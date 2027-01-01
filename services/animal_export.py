"""The animal export with filters (CUSTOM_EXPORT_PLAN.md): the address read into a checked set of filters, and the
one query the page and the Excel file both use. Nothing here knows about Flask (like bulk_io.py): app.py passes in
the address, today, the breeds the herd has and the register's query, and shows the messages (Msg) in the visitor's
language. Nothing is saved or changed by the page.

    f, errors = parse(request.args, today, breeds, milk_allowed=admin)
    sql, args = query(base_sql, base_args, f, today)          # one row per animal, sorted by the caller
"""
from dataclasses import dataclass, field
from datetime import date

from services import breeding, checks
from services import nakshatra as nak
from services.checks import msg

RESULTS = ("Pending", "Confirmed", "Not pregnant", "Calved")
METHODS = ("Artificial insemination", "Natural service")
SEXES = ("Female", "Male")
STATUSES = ("Active", "Sold", "Dead")
UNITS = ("years", "months")
MAX_AGE = 600                 # months: an age box above 50 years is a typing slip
MAX_WORDS = 10                # semen words looked for

# the register's quick filters (app._STAGE_SQL) on this query's outer alias
STAGE_SQL = {"pregnant": "a.is_pregnant", "milking": "a.is_milking", "pregnant_milking": "a.is_pregnant AND a.is_milking",
             "dry": "a.is_dry", "heifer": "a.is_heifer", "calf": "a.is_calf"}

# (key, heading, group). The headings are translated in i18n.MR. No purchase price in this file.
COLUMNS = [
    ("tag", "Tag", "animal"), ("name", "Name", "animal"), ("sex", "Sex", "animal"), ("breed", "Breed", "animal"),
    ("dob", "Date of birth", "animal"), ("age", "Age", "animal"), ("age_months", "Age in months", "animal"),
    ("nakshatra", "Nakshatra", "animal"), ("status", "Status", "animal"),
    ("other_name", "Other name", "animal"), ("species", "Type", "animal"), ("birth_time", "Birth time", "animal"),
    ("nak_basis", "Nakshatra basis", "animal"), ("color", "Colour", "animal"), ("weight", "Weight (kg)", "animal"),
    ("mother", "Mother", "animal"), ("father", "Father", "animal"), ("source", "Source", "animal"),
    ("left_on", "Date sold or died", "animal"), ("left_note", "Note on sale or death", "animal"),
    ("notes", "Notes", "animal"),
    ("stage", "Stage", "breeding"), ("svc_date", "Service date", "breeding"), ("svc_method", "Method", "breeding"),
    ("svc_semen", "Semen or bull", "breeding"), ("svc_result", "Result", "breeding"),
    ("svc_fits", "Number of services that fit", "breeding"), ("expected", "Expected calving", "breeding"),
    ("last_calving", "Last calving", "breeding"), ("calf_sex", "Calf's sex", "breeding"),
    ("calvings", "Number of calvings", "breeding"), ("last_heat", "Last heat", "breeding"),
    ("litres", "Litres", "milk"), ("milk_days", "Days with milk", "milk"),
    ("litres_per_day", "Litres per day with milk", "milk"),
]
KEYS = [k for k, _, _ in COLUMNS]
LABELS = {k: label for k, label, _ in COLUMNS}
GROUPS = (("animal", "Animal"), ("breeding", "Breeding"), ("milk", "Milk in the period"))
DEFAULT = ("tag", "name", "sex", "breed", "dob", "age", "age_months", "nakshatra", "status")
SERVICE_COLS = ("svc_date", "svc_method", "svc_semen", "svc_result", "svc_fits")
MILK_COLS = ("litres", "milk_days", "litres_per_day")

# the names in the address of the filters under "More filters" (the <details> is open when one is used)
MORE = ("q", "sex", "status", "stage", "exp_from", "exp_to", "calv_from", "calv_to", "milk_from", "milk_to")


@dataclass
class Filters:
    dob_from: date | None = None
    dob_to: date | None = None
    dob_unknown: bool = False
    age_from: int | None = None
    age_to: int | None = None
    age_unit: str = "years"
    naks: list = field(default_factory=list)
    nak_unknown: bool = False
    breeds: list = field(default_factory=list)
    breed_unknown: bool = False
    svc_from: date | None = None
    svc_to: date | None = None
    semen: str = ""
    method: str | None = None
    results: list = field(default_factory=list)
    svc_latest: bool = False
    q: str = ""
    sex: str | None = None
    status: str = "Active"          # as in the register; "" is every status
    stage: str | None = None
    exp_from: date | None = None
    exp_to: date | None = None
    calv_from: date | None = None
    calv_to: date | None = None
    milk_from: date | None = None
    milk_to: date | None = None
    cols: list = field(default_factory=list)   # the columns of the file, in COLUMNS order
    milk_allowed: bool = True

    @property
    def months(self):
        """The age boxes in months: (from, to)."""
        k = 12 if self.age_unit == "years" else 1
        return (None if self.age_from is None else self.age_from * k, None if self.age_to is None else self.age_to * k)

    @property
    def uses_dob(self):
        return bool(self.dob_from or self.dob_to or self.age_from is not None or self.age_to is not None)

    @property
    def uses_nak(self):
        return bool(self.naks)

    @property
    def uses_breed(self):
        return bool(self.breeds)

    @property
    def uses_service(self):
        return bool(self.svc_from or self.svc_to or self.semen or self.method or self.results or self.svc_latest)

    @property
    def uses_expected(self):
        return bool(self.exp_from or self.exp_to)

    @property
    def uses_calving(self):
        return bool(self.calv_from or self.calv_to)

    @property
    def uses_milk(self):
        return bool(self.milk_from or self.milk_to)

    @property
    def more_open(self):
        return bool(self.q or self.sex or self.status != "Active" or self.stage or self.uses_expected
                    or self.uses_calving or self.uses_milk)

    @property
    def words(self):
        return [w for w in self.semen.split() if w][:MAX_WORDS]


def _day(args, name, errors):
    d, bad = checks.parse_day(args.get(name))
    if bad:
        errors[name] = msg("Choose a date.")
    return d


def _pair(args, lo, hi, errors):
    a, b = _day(args, lo, errors), _day(args, hi, errors)
    if a and b and b < a and hi not in errors:
        errors[hi] = msg("The end date can't be before the start date.")
    return a, b


def _whole(args, name, errors):
    t = (args.get(name) or "").strip()
    if not t:
        return None
    if not t.isdigit() or int(t) > MAX_AGE:
        errors[name] = msg("Type a whole number.")
        return None
    return int(t)


def parse(args, today, breeds, milk_allowed=True):
    """(Filters, errors {field: Msg}) from the address. A wrong date or number, or a "from" after its "to", is an
    error at its field (the caller then shows no list and makes no file). An unknown nakshatra, breed, result,
    method, sex, status, stage or column is dropped; so is milk when milk_allowed is False (staff)."""
    errors = {}
    tick = lambda k: args.get(k) in ("1", "on", "yes")  # noqa: E731
    f = Filters(milk_allowed=milk_allowed)
    f.dob_from, f.dob_to = _pair(args, "dob_from", "dob_to", errors)
    f.dob_unknown = tick("dob_unknown")
    f.age_from, f.age_to = _whole(args, "age_from", errors), _whole(args, "age_to", errors)
    f.age_unit = args.get("age_unit") if args.get("age_unit") in UNITS else "years"
    if f.age_from is not None and f.age_to is not None and f.age_to < f.age_from:
        errors["age_to"] = msg("The upper age can't be below the lower age.")
    f.naks = [k for k in nak.KEYS if k in set(args.getlist("nak"))]
    f.nak_unknown = tick("nak_unknown")
    f.breeds = [b for b in breeds if b in set(args.getlist("breed"))]
    f.breed_unknown = tick("breed_unknown")
    f.svc_from, f.svc_to = _pair(args, "svc_from", "svc_to", errors)
    f.semen = " ".join((args.get("semen") or "").split())[:200]
    f.method = args.get("method") if args.get("method") in METHODS else None
    f.results = [r for r in RESULTS if r in set(args.getlist("result"))]
    f.svc_latest = tick("svc_latest")
    f.q = (args.get("q") or "").strip()[:100]
    f.sex = args.get("sex") if args.get("sex") in SEXES else None
    status = args.get("status", "Active")
    f.status = status if status in STATUSES or status == "" else "Active"
    f.stage = args.get("stage") if args.get("stage") in STAGE_SQL else None
    f.exp_from, f.exp_to = _pair(args, "exp_from", "exp_to", errors)
    f.calv_from, f.calv_to = _pair(args, "calv_from", "calv_to", errors)
    if milk_allowed:
        f.milk_from, f.milk_to = _pair(args, "milk_from", "milk_to", errors)
    chosen = set(args.getlist("col"))
    f.cols = [k for k in KEYS if k in chosen and (k not in MILK_COLS or f.uses_milk)]
    if not f.cols:
        f.cols = default_columns(f)
    return f, errors


def default_columns(f):
    """The columns ticked at the start: the usual ones, and the columns of each filter in use."""
    on = set(DEFAULT)
    if f.uses_service:
        on |= set(SERVICE_COLS)
    if f.uses_expected:
        on.add("expected")
    if f.uses_calving:
        on.add("last_calving")
    if f.stage:
        on.add("stage")
    if f.uses_milk:
        on |= set(MILK_COLS)
    return [k for k in KEYS if k in on]


def like(text):
    """A LIKE pattern for text anywhere, with %, _ and \\ as plain characters (ESCAPE '\\')."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _gestation_sql(species):
    """breeding.gestation_days in SQL: the days from service to calving by type."""
    whens = " ".join(f"WHEN {species}='{k}' THEN {v}" for k, v in breeding.GESTATION_DAYS.items())
    return f"(CASE {whens} ELSE {breeding.DEFAULT_GESTATION_DAYS} END)"


RESULT_SQL = ("CASE WHEN b.actual_calving IS NOT NULL OR EXISTS (SELECT 1 FROM calvings v WHERE v.breeding_id=b.id"
              " AND v.kind='Delivery') THEN 'Calved' ELSE b.pregnancy END")
EXPECTED_SQL = f"COALESCE(b.expected_calving, b.date + {_gestation_sql('a.species')})"
LATEST = "b.id = (SELECT x.id FROM breedings x WHERE x.cattle_id=a.id ORDER BY x.date DESC, x.id DESC LIMIT 1)"


def service_conditions(f):
    """(SQL on breedings b of animal a, args): every service condition, all on one and the same service."""
    conds, args = [], []
    if f.svc_latest:
        conds.append(LATEST)
    if f.svc_from:
        conds.append("b.date >= %s")
        args.append(f.svc_from)
    if f.svc_to:
        conds.append("b.date <= %s")
        args.append(f.svc_to)
    for w in f.words:  # every word, in any order and any case
        conds.append("b.bull_or_semen ILIKE %s ESCAPE '\\'")
        args.append(like(w))
    if f.method:
        conds.append("b.method = %s")
        args.append(f.method)
    if f.results:
        conds.append(f"({RESULT_SQL}) = ANY(%s)")
        args.append(list(f.results))
    return " AND ".join(conds) or "TRUE", args


def _either(known, unknown_sql, with_unknown):
    """A filter with its "Not known" tick: the known condition, or also the animals without the value."""
    if known and with_unknown:
        return f"(({known}) OR {unknown_sql})"
    if known:
        return known
    return unknown_sql if with_unknown else None


def query(base_sql, base_args, f, today, unknown=None):
    """(SQL, args) of the matching animals, one row each, not sorted: the register's columns and flags (base_sql,
    the register's query with its args) and the export's own: the newest service that fits (svc_*: id, date, method,
    semen, result, expected, actual, fits), the expected calving of a pregnant cow (exp_calving), the last calving
    (last_calving, n_calvings, calf_sex), the last heat and, with a milk period, litres and milk_days.
    unknown: "dob", "nak" or "breed": that filter as "value not known" instead (the notes under the count)."""
    svc_sql, svc_args = service_conditions(f)
    parts, args = [], list(base_args)
    milk = f.uses_milk and f.milk_allowed
    milk_args = []
    if milk:
        mconds = ["m.cattle_id=a.id"]
        if f.milk_from:
            mconds.append("m.date >= %s")
            milk_args.append(f.milk_from)
        if f.milk_to:
            mconds.append("m.date <= %s")
            milk_args.append(f.milk_to)
    sql = (
        "SELECT a.*, fs.*, ls.exp_calving, lc.last_calving, lc.n_calvings,"
        " (SELECT string_agg(v.calf_sex, ', ' ORDER BY v.id) FROM calvings v WHERE v.cattle_id=a.id"
        "  AND v.kind='Delivery' AND v.date=lc.last_calving) AS calf_sex,"
        " (SELECT max(h.date) FROM heats h WHERE h.cattle_id=a.id) AS last_heat"
        + (", mk.litres, mk.milk_days" if milk else "")
        + f" FROM ({base_sql}) a"
        f" LEFT JOIN LATERAL (SELECT b.id AS svc_id, b.date AS svc_date, b.method AS svc_method,"
        f"  b.bull_or_semen AS svc_semen, {RESULT_SQL} AS svc_result, {EXPECTED_SQL} AS svc_expected,"
        f"  b.actual_calving AS svc_actual, COUNT(*) OVER () AS svc_fits FROM breedings b"
        f"  WHERE b.cattle_id=a.id AND {svc_sql} ORDER BY b.date DESC, b.id DESC LIMIT 1) fs ON TRUE"
        f" LEFT JOIN LATERAL (SELECT {EXPECTED_SQL} AS exp_calving FROM breedings b WHERE b.cattle_id=a.id"
        "  ORDER BY b.date DESC, b.id DESC LIMIT 1) ls ON TRUE"
        " LEFT JOIN LATERAL (SELECT max(d) AS last_calving, count(*) AS n_calvings FROM (SELECT v.date AS d FROM calvings v"
        "  WHERE v.cattle_id=a.id AND v.kind='Delivery' UNION SELECT b.actual_calving FROM breedings b"
        "  WHERE b.cattle_id=a.id AND b.actual_calving IS NOT NULL) x) lc ON TRUE"
        + (f" LEFT JOIN LATERAL (SELECT sum(m.litres) AS litres, count(DISTINCT m.date) AS milk_days FROM milk_records m"
           f"  WHERE {' AND '.join(mconds)}) mk ON TRUE" if milk else "")
        + " WHERE TRUE")
    args += svc_args + milk_args

    def add(cond, *values):
        nonlocal sql
        if cond:
            sql += f" AND {cond}"
            args.extend(values)

    # birth date and age (age: on the day, today for an active animal, the day it left for a sold or dead one)
    known, known_args = [], []
    if f.dob_from:
        known.append("a.dob >= %s")
        known_args.append(f.dob_from)
    if f.dob_to:
        known.append("a.dob <= %s")
        known_args.append(f.dob_to)
    lo, hi = f.months
    ref = "(CASE WHEN a.status='Active' THEN %s::date ELSE a.left_on END)"
    if lo is not None:
        known.append(f"a.dob <= ({ref} - make_interval(months => %s))::date")
        known_args += [today, lo]
    if hi is not None:
        known.append(f"a.dob >= ({ref} - make_interval(months => %s))::date")
        known_args += [today, hi]
    if unknown == "dob":
        add("a.dob IS NULL")
    else:
        cond = _either(" AND ".join(known), "a.dob IS NULL", f.dob_unknown)
        add(cond, *(known_args if known else []))
    # nakshatra and breed, with their "Not known"
    if unknown == "nak":
        add("a.nakshatra IS NULL")
    else:
        add(_either("a.nakshatra = ANY(%s)" if f.naks else "", "a.nakshatra IS NULL", f.nak_unknown),
            *([list(f.naks)] if f.naks else []))
    no_breed = "NULLIF(a.breed, '') IS NULL"
    if unknown == "breed":
        add(no_breed)
    else:
        add(_either("a.breed = ANY(%s)" if f.breeds else "", no_breed, f.breed_unknown),
            *([list(f.breeds)] if f.breeds else []))
    if f.uses_service:
        add("fs.svc_id IS NOT NULL")
    if f.q:
        p = like(f.q)
        add("(a.tag_no ILIKE %s ESCAPE '\\' OR a.name ILIKE %s ESCAPE '\\' OR a.other_name ILIKE %s ESCAPE '\\'"
            " OR a.sire ILIKE %s ESCAPE '\\')", p, p, p, p)
    if f.sex:
        add("a.sex = %s", f.sex)
    if f.status:
        add("a.status = %s", f.status)
    if f.stage:
        add(STAGE_SQL[f.stage])
    if f.uses_expected:  # the latest service is Confirmed and not calved: the register's "Pregnant"
        add("a.is_pregnant")
        if f.exp_from:
            add("ls.exp_calving >= %s", f.exp_from)
        if f.exp_to:
            add("ls.exp_calving <= %s", f.exp_to)
    if f.calv_from:
        add("lc.last_calving >= %s", f.calv_from)
    if f.calv_to:
        add("lc.last_calving <= %s", f.calv_to)
    if milk:
        add("mk.milk_days > 0")
    return sql, args


def services_query(animals_sql, animals_args, f):
    """(SQL, args) of every service that fits, of the matching animals: the file's Services sheet."""
    svc_sql, svc_args = service_conditions(f)
    return (f"SELECT a.tag_no, a.name, b.date, b.method, b.bull_or_semen, {RESULT_SQL} AS result,"
            f" {EXPECTED_SQL} AS expected, b.actual_calving FROM ({animals_sql}) a JOIN breedings b"
            f" ON b.cattle_id=a.id WHERE {svc_sql} ORDER BY a.tag_no, b.date, b.id",
            list(animals_args) + svc_args)


def age_months(dob, day):
    """Whole months from dob to day (29 Feb is reached on 28 Feb + 1 day, as in the query); None without both."""
    if not dob or not day:
        return None
    months = (day.year - dob.year) * 12 + day.month - dob.month - (1 if day.day < dob.day else 0)
    return max(months, 0)


def age_day(r, today):
    """The day an animal's age is for: today while active, else the day it left (None if that is not known)."""
    return today if r.get("status") == "Active" else r.get("left_on")


def nakshatra_basis(r):
    """How the saved nakshatra came: Birth time, Approximate (no birth time) or Typed (not the calculated one)."""
    if not r.get("nakshatra"):
        return ""
    if not r.get("dob"):
        return "Typed"
    b = nak.birth(r["dob"], r.get("birth_time") or None)
    if r["nakshatra"] != b.key:
        return "Typed"
    return "Birth time" if r.get("birth_time") and not b.approximate else "Approximate (no birth time)"


def type_words(notes):
    """The client's own words for a breed saved as Other: the notes line "Client's file: TYPE ..."."""
    for line in (notes or "").splitlines():
        if line.startswith("Client's file: TYPE "):
            return line[len("Client's file: TYPE "):].strip()
    return ""


def words(f, tr, name_of_nak, fmt):
    """The filters in words, [(heading, text)], for the Filters sheet: tr translates, name_of_nak(key) gives a
    nakshatra's name, fmt(date) a date."""
    out = []
    span = lambda a, b: f"{fmt(a) if a else '…'} – {fmt(b) if b else '…'}"  # noqa: E731
    known = lambda text, on: text + (f"; {tr('Not known')}" if on else "")  # noqa: E731
    if f.dob_from or f.dob_to or f.dob_unknown:
        out.append((tr("Birth date"), known(span(f.dob_from, f.dob_to) if f.dob_from or f.dob_to else "", f.dob_unknown)
                    .strip("; ")))
    if f.age_from is not None or f.age_to is not None:
        unit = tr("years") if f.age_unit == "years" else tr("months")
        out.append((tr("Age"), f"{'' if f.age_from is None else f.age_from} – {'' if f.age_to is None else f.age_to}"
                                f" {unit}".strip()))
    if f.naks or f.nak_unknown:
        out.append((tr("Nakshatra"), known(", ".join(name_of_nak(k) for k in f.naks), f.nak_unknown).strip("; ")))
    if f.breeds or f.breed_unknown:
        out.append((tr("Breed"), known(", ".join(tr(b) for b in f.breeds), f.breed_unknown).strip("; ")))
    if f.uses_service:
        bits = []
        if f.svc_from or f.svc_to:
            bits.append(span(f.svc_from, f.svc_to))
        if f.semen:
            bits.append(f"{tr('Semen or bull')}: {f.semen}")
        if f.method:
            bits.append(tr(f.method))
        if f.results:
            bits.append(", ".join(tr(r) for r in f.results))
        if f.svc_latest:
            bits.append(tr("Only the latest service"))
        out.append((tr("Insemination (service)"), "; ".join(bits)))
    if f.q:
        out.append((tr("Search"), f.q))
    if f.sex:
        out.append((tr("Sex"), tr(f.sex)))
    out.append((tr("Status"), tr(f.status) if f.status else tr("All")))
    if f.stage:
        out.append((tr("Stage"), tr(breeding.STAGES[f.stage])))
    if f.uses_expected:
        out.append((tr("Expected calving"), span(f.exp_from, f.exp_to)))
    if f.uses_calving:
        out.append((tr("Last calving"), span(f.calv_from, f.calv_to)))
    if f.uses_milk and f.milk_allowed:
        out.append((tr("Milk in a period"), span(f.milk_from, f.milk_to)))
    return out
