"""Sold and Dead animals (step 3B of the client import): the new fields, Change status for one animal or many,
and Delete refused for an animal with anything recorded. Made-up animals only."""
import html
import io
import re
from datetime import timedelta

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from conftest import farm_today, login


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


def animal(a, tag, **kw):
    cols = {"tag_no": tag, "sex": "Female", "species": "Cow", **kw}
    return ex(a, f"INSERT INTO cattle ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", list(cols.values()))


# one record of each kind that keeps an animal from being deleted: (name, SQL with %(id)s the animal)
KINDS = {
    "health": "INSERT INTO health_records (cattle_id, date, kind) VALUES (%(id)s, %(day)s, 'Check-up')",
    "vaccination": "INSERT INTO vaccinations (cattle_id, date_given, vaccine) VALUES (%(id)s, %(day)s, 'Anthrax')",
    "feeding": "INSERT INTO feedings (cattle_id, date, feed_type, quantity_kg) VALUES (%(id)s, %(day)s, 'Green fodder', 5)",
    "breeding": "INSERT INTO breedings (cattle_id, date, method) VALUES (%(id)s, %(old)s, 'Natural')",
    "milk": "INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%(id)s, %(day)s, 'Morning', 4.125)",
    "calf": "INSERT INTO cattle (tag_no, sex, species, dam_id) VALUES ('CALF-' || %(id)s, 'Male', 'Calf', %(id)s)",
    "task": "WITH t AS (INSERT INTO tasks (title, kind, due_date) VALUES ('Check', 'other', %(day)s) RETURNING id)"
            " INSERT INTO task_animals (task_id, cattle_id) SELECT id, %(id)s FROM t",
    "heat": "INSERT INTO heats (cattle_id, date) VALUES (%(id)s, %(day)s)",
    "calving": "INSERT INTO calvings (cattle_id, date, kind) VALUES (%(id)s, %(day)s, 'Delivery')",
    "calving as the calf": "INSERT INTO calvings (cattle_id, date, kind, calf_id)"
                           " SELECT id, %(day)s, 'Delivery', %(id)s FROM cattle WHERE tag_no='MOTHER-X'",
}
TABLES = ["health_records", "vaccinations", "feedings", "breedings", "milk_records", "heats", "calvings"]


def add(a, kind, cid):
    T = farm_today()
    ex(a, KINDS[kind], {"id": cid, "day": T, "old": T - timedelta(days=90)})


def counts(a, cid):
    out = {t: q(a, f"SELECT count(*) AS n FROM {t} WHERE cattle_id=%s", (cid,), one=True)["n"] for t in TABLES}
    out["calves"] = q(a, "SELECT count(*) AS n FROM cattle WHERE dam_id=%s", (cid,), one=True)["n"]
    out["tasks"] = q(a, "SELECT count(*) AS n FROM task_animals WHERE cattle_id=%s", (cid,), one=True)["n"]
    return out


def tags_on(page):
    return set(re.findall(r'<b>([A-Z0-9-]+)</b>', page))


# ---------------------------------------------------------------- the cattle form

def test_the_form_saves_other_name_birth_time_and_the_date_and_note_of_a_sale(farm):
    a = farm
    T = farm_today()
    b = login(a, "staff", "staff123")
    base = {"tag_no": "ST-1", "species": "Cow", "sex": "Female", "dob": (T - timedelta(days=900)).isoformat()}
    r = b.post("/cattle/new", {**base, "other_name": "Moti", "birth_time": "1 to 3am", "status": "Sold",
                               "left_on": (T - timedelta(days=10)).isoformat(), "left_note": "To Patil, Miraj"})
    assert r.status_code == 302
    c = q(a, "SELECT * FROM cattle WHERE tag_no='ST-1'", one=True)
    assert (c["other_name"], c["birth_time"], c["status"], c["left_on"], c["left_note"]) == \
        ("Moti", "1 to 3am", "Sold", T - timedelta(days=10), "To Patil, Miraj")
    page = text(b.get(f"/cattle/{c['id']}"))
    assert "Moti" in page and "time 1 to 3am" in page and "To Patil, Miraj" in page

    edit = {**base, "status": "Dead", "left_on": (T + timedelta(days=1)).isoformat()}
    page = text(b.post(f"/cattle/{c['id']}/edit", edit))
    assert "Date sold or died: can't be after today." in page
    edit["left_on"] = (T - timedelta(days=901)).isoformat()
    assert "Date sold or died: can't be before the date of birth." in text(b.post(f"/cattle/{c['id']}/edit", edit))
    assert q(a, "SELECT status FROM cattle WHERE id=%s", (c["id"],), one=True)["status"] == "Sold"  # nothing saved

    r = b.post(f"/cattle/{c['id']}/edit", {**base, "status": "Active", "left_on": T.isoformat(), "left_note": "x"})
    assert r.status_code == 302
    c = q(a, "SELECT * FROM cattle WHERE id=%s", (c["id"],), one=True)
    assert (c["status"], c["left_on"], c["left_note"], c["other_name"]) == ("Active", None, None, None)


# ---------------------------------------------------------------- a Sold or Dead animal keeps everything

@pytest.mark.parametrize("status", ["Sold", "Dead"])
def test_sold_or_dead_keeps_every_record_and_active_brings_it_back(farm, status):
    a = farm
    T = farm_today()
    tag = f"KEEP-{status.upper()}"
    cid = animal(a, tag, name="Gauri", dob=T - timedelta(days=1500))
    if not q(a, "SELECT 1 AS x FROM cattle WHERE tag_no='MOTHER-X'"):
        animal(a, "MOTHER-X")
    for kind in KINDS:
        if kind != "calving as the calf":
            add(a, kind, cid)
    before = counts(a, cid)
    assert all(before.values())
    b = login(a, "staff", "staff123")

    def herd():
        with a.app.test_request_context():
            return (a._stage_counts("")["milking"], {r["b"]["tag_no"] for r in a.breeding_reminders(T)},
                    tags_on(text(b.get("/cattle?q=KEEP"))))

    milking, reminders, register = herd()
    assert tag in reminders and tag in register

    r = b.post(f"/cattle/{cid}/status", {"was": "Active", "status": status, "left_on": T.isoformat(),
                                         "left_note": "Old age"})
    assert r.status_code == 302 and "Status saved." in text(b.get(r.headers["Location"]))
    assert counts(a, cid) == before
    now = herd()
    assert now[0] == milking - 1 and tag not in now[1] and tag not in now[2]  # out of herd counts and reminders
    profile = text(b.get(f"/cattle/{cid}"))
    assert f">{status}</span>" in profile and "Old age" in profile and "4.125" in profile  # records and milk stay
    assert tag in tags_on(text(b.get(f"/cattle?status={status}")))
    ws = load_workbook(io.BytesIO(b.get(f"/cattle/export.xlsx?status={status}").get_data())).active
    row = next(r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == tag)
    head = [c.value for c in ws[1]]
    assert (row[head.index("Status")], row[head.index("Note on sale or death")]) == (status, "Old age")
    milk = load_workbook(io.BytesIO(b.get(f"/records/milk/export.xlsx?cattle_id={cid}").get_data())).active
    assert any(r[0] == tag for r in milk.iter_rows(min_row=2, values_only=True))

    r = b.post(f"/cattle/{cid}/status", {"was": status, "status": "Active", "left_on": T.isoformat(), "left_note": "x"})
    assert r.status_code == 302
    c = q(a, "SELECT status, left_on, left_note FROM cattle WHERE id=%s", (cid,), one=True)
    assert (c["status"], c["left_on"], c["left_note"]) == ("Active", None, None)
    assert counts(a, cid) == before and herd() == (milking, reminders, register)


def test_one_animals_status_is_not_saved_over_a_change_made_meanwhile(farm):
    a = farm
    cid = animal(a, "STALE-1")
    b = login(a, "staff", "staff123")
    page = text(b.get(f"/cattle/{cid}/status"))
    assert 'name="was" value="Active"' in page
    ex(a, "UPDATE cattle SET status='Dead' WHERE id=%s", (cid,))  # someone else, meanwhile
    r = b.post(f"/cattle/{cid}/status", {"was": "Active", "status": "Sold", "left_note": "Sold to Kale"})
    assert r.status_code == 409 and "the status of STALE-1 was changed meanwhile" in text(r)
    assert q(a, "SELECT status, left_note FROM cattle WHERE id=%s", (cid,), one=True) == \
        {"status": "Dead", "left_note": None}
    assert login(a, "customer", "customer123").get(f"/cattle/{cid}/status").status_code == 403


# ---------------------------------------------------------------- many at once

def test_many_at_once_asks_first_then_saves_all_and_keeps_own_dates(farm):
    a = farm
    T = farm_today()
    old = T - timedelta(days=40)
    ids = {t: animal(a, t) for t in ("MANY-1", "MANY-2", "MANY-3")}
    ex(a, "UPDATE cattle SET status='Sold', left_on=%s, left_note='To Kale' WHERE tag_no='MANY-3'", (old,))
    ex(a, KINDS["milk"].replace("%(day)s", "%(later)s"), {"id": ids["MANY-1"], "later": T - timedelta(days=2)})
    b = login(a, "staff", "staff123")
    page = text(b.get("/cattle/status?status=&q=MANY"))
    assert tags_on(page) >= {"MANY-1", "MANY-2", "MANY-3"}
    form = {"q": "MANY", "status": "", "cid": [str(i) for i in ids.values()], "new_status": "Dead",
            "left_on": (T - timedelta(days=5)).isoformat(), "left_note": "",
            **{f"was_{i}": "Active" for i in ids.values()}, f"was_{ids['MANY-3']}": "Sold"}
    check = text(b.post("/cattle/status", form))
    assert "Change 3 animals to Dead?" in check and "Nothing has been saved yet." in check
    day = (T - timedelta(days=2))
    assert re.search(r"Last milk: [^<]*" + str(day.day), check)  # a record after the date: only a warning
    assert q(a, "SELECT count(*) AS n FROM cattle WHERE tag_no LIKE 'MANY-%%' AND status='Dead'", one=True)["n"] == 0

    r = b.post("/cattle/status", {**form, "confirm": "1"})
    assert r.status_code == 302 and "Status changed for 3 animals." in text(b.get(r.headers["Location"]))
    rows = {r["tag_no"]: r for r in q(a, "SELECT tag_no, status, left_on, left_note FROM cattle WHERE tag_no LIKE 'MANY-%%'")}
    assert {t: r["status"] for t, r in rows.items()} == {"MANY-1": "Dead", "MANY-2": "Dead", "MANY-3": "Dead"}
    assert rows["MANY-3"]["left_note"] == "To Kale"  # an empty note box never erases one
    assert q(a, "SELECT count(*) AS n FROM milk_records WHERE cattle_id=%s", (ids["MANY-1"],), one=True)["n"] == 1

    # Sold with its date and note, then Dead with both boxes empty: both kept; then Active: both emptied
    one = {"cid": [str(ids["MANY-3"])], f"was_{ids['MANY-3']}": "Dead", "new_status": "Sold", "left_on": "",
           "left_note": "", "confirm": "1"}
    ex(a, "UPDATE cattle SET left_on=%s WHERE id=%s", (old, ids["MANY-3"]))
    b.post("/cattle/status", one)
    c = q(a, "SELECT status, left_on, left_note FROM cattle WHERE id=%s", (ids["MANY-3"],), one=True)
    assert (c["status"], c["left_on"], c["left_note"]) == ("Sold", old, "To Kale")
    b.post("/cattle/status", {**one, f"was_{ids['MANY-3']}": "Sold", "new_status": "Active"})
    c = q(a, "SELECT status, left_on, left_note FROM cattle WHERE id=%s", (ids["MANY-3"],), one=True)
    assert (c["status"], c["left_on"], c["left_note"]) == ("Active", None, None)


def test_many_at_once_saves_nothing_when_one_changed_meanwhile(farm):
    a = farm
    ids = [animal(a, t) for t in ("RACE-1", "RACE-2")]
    b = login(a, "staff", "staff123")
    form = {"cid": [str(i) for i in ids], "new_status": "Sold", "left_note": "Market",
            **{f"was_{i}": "Active" for i in ids}, "confirm": "1"}
    ex(a, "UPDATE cattle SET status='Dead' WHERE id=%s", (ids[1],))
    r = b.post("/cattle/status", form)
    assert r.status_code == 409 and "the status of RACE-2 was changed meanwhile" in text(r)
    assert [c["status"] for c in q(a, "SELECT status FROM cattle WHERE id = ANY(%s) ORDER BY id", (ids,))] == \
        ["Active", "Dead"]  # all or nothing


def test_many_at_once_checks_the_form(farm):
    a = farm
    T = farm_today()
    cid = animal(a, "CHK-1", dob=T - timedelta(days=30))
    b = login(a, "staff", "staff123")
    assert "Tick at least one animal." in text(b.post("/cattle/status", {"new_status": "Sold"}))
    base = {"cid": [str(cid)], f"was_{cid}": "Active", "new_status": "Sold"}
    assert "can't be after today" in text(b.post("/cattle/status", {**base, "left_on": (T + timedelta(days=1)).isoformat()}))
    page = text(b.post("/cattle/status", {**base, "left_on": (T - timedelta(days=31)).isoformat()}))
    assert "before the date of birth of CHK-1" in page
    assert "choose one of the list" in text(b.post("/cattle/status", {**base, "new_status": "Gone"}))
    assert q(a, "SELECT status FROM cattle WHERE id=%s", (cid,), one=True)["status"] == "Active"
    c = login(a, "customer", "customer123")
    assert c.get("/cattle/status").status_code == 403 and c.post("/cattle/status", base).status_code == 403


# ---------------------------------------------------------------- delete

@pytest.mark.parametrize("kind", list(KINDS))
def test_delete_is_refused_for_an_animal_with_any_record(farm, kind):
    a = farm
    if not q(a, "SELECT 1 AS x FROM cattle WHERE tag_no='MOTHER-X'"):
        animal(a, "MOTHER-X")
    cid = animal(a, f"DEL-{kind.upper().replace(' ', '-')}")
    add(a, kind, cid)
    admin = login(a, "admin", "admin123")
    assert 'action="/cattle/%d/delete"' % cid not in text(admin.get(f"/cattle/{cid}"))  # no button on the profile
    r = admin.post(f"/cattle/{cid}/delete")
    assert r.status_code == 302 and r.headers["Location"] == f"/cattle/{cid}"
    assert "can't be deleted: it has records, calves, tasks, heats or calvings" in text(admin.get(r.headers["Location"]))
    assert q(a, "SELECT 1 AS x FROM cattle WHERE id=%s", (cid,))


def test_delete_works_for_an_animal_with_nothing(farm):
    a = farm
    cid = animal(a, "DEL-EMPTY")
    assert login(a, "staff", "staff123").post(f"/cattle/{cid}/delete").status_code == 403
    admin = login(a, "admin", "admin123")
    assert f'action="/cattle/{cid}/delete"' in text(admin.get(f"/cattle/{cid}"))
    r = admin.post(f"/cattle/{cid}/delete")
    assert r.headers["Location"] == "/cattle" and "Animal deleted." in text(admin.get("/cattle"))
    assert q(a, "SELECT 1 AS x FROM cattle WHERE id=%s", (cid,)) == []


# ---------------------------------------------------------------- the register's export and simple import

def test_the_register_import_and_export_carry_the_new_columns(farm):
    import csv
    a = farm
    T = farm_today()
    b = login(a, "staff", "staff123")
    out = io.StringIO()
    csv.writer(out).writerows([
        ["Tag number", "Sex", "Other name", "Birth time", "Status", "Date sold or died", "Note on sale or death"],
        ["IMP-1", "Female", "Tara", "5:30am", "Sold", (T - timedelta(days=3)).isoformat(), "To Jadhav"],
        ["IMP-2", "Female", "", "", "Active", (T - timedelta(days=3)).isoformat(), "ignored"],
        ["IMP-3", "Female", "", "", "Dead", (T + timedelta(days=3)).isoformat(), ""]])
    page = text(b.post("/import/lists", {"kind": "cattle", "file": (io.BytesIO(out.getvalue().encode()), "c.csv")},
                       content_type="multipart/form-data"))
    assert "Date sold or died: can't be after today." in page
    payload = re.search(r'name="payload" value="([^"]+)"', page).group(1)
    b.post("/import/confirm", {"payload": payload})
    rows = {r["tag_no"]: r for r in q(a, "SELECT tag_no, other_name, birth_time, status, left_on, left_note FROM cattle"
                                         " WHERE tag_no LIKE 'IMP-%%'")}
    assert set(rows) == {"IMP-1", "IMP-2"}  # IMP-3 has a problem: not imported
    assert (rows["IMP-1"]["other_name"], rows["IMP-1"]["birth_time"], rows["IMP-1"]["left_on"],
            rows["IMP-1"]["left_note"]) == ("Tara", "5:30am", T - timedelta(days=3), "To Jadhav")
    assert (rows["IMP-2"]["left_on"], rows["IMP-2"]["left_note"]) == (None, None)  # Active: emptied
    ws = load_workbook(io.BytesIO(b.get("/cattle/export.xlsx?status=Sold&q=IMP").get_data())).active
    head = [c.value for c in ws[1]]
    row = dict(zip(head, next(ws.iter_rows(min_row=2, values_only=True))))
    assert (row["Other name"], row["Birth time"], row["Note on sale or death"]) == ("Tara", "5:30am", "To Jadhav")
    assert row["Date sold or died"].date() == T - timedelta(days=3)
