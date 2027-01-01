"""Step 3C: the birth nakshatra from the birth time (services/nakshatra.birth), the cattle form, the imports and the
admin's difference list. Published times and Sangli sunrise from CLIENT_IMPORT_PLAN.md; made-up animals only."""
import csv
import html
import io
import re
from datetime import date, datetime, time, timedelta

import pytest
from werkzeug.security import generate_password_hash

import panchang
from conftest import farm_today, login
from services import client_io as ci
from services import nakshatra as nak

IST = panchang.IST


def minutes_apart(a, b):
    return abs((a - b).total_seconds()) / 60


def change_to(d, key):
    """When the moon enters nakshatra `key` on date d (from the whole day's changes)."""
    return next(when for when, k in nak.birth(d).changes if k == key)


# ---------------------------------------------------------------- the calculation

@pytest.mark.parametrize("when, key", [
    (datetime(2026, 3, 18, 6, 9), "purva_bhadrapada"), (datetime(2026, 5, 12, 1, 28), "purva_bhadrapada"),
    (datetime(2026, 7, 5, 15, 12), "purva_bhadrapada"), (datetime(2026, 8, 29, 3, 13), "purva_bhadrapada"),
    (datetime(2026, 12, 16, 14, 2), "purva_bhadrapada"),
    (datetime(2026, 2, 19, 20, 52), "uttara_bhadrapada"), (datetime(2026, 10, 23, 21, 2), "uttara_bhadrapada"),
    (datetime(2026, 12, 17, 15, 30), "uttara_bhadrapada")])
def test_published_change_times_within_3_minutes(when, key):
    """Into Purva Bhadrapada, and out of it (into Uttara Bhadrapada), as a published panchang gives them (IST)."""
    assert minutes_apart(change_to(when.date(), key), when.replace(tzinfo=IST)) <= 3


def test_sangli_sunrise_within_2_minutes():
    assert minutes_apart(panchang.sunrise(date(2027, 1, 1)), datetime(2027, 1, 1, 6, 59, tzinfo=IST)) <= 2
    times = [panchang.sunrise(date(2027, 1, 1) + timedelta(days=i)).time() for i in range(365)]
    early, late = min(times), max(times)
    assert minutes_apart(datetime.combine(date(2027, 1, 1), early), datetime(2027, 1, 1, 5, 56)) <= 2
    assert minutes_apart(datetime.combine(date(2027, 1, 1), late), datetime(2027, 1, 1, 7, 3)) <= 2


def test_a_day_without_a_time_is_read_at_sunrise():
    b = nak.birth(date(2027, 1, 1))
    assert (b.key, b.keys, b.approximate, b.exact) == ("chitra", ("chitra", "swati"), True, False)
    assert minutes_apart(change_to(date(2027, 1, 1), "swati"), datetime(2027, 1, 1, 17, 29, tzinfo=IST)) <= 2
    assert nak.birth(date(2027, 1, 2)).key == "swati"
    assert minutes_apart(change_to(date(2027, 1, 2), "vishakha"), datetime(2027, 1, 2, 19, 19, tzinfo=IST)) <= 2
    assert nak.from_birth_date(date(2026, 3, 17)) == "shatabhisha"  # sunrise; the old 6:00 AM rule gave Dhanishta
    assert nak.old_six_am(date(2026, 3, 17)) == "dhanishta"
    assert nak.birth(date(2026, 1, 13)).keys == ("vishakha",)  # only one that whole day
    assert len(nak.birth(date(2026, 1, 1)).keys) == 3
    assert nak.from_birth_date(date(2022, 6, 15)) == "mula"


@pytest.mark.parametrize("day, text, key, sunrise_key", [
    (date(2026, 7, 5), "3:00 PM", "shatabhisha", None), (date(2026, 7, 5), "3:25 PM", "purva_bhadrapada", None),
    (date(2026, 8, 29), "3:00 AM", "shatabhisha", "purva_bhadrapada"),
    (date(2026, 8, 29), "3:30 AM", "purva_bhadrapada", None)])
def test_the_birth_minute_decides_also_before_sunrise(day, text, key, sunrise_key):
    b = nak.birth(day, text)
    assert (b.key, b.keys, b.exact, b.approximate, b.sunrise_key) == (key, (key,), True, False, sunrise_key)


def test_a_change_close_to_the_time_and_a_range():
    b = nak.birth(date(2026, 7, 5), "3:05 PM")
    assert b.near and minutes_apart(b.near, datetime(2026, 7, 5, 15, 12, tzinfo=IST)) <= 3
    assert nak.birth(date(2026, 7, 5), "11:00 AM").near is None
    r = nak.birth(date(2026, 8, 29), "1 to 4am")
    assert (r.key, r.keys, r.exact, r.approximate) == ("shatabhisha", ("shatabhisha", "purva_bhadrapada"), False, False)
    night = nak.birth(date(2026, 7, 4), "11pm to 1am")  # ends the next day
    assert night.end - night.start == timedelta(hours=2) and night.end.date() == date(2026, 7, 5)


@pytest.mark.parametrize("text, start, end, next_day", [
    ("2:30am", time(2, 30), None, False), ("2.30 PM", time(14, 30), None, False),
    ("07: 24 PM", time(19, 24), None, False), ("14:30", time(14, 30), None, False),
    ("२:३० pm", time(14, 30), None, False), ("12:00 PM", time(12, 0), None, False),
    ("12:00 AM", time(0, 0), None, False), ("12 am", time(0, 0), None, False), ("5:30am", time(5, 30), None, False),
    ("1 To 4am", time(1, 0), time(4, 0), False), ("10 To 11pm", time(22, 0), time(23, 0), False),
    ("11pm to 1am", time(23, 0), time(1, 0), True), ("10 to 1pm", time(10, 0), time(13, 0), False),
    ("1 ते 3 am", time(1, 0), time(3, 0), False)])
def test_birth_times_as_written(text, start, end, next_day):
    assert nak.read_time(text) == (nak.BirthTime(start, end, next_day), None)


@pytest.mark.parametrize("text, problem", [("2:30", "ampm"), ("1 to 4", "ampm"), ("morning", "unreadable"),
                                           ("25:00", "unreadable"), ("2:75 pm", "unreadable"), ("", None), (None, None)])
def test_times_that_cannot_be_read(text, problem):
    assert nak.read_time(text) == (None, problem)
    if text:
        b = nak.birth(date(2026, 7, 5), text)  # counts as no time: sunrise, approximate
        assert (b.approximate, b.problem, b.key) == (True, problem, nak.from_birth_date(date(2026, 7, 5)))


# ---------------------------------------------------------------- the pages

@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
             ("staff", generate_password_hash("staff123"), "Staff", "staff"))
    return a


def text(r):
    return html.unescape(r.get_data(as_text=True))


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def ex(a, sql, args=()):
    with a.app.app_context():
        return a.ex(sql, args)


def save(b, url, **form):
    return b.post(url, {"species": "Cow", "sex": "Female", "status": "Active", "nakshatra": "", **form})


def row(a, tag):
    return q(a, "SELECT * FROM cattle WHERE tag_no=%s", (tag,), one=True)


def test_the_form_calculates_from_the_time_and_a_calculated_value_follows(farm):
    a = farm
    b = login(a, "staff", "staff123")
    assert save(b, "/cattle/new", tag_no="T-1", dob="2026-07-05", birth_time="3:00 PM").status_code == 302
    c = row(a, "T-1")
    assert (c["nakshatra"], c["birth_time"]) == ("shatabhisha", "3:00 PM")
    # the page sends the saved nakshatra back unchanged (no JavaScript): it was the calculated one, so it follows
    assert save(b, f"/cattle/{c['id']}/edit", tag_no="T-1", dob="2026-07-05", birth_time="3:25 PM",
                nakshatra="shatabhisha").status_code == 302
    assert row(a, "T-1")["nakshatra"] == "purva_bhadrapada"
    page = text(b.get(f"/cattle/{c['id']}/edit"))
    assert "Calculated for 3:25 PM." in page and "Close to a change (3:13 PM). Please check your panchang." in page


def test_a_nakshatra_by_hand_is_kept_until_use_calculated(farm):
    a = farm
    b = login(a, "staff", "staff123")
    save(b, "/cattle/new", tag_no="T-HAND", dob="2026-07-05", birth_time="3:00 PM", nakshatra="rohini")
    cid = row(a, "T-HAND")["id"]
    assert row(a, "T-HAND")["nakshatra"] == "rohini"
    save(b, f"/cattle/{cid}/edit", tag_no="T-HAND", dob="2026-07-06", birth_time="4:00 PM", nakshatra="rohini")
    assert row(a, "T-HAND")["nakshatra"] == "rohini"  # date and time changed: a value by hand stays
    page = text(b.get(f"/cattle/{cid}/edit"))
    calc = nak.name(nak.birth(date(2026, 7, 6), "4:00 PM").key)
    assert f"Calculated: {calc}. Saved: Rohini." in page
    assert re.search(r'<button class="ghost sm" name="use_calc" value="1" id="nak-use">', page)  # shown
    save(b, f"/cattle/{cid}/edit", tag_no="T-HAND", dob="2026-07-06", birth_time="4:00 PM", nakshatra="rohini",
         use_calc="1")
    assert row(a, "T-HAND")["nakshatra"] == nak.birth(date(2026, 7, 6), "4:00 PM").key


def test_the_form_refuses_a_time_it_cannot_use(farm):
    a = farm
    b = login(a, "staff", "staff123")
    for form, problem in [({"dob": "2026-07-05", "birth_time": "2:30"}, "Birth time: write AM or PM."),
                          ({"dob": "2026-07-05", "birth_time": "evening"},
                           "Birth time: evening is not a time, for example 2:30 AM or 1 AM to 4 AM."),
                          ({"birth_time": "2:30 AM"}, "Birth time: give the date of birth too.")]:
        r = save(b, "/cattle/new", tag_no="T-BAD", **form)
        assert problem in text(r) and row(a, "T-BAD") is None
    now = a.farm_now()
    if now.hour == 23 and now.minute >= 58:
        pytest.skip("no minute left today for a later time")
    r = save(b, "/cattle/new", tag_no="T-BAD", dob=farm_today().isoformat(), birth_time="11:59 PM")
    assert "Birth time: can't be later than now." in text(r) and row(a, "T-BAD") is None


def test_old_text_that_cannot_be_read_never_blocks_saving(farm):
    a = farm
    cid = ex(a, "INSERT INTO cattle (tag_no, sex, dob, birth_time, nakshatra) VALUES ('T-OLD', 'Female', '2026-07-05',"
                " 'early morning', 'rohini')")
    b = login(a, "staff", "staff123")
    page = text(b.get(f"/cattle/{cid}/edit"))
    assert "The birth time can't be read, so it is not used." in page
    r = save(b, f"/cattle/{cid}/edit", tag_no="T-OLD", name="Gauri", dob="2026-07-05", birth_time="early morning",
             nakshatra="rohini")
    assert r.status_code == 302 and row(a, "T-OLD")["name"] == "Gauri" and row(a, "T-OLD")["birth_time"] == "early morning"


def test_notes_before_sunrise_and_in_marathi(farm):
    a = farm
    cid = ex(a, "INSERT INTO cattle (tag_no, sex, dob, birth_time, nakshatra) VALUES ('T-NIGHT', 'Female', '2026-08-29',"
                " '3:00 AM', 'shatabhisha')")
    b = login(a, "staff", "staff123")
    page = text(b.get(f"/cattle/{cid}/edit"))
    assert "Calculated for 3:00 AM." in page and "At sunrise: Purva Bhadrapada." in page
    assert re.search(r"Close to a change \(3:1[34] AM\)", page)
    b.get("/lang/mr")
    page = text(b.get(f"/cattle/{cid}/edit"))
    assert "सूर्योदयाला: पूर्वा भाद्रपदा." in page and "पहाटे 3:00 साठी काढलेले." in page


def test_the_suggestion_follows_date_and_time(farm):
    b = login(farm, "staff", "staff123")
    got = b.get("/cattle/nakshatra-for?dob=2026-07-05&time=3:25 PM").get_json()
    assert (got["key"], got["keys"], got["mismatch"]) == ("purva_bhadrapada", ["purva_bhadrapada"], False)
    assert got["note"][0] == "Calculated for 3:25 PM."
    got = b.get("/cattle/nakshatra-for?dob=2026-07-05&time=3:25 PM&nakshatra=rohini").get_json()
    assert got["mismatch"] and "Calculated: Purva Bhadrapada. Saved: Rohini." in got["note"]
    got = b.get("/cattle/nakshatra-for?dob=2026-07-05&time=2:30").get_json()
    assert got["key"] is None and got["note"] == ["Birth time: write AM or PM."]
    got = b.get("/cattle/nakshatra-for?dob=2027-01-01").get_json()
    assert got["note"][0].startswith("Approximate: no birth time. Chitra until 5:")


def test_an_unclear_client_nakshatra_is_not_worked_out_by_itself(farm):
    a = farm
    cid = ex(a, "INSERT INTO cattle (tag_no, sex, dob, notes) VALUES ('T-UNCLEAR', 'Female', '2026-07-05',"
                " 'Client''s file: Nakshatra Chaitra')")
    b = login(a, "staff", "staff123")
    assert "none is worked out by itself" in text(b.get(f"/cattle/{cid}/edit"))
    save(b, f"/cattle/{cid}/edit", tag_no="T-UNCLEAR", name="Tara", dob="2026-07-05")
    assert (row(a, "T-UNCLEAR")["name"], row(a, "T-UNCLEAR")["nakshatra"]) == ("Tara", None)
    save(b, f"/cattle/{cid}/edit", tag_no="T-UNCLEAR", name="Tara", dob="2026-07-05", use_calc="1")
    assert row(a, "T-UNCLEAR")["nakshatra"] == nak.from_birth_date(date(2026, 7, 5))


def test_the_profile_says_approximate_without_a_time(farm):
    a = farm
    b = login(a, "staff", "staff123")
    day = date(2026, 3, 17)
    plain = ex(a, "INSERT INTO cattle (tag_no, sex, dob, nakshatra) VALUES ('T-APX', 'Female', %s, %s)",
               (day, nak.from_birth_date(day)))
    timed = ex(a, "INSERT INTO cattle (tag_no, sex, dob, birth_time, nakshatra) VALUES ('T-EXACT', 'Female', %s,"
                  " '3:00 PM', %s)", (day, nak.birth(day, "3:00 PM").key))
    assert "(approximate: no birth time)" in text(b.get(f"/cattle/{plain}"))
    page = text(b.get(f"/cattle/{timed}"))
    assert "(approximate: no birth time)" not in page and "time 3:00 PM" in page


def test_the_simple_import_works_out_a_blank_nakshatra_with_the_time(farm):
    a = farm
    b = login(a, "staff", "staff123")
    out = io.StringIO()
    csv.writer(out).writerows([["Tag number", "Sex", "Date of birth", "Birth time", "Nakshatra"],
                               ["IMP-T1", "Female", "2026-07-05", "3:25 PM", ""],
                               ["IMP-T2", "Female", "2026-07-05", "in the evening", ""],
                               ["IMP-T3", "Female", "2026-07-05", "3:25 PM", "Rohini"]])
    page = text(b.post("/import/lists", {"kind": "cattle", "file": (io.BytesIO(out.getvalue().encode()), "c.csv")},
                       content_type="multipart/form-data"))
    payload = re.search(r'name="payload" value="([^"]+)"', page).group(1)
    b.post("/import/confirm", {"payload": payload})
    assert row(a, "IMP-T1")["nakshatra"] == "purva_bhadrapada"
    assert (row(a, "IMP-T2")["nakshatra"], row(a, "IMP-T2")["birth_time"]) == \
        (nak.from_birth_date(date(2026, 7, 5)), "in the evening")  # kept as written, counts as no time
    assert row(a, "IMP-T3")["nakshatra"] == "rohini"


def test_the_cow_details_import_uses_the_clients_time():
    from test_client_cows import app_animal, one, plan
    e, cows = one(["NAME", "Bakula"], ["AGE", "B.O.D-5 Jul. 2026, Time: 3:25pm."], ["MEDICINE"])
    assert (e.dob, e.birth_time, e.nakshatra) == (date(2026, 7, 5), "3:25pm.", None)  # as written
    p = plan(cows, {0: -1}, [], new_info={-1: {"tag": "Cw 5", "sex": "Female"}})
    assert p.animals[0].values["nakshatra"] == "purva_bhadrapada"  # sunrise would give Shatabhisha
    mine = app_animal(1, "Cw 5", name="Bakula")  # in the app without a nakshatra: filled with the time
    assert plan(cows, {0: 1}, [mine]).animals[0].values["nakshatra"] == "purva_bhadrapada"
    assert ci.nak.birth(date(2026, 7, 5)).key == "shatabhisha"


# ---------------------------------------------------------------- the difference list

def test_the_difference_list_groups_once_and_changes_only_ticked_rows(farm):
    a = farm
    add = "INSERT INTO cattle (tag_no, sex, dob, birth_time, nakshatra) VALUES (%s, 'Female', %s, %s, %s)"
    ids = {tag: ex(a, add, (tag, d, t, n)) for tag, d, t, n in [
        ("DIFF-ALL", date(2026, 8, 29), "3:00 AM", "purva_bhadrapada"),  # fits all three groups: sunrise only
        ("DIFF-SIX", date(2026, 3, 17), None, "dhanishta"),               # the old 6:00 AM value
        ("DIFF-BAD", date(2026, 1, 13), None, "rohini"),                  # only Vishakha possible that day
        ("DIFF-OK", date(2026, 1, 13), None, "vishakha"),
        ("DIFF-HAND", date(2026, 1, 1), None, "krittika")]}               # by hand, possible that day: quiet
    assert nak.old_six_am(date(2026, 8, 29)) == "purva_bhadrapada" == nak.from_birth_date(date(2026, 8, 29))
    assert login(a, "staff", "staff123").get("/cattle/nakshatra-check").status_code == 403
    assert login(a, "staff", "staff123").post("/cattle/nakshatra-check", {"cid": [str(ids["DIFF-SIX"])]}).status_code == 403
    b = login(a, "admin", "admin123")
    page = text(b.get("/cattle/nakshatra-check"))
    assert "/cattle/nakshatra-check" in text(b.get("/cattle"))
    sections = {title: page.index(title) for title in
                ("Not possible on that date or time", "Nakshatra at sunrise that day", "Calculated earlier at 6:00 AM")}
    where = {tag: page.find(f"<b>{tag}</b>") for tag in ids}
    assert page.count("<b>DIFF-ALL</b>") == 1 and where["DIFF-OK"] == where["DIFF-HAND"] == -1
    assert sections["Nakshatra at sunrise that day"] < where["DIFF-ALL"] < sections["Calculated earlier at 6:00 AM"]
    assert sections["Calculated earlier at 6:00 AM"] < where["DIFF-SIX"]
    assert sections["Not possible on that date or time"] < where["DIFF-BAD"] < sections["Nakshatra at sunrise that day"]
    assert 'type="checkbox" name="cid" value="%d" checked' % ids["DIFF-BAD"] not in page  # nothing ticked
    assert row(a, "DIFF-SIX")["nakshatra"] == "dhanishta"  # nothing changed by looking

    seen = dict(re.findall(r'name="seen_(\d+)" value="([^"]*)"', page))
    form = {"cid": [str(ids["DIFF-SIX"]), str(ids["DIFF-BAD"])],
            **{f"seen_{i}": seen[str(i)] for i in (ids["DIFF-SIX"], ids["DIFF-BAD"])}}
    ex(a, "UPDATE cattle SET birth_time='9:00 AM' WHERE id=%s", (ids["DIFF-BAD"],))  # someone else, meanwhile
    r = b.post("/cattle/nakshatra-check", form)
    after = text(b.get(r.headers["Location"]))
    assert "Nakshatra changed for 1 animal." in after and "1 animal was changed meanwhile" in after
    assert row(a, "DIFF-SIX")["nakshatra"] == "shatabhisha"
    assert row(a, "DIFF-BAD")["nakshatra"] == "rohini" and row(a, "DIFF-ALL")["nakshatra"] == "purva_bhadrapada"
    b.get("/lang/mr")
    assert "नक्षत्र तपासणी" in text(b.get("/cattle/nakshatra-check"))
