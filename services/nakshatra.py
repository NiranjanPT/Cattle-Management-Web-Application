"""The 27 nakshatras: the one list of their names, an animal's birth nakshatra, and the nakshatra wheel.

Every animal in the cattle register can carry its birth nakshatra (cattle.nakshatra), stored as a fixed English
key such as "purva_phalguni" and shown in Marathi or English. panchang.py takes its names from this list too.

The birth nakshatra is where the moon stands (sidereal, Lahiri, panchang.positions) at the birth minute in India
time, when the birth time is known (cattle.birth_time, text as written; read_time). Without one it is the moon at
sunrise at the farm, as the Hindu calendar pages read the day, and it is marked approximate. Until step 3C the app
used 6:00 AM IST; old_six_am() finds such values, which are never changed silently.
"""
import math
import re
from collections import namedtuple
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache

Nakshatra = namedtuple("Nakshatra", "key en mr")

# standard order, Ashwini first
NAKSHATRAS = [Nakshatra(re.sub(r"\W+", "_", en.lower()), en, mr) for en, mr in [
    ("Ashwini", "अश्विनी"), ("Bharani", "भरणी"), ("Krittika", "कृत्तिका"), ("Rohini", "रोहिणी"),
    ("Mrigashira", "मृगशिरा"), ("Ardra", "आर्द्रा"), ("Punarvasu", "पुनर्वसु"), ("Pushya", "पुष्य"),
    ("Ashlesha", "आश्लेषा"), ("Magha", "मघा"), ("Purva Phalguni", "पूर्वा फाल्गुनी"),
    ("Uttara Phalguni", "उत्तरा फाल्गुनी"), ("Hasta", "हस्त"), ("Chitra", "चित्रा"), ("Swati", "स्वाती"),
    ("Vishakha", "विशाखा"), ("Anuradha", "अनुराधा"), ("Jyeshtha", "ज्येष्ठा"), ("Mula", "मूळ"),
    ("Purva Ashadha", "पूर्वाषाढा"), ("Uttara Ashadha", "उत्तराषाढा"), ("Shravana", "श्रवण"),
    ("Dhanishta", "धनिष्ठा"), ("Shatabhisha", "शततारका"), ("Purva Bhadrapada", "पूर्वा भाद्रपदा"),
    ("Uttara Bhadrapada", "उत्तरा भाद्रपदा"), ("Revati", "रेवती"),
]]
KEYS = [n.key for n in NAKSHATRAS]
_BY_KEY = {n.key: n for n in NAKSHATRAS}
NONE = "none"  # the cattle register's filter for animals without a nakshatra
SPAN = 360 / 27  # degrees of one nakshatra


def by_key(key):
    return _BY_KEY.get(key)


def name(key, lang="en"):
    """The name of a nakshatra key in a language ('' for none or an unknown key)."""
    n = _BY_KEY.get(key)
    return (n.mr if lang == "mr" else n.en) if n else ""


def _loose(text):
    return re.sub(r"[\s_\-.]+", "", str(text).strip().lower())


_LOOKUP = {_loose(v): n.key for n in NAKSHATRAS for v in (n.key, n.en, n.mr)}


def lookup(text):
    """The key for a key, an English name or a Marathi name (case and spaces don't matter); None if no match."""
    return _LOOKUP.get(_loose(text)) if text else None


@lru_cache(maxsize=4096)
def from_birth_date(d):
    """The birth nakshatra (key) of an animal born on date d with no birth time: the moon's nakshatra at sunrise at
    the farm (as the calendar pages read the day). birth() gives more: a birth time, the possible ones, changes."""
    return birth(_day(d)).key


def old_six_am(d):
    """The rule the app used until step 3C: the moon at 6:00 AM IST. Only to find rows calculated that way, which are
    never changed silently (the admin's difference list)."""
    import panchang  # here, not at the top: panchang takes its names from this module
    d = _day(d)
    return _key_at(datetime(d.year, d.month, d.day, 6, tzinfo=panchang.IST))


def _day(d):
    return d if isinstance(d, date) and not isinstance(d, datetime) else date.fromisoformat(str(d)[:10])


def _key_at(when):
    import panchang
    return KEYS[int(panchang.positions(when)[1] // SPAN) % 27]


# ---------------------------------------------------------------- the birth time, as written (cattle.birth_time)

BirthTime = namedtuple("BirthTime", "start end next_day")   # times of day; end None for one time; next_day: the
                                                             # range ends after midnight ("11pm to 1am")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_ONE = re.compile(r"^(\d{1,2})(?:\s*[:.]\s*(\d{2}))?\s*(a\.?\s*m\.?|p\.?\s*m\.?)?$", re.I)
_TO = re.compile(r"\s*(?:\bto\b|-|–|—)\s*|\s+ते\s+", re.I)  # ते: Marathi "to"


def _part(text):
    """(hour 0-23 or 1-12, minute, 'am' / 'pm' / '24' / None) of one time, or None if it isn't one."""
    m = _ONE.match(text.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    half = m.group(3) and ("am" if m.group(3).lower().startswith("a") else "pm")
    if mi > 59:
        return None
    if half:
        return (h, mi, half) if 1 <= h <= 12 else None
    if h == 0 or 13 <= h <= 23:
        return h, mi, "24"
    return (h, mi, None) if 1 <= h <= 12 else None


def _clock(h, mi, half):
    from datetime import time
    if half == "24":
        return time(h, mi)
    return time(h % 12 + (12 if half == "pm" else 0), mi)


def read_time(text):
    """(BirthTime, None) for a birth time as the client or the form writes it: 2:30am, 2.30 PM, 07: 24 PM, 14:30,
    Marathi digits, or a range 1 To 4am, 10 to 1pm (= 10 AM to 1 PM), 11pm to 1am (ends the next day).
    (None, None) for blank; (None, "ampm") for 2:30 (morning or afternoon?); (None, "unreadable") otherwise.
    12:00 AM is the start of the date, 12:00 PM noon."""
    t = re.sub(r"\s+", " ", str(text or "").translate(_DIGITS)).strip().strip(".,;")
    if not t:
        return None, None
    pieces = _TO.split(t)
    if len(pieces) == 1:
        p = _part(t)
        if p is None:
            return None, "unreadable"
        return (None, "ampm") if p[2] is None else (BirthTime(_clock(*p), None, False), None)
    if len(pieces) != 2:
        return None, "unreadable"
    a, b = _part(pieces[0]), _part(pieces[1])
    if a is None or b is None:
        return None, "unreadable"
    if b[2] is None:
        return None, "ampm"
    end = _clock(*b)
    if a[2] is None:  # the start takes the end's AM / PM, or the other half if it would be later than the end
        start = _clock(a[0], a[1], b[2] if b[2] != "24" else ("pm" if end.hour >= 12 else "am"))
        if start > end:
            start = _clock(a[0], a[1], "am" if start.hour >= 12 else "pm")
    else:
        start = _clock(*a)
    return BirthTime(start, end, end < start), None


# ---------------------------------------------------------------- the birth nakshatra

@dataclass(frozen=True)
class Birth:
    key: str                 # the nakshatra saved when none is given: at the time, the range's start, or sunrise
    keys: tuple              # every one possible: 1 with a time, those in a range, those of the whole day (1-3)
    exact: bool              # one readable time
    approximate: bool        # no readable time: sunrise at the farm
    start: datetime          # the moment, the range, or the whole day (IST)
    end: datetime
    changes: tuple           # ((IST time, key it changes to), ...) within start..end, or near the one time
    near: object             # a change 15 minutes or less from the time or the range's ends, else None
    sunrise_key: object      # born between midnight and sunrise, and the sunrise nakshatra is another one
    sunrise: datetime
    time: object             # BirthTime or None
    problem: object          # read_time's problem with the text, or None


NEAR = timedelta(minutes=15)


def _changes(start, end, tz=None):
    """((time, key), ...) when the moon enters another nakshatra between start and end (it only moves forward);
    the times in tz (India time when none is given)."""
    import panchang
    first, out = _key_at(start), []
    k = KEYS.index(first)
    last = KEYS.index(_key_at(end))
    while k != last:
        k = (k + 1) % 27
        when = panchang._crossing(lambda t: panchang.positions(t)[1], k * SPAN, start, end)  # to 20 seconds
        when = (when + timedelta(seconds=30)).replace(second=0, microsecond=0)  # to the nearest minute
        out.append((when.astimezone(tz or panchang.IST), KEYS[k]))
    return tuple(out)


@lru_cache(maxsize=8192)
def birth(dob, time_text=None):
    """The birth nakshatra of an animal born on dob (a date or YYYY-MM-DD) at time_text (cattle.birth_time, as
    written). With a time: the moon at that minute in India time, also between midnight and sunrise. Without one, or
    with text that can't be read: the moon at sunrise at the farm (panchang.LAT / LON), marked approximate."""
    import panchang
    d = _day(dob)
    rise = panchang.sunrise(d)
    bt, problem = read_time(time_text)
    day0 = datetime(d.year, d.month, d.day, tzinfo=panchang.IST)
    if bt is None:
        start, end = day0, day0 + timedelta(days=1)
        changes = _changes(start, end)
        return Birth(_key_at(rise), tuple(dict.fromkeys([_key_at(start)] + [k for _, k in changes])), False, True,
                     start, end, changes, None, None, rise, None, problem)
    start = day0 + timedelta(hours=bt.start.hour, minutes=bt.start.minute)
    if bt.end is None:
        end = start
        changes = _changes(start - NEAR, start + NEAR)
        near = changes[0][0] if changes else None
        key = _key_at(start)
        keys = (key,)
    else:
        end = day0 + timedelta(days=1 if bt.next_day else 0, hours=bt.end.hour, minutes=bt.end.minute)
        inside = _changes(start, end)
        around = _changes(start - NEAR, start + NEAR) + _changes(end - NEAR, end + NEAR)
        near = around[0][0] if around else None
        changes = inside
        key = _key_at(start)
        keys = tuple(dict.fromkeys([key] + [k for _, k in inside]))
    rise_key = _key_at(rise)
    sunrise_key = rise_key if start < rise and rise_key != key else None
    return Birth(key, keys, bt.end is None, False, start, end, changes, near, sunrise_key, rise, bt, None)


# ---------------------------------------------------------------- a person's birth nakshatra (Know your nakshatra)

@dataclass(frozen=True)
class Person:
    key: str                 # the birth nakshatra: at the minute, or at sunrise there when the time isn't known
    approximate: bool        # no time: the moon at sunrise at the place
    moment: datetime         # the birth minute, or that day's sunrise (in the place's zone)
    changes: tuple           # ((time, key it changes to), ...) that day (no time), or within 15 minutes (a time)
    near: object             # with a time: a change 15 minutes or less from it, else None
    keys: tuple              # no time: every nakshatra of that day, in order; with a time: the one


def person(day, at, lat, lon, tz):
    """A person's birth nakshatra, by the same calculation as the cattle's (birth()): the moon (Lahiri) at the
    birth minute `at` (a time of day, or None) on `day` in the zone tz (zoneinfo: the offset as it was on that date).
    Without a time: the moon at sunrise at the place (lat, lon), marked approximate, with the nakshatras of the
    whole day and the times they change. None when the time isn't known and the sun doesn't rise there that day."""
    import panchang
    if at is not None:
        moment = datetime(day.year, day.month, day.day, at.hour, at.minute, tzinfo=tz)
        key = _key_at(moment)
        changes = _changes(moment - NEAR, moment + NEAR, tz)
        return Person(key, False, moment, changes, changes[0][0] if changes else None, (key,))
    rise = panchang.sunrise_at(day, lat, lon, tz)
    if rise is None:
        return None
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    changes = _changes(start, end, tz)
    keys = tuple(dict.fromkeys([_key_at(start)] + [k for _, k in changes]))
    return Person(_key_at(rise), True, rise, changes, None, keys)


def counts_text(female, male, tr, buffalo=0):
    """"5 cows · 2 buffaloes · 1 bull" in the visitor's language (tr translates); "No animals" when all are 0.
    female and male leave out buffaloes, which are counted on their own."""
    parts = []
    if female:
        parts.append(tr("{n} cow", n=female) if female == 1 else tr("{n} cows", n=female))
    if buffalo:
        parts.append(tr("{n} buffalo", n=buffalo) if buffalo == 1 else tr("{n} buffaloes", n=buffalo))
    if male:
        parts.append(tr("{n} bull", n=male) if male == 1 else tr("{n} bulls", n=male))
    return " · ".join(parts) or tr("No animals")


# ---------------------------------------------------------------- the wheel
# An SVG 720 x 720: 27 segments between radius 130 (the centre disc with the logo) and 350, Ashwini centred at
# the top, going clockwise. Each name is written along its segment's radius; on the left half it is turned round
# so it never reads upside-down. A badge near the rim holds the number of animals.
SIZE, C = 720, 360
R_OUT, R_IN, R_LABEL, R_BADGE = 350, 130, 228, 322


def _point(angle, r):
    a = math.radians(angle)
    return round(C + r * math.sin(a), 2), round(C - r * math.cos(a), 2)


def _segments(r_out, r_in, r_label, r_badge):
    out = []
    for i in range(27):
        start, mid, end = (i - 0.5) * SPAN, i * SPAN, (i + 0.5) * SPAN
        (x1, y1), (x2, y2) = _point(start, r_out), _point(end, r_out)
        (x3, y3), (x4, y4) = _point(end, r_in), _point(start, r_in)
        path = (f"M{x1} {y1} A{r_out} {r_out} 0 0 1 {x2} {y2} L{x3} {y3} "
                f"A{r_in} {r_in} 0 0 0 {x4} {y4} Z")
        lx, ly = _point(mid, r_label)
        bx, by = _point(mid, r_badge)
        turn = mid - 90 if (mid % 360) < 180 else mid + 90  # right half reads outwards, left half inwards
        out.append({"path": path, "lx": lx, "ly": ly, "rotate": round(turn % 360, 2), "bx": bx, "by": by})
    return out


@lru_cache(maxsize=1)
def geometry():
    """For each segment: its path, where its label goes and how it is turned, and where its badge goes."""
    return _segments(R_OUT, R_IN, R_LABEL, R_BADGE)


# The home page's turning ring around the logo (templates/_nakshatra_ring.html): the same 720 x 720 drawing, but a
# thinner ring, so the logo in the middle is bigger. A name of two words is written in two lines.
RING_OUT, RING_IN, RING_LABEL = 350, 200, 278


@lru_cache(maxsize=1)
def _ring_geometry():
    return _segments(RING_OUT, RING_IN, RING_LABEL, RING_LABEL)


def ring(lang, link):
    """The 27 segments of the home page's ring, in order: shape, name in the page language (in one or two lines) and
    the address link(key) a segment opens.

    The ring turns, so a label can't be turned once for its half of the circle as on the wheel. Every label is written
    reading outwards (rotate = angle - 90) and its CSS animation turns it over by 180 degrees around its own centre
    (lx, ly) while it passes the top and the bottom (static/style.css, ring-upright). angle (0 at the top, clockwise)
    gives its delay, so it keeps in step with the ring; flip: on the left half, where it stands turned over when the
    ring is still."""
    out = []
    for i, (n, g) in enumerate(zip(NAKSHATRAS, _ring_geometry())):
        name, angle = (n.mr if lang == "mr" else n.en), round(i * SPAN, 2)
        out.append({"path": g["path"], "lx": g["lx"], "ly": g["ly"], "rotate": round((angle - 90) % 360, 2),
                    "angle": angle, "flip": angle > 180, "key": n.key, "name": name, "lines": name.split(" ", 1),
                    "href": link(n.key)})
    return out


def counts_by_key(rows):
    """{key: {"Female": n, "Male": n, "Buffalo": n}} from rows of (nakshatra, sex, n); sex is 'Buffalo' for every
    buffalo (app._NAKSHATRA_COUNTS_SQL), so Female and Male are the other animals. A key only when there are some."""
    out = {}
    for r in rows:
        out.setdefault(r["nakshatra"], {}).setdefault(r["sex"], 0)
        out[r["nakshatra"]][r["sex"]] += r["n"]
    return out


def wheel(counts, link, lang, tr, selected=None):
    """The 27 segments for templates/_nakshatra_wheel.html, in order.

    counts: {key: {"Female": n, "Male": n, "Buffalo": n}} (active animals); link(key) gives the address a segment
    opens.
    """
    segments = []
    for i, (n, g) in enumerate(zip(NAKSHATRAS, geometry())):
        c = counts.get(n.key, {})
        female, male, buffalo = c.get("Female", 0), c.get("Male", 0), c.get("Buffalo", 0)
        label = n.mr if lang == "mr" else n.en
        text = counts_text(female, male, tr, buffalo)
        segments.append({**g, "no": i + 1, "key": n.key, "name": label, "female": female, "male": male,
                         "buffalo": buffalo, "total": female + male + buffalo, "text": text, "aria": f"{label}: {text}", "href": link(n.key),
                         "on": n.key == selected})
    return segments
