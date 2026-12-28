"""The 27 nakshatras: the one list of their names, an animal's birth nakshatra, and the nakshatra wheel.

Every animal in the cattle register can carry its birth nakshatra (cattle.nakshatra), stored as a fixed English
key such as "purva_phalguni" and shown in Marathi or English. panchang.py takes its names from this list too.

The birth nakshatra is where the moon stands (sidereal, Lahiri) at 6:00 AM IST on the birth date. The Hindu
calendar pages read each day at sunrise at the farm instead, so on a day the nakshatra changes between 6:00 AM
and sunrise the two can differ.
"""
import math
import re
from collections import namedtuple
from datetime import date, datetime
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
BIRTH_HOUR = 6  # 6:00 AM IST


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
    """The birth nakshatra (key) of an animal born on date d: the moon's nakshatra at 6:00 AM IST."""
    import panchang  # here, not at the top: panchang takes its names from this module
    if not isinstance(d, date):
        d = date.fromisoformat(str(d))
    _, moon, _ = panchang.positions(datetime(d.year, d.month, d.day, BIRTH_HOUR, tzinfo=panchang.IST))
    return KEYS[int(moon // (360 / 27)) % 27]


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
SPAN = 360 / 27


def _point(angle, r):
    a = math.radians(angle)
    return round(C + r * math.sin(a), 2), round(C - r * math.cos(a), 2)


@lru_cache(maxsize=1)
def geometry():
    """For each segment: its path, where its label goes and how it is turned, and where its badge goes."""
    out = []
    for i in range(27):
        start, mid, end = (i - 0.5) * SPAN, i * SPAN, (i + 0.5) * SPAN
        (x1, y1), (x2, y2) = _point(start, R_OUT), _point(end, R_OUT)
        (x3, y3), (x4, y4) = _point(end, R_IN), _point(start, R_IN)
        path = (f"M{x1} {y1} A{R_OUT} {R_OUT} 0 0 1 {x2} {y2} L{x3} {y3} "
                f"A{R_IN} {R_IN} 0 0 0 {x4} {y4} Z")
        lx, ly = _point(mid, R_LABEL)
        bx, by = _point(mid, R_BADGE)
        turn = mid - 90 if (mid % 360) < 180 else mid + 90  # right half reads outwards, left half inwards
        out.append({"path": path, "lx": lx, "ly": ly, "rotate": round(turn % 360, 2), "bx": bx, "by": by})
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
