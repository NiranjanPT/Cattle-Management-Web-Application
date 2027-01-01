"""Know your nakshatra (the website's /nakshatra): a visitor's birth nakshatra from birth date, time and place, by
the same calculation as the cattle; the farm's cattle of it; all 27 to choose from; nothing saved."""
import html as htmllib
import logging
import re
from datetime import date, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import Browser, beside
from services import nakshatra as nak
from services import places

SANGLI = "Sangli, Maharashtra"
KOLKATA = ZoneInfo("Asia/Kolkata")


def text(r):
    return htmllib.unescape(r.get_data(as_text=True))


@pytest.fixture(scope="module")
def cattle(fresh_db):
    a = fresh_db
    with a.app.app_context():
        for tag, name, sex, key, status in [("K-M1", "Gauri", "Female", "mula", "Active"),
                                            ("K-M2", "Nandi", "Male", "mula", "Active"),
                                            ("K-M3", "Soldiya", "Female", "mula", "Sold"),
                                            ("K-R1", "Radha", "Female", "rohini", "Active")]:
            a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, status, nakshatra, purchase_price, notes)"
                 " VALUES (%s,%s,%s,'Gir',%s,%s,%s,98765,'SECRET-NOTE')",
                 (tag, name, "Bull" if sex == "Male" else "Cow", sex, status, key))
    yield
    with a.app.app_context():
        a.ex("DELETE FROM cattle WHERE tag_no LIKE 'K-%%'")


def visitor(fresh_db, lang="en"):
    v = Browser(fresh_db.app.test_client())
    if lang == "mr":
        v.get("/lang/mr")
    v.get("/nakshatra")  # sets the CSRF token
    return v


def ask(v, **fields):
    data = {"birth_date": "", "birth_time": "", "place": "", "lat": "", "lon": "", "tz": "", **fields}
    return v.post("/nakshatra", data)


def result(page):
    m = re.search(r'<h2 id="result-title">(.*?)</h2>', page)
    return m[1] if m else None


# ------------------------------------------------------------------ the calculation

def test_known_dates_by_the_cattle_calculation():
    day = date(2022, 6, 15)  # the cattle tests' BORN: Mula at sunrise, Purva Ashadha from 3:34 PM (IST)
    sangli = places.find(SANGLI)
    for at, key in [(time(10), "mula"), (time(15, 30), "mula"), (time(15, 40), "purva_ashadha"), (time(16), "purva_ashadha")]:
        assert nak.person(day, at, sangli.lat, sangli.lon, KOLKATA).key == key, at
    near = nak.person(day, time(15, 30), sangli.lat, sangli.lon, KOLKATA)
    assert near.near == near.changes[0][0] and near.near.strftime("%H:%M") == "15:34"
    assert nak.person(day, time(10), sangli.lat, sangli.lon, KOLKATA).near is None
    # the same calculation as the cattle's, across years and times of day
    for d, at in [(date(1950, 1, 26), time(0, 5)), (date(1975, 8, 15), time(23, 50)), (date(1999, 12, 31), time(12)),
                  (date(2010, 3, 3), time(6, 30)), (date(2024, 11, 1), time(18, 45))]:
        assert nak.person(d, at, sangli.lat, sangli.lon, KOLKATA).key == nak.birth(d, at.strftime("%H:%M")).key
    # the zone as it was on that date: India was on war time (+6:30) in 1943, so 10:00 then is 9:00 of +5:30
    war = nak.person(date(1943, 6, 1), time(10), sangli.lat, sangli.lon, KOLKATA)
    assert war.moment.utcoffset() == timedelta(hours=6, minutes=30)
    assert war.key == nak._key_at(war.moment) == nak.birth("1943-06-01", "9:00 am").key


def test_no_time_is_sunrise_there_with_the_day_s_changes():
    sangli = places.find(SANGLI)
    p = nak.person(date(2022, 6, 15), None, sangli.lat, sangli.lon, KOLKATA)
    assert p.approximate and p.key == "mula" and p.keys == ("mula", "purva_ashadha")
    assert [(t.strftime("%H:%M"), k) for t, k in p.changes] == [("15:34", "purva_ashadha")]
    assert p.moment.strftime("%H:%M") in ("05:58", "05:59")  # sunrise at Sangli
    far_east = nak.person(date(2022, 6, 15), None, 27.48, 95.0, KOLKATA)  # Assam: the sun rises an hour earlier
    assert far_east.moment < p.moment - timedelta(minutes=60)
    assert nak.person(date(2022, 12, 21), None, 78.2, 15.6, ZoneInfo("Europe/Oslo")) is None  # polar night


def test_abroad():
    day = date(2022, 6, 15)
    ny = nak.person(day, time(2), 40.71, -74.01, ZoneInfo("America/New_York"))  # 02:00 EDT = 11:30 IST: Mula
    assert ny.key == "mula" and ny.moment.utcoffset() == timedelta(hours=-4)
    assert nak.person(day, time(2), 40.71, -74.01, timezone(timedelta(hours=-4))).key == "mula"
    london = nak.person(date(2023, 1, 10), time(8), 51.51, -0.13, ZoneInfo("Europe/London"))  # winter: UTC+0
    assert london.moment.utcoffset() == timedelta(0) and london.key == nak._key_at(london.moment)


def test_place_list():
    rows = places.places()
    assert len(rows) > 3000
    assert all(6 <= p.lat <= 37.5 and 68 <= p.lon <= 98 for p in rows)  # inside India
    for lang in ("en", "mr"):
        labels = places.labels(lang)
        assert len(labels) == len(set(labels)), lang
    assert all(re.search("[\u0900-\u097f]", p.mr) for p in rows if p.mr)
    assert sum(1 for p in rows if p.state == "Maharashtra" and p.mr) > 300
    assert places.find("Sangli").name == "Sangli" and places.find("सांगली, महाराष्ट्र").name == "Sangli"
    assert places.find("Aurangabad") == places.SEVERAL  # in Bihar and in Maharashtra
    assert places.find("Aurangabad, Maharashtra").name == "Chhatrapati Sambhajinagar"
    assert places.find("Osmanabad").name == "Dharashiv" and places.find("Nowhere-pur") is None


# ------------------------------------------------------------------ the page

def test_result_with_cattle(fresh_db, cattle):
    v = visitor(fresh_db)
    page = text(ask(v, birth_date="2022-06-15", birth_time="10:00", place=SANGLI))
    assert result(page) == "Your nakshatra: Mula" and "Nakshatra 19 of 27" in page
    assert "The moon at 10:00 AM at Sangli, Maharashtra." in page and "Approximate" not in page
    section = page[page.index('id="result"'):page.index("<form")]
    assert "Gauri" in section and "Nandi" in section and "1 cow · 1 bull" in section
    assert "Soldiya" not in section and "98765" not in page and "SECRET-NOTE" not in page  # Active only, no private data


def test_birth_near_a_change(fresh_db, cattle):
    v = visitor(fresh_db)
    page = text(ask(v, birth_date="15/06/2022", birth_time="15:30", place=SANGLI))
    assert result(page) == "Your nakshatra: Mula"
    assert "The moon entered Purva Ashadha at 3:34 PM, close to this time." in page
    assert result(text(ask(v, birth_date="2022-06-15", birth_time="15:40", place=SANGLI))) == "Your nakshatra: Purva Ashadha"


def test_no_time_no_cattle(fresh_db, cattle):
    v = visitor(fresh_db)
    page = text(ask(v, birth_date="2022-06-15", no_time="1", place=SANGLI))
    assert result(page) == "Your nakshatra: Mula"
    assert re.search(r"<b>Approximate\.</b> The birth time isn't known, so this is the moon at sunrise \(5:5\d AM\) "
                     r"at Sangli, Maharashtra\.", page)
    assert "That day the moon changed nakshatra: Mula until 3:34 PM, then Purva Ashadha." in page
    page = text(ask(v, birth_date="2022-06-17", birth_time="12:00", place=SANGLI))  # Shravana: none at the farm
    assert result(page) == "Your nakshatra: Shravana"
    section = page[page.index('id="result"'):page.index("<form")]
    assert "No animals in this nakshatra yet." in section and 'href="/products"' in section


def test_abroad_by_hand(fresh_db):
    v = visitor(fresh_db)
    for tz in ("America/New_York", "-04:00", "UTC-4"):
        page = text(ask(v, birth_date="2022-06-15", birth_time="02:00", lat="40.71", lon="-74.01", tz=tz))
        assert result(page) == "Your nakshatra: Mula", tz
        assert "The moon at 2:00 AM at 40.71, -74.01." in page
    assert "<details class=\"full nak-by-hand\" open>" in page  # what was typed by hand stays open


def test_messages_at_the_field(fresh_db):
    v = visitor(fresh_db)
    tomorrow = (fresh_db.farm_today() + timedelta(days=2)).isoformat()
    cases = [
        ({"birth_date": "", "birth_time": "10:00", "place": SANGLI}, "birth_date", "Give the birth date."),
        ({"birth_date": "31/02/2020", "birth_time": "10:00", "place": SANGLI}, "birth_date", "Write the date as DD/MM/YYYY"),
        ({"birth_date": "1899-12-31", "birth_time": "10:00", "place": SANGLI}, "birth_date", "from 1 January 1900"),
        ({"birth_date": tomorrow, "birth_time": "10:00", "place": SANGLI}, "birth_date", "can't be in the future"),
        ({"birth_date": "2022-06-15", "place": SANGLI}, "birth_time", "or tick “I don't know the time”"),
        ({"birth_date": "2022-06-15", "birth_time": "10 to 11 am", "place": SANGLI}, "birth_time", "Give one time, not a range."),
        ({"birth_date": "2022-06-15", "birth_time": "25:99", "place": SANGLI}, "birth_time", "Write the time as"),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "place": ""}, "place", "Give the birth place."),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "place": "Aurangabad"}, "place", "more than one state"),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "lat": "95", "lon": "74", "tz": "+05:30"}, "lat", "from -90 to 90"),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "lat": "16", "lon": "abc", "tz": "+05:30"}, "lon", "from -180 to 180"),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "lat": "16", "lon": "74", "tz": "Mars/Base"}, "tz", "Unknown time zone"),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "lat": "16", "lon": "", "tz": ""}, "lon", "Give the longitude."),
        ({"birth_date": "2022-06-15", "birth_time": "10:00", "lat": "16", "lon": "", "tz": ""}, "tz", "Give the time zone."),
        ({"birth_date": "2022-12-21", "no_time": "1", "lat": "78.2", "lon": "15.6", "tz": "Europe/Oslo"}, "birth_time",
         "The sun doesn't rise there on that day."),
    ]
    for fields, name, message in cases:
        page = text(ask(v, **fields))
        assert message in beside(page, name), (fields, name, beside(page, name))
        assert result(page) is None, fields


def test_village_not_in_the_list(fresh_db):
    v = visitor(fresh_db)
    hint = "Village not in the list? Choose the nearest town."
    india = "Within India this doesn't change the nakshatra."
    page = text(v.get("/nakshatra"))
    assert hint in page and india not in page  # under the place box
    page = text(ask(v, birth_date="2022-06-15", birth_time="10:00", place="Chhotagaon"))
    assert beside(page, "place") == f"This place is not in our list. {hint} {india}"  # with a time: it doesn't matter
    page = text(ask(v, birth_date="2022-06-15", no_time="1", place="Chhotagaon"))
    assert beside(page, "place") == f"This place is not in our list. {hint}"  # without: sunrise is the town's
    m = visitor(fresh_db, "mr")
    page = text(ask(m, birth_date="2022-06-15", birth_time="10:00", place="छोटागाव"))
    assert "हे ठिकाण आमच्या यादीत नाही. गाव यादीत नाही? जवळचे शहर निवडा. भारतात यामुळे नक्षत्र बदलत नाही." in beside(page, "place")


def test_nothing_is_saved(fresh_db, cattle, caplog):
    """Birth details are never saved or logged, and never in the address: nothing in the database, the session, the
    logs, the browser's cache or the URL."""
    a = fresh_db

    def counts():
        with a.app.app_context():
            tables = [r["table_name"] for r in a.q("SELECT table_name FROM information_schema.tables"
                                                   " WHERE table_schema='public' AND table_type='BASE TABLE'")]
            return {t: a.q(f'SELECT COUNT(*) AS n FROM "{t}"', one=True)["n"] for t in tables}

    v = visitor(a)
    before = counts()
    caplog.set_level(logging.DEBUG)
    r = ask(v, birth_date="1987-03-14", birth_time="04:17", lat="12.3456", lon="76.5432", tz="+05:30")
    page = text(r)
    assert result(page) and r.status_code == 200
    assert counts() == before
    with v.client.session_transaction() as s:
        assert set(s.keys()) <= {"csrf", "_permanent"}, dict(s)
    for secret in ("1987", "04:17", "12.3456", "76.5432"):
        assert all(secret not in rec.getMessage() for rec in caplog.records), secret
    assert r.headers["Cache-Control"] == "no-store"
    assert '<form method="post" action="/nakshatra"' in page and "We don't save your birth details." in page
    # the result is not in an address: a GET with the details shows the empty form
    page = text(v.get("/nakshatra?birth_date=1987-03-14&birth_time=04:17&place=Sangli"))
    assert result(page) is None and 'value="1987-03-14"' not in page and 'value="04:17"' not in page


def test_or_choose_a_nakshatra(fresh_db, cattle):
    page = text(visitor(fresh_db).get("/nakshatra"))
    links = re.findall(r'<li><a href="/nakshatra/([a-z_]+)"( class="has")?>\s*<span class="no" aria-hidden="true">(\d+)</span>'
                       r'<b>([^<]+)</b><span class="c">([^<]+)</span>', page)
    assert [k for k, *_ in links] == nak.KEYS and [int(n) for _, _, n, _, _ in links] == list(range(1, 28))
    by_key = {k: (bool(has), name, c) for k, has, _, name, c in links}
    assert by_key["mula"] == (True, "Mula", "1 cow · 1 bull") and by_key["rohini"] == (True, "Rohini", "1 cow")
    assert by_key["revati"] == (False, "Revati", "No animals")
    assert 'class="nak-svg"' not in page  # the old big wheel is gone from this page
    assert "Places:" in page and "geonames.org" in page


def test_marathi(fresh_db, cattle):
    m = visitor(fresh_db, "mr")
    page = text(m.get("/nakshatra"))
    for shown in ("तुमचे नक्षत्र जाणून घ्या", "जन्मतारीख", "मला वेळ माहीत नाही", "जन्मठिकाण", "ठिकाण यादीत नाही",
                  "आम्ही तुमचे जन्मतपशील जतन करत नाही.", "किंवा नक्षत्र निवडा", '<option value="सांगली, महाराष्ट्र">'):
        assert shown in page, shown
    page = text(ask(m, birth_date="2022-06-15", no_time="1", place="सांगली, महाराष्ट्र"))
    assert result(page) == "तुमचे नक्षत्र: मूळ"
    assert "त्या दिवशी चंद्राचे नक्षत्र बदलले: मूळ दुपारी 3:34 पर्यंत, नंतर पूर्वाषाढा." in page
    assert "सांगली, महाराष्ट्र येथे सूर्योदयाच्या वेळचे" in page
