"""The rules a value must follow before it is saved: the same for the forms (app.py) and for imports (bulk_io.py).

Nothing here knows about Flask or the database. Each check gets values already read (dates as date, numbers as
Decimal, None for blank), "today" in India time from the caller, and returns [(field, Msg)]: a problem per field,
in English with its values, which the app shows beside the field in the visitor's language.
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

MAX_MILK_LITRES_PER_SESSION = Decimal(50)   # one cow, one milking: more than this is a typing mistake
PURITY = ["Pure", "Cross"]
A2_STATUSES = ["A2A2", "A1A2", "A1A1", "Not tested"]
STATUSES = ["Active", "Sold", "Dead"]   # a Sold or Dead animal keeps its records; it leaves herd counts and reminders
INAPH_RE = re.compile(r"[0-9]{12}")

# the dates of things that have already happened, by record kind: never after today
DONE_DATES = {"health": ("date",), "vaccinations": ("date_given",), "feeding": ("date",),
              "breeding": ("date", "actual_calving"), "milk": ("date",), "heats": ("date",), "calvings": ("date",)}
OPTIONAL_CHOICES = {"calf_sex"}  # a select that may stay blank
# numbers that must be more than 0 (a record of nothing is a mistake); other numbers may be 0
POSITIVE = {"feeding": ("quantity_kg",), "milk": ("litres",)}
FREE_TEXT_CHOICES = {"vaccine"}  # a task can name a vaccine that is not in the list


class Msg(NamedTuple):
    """A message in English with its values, e.g. Msg("Tag {tag}: ...", {"tag": "GIR-1"})."""
    text: str
    values: dict


def msg(text, **values):
    return Msg(text, values)


def norm_tag(tag):
    """A tag number as compared for uniqueness: spaces left out, any case ("GIR-001", "gir-001 ", "GIR - 001")."""
    return re.sub(r"\s+", "", tag or "").lower()


def parse_number(text):
    """(Decimal, None), (None, None) for blank, or (None, "bad") for text that is not a number."""
    t = (text or "").strip().replace(",", "") if isinstance(text, str) else text
    if t in (None, ""):
        return None, None
    if isinstance(t, Decimal):
        return t, None
    try:
        n = Decimal(str(t))
    except InvalidOperation:
        return None, "bad"
    return (n, None) if n.is_finite() else (None, "bad")


def parse_day(text):
    """(date, None), (None, None) for blank, or (None, "bad") for text that is not a YYYY-MM-DD date."""
    if isinstance(text, date):
        return text, None
    t = (text or "").strip()
    if not t:
        return None, None
    try:
        d = date.fromisoformat(t)
    except ValueError:
        return None, "bad"
    return (d, None) if 1900 <= d.year <= 2100 else (None, "bad")


def _future(field, label, d, today):
    return [(field, msg("{col}: can't be after today.", col=label))] if d and d > today else []


def genetics_problems(vals, labels):
    """Tidy the Genetics fields in place (as the cattle form and the import keep them); [(field, Msg)]."""
    out = []
    vals["breed_purity"] = vals.get("breed_purity") if vals.get("breed_purity") in PURITY else None
    vals["a2_status"] = vals.get("a2_status") if vals.get("a2_status") in A2_STATUSES else None
    if vals["breed_purity"] != "Cross":
        vals["cross_percent"] = None  # a cross % only means something for a cross-bred animal
    else:
        pct, bad = parse_number(vals.get("cross_percent"))
        if bad or (pct is not None and not 0 <= pct <= 100):
            out.append(("cross_percent", msg("Cross % must be a number from 0 to 100.")))
        else:
            vals["cross_percent"] = pct
    for k in ("a2_test_lab", "registration_no"):
        vals[k] = (vals.get(k) or "").strip() or None
    if vals.get("inaph_id"):
        vals["inaph_id"] = re.sub(r"[\s-]", "", str(vals["inaph_id"]))
        if not INAPH_RE.fullmatch(vals["inaph_id"]):
            out.append(("inaph_id", msg("The INAPH / Pashu Aadhaar number must be 12 digits.")))
    else:
        vals["inaph_id"] = None
    return out


def cattle_problems(vals, today, labels, *, self_tag=None, self_id=None, dam=None, sire_animal=None):
    """The cattle rules beyond what the form or file says about each cell.

    vals: weight_kg (Decimal), dob, purchase_date, a2_test_date (date), dam_id, sire (text).
    dam: the chosen mother {"id", "sex", "tag_no"} (or None); sire_animal: the animal whose tag the sire text is,
    if it is one (free semen IDs are not animals). A blank mother, father, weight or birth date is fine.
    """
    out = []
    lab = lambda k: labels.get(k, k)  # noqa: E731 (an import has no column for some fields)
    w = vals.get("weight_kg")
    if w is not None and w <= 0:
        out.append(("weight_kg", msg("{col}: must be more than 0.", col=lab("weight_kg"))))
    for k in ("dob", "purchase_date", "a2_test_date"):
        out += _future(k, lab(k), vals.get(k), today)
    if dam is not None:
        if (self_id is not None and dam["id"] == self_id) or (self_tag and norm_tag(dam["tag_no"]) == norm_tag(self_tag)):
            out.append(("dam_id", msg("{col}: an animal can't be its own mother.", col=lab("dam_id"))))
        elif dam["sex"] != "Female":
            out.append(("dam_id", msg("{col}: {tag} is not a female.", col=lab("dam_id"), tag=dam["tag_no"])))
    sire = (vals.get("sire") or "").strip()
    if sire and self_tag and norm_tag(sire) == norm_tag(self_tag):
        out.append(("sire", msg("{col}: an animal can't be its own father.", col=lab("sire"))))
    elif sire_animal is not None:
        if self_id is not None and sire_animal.get("id") == self_id:
            out.append(("sire", msg("{col}: an animal can't be its own father.", col=lab("sire"))))
        elif sire_animal["sex"] != "Male":
            out.append(("sire", msg("{col}: {tag} is not a male.", col=lab("sire"), tag=sire_animal["tag_no"])))
    if "status" in vals:
        if vals["status"] not in STATUSES:
            out.append(("status", msg("{col}: choose one of the list.", col=lab("status"))))
        elif vals["status"] == "Active":  # back to Active: the date and note of the sale or death go
            for k in ("left_on", "left_note"):
                if k in vals:
                    vals[k] = None
        else:
            out += left_problems(vals.get("left_on"), today, vals.get("dob"), lab("left_on"))
    return out


def left_problems(left_on, today, dob=None, label="Date sold or died"):
    """The date an animal was sold or died: not after today, not before its birth. Blank is fine."""
    if not left_on:
        return []
    if left_on > today:
        return [("left_on", msg("{col}: can't be after today.", col=label))]
    if dob and left_on < dob:
        return [("left_on", msg("{col}: can't be before the date of birth.", col=label))]
    return []


def record_problems(kind, fields, vals, today):
    """A health, vaccination, feeding, breeding, milk, heat or calving record. fields: app.RECORDS[kind]["fields"];
    vals: dates as date, numbers as Decimal, None for blank."""
    out = []
    labels = {name: label for name, label, *_ in fields}
    for name, label, ftype, options in fields:
        v = vals.get(name)
        if ftype == "select":
            if v is None and name in OPTIONAL_CHOICES:
                continue
            if v is None:
                out.append((name, msg("Choose the pregnancy status.") if name == "pregnancy"
                            else msg("{col}: required.", col=label)))
            elif v not in options and name not in FREE_TEXT_CHOICES:
                out.append((name, msg("{col}: choose one of the list.", col=label)))
        elif ftype == "number" and v is not None:
            if name in POSITIVE.get(kind, ()) and v <= 0:
                out.append((name, msg("{col}: must be more than 0.", col=label)))
            elif v < 0:
                out.append((name, msg("{col}: can't be less than 0.", col=label)))
    if kind == "milk" and vals.get("litres") is not None and vals["litres"] > MAX_MILK_LITRES_PER_SESSION:
        out.append(("litres", msg("{col}: at most {n} litres in one session.", col=labels["litres"],
                                  n=MAX_MILK_LITRES_PER_SESSION)))
    for name in DONE_DATES.get(kind, ()):
        out += _future(name, labels[name], vals.get(name), today)
    if kind == "health" and vals.get("date_to") and vals.get("date") and vals["date_to"] < vals["date"]:
        out.append(("date_to", msg("{col}: can't be before the date.", col=labels["date_to"])))
    if kind == "vaccinations" and vals.get("next_due") and vals.get("date_given") \
            and vals["next_due"] < vals["date_given"]:
        out.append(("next_due", msg("{col}: can't be before the date given.", col=labels["next_due"])))
    return out


def product_problems(vals, categories):
    """vals: name (text), price and stock (Decimal or None), category."""
    out = []
    if not (vals.get("name") or "").strip():
        out.append(("name", msg("Name: required.")))
    if vals.get("price") is None or vals["price"] <= 0:
        out.append(("price", msg("Price: must be more than 0.")))
    if vals.get("stock") is not None and vals["stock"] < 0:
        out.append(("stock", msg("Stock: can't be less than 0.")))
    if vals.get("category") not in categories:
        out.append(("category", msg("Category: choose one of the list.")))
    return out
