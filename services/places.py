"""The built-in list of Indian towns for "Know your nakshatra" (services/places_in.csv): name, state, latitude,
longitude, the Marathi name (Maharashtra only), old names. No outside service at run time.

The list: GeoNames cities15000 (towns of 15,000 people or more; CC BY 4.0, https://www.geonames.org/), India only,
one row per name in a state (the largest kept), Maharashtra's renamed towns under their new names with the old ones
in `also`. Every place here is in India's one time zone, Asia/Kolkata.
"""
import csv
import os
import re
from collections import namedtuple
from functools import lru_cache

Place = namedtuple("Place", "name state lat lon mr also")
ZONE = "Asia/Kolkata"
STATE_MR = {"Maharashtra": "महाराष्ट्र"}
SEVERAL = "several"  # find(): the name fits towns in more than one state


@lru_cache(maxsize=1)
def places():
    with open(os.path.join(os.path.dirname(__file__), "places_in.csv"), encoding="utf-8") as f:
        return tuple(Place(r["name"], r["state"], float(r["lat"]), float(r["lon"]), r["mr"],
                           tuple(a for a in r["also"].split(";") if a)) for r in csv.DictReader(f))


def label(p, lang="en"):
    """What the list shows and the box holds: "Sangli, Maharashtra", in Marathi "सांगली, महाराष्ट्र" (a town with no
    Marathi name stays in English)."""
    if lang == "mr" and p.mr:
        return f"{p.mr}, {STATE_MR.get(p.state, p.state)}"
    return f"{p.name}, {p.state}"


def labels(lang):
    return [label(p, lang) for p in places()]


def _loose(text):
    # only spaces and punctuation go: \W would also drop Devanagari vowel signs
    return re.sub(r"[\s,.;:'’\"()\[\]/\\_-]+", "", (text or "").casefold())


@lru_cache(maxsize=1)
def _index():
    """{loose text: [places]}: every label in both languages, and each name (also old and Marathi) without the state."""
    full, bare = {}, {}
    for p in places():
        states = {p.state, STATE_MR.get(p.state, p.state)}
        for n in {p.name, p.mr, *p.also} - {""}:
            bare.setdefault(_loose(n), []).append(p)
            for s in states:
                full.setdefault(_loose(f"{n} {s}"), []).append(p)
    return full, bare


def find(text):
    """The place typed or chosen: a Place, SEVERAL (a bare name of towns in more than one state) or None."""
    key = _loose(text)
    if not key:
        return None
    full, bare = _index()
    found = full.get(key) or bare.get(key) or []
    found = list(dict.fromkeys(found))
    if len(found) == 1:
        return found[0]
    return SEVERAL if found else None
