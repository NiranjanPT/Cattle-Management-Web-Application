"""Step 4B: heats and calvings on the app's own screens: counts, dashboard, the breeding form's "Actual calving" kept
in step with the calvings table, the Heat and Calving forms, and "Until" on health records. Made-up animals only."""
import html
import re
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import farm_today, login
from services import nakshatra as nak


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    with a.app.app_context():
        for u, role in [("staff", "staff"), ("customer", "customer")]:
            a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
                 (u, generate_password_hash(u + "123"), u.title(), role))
    return a


def text(r):
    return html.unescape(r.get_data(as_text=True))


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def ex(a, sql, args=()):
    with a.app.app_context():
        return a.ex(sql, args)


def cow(a, tag, sex="Female", **kw):
    cols = {"tag_no": tag, "sex": sex, "species": "Cow" if sex == "Female" else "Bull",
            "dob": farm_today() - timedelta(days=1400), **kw}
    return ex(a, f"INSERT INTO cattle ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", list(cols.values()))


def staff(a):
    return login(a, "staff", "staff123")


def tags(page):
    return set(re.findall(r"<b>([A-Z0-9-]+)</b>", page))


def service(b, cid, day, **kw):
    return b.post("/records/breeding/new", {"cattle_id": [str(cid)], "date": day.isoformat(), "method": "Natural service",
                                            "pregnancy": "Pending", **kw})


def breeding_of(a, cid):
    return q(a, "SELECT * FROM breedings WHERE cattle_id=%s ORDER BY id DESC LIMIT 1", (cid,), one=True)


def calvings_of(a, cid):
    return q(a, "SELECT * FROM calvings WHERE cattle_id=%s ORDER BY id", (cid,))


def calving(b, cid, day, **kw):
    return b.post("/records/calvings/new", {"cattle_id": [str(cid)], "date": day.isoformat(), "kind": "Delivery", **kw})


# ---------------------------------------------------------------- counts and the dashboard

def test_a_calving_makes_a_cow_calved_an_abortion_does_not(farm):
    a = farm
    t = farm_today()
    calved, aborted = cow(a, "ONLY-CALVING"), cow(a, "ONLY-ABORTION")
    ex(a, "INSERT INTO calvings (cattle_id, date, kind) VALUES (%s, %s, 'Delivery'), (%s, %s, 'Abortion')",
       (calved, t - timedelta(days=200), aborted, t - timedelta(days=200)))
    b = staff(a)
    heifers, dry = tags(text(b.get("/cattle?stage=heifer"))), tags(text(b.get("/cattle?stage=dry")))
    assert "ONLY-CALVING" not in heifers and "ONLY-CALVING" in dry  # calved, no milk: dry
    assert "ONLY-ABORTION" in heifers and "ONLY-ABORTION" not in dry


def test_one_birth_in_both_tables_counts_once_and_ends_pregnant(farm):
    a = farm
    t = farm_today()
    both = cow(a, "BOTH-TABLES")
    day = t - timedelta(days=20)
    bid = ex(a, "INSERT INTO breedings (cattle_id, date, method, pregnancy, actual_calving) VALUES (%s, %s,"
                " 'Natural service', 'Confirmed', %s)", (both, day - timedelta(days=283), day))
    ex(a, "INSERT INTO calvings (cattle_id, date, kind, breeding_id) VALUES (%s, %s, 'Delivery', %s)", (both, day, bid))
    b = login(a, "admin", "admin123")
    events = text(b.get("/dashboard"))
    assert events.count(f">BOTH-TABLES</a></td>\n      <td class=\"what\">🐄 Calved") == 1
    assert list(tags(text(b.get("/cattle?stage=dry&q=BOTH")))) == ["BOTH-TABLES"]
    # a calving saved without a link to the service still ends "pregnant"
    open_cow = cow(a, "UNLINKED")
    ex(a, "INSERT INTO breedings (cattle_id, date, method, pregnancy) VALUES (%s, %s, 'Natural service', 'Confirmed')",
       (open_cow, t - timedelta(days=300)))
    assert "UNLINKED" in tags(text(b.get("/cattle?stage=pregnant&q=UNLINKED")))
    ex(a, "INSERT INTO calvings (cattle_id, date, kind) VALUES (%s, %s, 'Delivery')", (open_cow, t - timedelta(days=5)))
    assert "UNLINKED" not in tags(text(b.get("/cattle?stage=pregnant&q=UNLINKED")))
    ex(a, "INSERT INTO heats (cattle_id, date) VALUES (%s, %s)", (open_cow, t))
    assert "🔔 Heat" in text(b.get("/dashboard"))


# ---------------------------------------------------------------- the breeding form's "Actual calving"

def test_actual_calving_writes_moves_and_empties_the_calving(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "AC-1")
    b = staff(a)
    served, born = t - timedelta(days=400), t - timedelta(days=120)
    assert service(b, cid, served, pregnancy="Confirmed", actual_calving=born.isoformat()).status_code == 302
    s = breeding_of(a, cid)
    [c] = calvings_of(a, cid)
    assert (c["date"], c["kind"], c["breeding_id"], c["nakshatra"]) == (born, "Delivery", s["id"], nak.from_birth_date(born))
    ex(a, "INSERT INTO calvings (cattle_id, date, kind, breeding_id) VALUES (%s, %s, 'Delivery', %s)", (cid, born, s["id"]))
    moved = born + timedelta(days=2)  # twins: both move with the date
    r = b.post(f"/records/breeding/{s['id']}/edit", {"cattle_id": str(cid), "date": served.isoformat(),
                                                    "method": "Natural service", "pregnancy": "Confirmed",
                                                    "actual_calving": moved.isoformat()}, follow_redirects=True)
    assert "The 2 calvings of this service moved to" in text(r)
    assert [c["date"] for c in calvings_of(a, cid)] == [moved, moved]
    # emptied: the one with its own details is kept and unlinked, the bare one (date and its own nakshatra) goes
    first, second = calvings_of(a, cid)
    ex(a, "UPDATE calvings SET calf_sex='Female' WHERE id=%s", (first["id"],))
    ex(a, "UPDATE calvings SET nakshatra=%s WHERE id=%s", (nak.from_birth_date(moved), second["id"]))
    r = b.post(f"/records/breeding/{s['id']}/edit", {"cattle_id": str(cid), "date": served.isoformat(),
                                                    "method": "Natural service", "pregnancy": "Confirmed",
                                                    "actual_calving": ""}, follow_redirects=True)
    assert "is kept (it has details); only its link to the service is removed." in text(r)
    left = calvings_of(a, cid)
    assert [(c["id"], c["breeding_id"], c["calf_sex"]) for c in left] == [(first["id"], None, "Female")]


def test_a_nakshatra_of_its_own_is_a_detail(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "AC-NAK")
    b = staff(a)
    born = t - timedelta(days=60)
    service(b, cid, born - timedelta(days=283), pregnancy="Confirmed", actual_calving=born.isoformat())
    s = breeding_of(a, cid)
    other = next(k for k in nak.KEYS if k != nak.from_birth_date(born))
    ex(a, "UPDATE calvings SET nakshatra=%s WHERE breeding_id=%s", (other, s["id"]))  # e.g. the client's own
    b.post(f"/records/breeding/{s['id']}/edit", {"cattle_id": str(cid), "date": s["date"].isoformat(),
                                                "method": "Natural service", "pregnancy": "Confirmed", "actual_calving": ""})
    assert [(c["nakshatra"], c["breeding_id"]) for c in calvings_of(a, cid)] == [(other, None)]


def test_actual_calving_links_a_calving_of_that_day_and_deleting_the_service_keeps_it(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "AC-2")
    born = t - timedelta(days=30)
    kept = ex(a, "INSERT INTO calvings (cattle_id, date, kind, calf_sex) VALUES (%s, %s, 'Delivery', 'Male')", (cid, born))
    b = staff(a)
    service(b, cid, born - timedelta(days=280), pregnancy="Confirmed", actual_calving=born.isoformat())
    s = breeding_of(a, cid)
    assert [(c["id"], c["breeding_id"]) for c in calvings_of(a, cid)] == [(kept, s["id"])]  # linked, not twice
    r = b.post(f"/records/breeding/{s['id']}/delete", follow_redirects=True)
    assert "Its calving is kept." in text(r)
    assert [(c["id"], c["breeding_id"]) for c in calvings_of(a, cid)] == [(kept, None)]


# ---------------------------------------------------------------- the Calving and Heat forms

def test_the_calving_form_links_the_service_and_keeps_it_in_step(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "CF-1")
    b = staff(a)
    served = t - timedelta(days=300)
    service(b, cid, served)
    born = served + timedelta(days=282)
    r = calving(b, cid, born, calf_sex="Female", bull_or_semen="B-H")
    assert "Linked to the service of" in text(b.get(r.headers["Location"]))
    s = breeding_of(a, cid)
    [c] = calvings_of(a, cid)
    assert (s["actual_calving"], s["pregnancy"], c["breeding_id"]) == (born, "Confirmed", s["id"])
    assert c["nakshatra"] == nak.from_birth_date(born)  # blank on a new calving: the date's (approximate)
    profile = text(b.get(f"/cattle/{cid}"))
    assert 'id="tab-calvings"' in profile and 'id="tab-heats"' in profile and "(approximate)" in profile
    moved = born + timedelta(days=1)
    b.post(f"/records/calvings/{c['id']}/edit", {"cattle_id": str(cid), "date": moved.isoformat(), "kind": "Delivery",
                                                 "calf_sex": "Female", "nakshatra": ""})
    assert breeding_of(a, cid)["actual_calving"] == moved
    assert calvings_of(a, cid)[0]["nakshatra"] is None  # an edited calving's blank stays blank
    r = b.post(f"/records/calvings/{c['id']}/delete", follow_redirects=True)
    assert "The service has no actual calving now." in text(r)
    assert breeding_of(a, cid)["actual_calving"] is None


def test_a_calf_born_that_day_gives_its_own_nakshatra(farm):
    a = farm
    t = farm_today()
    mother = cow(a, "CF-MOTHER")
    born = t - timedelta(days=10)
    calf = cow(a, "CF-CALF", dob=born, birth_time="3:00 PM", nakshatra=nak.birth(born, "3:00 PM").key, dam_id=mother)
    b = staff(a)
    calving(b, mother, born, calf_id=str(calf), calf_sex="Female")
    assert calvings_of(a, mother)[0]["nakshatra"] == nak.birth(born, "3:00 PM").key
    assert "(approximate)" not in text(b.get("/records/calvings?cattle_id=%d" % mother))


def test_another_calving_within_240_days_is_a_warning_and_an_abortion_links_nothing(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "CF-2")
    b = staff(a)
    calving(b, cid, t - timedelta(days=200))
    r = calving(b, cid, t - timedelta(days=100))
    assert r.status_code == 302 and "Check the dates: CF-2 has another calving on" in text(b.get(r.headers["Location"]))
    assert len(calvings_of(a, cid)) == 2  # saved all the same
    served = t - timedelta(days=400)
    service(b, cid, served)
    calving(b, cid, served + timedelta(days=150), kind="Abortion")
    assert breeding_of(a, cid)["actual_calving"] is None


def test_the_heat_form_and_until_on_health_records(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "HT-1")
    b = staff(a)
    assert b.post("/records/heats/new", {"cattle_id": [str(cid)], "date": t.isoformat(), "notes": "Bellowing"}).status_code == 302
    assert q(a, "SELECT notes FROM heats WHERE cattle_id=%s", (cid,), one=True)["notes"] == "Bellowing"
    assert b.post("/records/health/new", {"cattle_id": [str(cid)], "date": (t - timedelta(days=3)).isoformat(),
                                          "date_to": t.isoformat(), "kind": "Treatment"}).status_code == 302
    assert q(a, "SELECT date_to FROM health_records WHERE cattle_id=%s", (cid,), one=True)["date_to"] == t


def test_form_errors(farm):
    a = farm
    t = farm_today()
    cid, other = cow(a, "ERR-1"), cow(a, "ERR-2")
    someone_elses = cow(a, "ERR-CALF", dam_id=other)
    b = staff(a)
    future = (t + timedelta(days=1)).isoformat()
    assert "Date: can't be after today." in text(b.post("/records/heats/new", {"cattle_id": [str(cid)], "date": future}))
    assert "Date: can't be after today." in text(calving(b, cid, t + timedelta(days=1)))
    assert "Calf: a cow can't be her own calf." in text(calving(b, cid, t, calf_id=str(cid)))
    assert "Calf: ERR-CALF is another cow's calf." in text(calving(b, cid, t, calf_id=str(someone_elses)))
    assert "Calving or abortion: choose one of the list." in text(calving(b, cid, t, kind="Birth"))
    assert "Until: can't be before the date." in text(b.post("/records/health/new", {
        "cattle_id": [str(cid)], "date": t.isoformat(), "date_to": (t - timedelta(days=1)).isoformat(), "kind": "Treatment"}))
    assert calvings_of(a, cid) == [] and q(a, "SELECT 1 AS x FROM heats WHERE cattle_id=%s", (cid,)) == []


def test_who_may_use_them_and_marathi(farm):
    a = farm
    t = farm_today()
    cid = cow(a, "RIGHTS-1")
    c = login(a, "customer", "customer123")
    for url in ("/records/calvings", "/records/calvings/new", "/records/heats", "/records/heats/new"):
        assert c.get(url).status_code == 403
    assert calving(c, cid, t).status_code == 403
    b = staff(a)
    calving(b, cid, t)
    rid = calvings_of(a, cid)[0]["id"]
    assert b.get(f"/records/calvings/{rid}/edit").status_code == 200
    assert b.post(f"/records/calvings/{rid}/delete").status_code == 302 and calvings_of(a, cid) == []
    page = text(b.get("/records/calvings"))
    assert "Import CSV" not in page and "Add calving" in page
    assert b.get("/records/calvings/export.xlsx").status_code == 404
    male = cow(a, "RIGHTS-BULL", sex="Male")
    assert 'id="tab-calvings"' not in text(b.get(f"/cattle/{male}"))
    b.get("/lang/mr")
    calving(b, cid, t)
    page = text(b.get("/records/calvings"))
    assert "वेत" in page and "Delivery" not in page


def test_editing_a_record_keeps_its_own_animal_selected(farm):
    """Before: the edit page selected no animal, so the browser showed the first one in the list, and Save moved the
    record to it."""
    a = farm
    t = farm_today()
    first, mine = cow(a, "AAA-FIRST"), cow(a, "ZZZ-MINE")
    b = staff(a)
    calving(b, mine, t - timedelta(days=3))
    rid = calvings_of(a, mine)[0]["id"]
    page = text(b.get(f"/records/calvings/{rid}/edit"))
    assert f'<option value="{mine}" selected>' in page and f'<option value="{first}" selected>' not in page
    hid = ex(a, "INSERT INTO health_records (cattle_id, date, kind) VALUES (%s, %s, 'Check-up')", (mine, t))
    assert f'<option value="{mine}" selected>' in text(b.get(f"/records/health/{hid}/edit"))
