"""The farm's own Excel files, in the layout the farm keeps them: read them, find which animal each block means, and
write the same layout back. Nothing here knows about Flask (like bulk_io.py): app.py passes in the animals, the
remembered names and the milk already saved, and shows the problems (bulk_io.Msg) in the visitor's language.

The milk file, step by step:
    milk = read_milk(data, today)                          # every animal block with its records, and the problems
    found = match_all([b.label for b in milk.blocks], animals, remembered)
    plan = plan_milk(milk, chosen, saved, ticked)          # new records, the same, different, twice in the file
    (app.py saves plan.new in one transaction, with the new animals and the names chosen)
"""
import difflib
import hashlib
import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from services import breeding, checks
from services import nakshatra as nak
from services.bulk_io import MAX_BYTES, MAX_UNZIPPED, FileProblem
from services.checks import msg, norm_tag

SESSIONS = ("Morning", "Evening")
LETTERS = {"m": "Morning", "e": "Evening", "t": "Total"}
DAY_TOTALS = {"mt", "et", "tcollection"}    # the day's totals after the last animal: the blocks end there
MILK_MAX = checks.MAX_MILK_LITRES_PER_SESSION
OUTLIER_TIMES = 3                           # more than 3 times both neighbours' average: saved only when ticked
LITRE = Decimal("0.001")                    # milk is kept to 3 decimals (milk_records.litres NUMERIC(10,3))
SHOWN = 300                                 # problems and differences listed on a page; the rest are counted


def litres(v):
    """Litres to 3 decimals, half up (2.4265 -> 2.427). Excel's 2.4260000000000002 is 2.426."""
    return Decimal(str(v)).quantize(LITRE, rounding=ROUND_HALF_UP)


def _key(v):
    return re.sub(r"[\s.]+", "", str(v or "")).lower()


def _text(v):
    return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ("" if v is None else str(v))


def cell_name(row, col):
    """An Excel cell name from a row number (from 1) and a column index (from 0): C12."""
    return f"{get_column_letter(col + 1)}{row}"


# ---------------------------------------------------------------- reading the workbook

def open_workbook(filename, data):
    """The workbook of an uploaded .xlsx, values only (array formulas come back as their last value)."""
    if not (filename or "").lower().endswith(".xlsx"):
        raise FileProblem(msg("Choose the farm's Excel file (.xlsx)."))
    if not data:
        raise FileProblem(msg("The file is empty."))
    if len(data) > MAX_BYTES:
        raise FileProblem(msg("The file is larger than 5 MB."))
    buf = io.BytesIO(data)
    try:
        with zipfile.ZipFile(buf) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise FileProblem(msg("The Excel file is too large once unpacked."))
        return load_workbook(buf, read_only=True, data_only=True)
    except FileProblem:
        raise
    except Exception:  # not a zip, not a workbook, broken XML...
        raise FileProblem(msg("The file is not a valid Excel .xlsx file.")) from None


def _as_day(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(\d{4}-\d{2}-\d{2})\s*", v)
        if m:
            try:
                return date.fromisoformat(m.group(1))
            except ValueError:
                return None
    return None


# ---------------------------------------------------------------- the milk file

@dataclass(frozen=True)
class MilkValue:
    day: date
    session: str
    litres: Decimal
    row: int           # Excel row number
    col: int           # column index, from 0

    @property
    def key(self):
        return f"{self.day.isoformat()}|{self.session}"


@dataclass
class MilkBlock:
    label: str                      # the name in row 1, as written
    first_col: int                  # its first column (index from 0), for messages and the order on the page
    cols: dict                      # {"Morning": index, "Evening": index}
    records: list = field(default_factory=list)
    zeros: int = 0
    suspicious: set = field(default_factory=set)   # keys (MilkValue.key) more than OUTLIER_TIMES its neighbours
    blank: set = field(default_factory=set)        # (day, session) of dated rows whose cell is empty or 0
    sheet_no: int = 0                              # its sheet's place among the milk sheets (a file per year)

    @property
    def place(self):
        return (self.sheet_no, self.first_col)

    @property
    def column(self):
        return get_column_letter(self.first_col + 1)

    # what the "Which animal is this?" page reads, the same for a cow sheet
    match_text = property(lambda self: self.label)
    days = property(lambda self: sorted({r.day for r in self.records}))
    count = property(lambda self: len(self.records))
    sex = "Female"
    name = property(lambda self: parse_label(self.label).name)


@dataclass
class MilkFile:
    sheet: str
    blocks: list
    problems: list = field(default_factory=list)   # Msg, each naming its sheet and cell
    zeros: int = 0
    words: int = 0          # "closed", "Start"... : no record
    unreadable: int = 0     # 1..45
    over: int = 0           # more than MILK_MAX litres
    later: int = 0          # values on dates after today: not read

    @property
    def records(self):
        return [r for b in self.blocks for r in b.records]

    kind = "milk"
    entries = property(lambda self: self.blocks)


def _milk_layout(rows):
    """(name row, letter row, date column, M / E / T cells) of a sheet shaped like the milk file, or None: a row with
    M and E cells, the animal names in the row above it, and a column of dates under it."""
    for i, row in enumerate(rows[1:12], start=1):
        letters = [j for j, v in enumerate(row) if _key(v) in LETTERS]
        if not {"m", "e"} <= {_key(row[j]) for j in letters}:
            continue
        below = rows[i + 1:i + 40]
        for d in range(0, min(letters)):
            # only the filled cells of the column count: a new year's sheet may have three dates and empty rows
            filled = [r[d] for r in below if d < len(r) and r[d] is not None and _text(r[d])]
            if filled and sum(1 for v in filled if _as_day(v)) >= max(1, (len(filled) + 1) // 2):
                return i - 1, i, d, len(letters)
    return None


def read_milk(data, today, filename="milk.xlsx"):
    """The milk file: the sheet found by its shape (the date column, then a block of M / E / T per animal).
    Raises FileProblem when no sheet has that shape or a block can't be read without guessing."""
    wb = open_workbook(filename, data)
    try:
        milk = _milk_sheets(wb, today)
        if milk is not None:
            return milk
    except FileProblem:
        raise
    except Exception:
        raise FileProblem(msg("The file is not a valid Excel .xlsx file.")) from None
    finally:
        wb.close()
    raise FileProblem(msg("This is not the farm's milk file: no sheet has a date column with M / E / T under each "
                          "animal's name."))


def _milk_sheets(wb, today):
    """Every sheet shaped like the milk file, read as one MilkFile (a file per year: 2026 and 2027 in one workbook),
    or None when no sheet has that shape."""
    files = []
    for ws in wb.worksheets:
        layout = _milk_layout([list(r) for r in ws.iter_rows(max_row=12, values_only=True)])
        if layout:
            files.append(_read_milk_sheet(ws.title, [list(r) for r in ws.iter_rows(values_only=True)], layout[:3],
                                          today))
    if not files:
        return None
    milk = MilkFile(", ".join(f.sheet for f in files), [])
    for n, f in enumerate(files):
        for b in f.blocks:
            b.sheet_no = n
        milk.blocks += f.blocks
        milk.problems += f.problems
        for k in ("zeros", "words", "unreadable", "over", "later"):
            setattr(milk, k, getattr(milk, k) + getattr(f, k))
    return milk


def _blocks(names, letters, date_col, sheet):
    """The animal blocks between the date column and the day totals. Headings may be incomplete: a block without
    M / E / T is M, E, T in order; a name over "E" with no "M" has its morning in the column before."""
    width = max(len(names), len(letters))
    names = names + [None] * (width - len(names))
    letters = letters + [None] * (width - len(letters))
    stop = next((j for j in range(date_col + 1, width) if _key(names[j]) in DAY_TOTALS), width)
    starts = [j for j in range(date_col + 1, stop) if _text(names[j])]
    blocks, used, problems, totals = [], set(), [], {}
    for n, j in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else stop
        marked = {k: LETTERS[_key(letters[k])] for k in range(j, end) if _key(letters[k]) in LETTERS}
        cols = {}
        if not marked:  # no headings at all: M, E, T in order
            cols = {"Morning": j, "Evening": j + 1} if j + 1 < end else {}
            taken = {j, j + 1, j + 2} & set(range(j, end))
        else:
            for k, s in marked.items():
                if s in cols and s != "Total":
                    problems.append(msg("Sheet {sheet}, column {col} ({name}): two {letter} columns.", sheet=sheet,
                                        col=get_column_letter(j + 1), name=_text(names[j]), letter=s[0]))
                cols.setdefault(s, k)
            taken = set(marked)
            if "Morning" not in cols and cols.get("Evening") == j and j - 1 > date_col and j - 1 not in used:
                cols["Morning"] = j - 1  # the name sits over E: the column before it is the morning
                taken.add(j - 1)
        if marked and "Total" not in cols and all(x in cols for x in SESSIONS):
            after = max(cols.values()) + 1  # a column after E without "T": its total, if it always is M + E
            if after < end and after not in marked:
                totals[after] = (cols["Morning"], cols["Evening"])
        cols.pop("Total", None)
        for s in SESSIONS:
            if s not in cols:
                problems.append(msg("Sheet {sheet}, column {col} ({name}): no {session} column found, so this "
                                    "animal is not read.", sheet=sheet, col=get_column_letter(j + 1),
                                    name=_text(names[j]), session=s))
        if all(s in cols for s in SESSIONS):
            blocks.append(MilkBlock(_text(names[j]), min(cols.values()), {s: cols[s] for s in SESSIONS}))
        used |= taken
    return blocks, used, stop, problems, totals


def _number(v):
    """("zero" | "word" | "bad" | "ok", Decimal or None) for one cell; None for blank."""
    if v is None or isinstance(v, bool):
        return None, None
    if isinstance(v, (int, float)):
        n = litres(v)
    else:
        t = _text(v)
        if not t:
            return None, None
        if not re.search(r"\d", t):
            return "word", None  # closed, Start...
        try:
            n = litres(t)
        except InvalidOperation:
            return "bad", None
    if n == 0:
        return "zero", n
    return ("bad" if n < 0 else "ok"), n


def _read_milk_sheet(sheet, rows, layout, today):
    name_row, letter_row, date_col = layout
    blocks, used, stop, problems, totals = _blocks(rows[name_row], rows[letter_row], date_col, sheet)
    milk = MilkFile(sheet, blocks, problems)
    session_cols = {c for b in blocks for c in b.cols.values()}
    loose = set()  # columns with numbers that belong to no animal
    for i, row in enumerate(rows[letter_row + 1:], start=letter_row + 2):
        day = _as_day(row[date_col]) if date_col < len(row) else None
        if day is None:
            has = [j for j in session_cols if j < len(row) and _number(row[j])[0] in ("ok", "bad")]
            if has:
                milk.problems.append(msg("Sheet {sheet}, row {row}: milk without a date in {cell}; the row is not read.",
                                         sheet=sheet, row=i, cell=cell_name(i, date_col)))
            continue  # empty prefilled rows, notes under the table
        if day > today:
            milk.later += sum(1 for j in session_cols if j < len(row) and _number(row[j])[0] == "ok")
            continue
        for j in range(date_col + 1, min(stop, len(row))):
            if j in used or j in loose or _number(row[j])[0] != "ok":
                continue
            if j in totals:
                m, e = (_number(row[c] if c < len(row) else None) for c in totals[j])
                if _number(row[j])[1] == (m[1] if m[0] == "ok" else 0) + (e[1] if e[0] == "ok" else 0):
                    continue  # the block's total without its heading: not read, like every T
            loose.add(j)
        for b in blocks:
            for s, j in b.cols.items():
                kind, n = _number(row[j] if j < len(row) else None)
                if kind in (None, "zero"):
                    b.blank.add((day, s))
                if kind == "zero":
                    b.zeros += 1
                    milk.zeros += 1
                elif kind == "word":
                    milk.words += 1
                elif kind == "bad":
                    milk.unreadable += 1
                    milk.problems.append(msg("Sheet {sheet}, cell {cell} ({name}, {date}, {session}): {value} is not a "
                                             "number of litres.", sheet=sheet, cell=cell_name(i, j), name=b.label,
                                             date=day.isoformat(), session=s, value=_text(row[j])[:20]))
                elif kind == "ok" and n > MILK_MAX:
                    milk.over += 1
                    milk.problems.append(msg("Sheet {sheet}, cell {cell} ({name}, {date}, {session}): {value} L is more "
                                             "than {n} L in one session, so it is not saved.", sheet=sheet,
                                             cell=cell_name(i, j), name=b.label, date=day.isoformat(), session=s,
                                             value=f"{n.normalize():f}", n=MILK_MAX))
                elif kind == "ok":
                    b.records.append(MilkValue(day, s, n, i, j))
    for j in sorted(loose):
        milk.problems.append(msg("Sheet {sheet}, column {col}: numbers under no animal's name; they are not read.",
                                 sheet=sheet, col=get_column_letter(j + 1)))
    for b in blocks:
        _mark_outliers(b)
    return milk


def _mark_outliers(block):
    """A value more than OUTLIER_TIMES the average of the values before and after it (same animal and session)."""
    for s in SESSIONS:
        values = sorted((r for r in block.records if r.session == s), key=lambda r: r.day)
        for before, r, after in zip(values, values[1:], values[2:]):
            if r.litres > OUTLIER_TIMES * (before.litres + after.litres) / 2:
                block.suspicious.add(r.key)


# ---------------------------------------------------------------- which animal is this?

EAR_TAG = re.compile(r"\(\s*\d{6}\s*\)")          # a six-digit number in brackets: an ear tag, not for matching
_K = re.compile(r"(?:c\s*w\s*-?\s*k|khillar|k)\s*-?\s*0*(\d+)\s*(.*)", re.I)
_MAIN = re.compile(r"(?:cow|c\s*w)?\s*-?\s*0*(\d+)\s*(.*)", re.I)
_CALF = re.compile(r"(?:(?:fe)?male\s+)?calf\s+(?:of\s+)?(.+)", re.I)  # (Male) Calf of Cw 5, Calf cwk 22(Name)
_TRAILING_NAME = (re.compile(r"\s*\([^)]*\)\s*$"), re.compile(r"\s+-\s*[^-]+$"))  # "(Name)", " - Name"


@dataclass(frozen=True)
class Label:
    """A name from the farm's files, read. series "main" (tag Cw 5) or "K" (tag CwK 5), or None for a name only."""
    text: str
    series: str | None = None
    number: int | None = None
    name: str | None = None
    mother: "Label | None" = None

    @property
    def tag(self):
        if self.series is None:
            return None
        return f"{'CwK' if self.series == 'K' else 'Cw'} {self.number}"


def name_key(text):
    """A name from the files as it is remembered in animal_names: spaces squeezed, any case."""
    return re.sub(r"\s+", " ", text or "").strip().lower()


def parse_label(text):
    """Cow 5, Cow5, Cw 5, CW 05, 5, 5 (Name), 5 - Name, Cw-5 -Name: main 5. Cwk 5, Cw K 5, CW K5, K 5, Khillar 5: K 5.
    Calf of Cw 5 (Name): the calf called Name of main 5. Anything else: a name."""
    t = re.sub(r"\s+", " ", EAR_TAG.sub(" ", text or "")).strip()
    m = _CALF.fullmatch(t)
    if m:
        inner = parse_label(m.group(1))
        if inner.series is None:  # Calf of Bakula: the name is the mother's
            return Label(text, mother=Label(inner.name or m.group(1), name=inner.name))
        return Label(text, name=inner.name, mother=Label(inner.tag, inner.series, inner.number))
    for series, rx in (("K", _K), ("main", _MAIN)):
        m = rx.fullmatch(t)
        if m:
            return Label(text, series, int(m.group(1)), m.group(2).strip(" -()").strip() or None)
    return Label(text, name=t or None)


def _tag_series(tag):
    """(series, number) of a tag in the app, when it is written like the farm's numbers. A tag that is only a number
    is not the farm's Cw number: such a tag belongs to another animal."""
    if not tag or tag.strip().isdigit():
        return None
    lab = parse_label(tag)
    return (lab.series, lab.number) if lab.series and lab.name is None else None


@dataclass
class Found:
    """What a label means: cattle_id when it is decided; otherwise suggestions (ids, closest first)."""
    label: str
    cattle_id: int | None = None
    how: str = ""                   # remembered, number, tag, name, calf
    suggestions: list = field(default_factory=list)
    why: str = ""                   # k: a main number with only a K animal; several: more than one animal fits


class Herd:
    """The animals in the app, indexed for matching. animals: rows with id, tag_no, name, dam_id."""

    def __init__(self, animals, remembered):
        self.animals = {a["id"]: a for a in animals}
        self.remembered = {k: v for k, v in remembered.items() if v in self.animals}
        self.by_number = defaultdict(list)
        self.by_tag = defaultdict(list)
        self.by_name = defaultdict(list)
        for a in animals:
            s = _tag_series(a["tag_no"])
            if s:
                self.by_number[s].append(a["id"])
            self.by_tag[norm_tag(a["tag_no"])].append(a["id"])
            if a.get("name"):
                self.by_name[name_key(a["name"])].append(a["id"])

    def close(self, text, limit=5):
        """Animals whose tag or name is spelled close to `text`, closest first."""
        words = {}
        for a in self.animals.values():
            for w in (a["tag_no"], a.get("name")):
                if w:
                    words.setdefault(name_key(w), []).append(a["id"])
        out = []
        for w in difflib.get_close_matches(name_key(text), list(words), n=limit * 2, cutoff=0.6):
            out += [i for i in words[w] if i not in out]
        return out[:limit]

    def match(self, text):
        lab = parse_label(text)
        found = Found(text)
        if name_key(text) in self.remembered:
            found.cattle_id, found.how = self.remembered[name_key(text)], "remembered"
            return found
        t = _text(text)
        for tag in dict.fromkeys([t, *(_text(rx.sub("", t)) for rx in _TRAILING_NAME)]):  # a tag as it is in the app
            ids = self.by_tag.get(norm_tag(tag), []) if tag and not tag.isdigit() else []
            if len(ids) == 1:
                found.cattle_id, found.how = ids[0], "tag"
                return found
        if lab.mother is not None:
            return self._calf(lab, found)
        if lab.series:
            ids = self.by_number.get((lab.series, lab.number), [])
            if len(ids) == 1:
                found.cattle_id, found.how = ids[0], "number"
                return found
            if ids:
                found.suggestions, found.why = list(ids), "several"
            elif lab.series == "main" and self.by_number.get(("K", lab.number)):
                found.suggestions, found.why = list(self.by_number[("K", lab.number)]), "k"
        else:
            name = lab.name or ""
            cores = [rx.sub("", name) for rx in _TRAILING_NAME]  # GIR-1 (Meera), GIR-1 - Meera: the tag GIR-1
            tags = [self.by_tag.get(norm_tag(t), []) for t in dict.fromkeys(x for x in [name, *cores] if x)]
            for ids, how in [(ids, "tag") for ids in tags] + [(self.by_name.get(name_key(name), []), "name")]:
                if len(ids) == 1:
                    found.cattle_id, found.how = ids[0], how
                    return found
        found.suggestions += [i for i in self.close(lab.name or text) if i not in found.suggestions]
        return found

    def _calf(self, lab, found):
        mothers = self.by_number.get((lab.mother.series, lab.mother.number), []) if lab.mother.series else \
            self.by_name.get(name_key(lab.mother.name), [])
        if len(mothers) == 1 and lab.name:
            calves = [i for i in self.by_name.get(name_key(lab.name), []) if self.animals[i]["dam_id"] == mothers[0]]
            if len(calves) == 1:
                found.cattle_id, found.how = calves[0], "calf"
                return found
        # the calf's name as a tag: the tag an import gave it (a calf whose mother is in neither the file nor the
        # app is saved without one), only if that animal has no mother or this one
        ids = self.by_tag.get(norm_tag(lab.name), []) if lab.name and not lab.name.isdigit() else []
        if len(ids) == 1 and self.animals[ids[0]].get("dam_id") in (None, *mothers[:1]) and len(mothers) <= 1:
            found.cattle_id, found.how = ids[0], "tag"
            return found
        found.suggestions = self.close(lab.name or lab.text)
        return found


def new_animal_guess(text):
    """The tag and name a "New animal" starts with, from a label: Cw 5 / CwK 5 with its name, or the name."""
    lab = parse_label(text)
    if lab.series:
        return lab.tag, lab.name
    return (lab.name or text).strip()[:40], lab.name


# ---------------------------------------------------------------- a difference from the app (4D)

def _plain(v):
    """A value as text, the same on the summary and on confirm: the tick carries it."""
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return f"{v.normalize():f}"
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, tuple):
        return "|".join(_plain(x) for x in v)
    return str(v)


def _hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


@dataclass
class Diff:
    """One value the file has otherwise than the app. It is saved only when the admin ticks it on the summary, and
    only while the app still has the value the summary showed."""
    cid: int                    # the animal
    table: str                  # milk_records, cattle, breedings, calvings, heats, health_records
    row: object                 # the row's id; milk: (day, session); cattle: the animal's id
    field: str                  # the column
    label: str                  # what it is, in English (the page translates it)
    app: object                 # the app's value
    file: object                # the file's value
    day: date | None = None     # the record's date (None: the animal's own fields), for the order on the page
    sub: str = ""               # a line inside a text (a medicine line, a notes label)
    extra: dict = field(default_factory=dict)   # what the save needs besides the value

    @property
    def key(self):
        return f"{self.table}:{_plain(self.row)}:{self.field}:{self.sub}"

    @property
    def tick(self):
        """The checkbox value: which difference, and the app's value as shown."""
        return _hash(self.key) + "." + _hash(self.key + "\0" + _plain(self.app))


def ticks_of(values):
    """{key hash: full tick} of the ticks a form sent."""
    out = {}
    for v in values:
        k, _, _ = str(v).partition(".")
        if k:
            out[k] = str(v)
    return out


def tick_state(d, ticked):
    """None (not ticked), "use" (ticked, the app still has the value shown) or "stale" (the app's value changed)."""
    k = _hash(d.key)
    if k not in ticked:
        return None
    return "use" if ticked[k] == d.tick else "stale"


def newest_first(diffs):
    """The animal's own fields first, then by date, newest first."""
    return sorted(diffs, key=lambda d: (0, 0) if d.day is None else (1, -d.day.toordinal()))


@dataclass
class InApp:
    """A record of the file's animals the app has and the file doesn't (nothing is deleted)."""
    cid: int
    kind: str                   # RECORDS kind of app.py: milk, heats, breeding, calvings, health, vaccinations
    rid: int | None
    day: date
    what: str                   # English: "Morning", "Heat", "Service"...
    value: str = ""


# ---------------------------------------------------------------- what the milk file adds

@dataclass
class MilkPlan:
    new: list = field(default_factory=list)          # (cattle_id, day, session, litres)
    same: int = 0                                      # already in the app with this value: skipped
    different: list = field(default_factory=list)    # (block, MilkValue, litres in the app): the app's is kept
    twice: list = field(default_factory=list)        # (cattle_id, MilkValue, MilkValue): two blocks, one animal
    held: list = field(default_factory=list)         # (block, MilkValue): suspicious, not ticked
    left_out: int = 0                                  # records of blocks left out
    per_block: list = field(default_factory=list)    # (block, cattle_id or None, new count)
    diffs: list = field(default_factory=list)        # Diff: one for each of `different`
    not_in_file: list = field(default_factory=list)  # InApp: the app's milk on a day the file has empty or 0


def plan_milk(milk, chosen, saved, ticked=frozenset()):
    """What confirming would save. chosen: {block index: cattle_id or None (left out)}; saved: {(cattle_id, day,
    session): litres} already in milk_records for these animals; ticked: "block index|day|session" of suspicious
    values the admin wants saved."""
    plan = MilkPlan()
    seen = {}
    for n, b in enumerate(milk.blocks):
        cid = chosen.get(n)
        if cid is None:
            plan.left_out += len(b.records)
            plan.per_block.append((b, None, 0))
            continue
        for r in b.records:
            k = (cid, r.day, r.session)
            seen.setdefault(k, []).append((n, r))
    twice = {k for k, v in seen.items() if len(v) > 1}
    count = defaultdict(int)
    for k, values in seen.items():
        if k in twice:
            plan.twice.append((k[0], values[0][1], values[1][1]))
            continue
        n, r = values[0]
        b = milk.blocks[n]
        if k in saved:
            if saved[k] == r.litres:
                plan.same += 1
            else:
                plan.different.append((b, r, saved[k]))
                plan.diffs.append(Diff(k[0], "milk_records", (r.day, r.session), "litres", r.session, saved[k],
                                       r.litres, r.day, extra={"animal": b.label}))
        elif r.key in b.suspicious and f"{n}|{r.key}" not in ticked:
            plan.held.append((n, b, r))
        else:
            plan.new.append((k[0], r.day, r.session, r.litres))
            count[n] += 1
    plan.per_block += [(b, chosen[n], count[n]) for n, b in enumerate(milk.blocks) if chosen.get(n) is not None]
    plan.per_block.sort(key=lambda x: x[0].place)
    plan.different.sort(key=lambda x: (x[0].place, x[1].day, x[1].session))
    plan.twice.sort(key=lambda x: (x[1].day, x[1].session))
    plan.held.sort(key=lambda x: (x[1].place, x[2].day))
    for n, b in enumerate(milk.blocks):  # the app's milk on a day and session the file has empty or 0
        cid = chosen.get(n)
        if cid is None or not b.records:
            continue
        first, last = min(r.day for r in b.records), max(r.day for r in b.records)
        for (day, session) in sorted(b.blank):
            k = (cid, day, session)
            if first <= day <= last and k in saved and k not in seen:
                plan.not_in_file.append(InApp(cid, "milk", None, day, session, _plain(saved[k])))
    return plan


# ---------------------------------------------------------------- the milk file written back

EXPORT_MAX_BYTES = 4_400_000           # a download on Vercel is at most about 4.5 MB: larger is never sent
EXPORT_MAX_CELLS = 1_500_000           # far more would not fit in EXPORT_MAX_BYTES: not even built


def milk_heading(tag, name):
    """An animal's name in row 1 of the export: its tag, and its name in brackets. read_milk finds it again."""
    return f"{tag} ({name})" if name and name.strip() else tag


def milk_formulas(r, ncols):
    """The formulas of row r (Excel's number) after the animals' blocks: MT, ET and T Collection. Their ranges run
    from column C up to the column before the total itself (INDEX with COLUMN()), so M / E / T columns inserted for a
    new cow anywhere before MT are counted too, and a total never counts its own cell."""
    def upto(k):
        return f"$C{r}:INDEX(${r}:${r},COLUMN()-{k})", f"$C$2:INDEX($2:$2,COLUMN()-{k})"
    (m_vals, m_heads), (e_vals, e_heads) = upto(1), upto(2)
    mt, et = get_column_letter(ncols + 1), get_column_letter(ncols + 2)
    return [f'=IF(COUNT({m_vals}),SUMIF({m_heads},"M",{m_vals}),"")',
            f'=IF(COUNT({e_vals}),SUMIF({e_heads},"E",{e_vals}),"")',
            f'=IF(COUNT({mt}{r}:{et}{r}),SUM({mt}{r}:{et}{r}),"")']


def milk_workbook(animals, records, start, end):
    """The milk file's layout for the days start..end: Date, a block M / E / T per animal, then MT / ET / T Collection.
    animals: [(cattle_id, heading)] in order; records: {(cattle_id, day, session): litres}. Every day has its row,
    also those still to fill; T and the day's totals are Excel formulas (the import reads only M and E). The headings
    stay in English, as in the farm's file, so the file can be imported again."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Each Cow Vertical")
    ws.freeze_panes = "C3"
    ws.column_dimensions["B"].width = 12

    def bold(v):
        c = WriteOnlyCell(ws, value=v)
        c.font = Font(bold=True)
        return c

    ws.append([None, bold("Date")] + [x for _, h in animals for x in (bold(h), None, None)]
              + [bold("MT"), bold("ET"), bold("T Collection")])
    ws.append([None, None] + [bold(x) for _ in animals for x in ("M", "E", "T")])
    ncols = 2 + 3 * len(animals)   # columns A .. the last T
    day, r = start, 3
    while day <= end:
        d = WriteOnlyCell(ws, value=day)
        d.number_format = "yyyy-mm-dd"
        row = [None, d]
        for k, (cid, _) in enumerate(animals):
            m, e = records.get((cid, day, "Morning")), records.get((cid, day, "Evening"))
            mc, ec = get_column_letter(3 + 3 * k), get_column_letter(4 + 3 * k)
            row += [m, e, f'=IF(COUNT({mc}{r}:{ec}{r}),SUM({mc}{r}:{ec}{r}),"")']
        ws.append(row + (milk_formulas(r, ncols) if animals else [None, None, None]))
        day += timedelta(days=1)
        r += 1
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- the Cow Details file: one sheet per animal

# Labels in column A, as letters only (AGE (B.O.D) is AGEBOD); a slip within difflib 0.8 of one still counts.
COW_LABELS = {
    "NAME": ("NAME", "COWNAME"), "TYPE": ("TYPE", "BREED"),
    "MOTHER": ("MOTHERSDETAILS", "MOTHERDETAILS", "MOTHER", "MOTHERS"),
    "FATHER": ("FATHERSNAME", "FATHERNAME", "FATHER", "FATHERS"),
    "AGE": ("AGE", "AGEBOD", "BOD", "DOB", "DATEOFBIRTH"), "NAKSHATRA": ("NAKSHATRA", "NAKASHATRA", "NAKASHTRA"),
    "PREGNANCY": ("PREGNANCY",), "DELIVERY": ("DELIVERYDETAILS", "DELIVERY"), "CALF": ("CALF", "CALVES"),
    "HISTORY": ("HISTORY",), "ISSUES": ("ISSUESCURRENT", "CURRENTISSUES", "ISSUES"), "STATUS": ("CURRENTSTATUS",),
    "MEDICINE": ("MEDICINE", "MEDICINES"), "NOTES": ("NOTES", "NOTE"), "SOLD": ("SOLD", "SOLDDEAD"), "DEAD": ("DEAD",),
}
_ALIASES = {a: k for k, aliases in COW_LABELS.items() for a in aliases}
_JUNK_LABEL = re.compile(r"^(?:table\s*\d*|[*`'\s.-]*)$", re.I)   # Numbers' table titles, * and `
NOTHING = {"", "no", "n0", "nil", "none", "-", "--", "na", "n/a"}   # written under a label, says nothing
MONTHS = {m: n for n, names in enumerate([("jan", "january"), ("feb", "february"), ("mar", "march"),
                                          ("apr", "april"), ("may",), ("jun", "june"), ("jul", "july"),
                                          ("aug", "august"), ("sep", "sept", "september"),
                                          ("oct", "october"), ("nov", "november"), ("dec", "december")], 1)
          for m in names}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE_TEXT = re.compile(
    r"(?<!\d)(?P<d1>\d{1,2})\s*[/\-.]\s*(?P<m1>\d{1,2})\s*[/\-.]\s*(?P<y1>\d{4}|\d{2})(?!\d)"          # 25/8/2026, 27-6-26
    # 7 Jan. 2023, 12-Jan-23, 16Aug.23, 20Feb26, 5-Oct–25 (a long dash, or the broken character Numbers writes)
    r"|(?<!\d)(?P<d2>\d{1,2})\s*[-–—.]?\s*(?P<mon>" + _MON + r")(?![a-z])\.?\s*[-,–—\ufffd]?\s*(?P<y2>\d{4}|\d{2})?(?!\d)"
    , re.I)
_TO = re.compile(r"^\s*[.,]?\s*to\b", re.I)
_SOLD_WORDS = re.compile(r"^\s*cow\s+sold\b|\bsale\s+to\b|^\s*sold\s*$", re.I)
_DEATH_WORDS = re.compile(r"\b(death|dead|died|expired|expair(?:ed)?)\b", re.I)
_DEWORM = re.compile(r"de-?\s*worm", re.I)
_NUMBER_IN_TEXT = re.compile(r"\b(?:cow\s*no\.?|cw\s*-?\s*(?P<k>k)?|cow)\s*[-.:]?\s*0*(?P<n>\d{1,4})\b", re.I)
VACCINES = (("fmd|foot\\s*and\\s*mouth", "FMD (Foot and Mouth)", False), ("brucel", "Brucellosis", False),
            ("theiler", "Theileriosis", False), ("\\bhs\\b", "HS (Haemorrhagic Septicaemia)", False),
            ("\\bbq\\b", "BQ (Black Quarter)", False), ("lumpy", "Lumpy Skin Disease", True),
            ("anthrax", "Anthrax", True), ("rabies", "Rabies", True))


def cow_label(v):
    """The label a column-A cell holds (NAME, MEDICINE...), or None; DEAD - 15 Oct 2026 is DEAD."""
    t = _text(v)
    if not t or _JUNK_LABEL.match(t):
        return None
    if re.match(r"\s*dead\b", t, re.I):
        return "DEAD"
    letters = re.sub(r"[^A-Z]", "", t.upper())
    if letters in _ALIASES:
        return _ALIASES[letters]
    close = difflib.get_close_matches(letters, list(_ALIASES), n=1, cutoff=0.8)
    return _ALIASES[close[0]] if close else None


def _year(y, fallback=None):
    if not y:
        return fallback
    y = int(y)
    return y + 2000 if y < 100 else y


def find_dates(text):
    """[(date, start, end)] of the dates written in a text, in order. Slashes and dashes are day/month/year; a
    date without a year takes the year of the next one (20 Oct To 25 Oct 2026). A date that doesn't exist is left out."""
    found = []
    text = re.sub(r"(?<![a-z0-9])0ct(?![a-z])", "oct", text or "", flags=re.I)  # 16 0ct 2026: a zero for the O
    for m in _DATE_TEXT.finditer(text):
        if m.group("d1"):
            d, mo, y = int(m.group("d1")), int(m.group("m1")), _year(m.group("y1"))
        else:
            d, mo, y = int(m.group("d2")), MONTHS[m.group("mon").lower()[:3]], _year(m.group("y2"))
        found.append([d, mo, y, m.start(), m.end()])
    for i in range(len(found) - 2, -1, -1):
        if found[i][2] is None:
            found[i][2] = found[i + 1][2]
    out = []
    for d, mo, y, s, e in found:
        try:
            out.append((date(y, mo, d), s, e)) if y else None
        except ValueError:
            pass
    return out


@dataclass
class CowLine:
    """One medicine, history or issue line of a sheet."""
    day: date
    date_to: date | None
    text: str
    reason: str = ""
    doctor: str = ""
    open_end: bool = False       # "To" with no end date: one day, and "continued" in the notes
    row: int = 0


@dataclass
class CowBirth:
    """A dated line under DELIVERY DETAILS with male, female, calf, delivered or abortion on it: one calving."""
    day: date
    kind: str                       # Delivery / Abortion
    sex: str | None
    nakshatra: str | None
    words: str                      # the line as written: kept in the calving's notes
    sheet: str
    row: int

    @property
    def where(self):
        return f"{self.sheet} {cell_name(self.row, 1)}"


@dataclass
class HealthGroup:
    """One health record to be: every line of an animal's date (and date to)."""
    day: date
    date_to: date | None
    kind: str
    lines: list = field(default_factory=list)       # medicines (treatment), or the text of a history / issue line
    reasons: list = field(default_factory=list)     # diagnosis
    doctors: list = field(default_factory=list)     # vet_name
    continued: bool = False
    rows: list = field(default_factory=list)

    @property
    def key(self):
        return (self.day, self.date_to, self.kind in ("Check-up", "Illness") and self.kind)


@dataclass
class CowEntry:
    """One animal of the Cow Details file: one sheet, or the sheets with the same number joined."""
    label: str                                      # the sheet title, as matched and remembered
    sheets: list
    match_text: str                                 # what is matched: the title, or the NAME cell's number
    name: str | None = None
    other_name: str | None = None
    breed: str | None = None
    dob: date | None = None
    birth_time: str | None = None
    nakshatra: str | None = None
    nakshatra_unclear: bool = False                 # the file names one that can't be read: none is calculated
    sire: str | None = None
    mother_text: str | None = None
    sex: str | None = None                          # Male / Female when the file says it, else asked
    calf: bool = False
    notes: list = field(default_factory=list)       # "Client's file: ..." lines and the NOTES lines
    health: list = field(default_factory=list)      # HealthGroup
    vaccinations: list = field(default_factory=list)  # (CowLine, vaccine)
    calves: list = field(default_factory=list)      # (series, number) of calves this sheet names as its own
    title_mother: str | None = None                 # "Calf of Cw 5": the mother the sheet title names
    sold: list = field(default_factory=list)        # the client's words
    dead: bool = False
    dead_on: date | None = None
    death_words: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)   # Msg: two sheets or the title and NAME disagree
    births: list = field(default_factory=list)      # CowBirth: the calvings under DELIVERY DETAILS

    @property
    def count(self):
        return len(self.health) + len(self.vaccinations)

    @property
    def days(self):
        return sorted({g.day for g in self.health} | {v.day for v, _ in self.vaccinations})


@dataclass
class CowFile:
    entries: list
    problems: list = field(default_factory=list)    # Msg with sheet and row
    empty: list = field(default_factory=list)       # titles of sheets with nothing but labels
    sheets: int = 0
    medicine_rows: int = 0
    delivery_care: int = 0      # lines under DELIVERY DETAILS saved as health records or vaccinations
    delivery_notes: int = 0     # lines under DELIVERY DETAILS kept in the notes
    delivery_naks: int = 0      # births that got their nakshatra from the line under them
    kind = "cows"


def vaccine_of(text):
    """The vaccine a medicine line gives, or None. The illnesses are also treated: "For Lumpy", "Due to lumpy" and
    a treatment are not vaccinations; lumpy, anthrax and rabies count only with dose or vaccine; HS and BQ as words."""
    t = text.lower()
    if re.search(r"\b(for|due\s+to|treat\w*)\b", t):
        return None
    for pattern, vaccine, needs_dose in VACCINES:
        if re.search(pattern, t):
            if needs_dose and not re.search(r"dose|vaccin", t):
                return None
            return vaccine
    return "Other" if "vaccin" in t else None


def mother_of(text):
    """A Label for a mother written as Name (Cow No.16), Cw3 - Name, Name Cw62, a name; None for NO."""
    t = _text(text)
    if t.lower().strip(" .") in NOTHING:
        return None
    m = _NUMBER_IN_TEXT.search(t)
    if m:
        rest = _text((t[:m.start()] + " " + t[m.end():]).strip(" -()")).strip(" -()") or None
        return Label(t, "K" if m.group("k") else "main", int(m.group("n")), rest)
    lab = parse_label(re.sub(r"^\s*cw\s*k?\s+(?=\D)", "", t, flags=re.I))
    return Label(t, lab.series, lab.number, lab.name)


# The sex of a new animal the Cow Details file doesn't state: its own heat, insemination, pregnancy or calving says
# female; a male word says nothing sure (listed to check). Whole words only; heat stress / stroke is no heat; a line
# about the animal's own birth (born, delivered by Cw 5, calf of Cw 5) is skipped.
FEMALE_WORDS = re.compile(r"\b(?:heat(?!\s+(?:stress|stroke)\b)|in\s+heat|ai|a\.i|insemination|inseminated|semen|"
                          r"pregnan\w*|calved|calving|delivered|delivery|abort\w*)\b", re.I)
MALE_WORDS = re.compile(r"\b(?:male|bull|bulls|ox|oxen)\b|\bsemen\s+collect\w*", re.I)
OWN_BIRTH = re.compile(r"\bborn\b|\bdelivered\s+by\b|\bcalf\s+of\b", re.I)


def _sheet_texts(e):
    texts = [e.label, *e.notes, *(b.words for b in e.births), *(line.text for line, _ in e.vaccinations)]
    for g in e.health:
        texts += [*g.lines, *g.reasons] if isinstance(g, HealthGroup) else [g[1].text, g[1].reason]
    return [t for t in texts if t]


def sex_signs(e):
    """"male" when any text of the sheet has a male word (nothing is decided then), "female" for the animal's own
    calving, heat, insemination or pregnancy, else None."""
    texts = _sheet_texts(e)
    if any(MALE_WORDS.search(t) for t in texts):
        return "male"
    if e.births or any(FEMALE_WORDS.search(t) for t in texts if not OWN_BIRTH.search(t)):
        return "female"
    return None


def mother_mentions(cows, herd):
    """{id(entry): "sure" / "unsure"}: the entries another sheet names as its mother (MOTHER row or a "Calf of ..."
    title). "unsure" when the words fit more than one sheet or animal of the app (a number or name on two)."""
    by_num, by_name = defaultdict(list), defaultdict(list)
    for e in cows.entries:
        lab = parse_label(e.match_text)
        if lab.series and lab.mother is None:
            by_num[(lab.series, lab.number)].append(e)
        if e.name:
            by_name[name_key(e.name)].append(e)
    out = {}
    for e in cows.entries:
        for text in (e.mother_text, e.title_mother):
            lab = mother_of(text) if text else None
            if lab is None:
                continue
            if lab.series:
                found, app = by_num[(lab.series, lab.number)], herd.by_number.get((lab.series, lab.number), [])
            elif lab.name:
                found, app = by_name[name_key(lab.name)], herd.by_name.get(name_key(lab.name), [])
            else:
                continue
            sure = len(found) + len(app) == 1
            for m in found:
                if m is not e:
                    out[id(m)] = "sure" if sure and out.get(id(m)) != "unsure" else "unsure"
    return out


def sheet_label(title):
    """The sheet title as a label: Numbers' "- Table 1" left out; (Male) Calf of ... and Calf cwk 22(Name) read."""
    t = re.sub(r"\s*-?\s*table\s*\d+(?:-\d+)?\s*$", "", _text(title), flags=re.I).strip(" -")
    t = re.sub(r"\s*-\s*-\s*", " - ", t)
    return t or _text(title)


def _cells(row, width=8):
    row = list(row) + [None] * width
    return row[:max(width, len(row))]


def _meaningful(rows):
    return any(_text(v).lower().strip(" .") not in NOTHING for _, r in rows for v in r[1:] if v is not None)


def read_cows(data, today, filename="cows.xlsx", breeds=()):
    """The Cow Details file: every animal sheet (after Export Summary) with its details, medicines and marks.
    Raises FileProblem when no sheet has the labels."""
    wb = open_workbook(filename, data)
    try:
        sheets = [(ws.title, [_cells(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
    except Exception:
        raise FileProblem(msg("The file is not a valid Excel .xlsx file.")) from None
    finally:
        wb.close()
    return _read_cow_sheets(sheets, today, breeds)


def is_cow_file(sheets):
    labelled = sum(1 for _, rows in sheets if {cow_label(r[0]) for r in rows[:12]} >= {"NAME", "MEDICINE"}
                   or {cow_label(r[0]) for r in rows} >= {"NAME", "MEDICINE"})
    return labelled >= 1


FORM_TITLE = "New animal"
FORM_LABELS = ("NAME", "TYPE", "MOTHER'S DETAILS", "FATHERS NAME", "AGE (B.O.D)", "DELIVERY DETAILS", "HISTORY",
               "ISSUES CURRENT", "MEDICINE", "NOTES")


def is_form(title):
    """A copy of the export's empty form: New animal, New animal (2), New animal - Table 1."""
    return re.sub(r"[^a-z]", "", (title or "").lower()).startswith("newanimal")


def _read_cow_sheets(sheets, today, breeds):
    out = CowFile([])
    parsed = []
    for title, rows in sheets:
        if re.sub(r"[^a-z]", "", title.lower()) == "exportsummary":
            continue
        out.sheets += 1
        sections = _sections(rows)
        if not sections:
            out.empty.append(_text(title))
            continue
        if not any(_meaningful(rs) for _, rs in sections):
            out.empty.append(_text(title))
            continue
        e = _read_cow_sheet(title, sections, today, breeds, out)
        if is_form(title):  # a filled form is the animal its NAME cell says: Cw 200 Radha, or Radha
            text = e.match_text if parse_label(e.match_text).series else e.name
            if not text:
                out.problems.append(msg("Sheet {sheet}: fill in NAME, or the animal is not saved.", sheet=_text(title)))
                continue
            e.label = e.match_text = text
        parsed.append(e)
    by_tag = {}
    for e in parsed:
        lab = parse_label(e.match_text)
        key = (lab.series, lab.number) if lab.series and lab.mother is None else None
        if key and key in by_tag:
            _join(by_tag[key], e)
            continue
        if key:
            by_tag[key] = e
        out.entries.append(e)
    return out


def _sections(rows):
    """[(label, [(row number, cells)])]: every row belongs to the label above it."""
    out, current = [], None
    for i, r in enumerate(rows, start=1):
        lab = cow_label(r[0])
        if lab:
            current = [lab, []]
            out.append(current)
        elif current is None:
            continue
        else:
            extra, r = _text(r[0]), [None] + list(r[1:])
            if extra and not _JUNK_LABEL.match(extra):  # START DAILY: part of the row's text
                j = next((j for j in range(1, len(r)) if r[j] is None or isinstance(r[j], str)), len(r))
                r[j:j + 1] = [_text(f"{extra} {_text(r[j]) if j < len(r) else ''}")]
        current[1].append((i, r))
    return out if any(lab in ("NAME", "MEDICINE", "TYPE") for lab, _ in out) else []


def _first_text(rows):
    for _, r in rows:
        for v in r[1:]:
            if isinstance(v, str) and _text(v):
                return _text(v)
    return None


def _note(e, label, text):
    line = _text(f"Client's file: {label} {_text(text)}")
    if line not in e.notes:
        e.notes.append(line)


BREED_SPELLINGS = {"hariyani": "Hariana", "hariyana": "Hariana", "haryana": "Hariana", "haryani": "Hariana",
                   "hariani": "Hariana", "rathee": "Rathi", "rathii": "Rathi"}  # letters only, lower case


def _breed(text, breeds):
    t = re.sub(r"[^a-z]", "", (text or "").lower())
    plain = {re.sub(r"[^a-z]", "", b.lower()): b for b in breeds if b != "Other"}
    if t in plain:
        return plain[t]
    if BREED_SPELLINGS.get(t) in breeds:
        return BREED_SPELLINGS[t]
    close = difflib.get_close_matches(t, list(plain), n=1, cutoff=0.85)
    return plain[close[0]] if close else None


_NAK_TEXT = re.compile(r"n[ae]k\w*\s*[:\-]\s*([A-Za-z][A-Za-z ]*?)\s*(?:[,.;]|$)", re.I)
_TIME_TEXT = re.compile(r"time\s*[:\-]?\s*([^,;]+?)\s*(?:,|;|$)", re.I)


# The client's own spellings (Marathi names in Latin letters), letters only, lower case
NAK_SPELLINGS = {
    "ashvini": "ashwini", "aswini": "ashwini", "bharni": "bharani", "kritika": "krittika",
    "krutika": "krittika", "kruttika": "krittika", "kritthika": "krittika", "rohinee": "rohini",
    "mrugshirsh": "mrigashira", "mrugshira": "mrigashira", "mrugashira": "mrigashira", "mrugashirsha": "mrigashira",
    "mrugshirsha": "mrigashira", "mrigshira": "mrigashira", "mrigashirsha": "mrigashira", "mrug": "mrigashira",
    "aardra": "ardra", "adra": "ardra", "aadra": "ardra", "punarvas": "punarvasu", "pushy": "pushya",
    "aashlesha": "ashlesha", "aslesha": "ashlesha", "ashlesa": "ashlesha",
    "purvafalguni": "purva_phalguni", "purvaphalguni": "purva_phalguni", "purvfalguni": "purva_phalguni",
    "uttarfalguni": "uttara_phalguni", "uttarafalguni": "uttara_phalguni", "uttarphalguni": "uttara_phalguni",
    "hast": "hasta", "chitraa": "chitra", "svati": "swati", "swaati": "swati", "vishaka": "vishakha",
    "visakha": "vishakha", "anuradhaa": "anuradha", "jeshtha": "jyeshtha", "jeshta": "jyeshtha", "jyeshta": "jyeshtha",
    "jyestha": "jyeshtha", "mul": "mula", "mool": "mula", "moola": "mula", "mula": "mula",
    "purvashadha": "purva_ashadha", "purvashada": "purva_ashadha", "purvaashadha": "purva_ashadha",
    "uttarashadha": "uttara_ashadha", "uttarashada": "uttara_ashadha", "uttarashadh": "uttara_ashadha",
    "uttaraashadha": "uttara_ashadha", "shravan": "shravana", "shrawan": "shravana",
    "dhanishtha": "dhanishta", "dhanista": "dhanishta", "shattaraka": "shatabhisha", "shatataraka": "shatabhisha",
    "shatatarka": "shatabhisha", "shattarka": "shatabhisha", "shatbhisha": "shatabhisha", "shatabhisa": "shatabhisha",
    "purvabhadrapada": "purva_bhadrapada", "purvabhadra": "purva_bhadrapada", "uttarbhadrapada": "uttara_bhadrapada",
    "uttarabhadra": "uttara_bhadrapada", "uttarbhadra": "uttara_bhadrapada", "rewati": "revati",
    "ubhadrapada": "uttara_bhadrapada", "uttarbhadrapad": "uttara_bhadrapada", "pbhadrapada": "purva_bhadrapada",
    "purvabhadrapad": "purva_bhadrapada", "ardraa": "ardra", "mrugashirsh": "mrigashira", "purvafalgun": "purva_phalguni",
    "uttarfalgun": "uttara_phalguni", "punarvasan": "punarvasu",
}
# Never read as a nakshatra: names of months and half names (Purva or Uttara?), and words such as Ashvat.
# They are listed in the preview and kept in the notes, never guessed.
NAK_UNCLEAR = {"chaitra", "vaishakh", "vaishakha", "ashadh", "ashadha", "shravanmas", "bhadrapad", "bhadrapada",
               "ashvin", "ashwin", "ashvat", "ashwat", "kartik", "kartika", "margashirsh", "margashirsha", "paush",
               "magh", "phalgun", "falgun", "purva", "uttara", "uttar", "phalguni", "falguni", "bhadra",
               "purvapadha"}  # Purva (Ba)dhrapada or Purva (Sh)adha?
AHORATRA = re.compile(r"\bahoratra\b", re.I)  # "all day": says nothing about which nakshatra
_NAK_LETTERS = {**{re.sub(r"[^a-z]", "", nak.name(k).lower()): k for k in nak.KEYS}, **NAK_SPELLINGS}


def _nakshatra(word):
    """The key of a nakshatra as the client writes it; None when it is unclear or not one (never guessed: only a
    slip of a letter or two in a known spelling is read)."""
    word = AHORATRA.sub("", str(word))
    key = nak.lookup(word)
    if key:
        return key
    t = re.sub(r"[^a-z]", "", word.lower())
    if not t or t in NAK_UNCLEAR:
        return None
    if t in _NAK_LETTERS:
        return _NAK_LETTERS[t]
    close = difflib.get_close_matches(t, list(_NAK_LETTERS), n=2, cutoff=0.85)
    keys = {_NAK_LETTERS[c] for c in close}
    return keys.pop() if len(keys) == 1 else None


def _set_nakshatra(e, text, problems, sheet):
    """The animal's own nakshatra from the file's words: kept in the notes; one that can't be read is listed."""
    _note(e, "Nakshatra", text)
    key = _nakshatra(text)
    if key:
        e.nakshatra = e.nakshatra or key
    else:
        e.nakshatra_unclear = True
        problems.append(msg("Sheet {sheet}: the nakshatra {value} is not clear; it is kept in the notes and not "
                            "saved.", sheet=sheet, value=text))


def _read_age(e, rows, problems, sheet):
    for i, r in rows:
        for v in r[1:]:
            if v is None or v == "":
                continue
            if isinstance(v, (datetime, date)):
                e.dob = e.dob or _as_day(v)
                continue
            t = _text(v)
            if not t:
                continue
            m = _NAK_TEXT.search(t)
            if m:
                _set_nakshatra(e, m.group(1).strip(), problems, sheet)
            m = _TIME_TEXT.search(t)
            if m:
                e.birth_time = e.birth_time or m.group(1).strip()
            dates = find_dates(t)
            if dates:
                e.dob = e.dob or dates[0][0]
            if not (dates or m or _NAK_TEXT.search(t)):
                _note(e, "AGE", t)


def _read_cow_sheet(title, sections, today, breeds, out):
    sheet = _text(title)
    label = sheet_label(title)
    lab = parse_label(label)
    e = CowEntry(label, [sheet], label)
    if re.match(r"\s*male\s+calf", label, re.I):
        e.sex, e.calf = "Male", True
    elif re.match(r"\s*female\s+calf", label, re.I):
        e.sex, e.calf = "Female", True
    elif re.match(r"\s*calf\b", label, re.I):
        e.calf = True
    if lab.mother is not None:
        e.title_mother = lab.mother.text
    e.name = lab.name if lab.series or lab.mother else None
    female = False
    last = None  # (day, date_to, open) of the row above, for a medicine row without a date
    for name, rows in sections:
        if name == "NAME":
            text = _first_text(rows[:1])
            other = next((_text(r[5]) for _, r in rows[:1] if _text(r[5])), None)
            e.other_name = e.other_name or other
            if text:
                nlab = parse_label(text)
                if nlab.series and not lab.series:
                    e.match_text = text
                elif nlab.series and (nlab.series, nlab.number) != (lab.series, lab.number):
                    e.conflicts.append(msg("Sheet {sheet}: the title says {title} and the NAME cell {cell}; the title's "
                                           "number is used.", sheet=sheet, title=lab.tag, cell=nlab.tag))
                e.name = e.name or (nlab.name if nlab.series else text)
        elif name == "TYPE":
            text = _first_text(rows)
            if text:
                e.breed = _breed(text, breeds)
                if e.breed is None:
                    e.breed = "Other"
                    _note(e, "TYPE", text)
        elif name == "MOTHER":
            text = _first_text(rows)
            if text and text.lower().strip(" .") not in NOTHING and not e.mother_text:
                e.mother_text = text
        elif name == "FATHER":
            e.sire = e.sire or _first_text(rows)
        elif name == "AGE":
            _read_age(e, rows, out.problems, sheet)
        elif name == "NAKSHATRA":
            text = _first_text(rows)
            if text:
                _set_nakshatra(e, text, out.problems, sheet)
        elif name in ("PREGNANCY", "DELIVERY", "CALF"):
            if _meaningful(rows):
                female = True
            if name == "PREGNANCY" and _first_text(rows) and _meaningful(rows):
                _note(e, "PREGNANCY", _first_text(rows))
            if name == "DELIVERY":  # a sheet may have a second DELIVERY DETAILS further down
                before, e.births = e.births, []
                section_last, above = None, None
                for i, r in rows:
                    section_last, above = _delivery_line(e, sheet, i, r, today, section_last, above, out)
                e.births = _merge_births(before, e.births)
            if name == "CALF":
                for _, r in rows:
                    for v in r[1:]:
                        m = re.search(r"cow\s*no\.?\s*-?\s*(\d+)", _text(v), re.I)
                        if m:
                            e.calves.append(("main", int(m.group(1))))
        elif name in ("HISTORY", "ISSUES", "STATUS", "NOTES"):
            for i, r in rows:
                _history_row(e, name, sheet, i, r, today, out)
        elif name == "SOLD":  # SOLD, SOLD / DEAD, and what is written beside or under it
            e.sold.append(_text(" ".join(_text(v) for k, (_, r) in enumerate(rows) for v in (r if k == 0 else r[1:]))))
        elif name == "DEAD":  # DEAD, DEAD - 15 Oct 2026
            words = _text(" ".join(_text(v) for v in rows[0][1]))
            dates = find_dates(words)
            e.dead, e.dead_on = True, dates[0][0] if dates else None
            _note(e, "", words)
        elif name == "MEDICINE":
            for i, r in rows:
                last = _medicine_row(e, sheet, i, r, today, last, out)
    if female and e.sex is None:
        e.sex = "Female"
    e.health = _group(e, e.health)
    return e


# A birth under DELIVERY DETAILS: "1- male (9pm)", "1male", "female calf, Nak: Rohini", "delivered on 5 Jan 2023".
# With a medicine or care word on the same line ("Calf deworming 5 ml") it is not read as a birth: listed.
BIRTH_WORDS = re.compile(r"(?<![a-z])(female|male|calf|calfs|calves|deliver(?:ed|y)|abort\w*)(?![a-z])", re.I)
CARE_WORDS = re.compile(r"medicin|\bdoses?\b|de-?\s*worm|vaccin|\binj|tablet|bolus|\d\s*ml\b|\bml\s*\d|"
                        r"powder|syrup|treat|calcium|tonic|ointment|\bspray|drench", re.I)
_FEMALE = re.compile(r"(?<![a-z])female(?![a-z])", re.I)
_MALE = re.compile(r"(?<![a-z])male(?![a-z])", re.I)


def _merge_births(a, b):
    """Births of two DELIVERY DETAILS sections or two sheets of one animal: a day written in both is one birth; two
    lines of one day inside one section are twins and stay two."""
    mine, theirs = defaultdict(list), defaultdict(list)
    for x in a:
        mine[x.day].append(x)
    for x in b:
        theirs[x.day].append(x)
    out = []
    for d in set(mine) | set(theirs):
        keep, other = (mine[d], theirs[d]) if len(mine[d]) >= len(theirs[d]) else (theirs[d], mine[d])
        for x, y in zip(keep, other):  # the same birth: what one copy lacks, the other may have
            x.sex = x.sex or y.sex
            x.nakshatra = x.nakshatra or y.nakshatra
        out += keep
    return sorted(out, key=lambda x: (x.day, x.sheet, x.row))


_NAK_OR_TIME = re.compile(r"\bn[ae]k\w*|\btime\b", re.I)   # "Nakashatra: Rohini", "time - 9:30 am": the calf's
_NAK_WORD = re.compile(r"\bn[ae]k\w*", re.I)


def _cells_text(r):
    """A row's cells as written, a date cell as 5 Jan 2023: what the notes keep."""
    return _text(" ".join(_day_text(_as_day(v)) if isinstance(v, (datetime, date)) else _text(v)
                          for v in r[1:] if v not in (None, "")))


def _delivery_line(e, sheet, i, r, today, last, above, out):
    """One line under DELIVERY DETAILS. A birth (_delivery_row); a nakshatra or time line directly under a birth is
    that birth's; any other line is medicine or care, read as MEDICINE reads it (its date, or the line above's);
    what can't be read is kept in the notes. Returns (the date a next line takes, the birth the next line is under)."""
    if not any(v not in (None, "") for v in r[1:]):
        return last, above
    text = _text(" ".join(_text(v) for v in r[1:] if isinstance(v, str) and _text(v)))
    if BIRTH_WORDS.search(text):
        n = len(e.births)
        _delivery_row(e, sheet, i, r, today, out)
        if len(e.births) > n:
            b = e.births[-1]
            return (b.day, None, False), b
        return last, None
    if _NAK_OR_TIME.search(text) and not CARE_WORDS.search(text):
        m = _NAK_TEXT.search(text)
        key = _nakshatra(m.group(1)) if m else None
        if above is not None and ((key and above.nakshatra in (None, key)) or not _NAK_WORD.search(text)):
            if key and above.nakshatra is None:
                above.nakshatra = key
                out.delivery_naks += 1
            above.words = _text(f"{above.words}, {text}")  # the words stay in the calving's notes
            return last, above
        _note(e, "DELIVERY DETAILS", _cells_text(r))
        out.delivery_notes += 1
        return last, above
    problems, health, vacc, notes, rows = len(out.problems), len(e.health), len(e.vaccinations), len(e.notes), \
        out.medicine_rows
    last = _medicine_row(e, sheet, i, r, today, last, out)
    out.medicine_rows = rows  # the MEDICINE count stays MEDICINE's
    if len(out.problems) > problems:  # not readable as a medicine: kept as written, not listed
        del out.problems[problems:]
        _note(e, "DELIVERY DETAILS", _cells_text(r))
        out.delivery_notes += 1
    elif len(e.health) > health or len(e.vaccinations) > vacc:
        out.delivery_care += 1
    elif len(e.notes) > notes:
        out.delivery_notes += 1
    return last, None


def _delivery_row(e, sheet, i, r, today, out):
    """One line under DELIVERY DETAILS: a birth (CowBirth), or care and medicine (not read here, as before)."""
    text = _text(" ".join(_text(v) for v in r[1:] if isinstance(v, str) and _text(v)))
    if not BIRTH_WORDS.search(text):
        return
    cells = [_as_day(v) for v in r[1:] if isinstance(v, (datetime, date))]
    dates = find_dates(text)
    day = cells[0] if cells else (dates[0][0] if dates else None)
    shown = _text(f"{_day_text(day)} {text}") if cells else text
    if CARE_WORDS.search(text):
        out.problems.append(msg("Sheet {sheet}, row {row}: {value} names a calf and a medicine or care, so it is not "
                                "read as a calving; it is kept in the notes.", sheet=sheet, row=i, value=shown))
    elif day is None:
        out.problems.append(msg("Sheet {sheet}, row {row}: the calving {value} has no day; it is kept in the notes and "
                                "not saved.", sheet=sheet, row=i, value=text))
    elif not date(1990, 1, 1) <= day <= today:
        out.problems.append(msg("Sheet {sheet}, row {row}: {value} has a wrong date; not read.", sheet=sheet, row=i,
                                value=shown))
    else:
        kind = "Abortion" if re.search(r"abort", text, re.I) else "Delivery"
        sex = None if kind == "Abortion" else "Female" if _FEMALE.search(text) else "Male" if _MALE.search(text) else None
        m = _NAK_TEXT.search(text)
        e.births.append(CowBirth(day, kind, sex, _nakshatra(m.group(1)) if m else None, text, sheet, i))
        return
    _note(e, "DELIVERY DETAILS", shown)


def _history_row(e, name, sheet, i, r, today, out):
    texts = [_text(v) for v in r[1:] if isinstance(v, str) and _text(v)]
    text = " ".join(texts)
    if name == "NOTES":  # as written: a line the export wrote comes back the same
        if text and text.lower().strip(" .") not in NOTHING and text not in e.notes:
            e.notes.append(text)
        return
    if name != "STATUS" and _SOLD_WORDS.search(text):
        e.sold.append(text)
        return
    day = next((_as_day(v) for v in r[1:] if isinstance(v, (datetime, date))), None)
    if day is None and texts:
        dates = find_dates(text)
        if dates:
            day = dates[0][0]
            text = _text(text[:dates[0][1]] + " " + text[dates[0][2]:]).strip(" -,.")
    if not text or text.lower().strip(" .") in NOTHING:
        return
    label = {"HISTORY": "HISTORY", "ISSUES": "ISSUES CURRENT", "STATUS": "CURRENT STATUS", "NOTES": ""}[name]
    if name in ("HISTORY", "ISSUES") and day is not None:
        if not date(1990, 1, 1) <= day <= today:
            out.problems.append(msg("Sheet {sheet}, row {row}: {value} has a wrong date; not read.", sheet=sheet,
                                    row=i, value=text[:60]))
            return
        kind = "Check-up" if name == "HISTORY" else "Illness"
        e.health.append(("line", CowLine(day, None, text, row=i), kind))
    else:
        _note(e, label, text)


def _dates_in(text):
    """(day, date_to, open end, the text without its dates and "To") of a text that holds a date, else None."""
    dates = find_dates(text)
    if not dates:
        return None
    day, date_to, open_end = dates[0][0], None, False
    cut = [(s_, e_) for _, s_, e_ in dates[:2]]
    to = _TO.match(text[dates[0][2]:])
    if to:  # 23 Feb 26 To 4 Mar 26; 28 Feb 26 To (no end: continued)
        cut.append((dates[0][2], dates[0][2] + to.end()))
        if len(dates) > 1:
            date_to = dates[1][0]
        else:
            open_end = True
    else:
        cut = cut[:1]
    rest = text
    for s_, e_ in sorted(cut, reverse=True):
        rest = rest[:s_] + " " + rest[e_:]
    return day, date_to, open_end, _text(rest).strip(" -.,;:\u2013")


def _medicine_row(e, sheet, i, r, today, last, out):
    """Reads one row of MEDICINE; returns the (day, date_to, open end) that a next row without a date takes.
    Older sheets: B date, C "to", D end date, E medicine, F reason, G doctor. Newer: medicine in C or D, reason next.
    A date may also be written in the text (2 DEC. 2021- ..., 23 Feb 26 To 4 Mar 26)."""
    cells = (list(r[1:8]) + [None] * 7)[:7]
    is_day = [isinstance(v, (datetime, date)) for v in cells]
    texts = ["" if is_day[j] or _JUNK_LABEL.match(_text(v)) else _text(v) for j, v in enumerate(cells)]  # * or ` alone
    if not any(is_day) and not any(texts):
        return last
    out.medicine_rows += 1
    all_text = _text(" ".join(t for t in texts if t))
    if _SOLD_WORDS.search(all_text):
        e.sold.append(all_text)
        return last
    if re.fullmatch(r"dead", all_text, re.I) and not any(is_day):  # DEAD written in column B
        e.dead = True
        _note(e, "", "DEAD")
        return last
    day = date_to = None
    open_end = False
    if is_day[0]:
        day = _as_day(cells[0])
    elif texts[0] and (got := _dates_in(texts[0])):
        day, date_to, open_end, texts[0] = got
    if re.fullmatch(r"\d+\s*days?", texts[0], re.I):  # 20days (before delivery): no date to take
        out.problems.append(msg("Sheet {sheet}, row {row}: {value} is not a date or a medicine; not read.", sheet=sheet,
                                row=i, value=_text(" ".join(t for t in texts if t))[:60]))
        return last
    older = texts[1].lower().strip(" .") == "to" or (not texts[1] and not texts[2] and bool(texts[3]))
    if texts[1].lower().strip(" .") == "to":
        texts[1] = ""
        if is_day[2]:
            date_to = _as_day(cells[2])
        elif texts[2] and (got := _dates_in(texts[2])):
            date_to, texts[2] = got[0], got[3]
        else:
            open_end = True
    if older:
        medicine = _text(" ".join(t for t in (texts[0], texts[3]) if t))
        reason, doctor = texts[4], texts[5]
    else:
        parts = [t for t in texts if t]
        medicine, reason, doctor = (parts[0] if parts else ""), " ; ".join(parts[1:]), ""
    medicine = "" if _JUNK_LABEL.match(medicine) else medicine  # * or ` alone
    if day is None and medicine and (got := _dates_in(medicine)):
        day, date_to, open_end, medicine = got
        if not medicine and reason and not older:
            medicine, reason = reason, ""
    if not medicine and not reason:
        return (day, date_to, open_end) if day else last  # a date alone: for the rows under it
    if day is None:
        if last is None:
            if re.fullmatch(r"[\d\s/.\-]+|\d+\s*days?", medicine, re.I):
                out.problems.append(msg("Sheet {sheet}, row {row}: {value} is not a date or a medicine; not read.",
                                        sheet=sheet, row=i, value=medicine[:60]))
            else:
                out.problems.append(msg("Sheet {sheet}, row {row}: {value} has no date and no date above it; not "
                                        "read.", sheet=sheet, row=i, value=(medicine or reason)[:60]))
            return last
        day, date_to, open_end = last
    if re.fullmatch(r"\d+\s*days?", medicine, re.I) and not reason:
        out.problems.append(msg("Sheet {sheet}, row {row}: {value} is not a date or a medicine; not read.",
                                sheet=sheet, row=i, value=medicine[:60]))
        return (day, date_to, open_end)
    if not date(1990, 1, 1) <= day <= today:
        out.problems.append(msg("Sheet {sheet}, row {row}: {value} has a wrong date; not read.", sheet=sheet, row=i,
                                value=(medicine or reason)[:60]))
        return last
    if date_to is not None and date_to < day:
        out.problems.append(msg("Sheet {sheet}, row {row}: {value}: the end date {end} is before the start date "
                                "{start}; not read.", sheet=sheet, row=i, value=(medicine or reason)[:60],
                                end=date_to.isoformat(), start=day.isoformat()))
        return last
    line = CowLine(day, date_to, medicine or reason, reason if medicine else "", doctor, open_end, i)
    if _DEATH_WORDS.search(line.text):
        e.death_words.append(line.text)
        _note(e, "MEDICINE", f"{day.isoformat()} {line.text}")
        return (day, date_to, open_end)
    vaccine = vaccine_of(medicine) if medicine else None
    if vaccine:
        e.vaccinations.append((line, vaccine))
    else:
        e.health.append(("line", line, "Treatment"))
    return (day, date_to, open_end)


def _group(e, items):
    """The lines of a sheet as health records: one per date (and date to) and kind group."""
    groups = {}
    for _, line, kind in items:
        k = (line.day, line.date_to, kind if kind in ("Check-up", "Illness") else "med")
        g = groups.get(k)
        if g is None:
            g = groups[k] = HealthGroup(line.day, line.date_to, kind)
        if line.text and line.text not in g.lines:
            g.lines.append(line.text)
        if line.reason and line.reason not in g.reasons:
            g.reasons.append(line.reason)
        if line.doctor and line.doctor not in g.doctors:
            g.doctors.append(line.doctor)
        g.continued |= line.open_end
        g.rows.append(line.row)
    for g in groups.values():
        if g.kind == "Treatment" and any(_DEWORM.search(x) for x in g.lines):
            g.kind = "Deworming"
    return sorted(groups.values(), key=lambda g: (g.day, g.date_to or g.day, g.kind))


def _join(a, b):
    """A second sheet of the same animal: what the first doesn't have is taken; a different value is listed."""
    a.sheets += b.sheets
    for f in ("name", "other_name", "breed", "dob", "birth_time", "nakshatra", "sire", "mother_text", "title_mother",
              "sex"):
        va, vb = getattr(a, f), getattr(b, f)
        if va is None:
            setattr(a, f, vb)
        elif vb is not None and vb != va:
            a.conflicts.append(msg("Sheets {first} and {second} of one animal differ in {field}: {a} / {b}; the first "
                                   "is used.", first=a.sheets[0], second=b.sheets[0], field=f, a=va, b=vb))
    a.notes += [x for x in b.notes if x not in a.notes]
    a.health = sorted(a.health + b.health, key=lambda g: (g.day, g.date_to or g.day, g.kind))
    a.vaccinations += b.vaccinations
    a.calves += b.calves
    a.births = _merge_births(a.births, b.births)
    a.sold += b.sold
    a.death_words += b.death_words
    a.conflicts += b.conflicts
    a.dead = a.dead or b.dead
    a.nakshatra_unclear = a.nakshatra_unclear or b.nakshatra_unclear
    a.dead_on = a.dead_on or b.dead_on


def read_file(data, today, filename="file.xlsx", breeds=()):
    """The milk file, the Cow Details file or the heat, semen and delivery file, whichever the workbook is."""
    wb = open_workbook(filename, data)
    try:
        milk = _milk_sheets(wb, today)
        if milk is not None:
            return milk
        sheets = [(ws.title, [_cells(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
    except FileProblem:
        raise
    except Exception:
        raise FileProblem(msg("The file is not a valid Excel .xlsx file.")) from None
    finally:
        wb.close()
    if is_heat_file(sheets):
        return read_heats(sheets, _formulas(data, [t for t, _ in sheets if heat_sheet_kind(t) == "after"]), today)
    if is_cow_file(sheets):
        return _read_cow_sheets(sheets, today, breeds)
    raise FileProblem(msg("This is not one of the farm's files: no sheet has dates with M / E / T under each animal's "
                          "name (milk), no sheet has the NAME and MEDICINE labels (Cow Details), and it doesn't have "
                          "the heat, semen and calving sheets."))


def _formulas(data, titles):
    """{title: rows as written} of some sheets: a formula stays a formula (the file was checked by open_workbook)."""
    if not titles:
        return {}
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    try:
        return {t: [list(r) for r in wb[t].iter_rows(values_only=True)] for t in titles}
    finally:
        wb.close()


# ---------------------------------------------------------------- what the Cow Details file adds

FIELD_LABELS = {"name": "Name", "other_name": "Other name", "breed": "Breed", "dob": "Date of birth",
                "birth_time": "Birth time", "nakshatra": "Nakshatra", "sire": "Father (sire / semen)",
                "dam_id": "Mother (dam)", "sex": "Sex"}
FILLED = ("name", "other_name", "breed", "dob", "birth_time", "nakshatra", "sire")
HEALTH_LABELS = {"treatment": "Treatment / medicine", "diagnosis": "Diagnosis / symptoms"}


def line_key(text):
    """A medicine or health line as compared with what the app has: any case, spaces squeezed, no end dots."""
    return re.sub(r"\s+", " ", str(text or "")).strip(" .,;").lower()


@dataclass
class AnimalPlan:
    n: int                                          # the entry's place in the file
    entry: CowEntry
    cid: int                                        # cattle id, or a negative number for a new animal
    new: bool
    values: dict = field(default_factory=dict)      # a new animal: its columns; one in the app: the empty fields filled
    notes: list = field(default_factory=list)       # lines added to the notes
    dam: int | None = None                          # set when the animal has no mother yet
    health: list = field(default_factory=list)      # (date, date_to, kind, diagnosis, treatment, vet_name, notes)
    vaccinations: list = field(default_factory=list)  # (date_given, vaccine, dose, given_by)
    same: int = 0                                   # health records and vaccinations already in the app
    differences: list = field(default_factory=list)  # (field label, in the app, in the file)


@dataclass
class CowPlan:
    animals: list = field(default_factory=list)
    left_out: list = field(default_factory=list)    # entries left out
    sold: list = field(default_factory=list)        # (entry, cid, words)
    dead: list = field(default_factory=list)        # (entry, cid, date or None, what happens: dead / kept / records)
    death_words: list = field(default_factory=list)  # (entry, cid, text)
    mothers: list = field(default_factory=list)     # (entry, cid, text): mother not found, kept in the notes
    problems: list = field(default_factory=list)    # Msg
    calvings: list = field(default_factory=list)    # PlanCalving: the births under DELIVERY DETAILS
    fill: list = field(default_factory=list)        # (calving id, {field: value}): empty fields of one in the app
    two_dates: list = field(default_factory=list)   # (cid, [(day, where)]): one birth, different dates: none saved
    diffs: list = field(default_factory=list)       # Diff: saved only when ticked
    not_in_file: list = field(default_factory=list)  # InApp: health records and vaccinations the file doesn't have

    @property
    def counts(self):
        a = self.animals
        return {"new": sum(x.new for x in a), "updated": sum(1 for x in a if not x.new and (x.values or x.notes or x.dam)),
                "health": sum(len(x.health) for x in a), "vaccinations": sum(len(x.vaccinations) for x in a),
                "same": sum(x.same for x in a), "differences": sum(len(x.differences) for x in a),
                "calvings": sum(1 for c in self.calvings if c.kind == "Delivery"),
                "abortions": sum(1 for c in self.calvings if c.kind == "Abortion"), "filled": len(self.fill)}


SOLD_NOTE = "Sold mark in the client's file: "   # one notes line per sold mark: the import writes it, the
                                                # register's filter "Marked sold in the client's file" finds it


def sold_note(words):
    """The notes line of one sold mark of the client's file."""
    return SOLD_NOTE + _text(words)


def sold_marks(notes):
    """The client's words of each sold mark in an animal's notes."""
    return [x[len(SOLD_NOTE):].strip() for x in (notes or "").splitlines() if x.startswith(SOLD_NOTE)]


def sold_note_sql(column="c.notes"):
    """(SQL condition, argument): the notes have a sold mark line, the same rule as sold_marks."""
    like = SOLD_NOTE.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"(E'\\n' || COALESCE({column}, '')) LIKE %s", "%\n" + like + "%"


def _same_text(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return line_key(a) == line_key(b)
    return a == b


NOTE_LABELS = ("PREGNANCY", "AGE", "TYPE", "MOTHER")   # a newer file's line of one of these is a difference
CLOSE_LINE = 0.8                                       # a medicine line this close to one the app has: corrected


def _note_label(line):
    for label in NOTE_LABELS:
        if line.startswith(f"Client's file: {label} "):
            return label
    return None


def _close_pairs(missing, spare):
    """[(file line, (id, column, app line))]: each file line the app lacks with the closest app line of that day that
    the file no longer has, one to one, when they are close in spelling (a corrected line)."""
    pairs = []
    for x, y in [(x, y) for x in missing for y in spare]:
        r = difflib.SequenceMatcher(None, line_key(x), line_key(y[2])).ratio()
        if r >= CLOSE_LINE:
            pairs.append((r, x, y))
    out, used_x, used_y = [], set(), set()
    for _, x, y in sorted(pairs, key=lambda t: -t[0]):
        if x not in used_x and y not in used_y:
            used_x.add(x)
            used_y.add(y)
            out.append((x, y))
    return out


def plan_cows(cows, chosen, herd, app, health, vaccinations, new_info, calvings=None, rows=None):
    """What confirming would save. chosen: {entry index: cattle_id, a negative number (new animal) or None (left
    out)}; herd: Herd of the app's animals; app: {cattle_id: the animal's row}; health: {(cattle_id, date): line_keys of
    its health records}; vaccinations: {(cattle_id, date_given, vaccine)}; new_info: {negative id: {tag, sex, name}};
    calvings: {cattle_id: [calvings rows in the app: id, date, kind, calf_sex, calf_id, nakshatra]}; rows: the app's
    records with their ids, "health" {(cattle_id, date): [(id, column, line)]} and "vacc" {(cattle_id, date_given,
    vaccine): id}, for corrected lines and "In the app, not in this file".
    Only empty fields are filled; a value in the app only with a tick (plan.diffs); a status is never changed in the
    app and never Sold."""
    rows = rows or {}
    plan = CowPlan()
    by_tag, by_name = {}, defaultdict(list)
    for n, e in enumerate(cows.entries):
        lab = parse_label(e.match_text)
        if lab.series and lab.mother is None and chosen.get(n) is not None:
            by_tag[(lab.series, lab.number)] = chosen[n]
        if e.name and chosen.get(n) is not None:
            by_name[name_key(e.name)].append(chosen[n])

    def sex_of(cid):
        return new_info[cid].get("sex") if cid < 0 else app[cid]["sex"]

    def find(text):
        """The animal a mother or calf is written as: by number, else the app's tag or name, else this file's name."""
        lab = mother_of(text) if isinstance(text, str) else text
        if lab is None:
            return None
        if lab.series:
            ids = herd.by_number.get((lab.series, lab.number), [])
            return ids[0] if len(ids) == 1 else by_tag.get((lab.series, lab.number))
        found = herd.match(lab.text)
        if found.cattle_id:
            return found.cattle_id
        ids = by_name.get(name_key(lab.name), [])
        return ids[0] if len(set(ids)) == 1 else None

    plans = {}
    for n, e in enumerate(cows.entries):
        cid = chosen.get(n)
        if cid is None:
            plan.left_out.append(e)
            continue
        p = plans[n] = AnimalPlan(n, e, cid, cid < 0)
        plan.animals.append(p)
        plan.problems += e.conflicts
        row = app.get(cid, {})
        status = row.get("status")
        lines = [x for x in e.notes if not (status == "Dead" and x.startswith("Client's file: DEAD"))]
        if status != "Sold":
            lines += [sold_note(w) for w in e.sold]
        plan.sold += [(e, cid, w) for w in e.sold]
        plan.death_words += [(e, cid, w) for w in e.death_words]
        dam = None
        title_is_tag = row and name_key(e.label) == name_key(sheet_label(export_title(row["tag_no"], row["name"])))
        mothers = [m for m in (e.mother_text, None if title_is_tag else e.title_mother) if m]  # a tag names no mother
        if mothers:
            written, dam = next(((m, d) for m in mothers if (d := find(m)) is not None), (mothers[0], None))
            if dam is not None and sex_of(dam) != "Female":  # the MOTHER row first, then the title
                plan.problems.append(msg("{name}: the mother {mother} is not a female, so she is not linked.",
                                         name=e.label, mother=written))
                dam = None
            if dam == cid:
                dam = None
            if dam is None and not row.get("dam_id"):  # the app knows no mother either: the words go in the notes
                plan.mothers.append((e, cid, mothers[0]))
                lines.append(f"Client's file: MOTHER {mothers[0]}")
        days = [d for d in e.days]
        if p.new:
            info = new_info[cid]
            sex = info.get("sex") or e.sex
            dead = e.dead and not (e.dead_on and any(d > e.dead_on for d in days))
            p.values = {"name": e.name or info.get("name"), "other_name": e.other_name, "breed": e.breed, "dob": e.dob,
                        "birth_time": e.birth_time, "nakshatra": e.nakshatra or (nak.birth(e.dob, e.birth_time).key if e.dob and not e.nakshatra_unclear
                                                      else None),
                        "sire": e.sire, "sex": sex, "species": "Calf" if e.calf else ("Bull" if sex == "Male" else "Cow"),
                        "status": "Dead" if dead else "Active", "left_on": e.dead_on if dead else None,
                        "source": "Born on farm" if dam else None}
            if e.dead:
                plan.dead.append((e, cid, e.dead_on, "dead" if dead else "records"))
        else:
            for f in FILLED:
                mine, theirs = row.get(f), getattr(e, f)
                if f == "nakshatra" and theirs is None and not mine and (e.dob or row.get("dob")) \
                        and not e.nakshatra_unclear:  # only fills an empty one: the client's date and time, if any
                    theirs = nak.birth(e.dob or row["dob"], e.birth_time or row.get("birth_time")).key
                if theirs in (None, ""):
                    continue
                if mine in (None, ""):
                    p.values[f] = theirs
                elif not _same_text(mine, theirs):
                    shown = (nak.name(mine), nak.name(theirs)) if f == "nakshatra" else (mine, theirs)
                    p.differences.append((FIELD_LABELS[f], *shown))
                    plan.diffs.append(Diff(cid, "cattle", cid, f, FIELD_LABELS[f], mine, theirs))
            if e.sex and row.get("sex") and e.sex != row["sex"]:
                p.differences.append((FIELD_LABELS["sex"], row["sex"], e.sex))
                plan.diffs.append(Diff(cid, "cattle", cid, "sex", FIELD_LABELS["sex"], row["sex"], e.sex))
            if e.dead:
                plan.dead.append((e, cid, e.dead_on, "kept"))
        if dam is not None:
            if p.new or row.get("dam_id") is None:
                p.dam = dam
            elif row["dam_id"] != dam:
                p.differences.append((FIELD_LABELS["dam_id"], herd.animals[row["dam_id"]]["tag_no"]
                                      if row["dam_id"] in herd.animals else row["dam_id"], written))
                plan.diffs.append(Diff(cid, "cattle", cid, "dam_id", FIELD_LABELS["dam_id"], row["dam_id"], dam))
        app_lines = (row.get("notes") or "").splitlines()
        had = set(line_key(x) for x in app_lines)
        p.notes = [x for x in dict.fromkeys(lines) if line_key(x) not in had]
        if not p.new:  # a newer file's PREGNANCY / AGE / TYPE / MOTHER line: a difference, not a second line
            theirs = [x for x in p.notes if _note_label(x)]
            keys = {line_key(x) for x in lines}
            for label in NOTE_LABELS:
                old = [x for x in app_lines if _note_label(x) == label and line_key(x) not in keys]
                new = [x for x in theirs if _note_label(x) == label]
                for a, b in zip(old, new):
                    p.notes.remove(b)
                    plan.diffs.append(Diff(cid, "cattle", cid, "notes", "Notes", a, b, sub=label))
        file_keys = defaultdict(set)   # every line of the file on a day, health and diagnosis
        for g in e.health:
            file_keys[g.day] |= {line_key(x) for x in g.lines + g.reasons}
        app_rows = rows.get("health", {})
        used = set()
        for g in e.health:
            have = health.get((cid, g.day), set())
            missing = [x for x in g.lines if line_key(x) not in have]
            spare = [y for y in app_rows.get((cid, g.day), []) if line_key(y[2]) not in file_keys[g.day]
                     and y not in used] if cid > 0 else []
            for x, (rid, col, old) in _close_pairs(missing, spare):
                used.add((rid, col, old))
                missing.remove(x)
                file_keys[g.day].add(line_key(old))
                plan.diffs.append(Diff(cid, "health_records", rid, col, HEALTH_LABELS[col], old, x, g.day,
                                       sub=line_key(old)))
            if not missing:
                p.same += 1
                continue
            checkup = g.kind in ("Check-up", "Illness")
            p.health.append((g.day, g.date_to, g.kind,
                             "\n".join(missing) if checkup else ("; ".join(g.reasons) or None),
                             None if checkup else "\n".join(missing), "; ".join(g.doctors) or None,
                             "continued" if g.continued else None))
        seen = set()
        for line, vaccine in e.vaccinations:
            k = (cid, line.day, vaccine)
            if k in vaccinations or k in seen:
                p.same += 1
                continue
            seen.add(k)
            p.vaccinations.append((line.day, vaccine, line.text[:200], line.doctor or None))
        if cid > 0 and e.days:  # in the app, not in this file: between the sheet's first and last day
            first, last = e.days[0], e.days[-1]
            done = set()
            for (c, day), recs in app_rows.items():
                if c != cid or not first <= day <= last:
                    continue
                for rid in dict.fromkeys(r[0] for r in recs):
                    texts = [r[2] for r in recs if r[0] == rid]
                    if rid not in done and not any(line_key(t) in file_keys[day] for t in texts):
                        done.add(rid)
                        plan.not_in_file.append(InApp(cid, "health", rid, day, "Health record", texts[0][:80]))
            mine = {(line.day, v) for line, v in e.vaccinations}
            for (c, day, vaccine), rid in rows.get("vacc", {}).items():
                if c == cid and first <= day <= last and (day, vaccine) not in mine:
                    plan.not_in_file.append(InApp(cid, "vaccinations", rid, day, "Vaccination", vaccine))
    for n, e in enumerate(cows.entries):  # CALF lines: a calf without a mother gets this animal
        if n not in plans:
            continue
        for series, number in e.calves:
            calf = find(Label(f"{series} {number}", series, number))
            if calf is None or calf == plans[n].cid:
                continue
            target = next((p for p in plan.animals if p.cid == calf), None)
            has_dam = (target.dam if target else None) or app.get(calf, {}).get("dam_id")
            if has_dam is None and sex_of(plans[n].cid) == "Female":
                if target is None:
                    target = AnimalPlan(-1, e, calf, False)
                    plan.animals.append(target)
                target.dam = plans[n].cid
    _plan_births(plan, app, calvings or {})
    return plan


def _plan_births(plan, app, calvings):
    """The births under DELIVERY DETAILS, by 4A's rules: the same day as a calving in the app is that one (its empty
    fields filled); one birth with different dates (another birth line, a calving in the app, a calf's birth date, a
    "Calving dates differ" line, less than 240 days apart) saves none of them: listed, and the line in the notes."""
    calves = defaultdict(dict)  # {mother: {calf id: (birth date, sex)}}: in the app, and this file's new mothers
    for a in app.values():
        if a.get("dam_id"):
            calves[a["dam_id"]][a["id"]] = (a.get("dob"), a.get("sex"))
    for q in plan.animals:
        row = app.get(q.cid, {})
        dob = q.values.get("dob") or row.get("dob") or (q.entry.dob if q.n >= 0 else None)
        sex = q.values.get("sex") or row.get("sex")
        mother = q.dam if q.dam is not None else row.get("dam_id")
        if mother is not None:
            calves[mother][q.cid] = (dob, sex)
    for p in plan.animals:
        e, cid = p.entry, p.cid
        if p.n < 0 or not e.births:
            continue
        row = app.get(cid, {})
        sex = p.values.get("sex") or row.get("sex")
        dob = p.values.get("dob") or row.get("dob") or e.dob
        extra, by_day = [], defaultdict(list)
        for b in e.births:
            if sex == "Male":
                plan.problems.append(msg("{name}: the calving of {date} is written on a male animal; it is kept in the "
                                         "notes and not saved.", name=e.label, date=b.day.isoformat()))
            elif dob and b.day < dob + timedelta(days=365):
                plan.problems.append(msg("{name}: the calving of {date} is less than a year after the animal's own "
                                         "birth; it is kept in the notes and not saved.", name=e.label,
                                         date=b.day.isoformat()))
            else:
                by_day[b.day].append(b)
                continue
            extra.append(f"Client's file: DELIVERY DETAILS {_day_text(b.day)} {b.words}")
        app_rows = defaultdict(list)
        for r in calvings.get(cid, []) if cid > 0 else []:
            app_rows[r["date"]].append(r)
        mine = calves.get(cid, {})
        calf_days = {d for d, _ in mine.values() if d}
        noted = noted_days(row.get("notes"), set(app_rows)) if cid > 0 else set()
        held, notes, moved = set(), {}, set()
        for cluster in two_date_clusters(by_day, set(app_rows), calf_days, noted):
            mv = movable_calving(cluster, set(by_day), app_rows, calf_days, noted)
            if mv and mv[0].get("kind") == by_day[mv[1]][0].kind and len(by_day[mv[1]]) == 1:
                plan.diffs.append(Diff(cid, "calvings", mv[0]["id"], "date", "Calving date", mv[0]["date"], mv[1],
                                       mv[1]))
                held.add(mv[1])
                moved.add(mv[1])
                continue
            plan.two_dates.append((cid, [(x, ", ".join([b.where for b in by_day.get(x, [])]
                                                       + _where_parts(x, set(app_rows), calf_days, noted)))
                                         for x in cluster]))
            held |= {x for x in cluster if x in by_day}
            _add_differ_note(notes, app, cid, cluster, set(by_day) - set(app_rows))
        extra = notes.get(cid, []) + extra
        for d in sorted(held - set(app_rows) - moved):  # the words of a birth not saved stay in the notes
            extra += [f"Client's file: DELIVERY DETAILS {_day_text(d)} {b.words}" for b in by_day[d]]
        for day, bs in sorted(by_day.items()):
            if day in held:
                continue
            old = sorted(app_rows.get(day, []), key=lambda r: r["id"])
            kids = sorted([k for k, (d, _) in mine.items() if d == day], key=lambda k: (k < 0, abs(k)))
            p.same += min(len(old), len(bs))
            for i, b in enumerate(bs):
                kid = kids[i] if i < len(kids) and b.kind == "Delivery" else None
                if i < len(old):
                    for d in _fill_calving(plan.fill, old[i], b.kind, b.sex, kid, b.nakshatra, cid=cid, day=day):
                        plan.diffs.append(d)
                        p.differences.append((d.label, d.app, d.file))
                    continue
                plan.calvings.append(PlanCalving(cid, day, b.kind, (b.sex or (mine[kid][1] if kid else None))
                                                 if b.kind == "Delivery" else None, kid, nakshatra=b.nakshatra,
                                                 notes=f"Client's file: DELIVERY DETAILS {b.words}"))
        had = {line_key(x) for x in (row.get("notes") or "").splitlines()} | {line_key(x) for x in p.notes}
        p.notes += [x for x in dict.fromkeys(extra) if line_key(x) not in had]


# ---------------------------------------------------------------- the Cow Details file written back

def export_title(tag, name):
    """An animal's sheet title in the export: tag (name), as Excel allows it (31 characters, no [ ] : * ? / \\)."""
    return re.sub(r"[\[\]:*?/\\]", " ", milk_heading(tag, name)).strip()[:31] or "Animal"


def _sheet_title(text, taken):
    t = text
    base, k = t, 2
    while t.lower() in taken:
        t = f"{base[:26]} ({k})"
        k += 1
    taken.add(t.lower())
    return t


def _day_text(d):
    return f"{d.day} {d.strftime('%b')} {d.year}"


BIRTH_NOTE = "Client's file: DELIVERY DETAILS "   # a calving's notes: the line of the Cow Details file


def calving_words(c, herd_names):
    """A calving as a DELIVERY DETAILS line: the client's own words if the import kept them, else Male calf / Female
    calf / Calf / Abortion and the calf's tag. The Cow Details import reads it back as the same calving."""
    for line in (c.get("notes") or "").splitlines():
        words = line[len(BIRTH_NOTE):].strip() if line.startswith(BIRTH_NOTE) else ""
        if words and BIRTH_WORDS.search(words) and not CARE_WORDS.search(words):
            return words
    if c["kind"] == "Abortion":
        return "Abortion"
    text = {"Female": "Female calf", "Male": "Male calf"}.get(c.get("calf_sex"), "Calf")
    calf = herd_names.get(c.get("calf_id"))
    return f"{text} - {milk_heading(*calf)}" if calf else text


def cows_workbook(animals, health, vaccinations, herd_names, calvings=None):
    """One sheet per animal, labels in the order of the farm's file. animals: rows with id, tag_no, name, other_name,
    breed, dob, birth_time, sire, dam_id, status, left_on, notes; health: {cattle_id: [rows]}; vaccinations:
    {cattle_id: [rows]}; herd_names: {cattle_id: (tag_no, name)} for the mothers and calves; calvings: {cattle_id:
    [rows date, kind, calf_sex, calf_id, notes]}."""
    wb = Workbook(write_only=True)
    taken = set()
    for a in animals:
        ws = wb.create_sheet(_sheet_title(export_title(a["tag_no"], a["name"]), taken))
        ws.column_dimensions["A"].width = 18
        ws.column_dimensions["E"].width = 40

        def row(label, *cells):
            ws.append([label, *cells])

        row("NAME", a["name"], None, None, None, a["other_name"])
        if a["breed"] and a["breed"] != "Other":
            row("TYPE", a["breed"])
        dam = herd_names.get(a["dam_id"])
        row("MOTHER'S DETAILS", milk_heading(*dam) if dam else None)
        row("FATHERS NAME", a["sire"])
        row("AGE (B.O.D)", a["dob"], f"Time: {a['birth_time']}" if a["birth_time"] else None)
        for k, c in enumerate((calvings or {}).get(a["id"], [])):
            row("DELIVERY DETAILS" if k == 0 else None, c["date"], None, None, calving_words(c, herd_names))
        recs = health.get(a["id"], [])
        for label, kinds in (("HISTORY", ("Check-up",)), ("ISSUES CURRENT", ("Illness",))):
            first = True
            for h in recs:
                if h["kind"] in kinds:
                    for text in (h["diagnosis"] or h["treatment"] or "").splitlines() or [""]:
                        row(label if first else None, h["date"], text)
                        first = False
            if first:
                row(label)
        first = True
        for h in recs:
            if h["kind"] in ("Check-up", "Illness"):
                continue
            lines = (h["treatment"] or h["diagnosis"] or "").splitlines() or [""]
            for k, text in enumerate(lines):
                cells = [h["date"], "to" if h["date_to"] else None, h["date_to"], text] if k == 0 else [None, None, None, text]
                cells += [h["diagnosis"] if k == 0 and h["treatment"] else None, h["vet_name"] if k == 0 else None]
                row("MEDICINE" if first else None, *cells)
                first = False
        for v in vaccinations.get(a["id"], []):
            dose = v["dose"] if v["dose"] and not re.search(r"\b(for|due\s+to|treat\w*)\b", v["dose"], re.I) else None
            row("MEDICINE" if first else None, v["date_given"], None, None,
                f"{v['vaccine']} vaccine" + (f": {dose}" if dose else ""), None, v["given_by"])
            first = False
        if first:
            row("MEDICINE")
        notes = [x for x in (a["notes"] or "").splitlines() if x.strip()]
        for k, text in enumerate(notes or [None]):
            row("NOTES" if k == 0 else None, text)
        if a["status"] == "Sold":
            row("SOLD")
        elif a["status"] == "Dead":
            row("DEAD" + (f" - {_day_text(a['left_on'])}" if a["left_on"] else ""))
    # an empty form at the end: the farm copies it for each new animal ("New animal", "New animal (2)") and fills in
    # NAME; the import reads a filled form as the animal its NAME cell says, and leaves an empty one out
    ws = wb.create_sheet(_sheet_title(FORM_TITLE, taken))
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["E"].width = 40
    for label in FORM_LABELS:
        ws.append([label])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- the heat, semen and delivery file written back

OBSERVATION = "Under Obervationafter AI"   # the client's sheet names and headings, spelling as in their file
HEAT_HEADINGS = {
    "Astrogen Cycle": ["Cow No."],
    "Semens": ["Cow No.", "AI Date"],
    OBSERVATION: ["Sr.No.", "Cow No.", "Which Semens Given", "AI-date", "1st Cycle", "Obsr.", "2nd Cycle", "Obsr.",
                  "3rd Cycle", "Obsr.", "Conform", None, "Tentative Date", "9 months", "8 months", "7 months"],
    "Delivery Details": ["Sr. No.", "Date", "Cow No.", "Product", "Semens", "From", "Nakshyatra", None, "Sr.No.",
                         "Cow No.", "Semens Given", "Tentative Date Of Delivery", "270 Days Complete",
                         "240 Days  Complete", "210 Days Complete", "6 Months Complete", "Semens ", "From"],
    "After Delivery waiting Heat": ["Sr.No.", "Cow No.", "Delivery Date", "1st Cycle", "2nd Cycle",
                                    "3rd Cycle=Semens Date"],
    "Problems": ["Sr.No.", "Cow No.", "Delivery Date", "Problem"],
    "Calfs": ["Sr.No.", "Cow No.", "Mother No.", "D.O.B", "Age in Months"],
}
DATE_FORMAT = "d-mmm-yy"
EMPTY_ROWS = 50   # rows to fill under the heat file's sheets that calculate: their formulas ready, showing nothing


def _if_filled(ref, formula):
    """A formula of an empty row: "" while `ref` is empty, so Excel never keeps a date of 1900."""
    return f'=IF({ref}="","",{formula})'


def _semen_text(s):
    """A service's semen as the farm writes it: a natural service says so, so it is read back as one."""
    text = _text(s.get("bull_or_semen")) or None
    if s.get("method") == "Natural service" and service_method(text) != "Natural service":
        return f"Natural {text}" if text else "Natural"
    return text


def heats_workbook(animals, heats, services, calvings, illness):
    """The heat, semen and delivery file in the farm's layout. animals: rows with id, tag_no, name, status, left_on,
    notes, dam_id, dob; heats: {cattle_id: [days]}; services: {cattle_id: [rows date, method, bull_or_semen,
    pregnancy, actual_calving]}; calvings: {cattle_id: [rows date, kind, calf_sex, bull_or_semen, semen_from,
    nakshatra, notes]}; illness: {cattle_id: [rows date, diagnosis]}. The sheets' own calculations (21-day cycles,
    7 / 8 / 9 months, 9 months + 9 days, 6 months) are Excel formulas, never read back by read_heats."""
    wb = Workbook(write_only=True)
    names = {a["id"]: milk_heading(a["tag_no"], a["name"]) for a in animals}
    sheets = {}
    for title, head in HEAT_HEADINGS.items():
        sheets[title] = ws = wb.create_sheet(title)
        ws.column_dimensions["B"].width = 18
        if title == "Delivery Details":
            ws.append([title, None, None, None, None, None, None, None, "Tentative Date Of Delivery"])
        ws.append(head)

    def cell(title, value):
        c = WriteOnlyCell(sheets[title], value=value)
        if isinstance(value, date) or (isinstance(value, str) and value.startswith("=")):
            c.number_format = DATE_FORMAT
        return c

    # the cycle sheet: heats and calvings in date order, then Sell / Dead
    ws = "Astrogen Cycle"
    for a in animals:
        cid = a["id"]
        days = {c["date"]: c["kind"] for c in calvings.get(cid, [])}
        items = sorted([(d, 0, cell(ws, d)) for d in heats.get(cid, []) if d not in days]
                       + [(d, 1, f"{k} {_day_text(d)}") for d, k in days.items()], key=lambda x: (x[0], x[1]))
        if not items and not services.get(cid):
            continue
        marks = []
        if a["status"] == "Sold" or sold_marks(a.get("notes")):
            marks.append("Sell")
        if a["status"] == "Dead":
            marks.append("Dead" + (f" {_day_text(a['left_on'])}" if a.get("left_on") else ""))
        sheets[ws].append([names[cid]] + [x for _, _, x in items] + marks)
    # Semens: a service date, then its semen in the next cell
    ws = "Semens"
    for a in animals:
        row = [x for s in services.get(a["id"], []) for x in (cell(ws, s["date"]), _semen_text(s))]
        if row:
            sheets[ws].append([names[a["id"]]] + row)
    # Under Observation: the services still waiting for a calving, in date order, with the sheet's formulas
    ws = OBSERVATION
    waiting = sorted([(s["date"], a["id"], s) for a in animals for s in services.get(a["id"], [])
                      if s["pregnancy"] == "Pending" or (s["pregnancy"] == "Confirmed" and not s["actual_calving"])],
                     key=lambda x: (x[0], names[x[1]].lower()))
    for n, (d, cid, s) in enumerate(waiting, start=1):
        r = n + 1
        sheets[ws].append([n, names[cid], _semen_text(s), cell(ws, d), cell(ws, f"=D{r}+21"), None,
                           cell(ws, f"=E{r}+21"), None, cell(ws, f"=G{r}+21"), None,
                           "Yes" if s["pregnancy"] == "Confirmed" else None, None, cell(ws, f"=N{r}+9"),
                           cell(ws, f"=EDATE(D{r},9)"), cell(ws, f"=EDATE(D{r},8)"), cell(ws, f"=EDATE(D{r},7)")])
    for r in range(len(waiting) + 2, len(waiting) + 2 + EMPTY_ROWS):
        sheets[ws].append([None, None, None, None, cell(ws, _if_filled(f"D{r}", f"D{r}+21")), None,
                           cell(ws, _if_filled(f"E{r}", f"E{r}+21")), None, cell(ws, _if_filled(f"G{r}", f"G{r}+21")),
                           None, None, None, cell(ws, _if_filled(f"N{r}", f"N{r}+9")),
                           cell(ws, _if_filled(f"D{r}", f"EDATE(D{r},9)")), cell(ws, _if_filled(f"D{r}", f"EDATE(D{r},8)")),
                           cell(ws, _if_filled(f"D{r}", f"EDATE(D{r},7)"))])
    # Delivery Details: the calvings (A-G), and beside them the services waiting (I-R), from Under Observation
    ws = "Delivery Details"
    births = sorted([(c["date"], a["id"], c) for a in animals for c in calvings.get(a["id"], [])],
                    key=lambda x: (x[0], names[x[1]].lower()))
    obs = f"'{OBSERVATION}'!"
    for n in range(1, max(len(births), len(waiting)) + EMPTY_ROWS + 1):
        row = [None] * 8
        if n <= len(births):
            d, cid, c = births[n - 1]
            unclear = next((x[len("Client's file: Nakshatra "):] for x in (c.get("notes") or "").splitlines()
                            if x.startswith("Client's file: Nakshatra ")), None)
            row = [n, cell(ws, d), names[cid], "Abortion" if c["kind"] == "Abortion" else c.get("calf_sex"),
                   c.get("bull_or_semen"), c.get("semen_from"), nak.name(c["nakshatra"]) if c.get("nakshatra")
                   else unclear, None]
        if n <= len(waiting):
            _, cid, s = waiting[n - 1]
            r = n + 1
            row += [n, names[cid], _semen_text(s), cell(ws, f"={obs}M{r}"), cell(ws, f"={obs}D{r}+270"),
                    cell(ws, f"={obs}D{r}+240"), cell(ws, f"={obs}D{r}+210"), cell(ws, f"=EDATE({obs}D{r},6)")]
        elif n <= len(waiting) + EMPTY_ROWS:  # Under Observation's empty rows, as they are filled in
            r, d = n + 1, f"{obs}D{n + 1}"
            row += [None, _if_filled(f"{obs}B{r}", f"{obs}B{r}"), _if_filled(f"{obs}C{r}", f"{obs}C{r}"),
                    cell(ws, _if_filled(d, f"{obs}M{r}")), cell(ws, _if_filled(d, f"{d}+270")),
                    cell(ws, _if_filled(d, f"{d}+240")), cell(ws, _if_filled(d, f"{d}+210")),
                    cell(ws, _if_filled(d, f"EDATE({d},6)"))]
        sheets[ws].append(row)
    # After Delivery waiting Heat: each calving, its 21-day cycles, then the heats typed until the next calving
    ws = "After Delivery waiting Heat"
    n, done = 0, set()
    for d, cid, c in births:
        if c["kind"] != "Delivery" or (cid, d) in done:  # twins: one row
            continue
        done.add((cid, d))
        n += 1
        r = n + 1
        later = sorted(x["date"] for x in calvings.get(cid, []) if x["date"] > d)
        until = later[0] if later else None
        typed = [cell(ws, h) for h in sorted(heats.get(cid, [])) if h > d and (until is None or h < until)]
        sheets[ws].append([n, names[cid], cell(ws, d), cell(ws, f"=C{r}+21"), cell(ws, f"=D{r}+21"),
                           cell(ws, f"=E{r}+21")] + typed)
    for r in range(n + 2, n + 2 + EMPTY_ROWS):
        sheets[ws].append([None, None, None, cell(ws, _if_filled(f"C{r}", f"C{r}+21")),
                           cell(ws, _if_filled(f"D{r}", f"D{r}+21")), cell(ws, _if_filled(f"E{r}", f"E{r}+21"))])
    # Problems: an illness on a calving day, one line each
    ws = "Problems"
    n, done = 0, set()
    for d, cid, c in births:
        if c["kind"] != "Delivery" or (cid, d) in done:
            continue
        done.add((cid, d))
        for h in [x for x in illness.get(cid, []) if x["date"] == d]:
            for line in (h["diagnosis"] or "").splitlines():
                if line.strip():
                    n += 1
                    sheets[ws].append([n, names[cid], cell(ws, d), line.strip()])
    # Calfs: the calf, its mother and birth date, and its age as a formula
    ws = "Calfs"
    n = 0
    for a in animals:
        if a.get("dam_id") in names:
            n += 1
            r = n + 1
            sheets[ws].append([n, names[a["id"]], names[a["dam_id"]], cell(ws, a["dob"]) if a.get("dob") else None,
                               f'=DATEDIF(D{r},TODAY(),"m")' if a.get("dob") else None])
    for r in range(n + 2, n + 2 + EMPTY_ROWS):
        sheets[ws].append([None, None, None, None, _if_filled(f"D{r}", f'DATEDIF(D{r},TODAY(),"m")')])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- the heat, semen and delivery file (step 4A)
# Sheets, found by their names (Numbers adds "- Table 1"): the cycle sheet (heats, calvings, Sell, Dead), Semens
# (service date, then the semen in the next cell), Under Observation after AI (animal, semen, AI date), Delivery
# Details (A-G: Sr, date, animal, calf's sex, semen, from, nakshatra), After Delivery waiting Heat (animal, calving
# date, then typed heat dates; the formulas are left out), Problems (animal, calving date, problem), Calfs (calf,
# mother, birth date). Columns the sheets calculate (cycles, tentative dates) are never read.

HEAT_SHEETS = (("after", "afterdelivery"), ("delivery", "deliverydetail"), ("cycle", "astrogen"), ("cycle", "cycle"),
               ("semens", "semen"), ("observation", "observ"), ("observation", "obervation"), ("problems", "problem"),
               ("calves", "calf"))
CALVING_WORDS = re.compile(r"^\s*(deliver(?:y|ed)|abortion)\b", re.I)
_SELL = re.compile(r"^\s*(sell|sold)\b", re.I)
_DEAD = re.compile(r"^\s*dead\b", re.I)
_MAYBE = re.compile(r"\bmay\s*be\b", re.I)
_ORDINAL = re.compile(r"\(\s*\d+\s*(?:st|nd|rd|th)\s*\)|\b\d+\s*(?:st|nd|rd|th)\b", re.I)  # 18 (2nd): her 2nd calf
_NATURAL_AT_START = re.compile(r"^\s*(?:n|b|bu)\s*-", re.I)   # N-, B-H, Bu-BH: a bull of the farm
_AI_WORD = re.compile(r"\bai\b", re.I)
_PREFIX = re.compile(r"^\s*(?:c\s*w\s*-?\s*k|c\s*w|cow|khillar|k)\b\s*-?\s*", re.I)


def heat_sheet_kind(title):
    t = re.sub(r"[^a-z]", "", str(title).lower())
    return next((k for k, w in HEAT_SHEETS if w in t), None)


def is_heat_file(sheets):
    return len({heat_sheet_kind(t) for t, rows in sheets if rows} - {None}) >= 3


def ask_key(label):
    """One question per animal, not per spelling: main:98 / K:98, a calf by its mother and name, else the name
    without Cw, Cwk or Khillar in front."""
    lab = parse_label(label)
    if lab.mother is not None:
        m = lab.mother
        return f"calf:{m.series}:{m.number}:{name_key(lab.name)}" if m.series else \
            f"calf:{name_key(m.name)}:{name_key(lab.name)}"
    if lab.series:
        return f"{lab.series}:{lab.number}"
    return "name:" + name_key(_PREFIX.sub("", lab.name or label))


@dataclass
class HeatCalving:
    day: date
    kind: str                       # Delivery / Abortion (the app's screens say Calving)
    sheet: str
    cell: str
    details: bool = False           # a Delivery Details row: twins are two such rows on one day
    sex: str | None = None
    semen: str | None = None
    source: str | None = None       # "From": where the semen came from
    nakshatra: str | None = None
    nak_text: str | None = None     # the client's words for a nakshatra that can't be read: listed, kept in notes
    extra: bool = False             # from After Delivery or Problems: a date only, not one of the calving records


@dataclass
class HeatService:
    day: date
    semen: str | None
    sheet: str
    cell: str


@dataclass
class HeatEntry:
    """One spelling of an animal in the heat file, with everything written against it."""
    label: str
    match_text: str
    ask: str
    sheets: list = field(default_factory=list)
    sex: str = "Female"             # new animals of this file start Female (the page can change it)
    heats: list = field(default_factory=list)       # (day, sheet, cell, note)
    services: list = field(default_factory=list)    # HeatService (Semens, after joining a repeated block)
    observed: list = field(default_factory=list)    # HeatService (Under Observation)
    calvings: list = field(default_factory=list)    # HeatCalving
    illness: list = field(default_factory=list)     # (day or None, text, sheet, cell)
    mothers: list = field(default_factory=list)     # (mother's label, birth date, sheet, cell): this is a calf
    sold: list = field(default_factory=list)        # (words, sheet, cell)
    dead: list = field(default_factory=list)        # (day or None, sheet, cell)
    neighbours: list = field(default_factory=list)  # numbers of the rows above and below (a bare 8 between 107, 109)

    @property
    def name(self):
        lab = parse_label(self.label)
        return lab.name

    @property
    def days(self):
        return sorted({h[0] for h in self.heats} | {s.day for s in self.services + self.observed}
                      | {c.day for c in self.calvings})

    @property
    def count(self):
        return len(self.heats) + len(self.services) + len(self.observed) + len(self.calvings) + len(self.illness)


@dataclass
class HeatFile:
    entries: list
    problems: list = field(default_factory=list)    # Msg with sheet and cell
    counts: dict = field(default_factory=dict)      # what each sheet holds, as read (for the check against 4A)
    bulls: set = field(default_factory=set)         # bull names that follow "Natural" somewhere in the file
    kind = "heats"

    def method(self, semen):
        return service_method(semen, self.bulls)


def neighbour_suggestions(entries, herd, found):
    """A bare 8 written between 107 and 109 may be Cw 108: suggested first, never decided."""
    if found.cattle_id is not None:
        return
    for e in entries:
        lab = parse_label(e.match_text)
        if lab.series != "main" or lab.mother is not None or lab.number >= 100:
            continue
        guess = 100 + lab.number
        if any(a and b and a < guess < b for a, b in e.neighbours):
            ids = [i for i in herd.by_number.get(("main", guess), []) if i not in found.suggestions]
            if ids:
                found.suggestions[:0] = ids
                found.why = found.why or "neighbours"


def service_method(semen, bulls=()):
    """Natural service for "Natural ...", N-, B-, Bu- or (without AI) a bull named after "Natural" elsewhere in
    the file; else artificial insemination. The semen text is kept as written either way."""
    t = _text(semen)
    if not t:
        return "Artificial insemination"
    low = t.lower()
    if "natural" in low or _NATURAL_AT_START.match(t):
        return "Natural service"
    if not _AI_WORD.search(t) and any(re.search(rf"\b{re.escape(b)}\b", low) for b in bulls):
        return "Natural service"
    return "Artificial insemination"


def _heat_cell(v):
    """What one cell of the cycle or Semens sheet holds: ("date", day, note), ("calving", kind, day or None),
    ("sell", words), ("dead", day or None), ("sentence", text) a date inside other words, ("text", text), or None."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, datetime):
        return "date", v.date(), None
    if isinstance(v, date):
        return "date", v, None
    t = _text(v)
    m = CALVING_WORDS.match(t)
    if m:
        dates = find_dates(t)
        return "calving", "Abortion" if m.group(1).lower().startswith("abort") else "Delivery", \
            dates[0][0] if dates else None
    if _SELL.match(t):
        return "sell", t
    if _DEAD.match(t):
        dates = find_dates(t)
        return "dead", dates[0][0] if dates else None
    dates = find_dates(t)
    if len(dates) == 1:
        d, s, e = dates[0]
        rest = re.sub(r"[\s.,()\-]+", " ", t[:s] + " " + t[e:]).strip()
        if not rest or _MAYBE.fullmatch(rest):
            return "date", d, "may be" if rest else None
    if dates:
        return "sentence", t
    return "text", t


def _out_of_order(days):
    """Indexes of dates whose year breaks the order of a row (2022 between two December 2026 dates)."""
    out = []
    for i in range(1, len(days) - 1):
        before, d, after = days[i - 1], days[i], days[i + 1]
        if before <= after and not (before <= d <= after) and d.year not in (before.year, after.year):
            out.append(i)
    return out


def read_heats(sheets, formulas, today):
    """The heat, semen and delivery file. sheets: [(title, rows of values)]; formulas: {title: rows as written}
    (for the After Delivery sheet: a formula there is a calculated cycle, not a heat)."""
    out = HeatFile([])
    entries = {}
    by_kind = {}
    for title, rows in sheets:
        k = heat_sheet_kind(title)
        if k and (k not in by_kind or len(rows) > len(by_kind[k][1])):
            by_kind[k] = (title, rows)
    counts = defaultdict(int)

    def problem(text, sheet, cell, value=None, **kw):
        out.problems.append(msg(text, sheet=_text(sheet), cell=cell, value=_text(value) if value is not None else "",
                                **kw))

    def entry(v, sheet):
        t = _text(v)
        if isinstance(v, float) and v.is_integer():
            t = str(int(v))
        t = _text(_ORDINAL.sub("", t)).strip(" -")
        if not t or t.lower().startswith(("cow no", "sr.no", "sr no")):
            return None
        key = name_key(t)
        if key not in entries:
            entries[key] = HeatEntry(t, t, ask_key(t))
        e = entries[key]
        if _text(sheet) not in e.sheets:
            e.sheets.append(_text(sheet))
        return e

    # bull names after "Natural", anywhere in the file
    for _, rows in sheets:
        for r in rows:
            for v in r:
                if isinstance(v, str):
                    m = re.search(r"natural\s+([a-z][a-z .-]*)", v, re.I)
                    if m and m.group(1).strip(" .-"):
                        out.bulls.add(m.group(1).strip(" .-").lower())

    def row_number(v):
        t = _text(v)
        return int(t) if t.isdigit() else (int(v) if isinstance(v, (int, float)) and float(v).is_integer() else None)

    def neighbours(rows, col, first):
        """{row index: (number above, number below)} of a sheet's animal column."""
        nums = [row_number(r[col]) if len(r) > col else None for r in rows]
        res = {}
        for i in range(first, len(rows)):
            above = next((nums[j] for j in range(i - 1, first - 1, -1) if nums[j] is not None), None)
            below = next((nums[j] for j in range(i + 1, len(rows)) if nums[j] is not None), None)
            res[i] = (above, below)
        return res

    def marks(e, c, sheet, cell):
        if c[0] == "sell":
            e.sold.append((c[1], _text(sheet), cell))
        elif c[0] == "dead":
            e.dead.append((c[1], _text(sheet), cell))

    # the cycle sheet: heats, calvings, Sell, Dead
    if "cycle" in by_kind:
        sheet, rows = by_kind["cycle"]
        near = neighbours(rows, 0, 1)
        for i, r in enumerate(rows[1:], start=2):
            e = entry(r[0], sheet) if r else None
            if e is None:
                if any(v not in (None, "") for v in r[1:]):
                    problem("Sheet {sheet}, row {row}: dates without an animal; not read.", sheet, None, row=i)
                continue
            e.neighbours.append(near[i - 1])
            days = []
            for j, v in enumerate(r[1:], start=1):
                c = _heat_cell(v)
                cell = cell_name(i, j)
                if c is None:
                    continue
                if c[0] == "date":
                    if c[1] > today:
                        problem("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", sheet, cell, v)
                        continue
                    days.append((c[1], cell, c[2]))
                    counts["cycle_heats"] += 1
                elif c[0] == "calving":
                    if c[2] is None:
                        problem("Sheet {sheet}, cell {cell}: {value} has no date that can be read; not saved.",
                                sheet, cell, v)
                    else:
                        e.calvings.append(HeatCalving(c[2], c[1], _text(sheet), cell))
                        counts["cycle_calvings"] += 1
                elif c[0] in ("sell", "dead"):
                    marks(e, c, sheet, cell)
                elif c[0] == "sentence":
                    problem("Sheet {sheet}, cell {cell}: {value} is not a heat date; not saved.", sheet, cell, v)
                else:
                    problem("Sheet {sheet}, cell {cell}: {value} is not a date; not read.", sheet, cell, v)
            bad = set(_out_of_order([d for d, _, _ in days]))
            for n, (d, cell, note) in enumerate(days):
                if n in bad:
                    problem("Sheet {sheet}, cell {cell}: {value} breaks the order of the row (a wrong year?); not "
                            "saved.", sheet, cell, d.isoformat())
                else:
                    e.heats.append((d, _text(sheet), cell, note))

    # Semens: a service date, then its semen in the next cell
    if "semens" in by_kind:
        sheet, rows = by_kind["semens"]
        near = neighbours(rows, 0, 1)
        for i, r in enumerate(rows[1:], start=2):
            e = entry(r[0], sheet) if r else None
            if e is None:
                if any(v not in (None, "") for v in r[1:]):
                    problem("Sheet {sheet}, row {row}: dates without an animal; not read.", sheet, None, row=i)
                continue
            e.neighbours.append(near[i - 1])
            found, last = [], None
            for j, v in enumerate(r[1:], start=1):
                c = _heat_cell(v)
                cell = cell_name(i, j)
                if c is None:
                    continue
                if c[0] == "date":
                    if c[1] > today:
                        problem("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", sheet, cell, v)
                        last = None
                        continue
                    last = HeatService(c[1], None, _text(sheet), cell)
                    found.append(last)
                    counts["semens_services"] += 1
                elif c[0] == "calving":
                    last = None
                    if c[2] is None:
                        problem("Sheet {sheet}, cell {cell}: {value} has no date that can be read; not saved.",
                                sheet, cell, v)
                    else:
                        e.calvings.append(HeatCalving(c[2], c[1], _text(sheet), cell))
                elif c[0] in ("sell", "dead"):
                    last = None
                    marks(e, c, sheet, cell)
                elif last is not None and last.semen is None:
                    last.semen = _text(v)
                elif _text(v).lower() not in ("ai date", "date"):
                    problem("Sheet {sheet}, cell {cell}: {value} has no service date before it; not read.", sheet,
                            cell, v)
            joined = {}
            for s in found:  # a repeated block: the same day once, both semen texts if they differ
                if s.day in joined:
                    o = joined[s.day]
                    if s.semen and line_key(s.semen) not in line_key(o.semen or ""):
                        o.semen = f"{o.semen} / {s.semen}" if o.semen else s.semen
                else:
                    joined[s.day] = s
            unique = list(joined.values())
            bad = set(_out_of_order([s.day for s in unique]))
            for n, s in enumerate(unique):
                if n in bad:
                    problem("Sheet {sheet}, cell {cell}: {value} breaks the order of the row (a wrong year?); not "
                            "saved.", sheet, s.cell, s.day.isoformat())
                else:
                    e.services.append(s)
            counts["semens_unique"] += len(unique)

    # Under Observation after AI: animal (B), semen (C), AI date (D); the cycle columns are calculated
    if "observation" in by_kind:
        sheet, rows = by_kind["observation"]
        near = neighbours(rows, 1, 1)
        seen = []
        for i, r in enumerate(rows[1:], start=2):
            r = list(r) + [None] * 4
            e = entry(r[1], sheet)
            if e is None:
                continue
            e.neighbours.append(near[i - 1])
            c = _heat_cell(r[3])
            cell = cell_name(i, 3)
            if c is None or c[0] != "date":
                problem("Sheet {sheet}, cell {cell}: {value} is not a date; not read.", sheet, cell, r[3])
                continue
            if c[1] > today:
                problem("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", sheet, cell, r[3])
                continue
            seen.append((c[1], e, HeatService(c[1], _text(r[2]) or None, _text(sheet), cell)))
            counts["observation_services"] += 1
        bad = set(_out_of_order([d for d, _, _ in seen]))  # the sheet's rows are in date order
        for n, (d, e, s) in enumerate(seen):
            if n in bad:
                problem("Sheet {sheet}, cell {cell}: {value} breaks the order of the rows (a wrong year?); not saved.",
                        sheet, s.cell, d.isoformat())
            else:
                e.observed.append(s)

    # Delivery Details, columns A-G only
    if "delivery" in by_kind:
        sheet, rows = by_kind["delivery"]
        for i, r in enumerate(rows, start=1):
            r = list(r) + [None] * 7
            if _text(r[1]).lower() == "date" or (r[1] is None and r[2] is None):
                continue
            e = entry(r[2], sheet)
            if e is None:
                continue
            c = _heat_cell(r[1])
            cell = cell_name(i, 1)
            if c is None or c[0] != "date":
                problem("Sheet {sheet}, cell {cell}: {value} is not a calving date; not saved.", sheet, cell, r[1])
                continue
            counts["delivery_rows"] += 1
            sex = _text(r[3]).capitalize() if _text(r[3]).lower() in ("male", "female") else None
            kind = "Abortion" if "abort" in _text(r[3]).lower() else "Delivery"
            words = _text(r[6])
            key = _nakshatra(words) if AHORATRA.sub("", words).strip() else None
            unclear = words if AHORATRA.sub("", words).strip() and key is None else None
            if unclear:
                problem("Sheet {sheet}, cell {cell}: the nakshatra {value} is not clear; it is kept in the notes and "
                        "not saved.", sheet, cell_name(i, 6), words)
            if c[1] > today:
                problem("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", sheet, cell, r[1])
                continue
            e.calvings.append(HeatCalving(c[1], kind, _text(sheet), cell, True, sex, _text(r[4]) or None,
                                          _text(r[5]) or None, key, unclear))

    # After Delivery waiting Heat: the calving date (C), then heats typed by hand (D onwards)
    if "after" in by_kind:
        sheet, rows = by_kind["after"]
        written = formulas.get(sheet, [])
        for i, r in enumerate(rows[1:], start=2):
            r = list(r) + [None] * 3
            e = entry(r[1], sheet)
            if e is None:
                continue
            raw = list(written[i - 1]) if i - 1 < len(written) else []
            for j, v in enumerate(r[2:], start=2):
                typed = raw[j] if j < len(raw) else v
                if typed is not None and not isinstance(typed, (str, int, float, datetime, date)):
                    continue  # an array formula: a calculated cycle
                if isinstance(typed, str) and typed.startswith("="):
                    continue
                c = _heat_cell(v)
                cell = cell_name(i, j)
                if c is None or (c[0] == "text" and _JUNK_LABEL.match(c[1])):  # *** says nothing
                    continue
                if c[0] in ("sell", "dead"):
                    marks(e, c, sheet, cell)
                elif c[0] != "date":
                    problem("Sheet {sheet}, cell {cell}: {value} is not a date; not read.", sheet, cell, v)
                elif c[1] > today:
                    problem("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", sheet, cell, v)
                elif j == 2:
                    e.calvings.append(HeatCalving(c[1], "Delivery", _text(sheet), cell, extra=True))
                else:
                    e.heats.append((c[1], _text(sheet), cell, c[2]))
                    counts["after_heats"] += 1

    # Problems: an illness on the calving date
    if "problems" in by_kind:
        sheet, rows = by_kind["problems"]
        for i, r in enumerate(rows[1:], start=2):
            r = list(r) + [None] * 3
            text = _text(r[3])
            e = entry(r[1], sheet)
            if e is None or not text.strip("* "):
                continue
            c = _heat_cell(r[2])
            day = c[1] if c and c[0] == "date" else None
            e.illness.append((day, text, _text(sheet), cell_name(i, 3)))
            if day:
                e.calvings.append(HeatCalving(day, "Delivery", _text(sheet), cell_name(i, 2), extra=True))

    # Calfs: the calf (B), its mother (C, "18 (2nd)"), its birth date (D)
    if "calves" in by_kind:
        sheet, rows = by_kind["calves"]
        for i, r in enumerate(rows[1:], start=2):
            r = list(r) + [None] * 3
            calf, mother = entry(r[1], sheet), entry(r[2], sheet)
            if calf is None or mother is None:
                continue
            c = _heat_cell(r[3])
            calf.mothers.append((mother.label, c[1] if c and c[0] == "date" else None, _text(sheet), cell_name(i, 2)))

    out.entries = list(entries.values())
    out.counts = dict(counts)
    return out


# ---------------------------------------------------------------- what the heat file adds

CONFIRM_DAYS = {"Buffalo": (280, 340)}      # days from service to calving that confirm it; others:
CONFIRM_DEFAULT = (250, 320)
OLD_NOTE = "Result not in the client's file"   # a service's note: its result was guessed Not pregnant
TWO_DATES_DAYS = 240                          # two calvings of one cow closer than this: one of them is wrong
OLD_PENDING_DAYS = 320                        # a service without a result older than this: Not pregnant, listed
DIFFER_NOTE = "Calving dates differ in the client's files: "  # a cow's notes line: no calving near these dates is
                                                               # saved by an import until the app has one


def differ_note(days):
    """The notes line of one birth written with different dates."""
    return DIFFER_NOTE + ", ".join(_day_text(d) for d in sorted(set(days)))


def noted_days(notes, app_days):
    """The dates of the cow's "Calving dates differ" lines that still hold: those the app has no calving near
    (less than 240 days) yet. Once the admin has added the right one, they hold nothing."""
    held = set()
    for line in (notes or "").splitlines():
        if line.startswith(DIFFER_NOTE):
            days = {d for d, _, _ in find_dates(line[len(DIFFER_NOTE):])}
            if not any(abs((d - a).days) < TWO_DATES_DAYS for d in days for a in app_days):
                held |= days
    return held


def movable_calving(cluster, file_days, app_rows, calf_days, noted):
    """(the app's calving row, the file's day) when a cluster is just one calving in the app and one other date in the
    file, with no calf's birth date and no notes line in it: a difference, and the tick moves the app's calving.
    app_rows: {day: [calvings rows]}. Else None: listed, none saved (4A)."""
    in_app = [d for d in cluster if d in app_rows]
    in_file = [d for d in cluster if d in file_days]
    if len(cluster) != 2 or len(in_app) != 1 or len(in_file) != 1 or in_app[0] in file_days:
        return None
    if any(d in calf_days or d in noted for d in cluster):
        return None
    rows = app_rows[in_app[0]]
    if len(rows) != 1 or rows[0].get("id") is None:
        return None
    return rows[0], in_file[0]


def two_date_clusters(file_days, app_days, calf_days, noted=()):
    """[[days]]: dates of one cow less than 240 days apart in a row, with more than one date and at least one of the
    file's: one birth written with different dates, none of the file's is saved. file_days: the file's calving days;
    app_days: calvings in the app; calf_days: birth dates of her calves; noted: noted_days."""
    every = sorted(set(file_days) | set(app_days) | set(calf_days) | set(noted))
    out, cluster = [], []
    for d in every + [None]:
        if d is not None and cluster and (d - cluster[-1]).days < TWO_DATES_DAYS:
            cluster.append(d)
            continue
        if len(cluster) > 1 and any(x in file_days for x in cluster):
            out.append(cluster)
        cluster = [d] if d is not None else []
    return out


def _where_parts(x, app_days, calf_days, noted):
    parts = []
    if x in app_days:
        parts.append("in the app")
    if x in calf_days:
        parts.append("a calf's birth date")
    if x in noted:
        parts.append("in the cow's notes")
    return parts


@dataclass
class PlanService:
    cid: int
    day: date
    method: str
    semen: str | None
    pregnancy: str = "Pending"
    expected: date | None = None
    actual: date | None = None
    note: str | None = None
    key: int = 0                                 # links a calving to it on confirm


@dataclass
class PlanCalving:
    cid: int
    day: date
    kind: str
    calf_sex: str | None = None
    calf_id: int | None = None
    semen: str | None = None
    source: str | None = None
    nakshatra: str | None = None
    notes: str | None = None
    service: int | None = None                   # PlanService.key
    app_service: int | None = None               # or the id of a service in the app


@dataclass
class HeatPlan:
    services: list = field(default_factory=list)     # PlanService
    calvings: list = field(default_factory=list)     # PlanCalving
    heats: list = field(default_factory=list)        # (cid, day, note)
    illness: list = field(default_factory=list)      # (cid, day, text)
    dams: list = field(default_factory=list)         # (calf cid, mother cid): only where the calf has none
    dobs: list = field(default_factory=list)         # (cid, birth date): only where it is empty
    notes: dict = field(default_factory=dict)        # {cid: [lines]}
    new: dict = field(default_factory=dict)          # {negative id: values of the new animal}
    same: dict = field(default_factory=lambda: defaultdict(int))  # already in the app: heats, services, ...
    two_dates: list = field(default_factory=list)    # (cid, [(day, where)]): none of them saved
    two_mothers: list = field(default_factory=list)  # (day, [(cid, where)]): neither saved
    no_date: list = field(default_factory=list)      # (cid, service day, calving day): Confirmed, no calving date
    old_pending: list = field(default_factory=list)  # (cid, service day)
    sold: list = field(default_factory=list)         # (cid, words, added)
    dead: list = field(default_factory=list)         # (cid, day, "dead" for a new animal / "kept")
    differences: list = field(default_factory=list)  # (cid, field label, in the app, in the file)
    fill: list = field(default_factory=list)         # (calving id, {field: value}): its empty fields from the file
    problems: list = field(default_factory=list)     # Msg
    left_out: list = field(default_factory=list)     # entries left out
    diffs: list = field(default_factory=list)        # Diff: saved only when ticked
    results: list = field(default_factory=list)      # (service id, old pregnancy, new pregnancy, actual calving,
                                                     #  drop the note): a service in the app gets the file's result
    links: list = field(default_factory=list)        # (calving id, ("app", service id) or ("new", PlanService.key))
    service_fill: list = field(default_factory=list)  # (service id, semen): its empty semen from the file
    heat_fill: list = field(default_factory=list)    # (heat id, note): its empty notes from the file
    not_in_file: list = field(default_factory=list)  # InApp: heats, services, calvings the file doesn't have

    @property
    def counts(self):
        s = self.services
        return {"heats": len(self.heats), "services": len(s),
                "confirmed": sum(1 for x in s if x.pregnancy == "Confirmed"),
                "not_pregnant": sum(1 for x in s if x.pregnancy == "Not pregnant"),
                "pending": sum(1 for x in s if x.pregnancy == "Pending"),
                "calvings": sum(1 for c in self.calvings if c.kind == "Delivery"),
                "abortions": sum(1 for c in self.calvings if c.kind == "Abortion"),
                "illness": len(self.illness), "mothers": len(self.dams), "new": len(self.new),
                "same": sum(self.same.values()), "filled": len(self.fill), "results": len(self.results)}


def _where(c):
    return f"{c.sheet} {c.cell}"


def _fill_calving(fills, old, kind, sex, calf_id, nakshatra, semen=None, source=None, cid=None, day=None):
    """A calving the app has on this day: its empty fields are filled from the file (fills: [(id, {field: value})]).
    A field with another value is returned as a Diff: the app keeps its own unless the admin ticks it."""
    if old.get("kind") != kind or old.get("id") is None:  # no id: a service's actual calving without a calving row
        return []
    vals = {"calf_sex": sex, "calf_id": calf_id, "nakshatra": nakshatra, "bull_or_semen": semen, "semen_from": source}
    fill = {f: v for f, v in vals.items() if v is not None and old.get(f) in (None, "")}
    if fill:
        fills.append((old["id"], fill))
    return [Diff(cid, "calvings", old["id"], f, CALVING_LABELS[f], old[f], v, old.get("date") or day)
            for f, v in vals.items() if f != "calf_id" and v not in (None, "") and old.get(f) not in (None, "")
            and not _same_text(old[f], v)]


CALVING_LABELS = {"calf_sex": "Calf's sex", "nakshatra": "Calf's nakshatra", "bull_or_semen": "Bull / semen ID",
                  "semen_from": "Semen from"}


def _add_differ_note(notes, app, cid, cluster, new_days):
    """The "Calving dates differ" line for a cluster that holds back one of the file's dates not in the app yet;
    once only (a file exported from the app and imported again adds nothing)."""
    if not any(x in new_days for x in cluster):
        return
    line = differ_note(cluster)
    had = {line_key(x) for x in ((app.get(cid) or {}).get("notes") or "").splitlines()} if cid > 0 else set()
    if line_key(line) not in had and line not in notes.get(cid, []):
        notes.setdefault(cid, []).append(line)


def plan_heats(heats, chosen, app, new_info, have, today):
    """What confirming the heat file would save. chosen: {entry index: cattle_id, a negative number (new animal) or
    None}; app: {cattle_id: row (tag_no, name, sex, species, dob, dam_id, status, notes)}; new_info: {negative id:
    {tag, sex, name}}; have: what the app holds for these animals: "heats" {(cid, day)}, "breedings" {cid: [days]},
    "calvings" {(cid, day): how many}, "calves" {mother: [(cid, birth date)]}, "illness" {(cid, day, line_key)}.
    Nothing in the app is overwritten; a status never becomes Sold."""
    plan = HeatPlan()
    groups, label_cid = defaultdict(list), {}
    for n, e in enumerate(heats.entries):
        cid = chosen.get(n)
        label_cid[name_key(e.label)] = cid
        if cid is None:
            plan.left_out.append(e)
        else:
            groups[cid].append(e)

    def species(cid):
        return "Cow" if cid < 0 else (app[cid].get("species") or "Cow")

    def sex(cid):
        if cid < 0:
            return (new_info.get(cid) or {}).get("sex") or "Female"
        return app[cid].get("sex")

    # calvings: per cow and day, Delivery Details rows apart from the other sheets (twins are two such rows)
    days = defaultdict(dict)
    for cid, es in groups.items():
        for e in es:
            for c in e.calvings:
                slot = days[cid].setdefault(c.day, {"dd": [], "other": [], "extra": []})
                slot["dd" if c.details else "extra" if c.extra else "other"].append(c)
    held = set()
    by_day = defaultdict(lambda: {"dd": set(), "other": set()})
    for cid, dd in days.items():
        for day, slot in dd.items():
            if slot["dd"] and not slot["other"]:
                by_day[day]["dd"].add(cid)
            elif slot["other"] and not slot["dd"]:
                by_day[day]["other"].add(cid)
    # one birth written under two mothers: a cow only in Delivery Details and another only in the calving records
    # (the cycle sheet and Semens; After Delivery and Problems only repeat a date): neither is saved
    for day, v in sorted(by_day.items()):
        if v["dd"] and v["other"]:
            cows = sorted(v["dd"] | v["other"], key=lambda c: (c < 0, abs(c)))
            plan.two_mothers.append((day, [(cid, ", ".join(_where(c) for s in days[cid][day].values() for c in s))
                                           for cid in cows]))
            held |= {(cid, day) for cid in cows}
    moved = set()                       # (cid, day): the file's date of a calving the app has on another day
    for cid, dd in days.items():  # two dates of one cow less than 240 days apart: none of them is saved
        app_days = {d for (c, d), k in have["calvings"].items() if c == cid and k}
        calf_days = {dob for _, dob in have["calves"].get(cid, []) if dob}
        noted = noted_days(app[cid].get("notes"), app_days) if cid > 0 else set()
        rows_by_day = {d: rs for (c, d), rs in have.get("calving_rows", {}).items() if c == cid}
        for cluster in two_date_clusters(dd, app_days, calf_days, noted):
            mv = movable_calving(cluster, set(dd), rows_by_day, calf_days, noted)
            if mv:  # one calving in the app, another date in the file: a difference, the tick moves it
                slot = dd[mv[1]]
                kind = "Abortion" if any(c.kind == "Abortion" for c in slot["dd"] + slot["other"]) else "Delivery"
                if mv[0].get("kind") == kind and len(slot["dd"]) <= 1:
                    plan.diffs.append(Diff(cid, "calvings", mv[0]["id"], "date", "Calving date", mv[0]["date"],
                                           mv[1], mv[1]))
                    held.add((cid, mv[1]))
                    moved.add((cid, mv[1]))
                    continue
            plan.two_dates.append((cid, [(x, ", ".join([_where(c) for s in dd.get(x, {}).values() for c in s]
                                                       + _where_parts(x, app_days, calf_days, noted)))
                                         for x in cluster]))
            held |= {(cid, x) for x in cluster if x in dd}
            _add_differ_note(plan.notes, app, cid, cluster, set(dd) - app_days)
    calvings_at = defaultdict(set)      # saved (new or in the app): the results of services
    abortions_at = defaultdict(set)
    listed_at = defaultdict(set)        # listed, not saved: never a reason for "Not pregnant"
    for (c, d), k in have["calvings"].items():
        if k:
            calvings_at[c].add(d)
    for cid, dd in days.items():
        calves = defaultdict(list)
        for kid, dob in have["calves"].get(cid, []):
            calves[dob].append(kid)
        for day, slot in sorted(dd.items()):
            kind = "Abortion" if any(c.kind == "Abortion" for c in slot["dd"] + slot["other"]) else "Delivery"
            slot_rows = slot["dd"] or slot["other"][:1] or slot["extra"][:1]
            if (cid, day) in held:
                if kind == "Delivery" and (cid, day) not in moved:
                    listed_at[cid].add(day)
                continue
            (abortions_at if kind == "Abortion" else calvings_at)[cid].add(day)
            rows = slot_rows
            k = have["calvings"].get((cid, day), 0)
            plan.same["calvings"] += min(k, len(rows))
            for i, old in enumerate(have.get("calving_rows", {}).get((cid, day), [])[:len(rows)]):
                c = rows[i]  # the same calving: its empty fields from Delivery Details, never one the app has
                for d in _fill_calving(plan.fill, old, kind, c.sex if kind == "Delivery" else None,
                                       calves[day][i] if i < len(calves[day]) else None, c.nakshatra,
                                       (c.semen or "")[:200] or None, c.source, cid=cid, day=day):
                    plan.diffs.append(d)
                    plan.differences.append((cid, d.label, d.app, d.file))
            for i in range(k, len(rows)):
                c = rows[i]
                notes = f"Client's file: Nakshatra {c.nak_text}" if c.nak_text else None
                plan.calvings.append(PlanCalving(cid, day, kind, c.sex if kind == "Delivery" else None,
                                                 calves[day][i] if i < len(calves[day]) else None, c.semen, c.source,
                                                 c.nakshatra, notes))

    # services: Semens, and Under Observation unless the same day or one day apart; not one the app has
    heat_days = defaultdict(set)
    for cid, es in groups.items():
        for e in es:
            heat_days[cid] |= {h[0] for h in e.heats}
    key, matched = 0, {}
    for cid, es in groups.items():
        found, semens = {}, set()
        for s in [s for e in es for s in e.services] + [s for e in es for s in e.observed]:
            # the same day is one service; one day apart only between Semens and Under Observation (days in a row
            # inside one sheet are real)
            near = s.day if s.day in found else None
            if near is None and s in [x for e in es for x in e.observed]:
                near = next((d for d in (s.day - timedelta(days=1), s.day + timedelta(days=1)) if d in semens), None)
            elif s.day not in found:
                semens.add(s.day)
            if near is not None:
                o = found[near]
                if s.semen and line_key(s.semen) not in line_key(o.semen or ""):
                    o.semen = f"{o.semen} / {s.semen}" if o.semen else s.semen
                continue
            found[s.day] = HeatService(s.day, s.semen, s.sheet, s.cell)
        srows = have.get("service_rows", {}).get(cid)
        if srows is None:  # only the dates (a plan without the app's rows)
            srows = [{"id": None, "date": d} for d in have["breedings"].get(cid, [])]
        srows = sorted(srows, key=lambda r: (r["date"], r["id"] or 0))
        app_days = [r["date"] for r in srows]
        # the same service: the same day first; one day apart only when the file doesn't hold the app's own day
        match, taken = {}, set()
        for near in (False, True):
            for d in sorted(found):
                if d in match:
                    continue
                r = next((r for r in srows if id(r) not in taken and (
                    abs((r["date"] - d).days) == 1 and r["date"] not in found if near else r["date"] == d)), None)
                if r is not None:
                    match[d] = r
                    taken.add(id(r))
        matched[cid] = {r["id"] for r in match.values()}
        mine = []
        for s in sorted(found.values(), key=lambda x: x.day):
            r = match.get(s.day)
            if r is None:
                key += 1
                mine.append(PlanService(cid, s.day, heats.method(s.semen), s.semen, key=key))
                continue
            plan.same["services"] += 1
            if r["id"] is not None and s.semen:  # its empty semen filled, another one listed
                semen, method = s.semen[:200], heats.method(s.semen)
                if not r.get("bull_or_semen"):
                    plan.service_fill.append((r["id"], semen))
                elif line_key(semen) not in line_key(r["bull_or_semen"]):
                    plan.diffs.append(Diff(cid, "breedings", r["id"], "bull_or_semen", "Bull / semen ID",
                                           r["bull_or_semen"], semen, r["date"]))
                if r.get("method") and method != r["method"]:
                    plan.diffs.append(Diff(cid, "breedings", r["id"], "method", "Method", r["method"], method,
                                           r["date"]))
        lo, hi = CONFIRM_DAYS.get(species(cid), CONFIRM_DEFAULT)
        fits = lambda day, d: lo <= (d - day).days <= hi  # noqa: E731
        every_service = sorted({s.day for s in mine} | set(app_days))

        def later(day, before=None):
            """A later service, a heat more than a day later, a calving or an abortion (before `before`)."""
            ev = [x for x in every_service if x > day] + [h for h in heat_days[cid] if h > day + timedelta(days=1)] \
                + [x for x in calvings_at[cid] | abortions_at[cid] if x > day]
            return any(x < before for x in ev) if before else bool(ev)
        # each calving: the service of the app that already has it, else the latest fitting one without a calving
        cands = sorted([("new", s.key, s.day, None) for s in mine]
                       + [("app", r["id"], r["date"], r.get("actual_calving")) for r in srows if r["id"] is not None],
                       key=lambda c: c[2])
        linked = {}
        for d in sorted(calvings_at[cid] | listed_at[cid]):
            c = next((c for c in cands if c[0] == "app" and c[3] == d and (c[0], c[1]) not in linked), None) or \
                next((c for c in reversed(cands) if c[3] is None and fits(c[2], d) and (c[0], c[1]) not in linked),
                     None)
            if c is not None:
                linked[(c[0], c[1])] = d
        confirmed = set()
        for s in mine:
            s.expected = s.day + timedelta(days=breeding.gestation_days(species(cid)))
            d = linked.get(("new", s.key))
            if d is not None and d in listed_at[cid]:
                s.pregnancy = "Confirmed"
                plan.no_date.append((cid, s.day, d))
                continue
            if d is not None:
                s.pregnancy, s.actual = "Confirmed", d
                confirmed.add(("new", s.key))
                for c in plan.calvings:
                    if c.cid == cid and c.day == d and c.service is None:
                        c.service = s.key
                continue
            if later(s.day):
                s.pregnancy = "Not pregnant"
            elif (today - s.day).days > OLD_PENDING_DAYS:
                s.pregnancy, s.note = "Not pregnant", OLD_NOTE
                plan.old_pending.append((cid, s.day))
        for r in srows:  # a service in the app: its result by the same rules, never over one typed in the app
            if r["id"] is None:
                continue
            d, old = linked.get(("app", r["id"])), r.get("pregnancy")
            noted = (r.get("notes") or "") == OLD_NOTE
            auto = old == "Pending" or (old == "Not pregnant" and noted)
            if d is not None and d in listed_at[cid]:
                continue  # its calving is listed, not saved: nothing changes
            if d is not None:
                if old == "Confirmed":
                    if r.get("actual_calving") is None:
                        plan.results.append((r["id"], old, "Confirmed", d, False))
                    confirmed.add(("app", r["id"]))
                elif auto:
                    plan.results.append((r["id"], old, "Confirmed", d, noted))
                    confirmed.add(("app", r["id"]))
                else:
                    plan.diffs.append(Diff(cid, "breedings", r["id"], "pregnancy", "Pregnancy", old, "Confirmed",
                                           r["date"], extra={"actual": d}))
                continue
            if old == "Confirmed":  # only an abortion before her calving can come says otherwise (heats and services
                # written after a confirmation are the farm's notes, not a result)
                if r.get("actual_calving") is None and any(r["date"] < x <= r["date"] + timedelta(days=hi)
                                                           for x in abortions_at[cid]):
                    plan.diffs.append(Diff(cid, "breedings", r["id"], "pregnancy", "Pregnancy", old, "Not pregnant",
                                           r["date"]))
            elif later(r["date"]):
                if auto:
                    plan.results.append((r["id"], old, "Not pregnant", None, noted))
            elif old == "Pending" and (today - r["date"]).days > OLD_PENDING_DAYS:
                plan.diffs.append(Diff(cid, "breedings", r["id"], "pregnancy", "Pregnancy", old, "Not pregnant",
                                       r["date"], extra={"note": OLD_NOTE}))
        for (ref, d) in linked.items():  # calvings follow their service: those in the app and the new ones
            if ref not in confirmed:
                continue
            for (c, day), rs in have.get("calving_rows", {}).items():
                if c == cid and day == d:
                    plan.links += [(x["id"], ref) for x in rs if x["id"] is not None and x.get("kind") == "Delivery"
                                   and not x.get("breeding_id")]
            if ref[0] == "app":
                for c in plan.calvings:
                    if c.cid == cid and c.day == d and c.service is None and c.kind == "Delivery":
                        c.app_service = ref[1]
        plan.services += mine

    # heats: the cycle sheet and After Delivery, not on a calving day, not one the app has
    for cid, es in groups.items():
        notes = {}
        for e in es:
            for d, _, _, note in e.heats:
                notes[d] = notes.get(d) or note
        skip = set(days[cid]) | calvings_at[cid] | abortions_at[cid]
        for d in sorted(notes):
            if d in skip:
                continue
            if (cid, d) in have["heats"]:
                plan.same["heats"] += 1
                hr = have.get("heat_rows", {}).get((cid, d))
                if hr and notes[d]:  # its empty notes filled, other notes listed
                    if not hr.get("notes"):
                        plan.heat_fill.append((hr["id"], notes[d]))
                    elif not _same_text(hr["notes"], notes[d]):
                        plan.diffs.append(Diff(cid, "heats", hr["id"], "notes", "Notes", hr["notes"], notes[d], d))
            else:
                plan.heats.append((cid, d, notes[d]))

    # problems of a calving: an illness that day
    for cid, es in groups.items():
        seen = set()
        for e in es:
            for day, text, sheet, cell in e.illness:
                if day is None:
                    plan.problems.append(msg("Sheet {sheet}, cell {cell}: {value} has no calving date; not saved.",
                                             sheet=sheet, cell=cell, value=text))
                    continue
                k = (cid, day, line_key(text))
                if k in have["illness"]:
                    plan.same["illness"] += 1
                elif k not in seen:
                    seen.add(k)
                    plan.illness.append((cid, day, text))

    # Calfs: the mother, and the birth date, only where the app has none
    for cid, es in groups.items():
        for e in es:
            for mother, dob, sheet, cell in e.mothers:
                m = label_cid.get(name_key(mother))
                if m is None or m == cid:
                    continue
                if sex(m) != "Female":
                    plan.problems.append(msg("Sheet {sheet}, cell {cell}: the mother {value} is not a female, so she "
                                             "is not linked.", sheet=sheet, cell=cell, value=mother))
                    continue
                row = app.get(cid, {})
                if cid < 0 or row.get("dam_id") is None:
                    if (cid, m) not in plan.dams:
                        plan.dams.append((cid, m))
                elif row["dam_id"] != m:
                    plan.differences.append((cid, "Mother (dam)", row["dam_id"], m))
                    if not any(d.key == f"cattle:{cid}:dam_id:" for d in plan.diffs):
                        plan.diffs.append(Diff(cid, "cattle", cid, "dam_id", "Mother (dam)", row["dam_id"], m))
                if dob:
                    if cid < 0 or row.get("dob") is None:
                        if not any(c == cid for c, _ in plan.dobs):
                            plan.dobs.append((cid, dob))
                    elif row["dob"] != dob:
                        plan.differences.append((cid, "Date of birth", row["dob"], dob))
                        if not any(d.key == f"cattle:{cid}:dob:" for d in plan.diffs):
                            plan.diffs.append(Diff(cid, "cattle", cid, "dob", "Date of birth", row["dob"], dob))

    # Sell: one sold mark in the notes (never status Sold); Dead: only a new animal
    for cid, es in groups.items():
        words = next((w for e in es for w, _, _ in e.sold), None)
        if words:
            has = cid > 0 and (sold_marks(app[cid].get("notes")) or app[cid].get("status") == "Sold")
            if not has:
                plan.notes.setdefault(cid, []).append(sold_note(words))
            plan.sold.append((cid, words, not has))
        dead = [d for e in es for d, _, _ in e.dead]
        if dead:
            day = next((d for d in dead if d), None)
            plan.dead.append((cid, day, "dead" if cid < 0 else "kept"))

    # in the app, not in this file: heats, services and calvings between the animal's first and last day in the file
    for cid, es in groups.items():
        ds = sorted({d for e in es for d in e.days})
        if cid < 0 or not ds:
            continue
        first, last = ds[0], ds[-1]
        inside = lambda d: first <= d <= last  # noqa: E731
        file_heats = {h[0] for e in es for h in e.heats}
        for (c, d), hr in sorted(have.get("heat_rows", {}).items(), key=lambda x: x[0][1]):
            if c == cid and inside(d) and d not in file_heats:
                plan.not_in_file.append(InApp(cid, "heats", hr["id"], d, "Heat", hr.get("notes") or ""))
        for r in have.get("service_rows", {}).get(cid, []):
            if r["id"] is not None and inside(r["date"]) and r["id"] not in matched.get(cid, set()):
                plan.not_in_file.append(InApp(cid, "breeding", r["id"], r["date"], "Service",
                                              r.get("bull_or_semen") or ""))
        for (c, d), rs in sorted(have.get("calving_rows", {}).items(), key=lambda x: x[0][1]):
            if c == cid and inside(d) and d not in days.get(cid, {}):
                plan.not_in_file += [InApp(cid, "calvings", r["id"], d, "Calving" if r.get("kind") == "Delivery"
                                           else "Abortion") for r in rs if r["id"] is not None]

    # new animals
    for cid in [c for c in groups if c < 0]:
        info, es = new_info.get(cid) or {}, groups[cid]
        calf = any(parse_label(e.label).mother is not None for e in es)
        dead = next((x for x in plan.dead if x[0] == cid), None)
        plan.new[cid] = {"tag_no": info.get("tag"), "name": info.get("name") or es[0].name, "sex": sex(cid),
                         "species": "Calf" if calf else ("Bull" if sex(cid) == "Male" else "Cow"),
                         "status": "Dead" if dead else "Active", "left_on": dead[1] if dead else None,
                         "notes": "\n".join(plan.notes.get(cid, [])) or None}
    return plan
