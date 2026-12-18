"""Breeding reminders after a service: heat watch, pregnancy check, drying off; and the Genetics box."""
from datetime import date, timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import login
from services import breeding as br

S = date(2026, 3, 31)  # a service date at a month end: + 6 months is 30 Sep, + 7 months is 31 Oct


def rec(**kw):
    return {"date": S, "pregnancy": "Pending", "heat_watch_from": None, "heat_result": None, "actual_calving": None,
            "dry_off_started_on": None, "dried_off_on": None, "expected_calving": None, **kw}


def due(b, today):
    return [(r["kind"], r["overdue"]) for r in br.reminders_for(b, today)]


def on_day(n):
    return S + timedelta(days=n)


# ------------------------------------------------------------------ the schedule, without the database

@pytest.mark.parametrize("day,expected", [
    (17, []),
    (18, [("heat", False)]),
    (21, [("heat", False)]),
    (23, [("heat", False)]),
    (24, [("heat", True)]),    # nobody answered: overdue ...
    (27, [("heat", True)]),
    (28, [("pregnancy", False)]),  # ... until the pregnancy check takes over
    (35, [("pregnancy", True)]),
])
def test_after_a_service(day, expected):
    assert due(rec(), on_day(day)) == expected


def test_day_21_is_the_main_day():
    (r,) = br.reminders_for(rec(), on_day(21))
    assert r["main"] and r["today"] and r["due"] == on_day(21) and r["window"] == (on_day(18), on_day(23))
    (r,) = br.reminders_for(rec(), on_day(19))
    assert not r["main"] and r["day_no"] == 19


def test_no_heat_waits_for_the_pregnancy_check():
    b = rec(heat_result="No heat")
    assert due(b, on_day(20)) == [] and due(b, on_day(28)) == [("pregnancy", False)]


def test_heat_seen_ends_the_reminders():
    b = rec(pregnancy="Not pregnant", heat_result="Heat")
    assert all(due(b, on_day(n)) == [] for n in range(0, 120, 3))


def test_open_animal_is_watched_each_cycle():
    b = rec(pregnancy="Not pregnant", heat_watch_from=on_day(21))  # pregnancy check said Not pregnant
    assert due(b, on_day(38)) == [] and due(b, on_day(39)) == [("heat", False)] and due(b, on_day(44)) == [("heat", False)]
    (r,) = br.reminders_for(b, on_day(42))
    assert r["main"] and r["open"]
    assert due(b, on_day(45)) == []  # missed: the next window, days 60 to 65
    (r,) = br.reminders_for(b, on_day(61))
    assert r["due"] == on_day(63) and not r["overdue"]
    # set to Not pregnant by hand in the breeding form: watched from the next cycle too
    assert due(rec(pregnancy="Not pregnant"), on_day(39)) == [("heat", False)]


def test_pregnant_dry_off_months():
    b = rec(pregnancy="Confirmed")
    assert br.add_months(S, 6) == date(2026, 9, 30) and br.add_months(S, 7) == date(2026, 10, 31)
    assert due(b, date(2026, 9, 29)) == []
    assert due(b, date(2026, 9, 30)) == [("dry_start", False)]
    assert due(b, date(2026, 10, 31)) == [("dry_start", True), ("dry_full", False)]
    assert due(rec(pregnancy="Confirmed", dry_off_started_on=date(2026, 10, 1)), date(2026, 10, 31)) == [("dry_full", False)]
    assert due(rec(pregnancy="Confirmed", dried_off_on=date(2026, 10, 31)), date(2026, 11, 5)) == []


def test_calved_has_no_reminders():
    assert due(rec(pregnancy="Confirmed", actual_calving=date(2027, 1, 8)), date(2027, 1, 9)) == []


def test_settings_are_in_one_place():
    assert (br.HEAT_WATCH_FROM, br.HEAT_MAIN_DAY, br.HEAT_WATCH_TO, br.PREG_CHECK_DAY) == (18, 21, 23, 28)
    assert (br.DRY_OFF_START_MONTHS, br.DRY_COMPLETE_MONTHS, br.CYCLE_DAYS) == (6, 7, 21)
    assert br.gestation_days("Cow") == 283 and br.gestation_days("Buffalo") == 310


def test_status():
    t = on_day(10)
    assert br.status_of(None, t) is None
    assert br.status_of(rec(), t)["label"] == "Inseminated" and br.status_of(rec(), t)["day_no"] == 10
    assert br.status_of(rec(pregnancy="Not pregnant"), t)["label"] == "Open (not pregnant)"
    s = br.status_of(rec(pregnancy="Confirmed", expected_calving=on_day(283)), t)
    assert (s["label"], s["days_to_go"], s["dry"]) == ("Pregnant", 273, None)


# ------------------------------------------------------------------ in the app

@pytest.fixture(scope="module")
def herd(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('cust', %s, 'Cust', 'customer')",
             (generate_password_hash("cust123"),))
        for tag in ("YES-1", "NO-2", "PREG-3", "OPEN-4", "DRY-5", "DRY-6", "OLD-7"):
            ids[tag] = a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES (%s, 'Gauri', 'Cow', 'Female')",
                            (tag,))
    return ids


def one(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)


def serve(a, cid, served, **kw):
    """A service (insemination) on `served`; returns the breeding record's id."""
    row = {"cattle_id": cid, "date": served, "method": "Artificial insemination", "pregnancy": "Pending",
           "expected_calving": served + timedelta(days=283), **kw}
    with a.app.app_context():
        return a.ex(f"INSERT INTO breedings ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))


def reminders(a, today, cid):
    with a.app.app_context():
        return [r["kind"] for r in a.breeding_reminders(today, cid)]


def page(b, url):
    return b.get(url).get_data(as_text=True)


def test_heat_yes_adds_a_reinseminate_task_and_a_new_service_restarts(fresh_db, herd):
    a, cid, today = fresh_db, herd["YES-1"], fresh_db.farm_today()
    bid = serve(a, cid, today - timedelta(days=21))
    staff = login(a, "admin", "admin123")
    dash = page(staff, "/dashboard")
    assert "Breeding reminders" in dash and "Watch for heat" in dash and "Main day" in dash and "YES-1" in dash
    assert "Heat observed?" in page(staff, f"/cattle/{cid}")

    r = staff.post(f"/breeding/{bid}/heat", {"seen": "yes", "back": "/dashboard"}, follow_redirects=True)
    assert "heat observed" in r.get_data(as_text=True) and "Re-inseminate task" in r.get_data(as_text=True)
    b = one(a, "SELECT * FROM breedings WHERE id=%s", (bid,))
    assert (b["pregnancy"], b["heat_result"], b["heat_checked_on"]) == ("Not pregnant", "Heat", today)
    t = one(a, "SELECT * FROM tasks WHERE title='Re-inseminate'")
    assert (t["kind"], t["item"], t["due_date"], t["status"]) == ("breeding", "Artificial insemination", today,
                                                                  "Unassigned")  # for the admin to assign
    assert one(a, "SELECT cattle_id FROM task_animals WHERE task_id=%s", (t["id"],))["cattle_id"] == cid
    assert reminders(a, today, cid) == []

    again = staff.post(f"/breeding/{bid}/heat", {"seen": "yes"}, follow_redirects=True)  # a second click
    assert "already answered" in again.get_data(as_text=True)
    assert one(a, "SELECT COUNT(*) AS n FROM tasks WHERE title='Re-inseminate'")["n"] == 1

    # the admin gives it to a staff member; their Submit opens the breeding form; saving the new service submits
    # the task for approval and restarts the cycle; the admin's approval makes it done
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('breeder', %s, 'Breeder', 'staff')",
             (generate_password_hash("breeder123"),))
    breeder_id = one(a, "SELECT id FROM users WHERE username='breeder'")["id"]
    staff.post(f"/tasks/{t['id']}/edit", {"kind": "breeding", "item": "Artificial insemination", "title": "Re-inseminate",
                                          "due_date": today.isoformat(), "repeat": "none", "cattle_id": str(cid),
                                          "assigned_to": str(breeder_id)})
    breeder = login(a, "breeder", "breeder123")
    form = page(breeder, f"/records/breeding/new?task={t['id']}")
    assert "Doing task Re-inseminate" in form and f'<option value="{cid}" selected>' in form
    breeder.post("/records/breeding/new", {"task": str(t["id"]), "cattle_id": str(cid), "date": today.isoformat(),
                                           "method": "Artificial insemination", "pregnancy": "Pending"})
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (t["id"],))["status"] == "Submitted"
    assert reminders(a, today, cid) == [] and reminders(a, today + timedelta(days=21), cid) == ["heat"]
    staff.post(f"/tasks/{t['id']}/approve")
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (t["id"],))["status"] == "Done"


def test_heat_no_waits_for_the_pregnancy_check(fresh_db, herd):
    a, cid, today = fresh_db, herd["NO-2"], fresh_db.farm_today()
    served = today - timedelta(days=20)
    bid = serve(a, cid, served)
    staff = login(a, "admin", "admin123")
    r = staff.post(f"/breeding/{bid}/heat", {"seen": "no", "back": f"/cattle/{cid}"}, follow_redirects=True)
    assert "no heat seen" in r.get_data(as_text=True)
    b = one(a, "SELECT * FROM breedings WHERE id=%s", (bid,))
    assert (b["pregnancy"], b["heat_result"]) == ("Pending", "No heat")
    assert reminders(a, today, cid) == [] and reminders(a, served + timedelta(days=28), cid) == ["pregnancy"]
    assert one(a, "SELECT COUNT(*) AS n FROM task_animals WHERE cattle_id=%s", (cid,))["n"] == 0  # no task


def test_pregnant_schedules_drying_off_and_shows_calving(fresh_db, herd):
    a, cid, today = fresh_db, herd["PREG-3"], fresh_db.farm_today()
    served = today - timedelta(days=28)
    bid = serve(a, cid, served)
    staff = login(a, "admin", "admin123")
    assert reminders(a, today, cid) == ["pregnancy"] and "Pregnancy check due" in page(staff, "/dashboard")
    r = staff.post(f"/breeding/{bid}/pregnancy", {"result": "pregnant"}, follow_redirects=True)
    assert "PREG-3 is pregnant" in r.get_data(as_text=True)
    b = one(a, "SELECT * FROM breedings WHERE id=%s", (bid,))
    assert (b["pregnancy"], b["pregnancy_checked_on"]) == ("Confirmed", today)
    profile = page(staff, f"/cattle/{cid}")
    assert "Pregnant" in profile and "Expected calving" in profile
    assert (served + timedelta(days=283)).strftime("%d %b %Y") in profile and "days to go" in profile
    assert reminders(a, br.add_months(served, 6), cid) == ["dry_start"]
    assert reminders(a, br.add_months(served, 7), cid) == ["dry_start", "dry_full"]


def test_drying_off_done(fresh_db, herd):
    a, today = fresh_db, fresh_db.farm_today()
    six = serve(a, herd["DRY-5"], br.add_months(today, -6), pregnancy="Confirmed")
    seven = serve(a, herd["DRY-6"], br.add_months(today, -7), pregnancy="Confirmed")
    staff = login(a, "admin", "admin123")
    dash = page(staff, "/dashboard")
    assert "Start drying off" in dash and "Completely dry, stop milking" in dash
    assert reminders(a, today, herd["DRY-5"]) == ["dry_start"]
    staff.post(f"/breeding/{six}/dry", {"step": "start"})
    assert reminders(a, today, herd["DRY-5"]) == []
    assert one(a, "SELECT dry_off_started_on FROM breedings WHERE id=%s", (six,))["dry_off_started_on"] == today
    assert "Drying off" in page(staff, f"/cattle/{herd['DRY-5']}")
    assert reminders(a, today, herd["DRY-6"]) == ["dry_start", "dry_full"]
    staff.post(f"/breeding/{seven}/dry", {"step": "dry"})
    assert reminders(a, today, herd["DRY-6"]) == []  # completely dry covers starting too
    assert "· Dry" in page(staff, f"/cattle/{herd['DRY-6']}")


def test_not_pregnant_starts_the_heat_watch_again(fresh_db, herd, monkeypatch):
    a, cid, today = fresh_db, herd["OPEN-4"], fresh_db.farm_today()
    served = today - timedelta(days=30)
    bid = serve(a, cid, served)
    staff = login(a, "admin", "admin123")
    r = staff.post(f"/breeding/{bid}/pregnancy", {"result": "open"}, follow_redirects=True)
    assert "OPEN-4 is not pregnant" in r.get_data(as_text=True)
    b = one(a, "SELECT * FROM breedings WHERE id=%s", (bid,))
    assert (b["pregnancy"], b["heat_watch_from"], b["heat_result"]) == ("Not pregnant", served + timedelta(days=21), None)
    assert "Open (not pregnant)" in page(staff, f"/cattle/{cid}")
    assert reminders(a, today, cid) == [] and reminders(a, served + timedelta(days=39), cid) == ["heat"]

    # day 42: no heat this cycle either, so the next one is watched (days 60 to 65)
    monkeypatch.setattr(a, "farm_today", lambda: served + timedelta(days=42))
    staff.post(f"/breeding/{bid}/heat", {"seen": "no"})
    assert one(a, "SELECT heat_watch_from FROM breedings WHERE id=%s", (bid,))["heat_watch_from"] == served + timedelta(days=42)
    assert reminders(a, served + timedelta(days=50), cid) == [] and reminders(a, served + timedelta(days=60), cid) == ["heat"]
    # day 63: heat seen, so re-inseminate
    monkeypatch.setattr(a, "farm_today", lambda: served + timedelta(days=63))
    staff.post(f"/breeding/{bid}/heat", {"seen": "yes"})
    assert one(a, "SELECT heat_result FROM breedings WHERE id=%s", (bid,))["heat_result"] == "Heat"
    t = one(a, "SELECT t.* FROM tasks t JOIN task_animals x ON x.task_id=t.id WHERE x.cattle_id=%s", (cid,))
    assert t["title"] == "Re-inseminate" and t["due_date"] == served + timedelta(days=63)


def test_only_the_latest_service_has_reminders(fresh_db, herd):
    a, cid, today = fresh_db, herd["OLD-7"], fresh_db.farm_today()
    old = serve(a, cid, today - timedelta(days=60))
    serve(a, cid, today - timedelta(days=5))
    staff = login(a, "admin", "admin123")
    assert reminders(a, today, cid) == []  # the old service's pregnancy check is not shown
    r = staff.post(f"/breeding/{old}/pregnancy", {"result": "pregnant"}, follow_redirects=True)
    assert "already answered" in r.get_data(as_text=True)
    assert one(a, "SELECT pregnancy FROM breedings WHERE id=%s", (old,))["pregnancy"] == "Pending"


def test_bad_answers_and_customers_are_refused(fresh_db, herd):
    a = fresh_db
    bid = one(a, "SELECT id FROM breedings LIMIT 1")["id"]
    staff = login(a, "admin", "admin123")
    assert staff.post(f"/breeding/{bid}/heat", {"seen": "maybe"}).status_code == 400
    assert staff.post(f"/breeding/{bid}/dry", {"step": "x"}).status_code == 400
    assert staff.post("/breeding/999999/heat", {"seen": "yes"}).status_code == 404
    customer = login(a, "cust", "cust123")
    for url, data in [("heat", {"seen": "yes"}), ("pregnancy", {"result": "open"}), ("dry", {"step": "start"})]:
        assert customer.post(f"/breeding/{bid}/{url}", data).status_code == 403


def test_reminders_in_marathi(fresh_db, herd):
    a, today = fresh_db, fresh_db.farm_today()
    with a.app.app_context():
        cid = a.ex("INSERT INTO cattle (tag_no, species, sex) VALUES ('MR-8', 'Cow', 'Female')")
    serve(a, cid, today - timedelta(days=21))
    staff = login(a, "admin", "admin123")
    staff.get("/lang/mr")
    dash = page(staff, "/dashboard")
    assert "प्रजनन स्मरणपत्रे" in dash and "माज पाहा" in dash and "माज दिसला?" in dash and "मुख्य दिवस" in dash
    assert "रेतन झाले" in page(staff, f"/cattle/{cid}")


# ------------------------------------------------------------------ Genetics box

def test_genetics_saved_and_shown(fresh_db, herd):
    staff = login(fresh_db, "admin", "admin123")
    form = {"tag_no": "GEN-1", "species": "Cow", "sex": "Female", "status": "Active", "breed_purity": "Cross",
            "cross_percent": "62.5", "a2_status": "A2A2", "a2_test_date": "2026-11-02", "a2_test_lab": "NDDB Anand",
            "inaph_id": "1234 5678 9012", "registration_no": "GIR-HB-77"}
    r = staff.post("/cattle/new", form)
    assert r.status_code == 302
    c = one(fresh_db, "SELECT * FROM cattle WHERE tag_no='GEN-1'")
    assert (c["breed_purity"], c["a2_status"], c["inaph_id"], c["registration_no"]) == (
        "Cross", "A2A2", "123456789012", "GIR-HB-77")
    profile = page(staff, f"/cattle/{c['id']}")
    assert "Genetics" in profile and "Cross (62.5%)" in profile and "A2A2" in profile and "123456789012" in profile
    assert "NDDB Anand" in profile and "GIR-HB-77" in profile
    assert "Breed purity" in page(staff, f"/cattle/{c['id']}/edit")

    form.update(breed_purity="Pure")  # a cross % only belongs to a cross-bred animal
    staff.post(f"/cattle/{c['id']}/edit", form)
    assert one(fresh_db, "SELECT cross_percent FROM cattle WHERE id=%s", (c["id"],))["cross_percent"] is None


@pytest.mark.parametrize("field,value,message", [("inaph_id", "12345", "must be 12 digits"),
                                                 ("cross_percent", "140", "from 0 to 100")])
def test_genetics_bad_values_refused(fresh_db, herd, field, value, message):
    staff = login(fresh_db, "admin", "admin123")
    form = {"tag_no": "GEN-BAD", "species": "Cow", "sex": "Female", "status": "Active", "breed_purity": "Cross",
            field: value}
    r = staff.post("/cattle/new", form)
    assert r.status_code == 200 and message in r.get_data(as_text=True)
    assert one(fresh_db, "SELECT 1 AS x FROM cattle WHERE tag_no='GEN-BAD'") is None
