"""Task review: only the admin plans and assigns; staff see and submit only their own tasks; the admin approves
or sends back with a remark; every step is kept in the task's history."""
import io
import re
from datetime import timedelta

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from conftest import Browser, login


@pytest.fixture(scope="module")
def farm(fresh_db):
    """Two staff members (Ravi, Sita), a customer and a cow."""
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, name, role in [("ravi", "Ravi Patil", "staff"), ("sita", "Sita Jadhav", "staff"),
                              ("cust", "Cust Omer", "customer")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
                          (u, generate_password_hash(u + "123"), name, role))
        ids["cow"] = a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('COW-1', 'Gauri', 'Cow', 'Female')")
    return ids


def admin(a):
    return login(a, "admin", "admin123")


def user(a, name):
    return login(a, name, name + "123")


def page(b, url):
    r = b.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return r.get_data(as_text=True)


def one(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)


def history(a, tid):
    with a.app.app_context():
        return [(e["action"], e["note"]) for e in
                a.q("SELECT action, note FROM task_events WHERE task_id=%s ORDER BY created_at, id", (tid,))]


def new_task(a, title, assigned=None, **form):
    """The admin creates a task (due today, about the cow unless told otherwise); returns its id."""
    data = {"kind": "other", "title": title, "due_date": a.farm_today().isoformat(), "repeat": "none", **form}
    if assigned:
        data["assigned_to"] = str(assigned)
    r = admin(a).post("/tasks/new", data)
    assert r.status_code == 302
    return one(a, "SELECT id FROM tasks WHERE title=%s ORDER BY id DESC LIMIT 1", (title,))["id"]


# ------------------------------------------------------------------ who may do what

def test_permissions_on_every_route(fresh_db, farm):
    a = fresh_db
    tid = new_task(a, "Mend the gate", farm["ravi"], cattle_id=str(farm["cow"]))
    gets = ["/tasks", f"/tasks/{tid}", "/tasks/new", f"/tasks/{tid}/edit", "/tasks/export.xlsx"]
    posts = [f"/tasks/{tid}/{x}" for x in ("submit", "approve", "rework", "delete")]

    nobody = Browser(a.app.test_client())
    for url in gets:
        assert "/login" in nobody.get(url).headers["Location"], url

    cust = user(a, "cust")
    for url in gets:
        assert cust.get(url).status_code == 403, url
    for url in posts:
        assert cust.post(url, {"remark": "x"}).status_code == 403, url

    ravi = user(a, "ravi")
    assert ravi.get("/tasks").status_code == 200 and ravi.get(f"/tasks/{tid}").status_code == 200
    for url in ("/tasks/new", f"/tasks/{tid}/edit", "/tasks/export.xlsx"):
        assert ravi.get(url).status_code == 403, url
    for url in posts[1:]:  # approve, rework, delete: the admin's
        assert ravi.post(url, {"remark": "x"}).status_code == 403, url
    assert ravi.post("/tasks/new", {"title": "Mine", "kind": "other", "due_date": "2026-12-30"}).status_code == 403
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (tid,))["status"] == "Assigned"  # nothing changed

    boss = admin(a)
    for url in gets:
        assert boss.get(url).status_code == 200, url
    assert boss.post(posts[0]).status_code == 403  # the admin reviews; tasks are not handed in to them
    # staff see no buttons to plan, edit or delete
    html = page(ravi, "/tasks")
    assert "/tasks/new" not in html and f"/tasks/{tid}/edit" not in html and f"/tasks/{tid}/delete" not in html
    assert "/tasks/new" not in page(ravi, "/dashboard") and "/tasks/new" not in page(ravi, f"/cattle/{farm['cow']}")


def test_staff_see_only_their_own_tasks(fresh_db, farm):
    a = fresh_db
    mine = new_task(a, "Ravi brushes the cow", farm["ravi"], cattle_id=str(farm["cow"]))
    theirs = new_task(a, "Sita brushes the cow", farm["sita"], cattle_id=str(farm["cow"]))
    ravi = user(a, "ravi")
    for url in ("/tasks", "/dashboard", f"/cattle/{farm['cow']}", "/calendar"):
        html = page(ravi, url)
        assert "Ravi brushes the cow" in html and "Sita brushes the cow" not in html, url
    assert ravi.get(f"/tasks/{theirs}").status_code == 404
    assert ravi.post(f"/tasks/{theirs}/submit").status_code == 404
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (theirs,))["status"] == "Assigned"
    # the record form ignores someone else's task
    assert "Doing task" not in page(ravi, f"/records/health/new?task={theirs}")
    # the menu count is Ravi's own: his two tasks due today
    assert re.search(r'title="sent back, due today or overdue">2<', page(ravi, "/cattle"))
    boss = page(admin(a), "/tasks?tab=assigned")
    assert "Ravi brushes the cow" in boss and "Sita brushes the cow" in boss
    only_sita = page(admin(a), f"/tasks?tab=assigned&staff={farm['sita']}")
    assert "Sita brushes the cow" in only_sita and "Ravi brushes the cow" not in only_sita
    assert mine


# ------------------------------------------------------------------ the review

def test_rework_twice_then_approve(fresh_db, farm):
    a = fresh_db
    tid = new_task(a, "Clean the shed", farm["ravi"])
    ravi, boss = user(a, "ravi"), admin(a)
    status = lambda: one(a, "SELECT status FROM tasks WHERE id=%s", (tid,))["status"]  # noqa: E731

    r = ravi.post(f"/tasks/{tid}/submit", {"note": "Done in the morning", "back": f"/tasks/{tid}"},
                  follow_redirects=True)
    assert "Submitted for approval: Clean the shed." in r.get_data(as_text=True) and status() == "Submitted"
    assert "Clean the shed" in page(boss, "/tasks?tab=submitted")

    r = boss.post(f"/tasks/{tid}/rework", {"remark": "  "}, follow_redirects=True)  # a remark is required
    assert "Write a remark" in r.get_data(as_text=True) and status() == "Submitted"

    boss.post(f"/tasks/{tid}/rework", {"remark": "Corners still dirty"})
    assert status() == "Rework"
    mine = page(ravi, "/tasks")
    assert "Needs rework" in mine and "Corners still dirty" in mine and f'href="/tasks/{tid}">Submit again' in mine
    detail = page(ravi, f"/tasks/{tid}")
    assert 'class="flash error remark-box"' in detail and "Corners still dirty" in detail
    assert "need rework" in page(ravi, "/dashboard")

    ravi.post(f"/tasks/{tid}/submit", {"note": "Cleaned the corners"})
    boss.post(f"/tasks/{tid}/rework", {"remark": "Use disinfectant"})
    ravi.post(f"/tasks/{tid}/submit", {"note": "Disinfected"})
    assert status() == "Submitted"
    r = boss.post(f"/tasks/{tid}/approve", {"note": "Good work", "back": "/tasks"}, follow_redirects=True)
    assert "Approved: Clean the shed." in r.get_data(as_text=True) and status() == "Done"
    t = one(a, "SELECT * FROM tasks WHERE id=%s", (tid,))
    assert t["approved_at"] and t["submitted_by"] == farm["ravi"]
    assert t["approved_by"] == one(a, "SELECT id FROM users WHERE username='admin'")["id"]

    assert history(a, tid) == [("create", None), ("assign", "Ravi Patil"), ("submit", "Done in the morning"),
                               ("rework", "Corners still dirty"), ("submit", "Cleaned the corners"),
                               ("rework", "Use disinfectant"), ("submit", "Disinfected"), ("approve", "Good work")]
    detail = page(ravi, f"/tasks/{tid}")
    shown = [detail.index(x) for x in ("Done in the morning", "Corners still dirty", "Cleaned the corners",
                                       "Use disinfectant", "Disinfected", "Good work")]
    assert shown == sorted(shown)  # the history in order, on the task page
    assert f"/tasks/{tid}/approve" not in detail and f"/tasks/{tid}/submit" not in detail  # done: nothing left
    assert boss.get(f"/tasks/{tid}/edit").status_code == 302  # an approved task is not changed


def test_double_clicks_do_nothing_twice(fresh_db, farm):
    a = fresh_db
    tid = new_task(a, "Weekly hoof check", farm["ravi"], repeat="weekly")
    ravi, boss = user(a, "ravi"), admin(a)
    ravi.post(f"/tasks/{tid}/submit")
    r = ravi.post(f"/tasks/{tid}/submit", follow_redirects=True)
    assert "already submitted" in r.get_data(as_text=True)
    boss.post(f"/tasks/{tid}/approve")
    r = boss.post(f"/tasks/{tid}/approve", follow_redirects=True)
    assert "not waiting for review" in r.get_data(as_text=True)
    assert [x for x, _ in history(a, tid)] == ["create", "assign", "submit", "approve"]
    repeats = one(a, "SELECT COUNT(*) AS n, MIN(assigned_to) AS who, MIN(status) AS st FROM tasks"
                     " WHERE title='Weekly hoof check' AND id<>%s", (tid,))
    assert (repeats["n"], repeats["who"], repeats["st"]) == (1, farm["ravi"], "Assigned")  # one repeat, for Ravi


def test_record_task_reworked_without_a_second_record(fresh_db, farm):
    a = fresh_db
    tid = new_task(a, "Deworm Gauri", farm["ravi"], kind="health", item="Deworming", cattle_id=str(farm["cow"]))
    ravi, boss = user(a, "ravi"), admin(a)
    count = lambda: one(a, "SELECT COUNT(*) AS n FROM health_records WHERE cattle_id=%s", (farm["cow"],))["n"]  # noqa: E731
    before = count()
    assert "Doing task Deworm Gauri" in page(ravi, f"/records/health/new?task={tid}")
    ravi.post("/records/health/new", {"task": str(tid), "cattle_id": str(farm["cow"]),
                                      "date": a.farm_today().isoformat(), "kind": "Deworming",
                                      "task_note": "Gave 10 ml"})
    assert count() == before + 1
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (tid,))["status"] == "Submitted"
    boss.post(f"/tasks/{tid}/rework", {"remark": "Write the medicine in the record"})
    assert "Doing task" not in page(ravi, f"/records/health/new?task={tid}")  # no second record from the task
    detail = page(ravi, f"/tasks/{tid}")
    assert "Put the record right first" in detail and 'name="note"' in detail
    r = ravi.post(f"/tasks/{tid}/submit", {"note": "Medicine added to the record"})
    assert r.status_code == 302 and "/records/" not in r.headers["Location"]  # submitted here, not via the form
    assert count() == before + 1
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (tid,))["status"] == "Submitted"


def test_reinseminate_goes_to_the_admin_to_assign(fresh_db, farm):
    a = fresh_db
    T = a.farm_today()
    with a.app.app_context():
        bid = a.ex("INSERT INTO breedings (cattle_id, date, method, pregnancy, expected_calving)"
                   " VALUES (%s, %s, 'Artificial insemination', 'Pending', %s)",
                   (farm["cow"], T - timedelta(days=21), T + timedelta(days=262)))
    ravi, boss = user(a, "ravi"), admin(a)
    ravi.post(f"/breeding/{bid}/heat", {"seen": "yes"})
    t = one(a, "SELECT * FROM tasks WHERE title='Re-inseminate' ORDER BY id DESC LIMIT 1")
    assert (t["status"], t["assigned_to"]) == ("Unassigned", None)
    assert "Re-inseminate" in page(boss, "/tasks?tab=to_assign")
    assert f'href="/tasks/{t["id"]}"' not in page(ravi, "/tasks")  # not his until assigned
    boss.post(f"/tasks/{t['id']}/edit", {"kind": "breeding", "item": "Artificial insemination", "title": "Re-inseminate",
                                         "due_date": T.isoformat(), "repeat": "none", "cattle_id": str(farm["cow"]),
                                         "assigned_to": str(farm["ravi"])})
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (t["id"],))["status"] == "Assigned"
    assert "Re-inseminate" in page(ravi, "/tasks")
    form = page(ravi, f"/records/breeding/new?task={t['id']}")
    assert "Doing task Re-inseminate" in form and '<option value="Artificial insemination" selected>' in form
    ravi.post("/records/breeding/new", {"task": str(t["id"]), "cattle_id": str(farm["cow"]), "date": T.isoformat(),
                                        "method": "Artificial insemination", "pregnancy": "Pending"})
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (t["id"],))["status"] == "Submitted"  # not Done yet
    assert [x for x, _ in history(a, t["id"])] == ["create", "assign", "submit"]


# ------------------------------------------------------------------ counts, export, Marathi

def test_dashboard_counts_per_role(fresh_db, farm):
    a = fresh_db
    with a.app.app_context():
        q = lambda sql, *args: a.q(sql, args, one=True)["n"]  # noqa: E731
        review = q("SELECT COUNT(*) AS n FROM tasks WHERE status='Submitted'")
        to_assign = q("SELECT COUNT(*) AS n FROM tasks WHERE status='Unassigned'")
        ravi_open = q("SELECT COUNT(*) AS n FROM tasks WHERE assigned_to=%s AND status IN ('Assigned','Rework')",
                      farm["ravi"])
    boss = page(admin(a), "/dashboard")
    assert f'<span class="k">Waiting for review</span><span class="v">{review}</span>' in boss
    if to_assign:
        assert f"{to_assign} to assign" in boss
    assert "My tasks" not in boss
    ravi = page(user(a, "ravi"), "/dashboard")
    assert f'<span class="k">My tasks</span><span class="v">{ravi_open}</span>' in ravi
    assert "Waiting for review" not in ravi


def test_export_follows_the_tab_and_staff(fresh_db, farm):
    r = admin(fresh_db).get(f"/tasks/export.xlsx?tab=done&staff={fresh_db_staff(fresh_db, 'ravi')}")
    assert r.status_code == 200 and "tasks-done-" in r.headers["Content-Disposition"]
    ws = load_workbook(io.BytesIO(r.get_data())).active
    header = [c.value for c in ws[1]]
    assert header == ["Due", "Task", "What", "Animals", "Assigned to", "Status", "Submitted", "Approved",
                      "Approved by", "Last remark"]
    got = {row[1]: row for row in ws.iter_rows(min_row=2, values_only=True)}
    shed = got["Clean the shed"]
    assert shed[4] == "Ravi Patil" and shed[5] == "Done" and shed[9] == "Use disinfectant" and shed[7] is not None
    assert all(row[5] == "Done" and row[4] == "Ravi Patil" for row in got.values())


def fresh_db_staff(a, username):
    return one(a, "SELECT id FROM users WHERE username=%s", (username,))["id"]


def test_marathi(fresh_db, farm):
    ravi = user(fresh_db, "ravi")
    ravi.get("/lang/mr")
    assert "करायची कामे" in page(ravi, "/tasks")
    boss = admin(fresh_db)
    boss.get("/lang/mr")
    html = page(boss, "/tasks")
    assert "द्यायची बाकी" in html and "तपासणीसाठी सादर" in html and "पुन्हा करायचे" in html


# ------------------------------------------------------------------ staff who leave (last: it removes Sita)

def test_tasks_of_staff_who_leave_go_back_to_assign(fresh_db, farm):
    a = fresh_db
    todo = new_task(a, "Sita feeds the calves", farm["sita"])
    handed_in = new_task(a, "Sita sweeps", farm["sita"])
    user(a, "sita").post(f"/tasks/{handed_in}/submit")
    r = admin(a).post(f"/admin/users/{farm['sita']}/delete")
    assert r.status_code == 302
    gone = one(a, "SELECT status, assigned_to FROM tasks WHERE id=%s", (todo,))
    assert gone == {"status": "Unassigned", "assigned_to": None}
    assert history(a, todo)[-1] == ("assign", None)
    assert one(a, "SELECT status FROM tasks WHERE id=%s", (handed_in,))["status"] == "Submitted"  # still reviewed
    # a staff member disabled by the admin: the same
    with a.app.app_context():
        temp = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('temp', 'x', 'Temp', 'staff')")
    t2 = new_task(a, "Temp waters the plants", temp)
    admin(a).post(f"/admin/users/{temp}/edit", {"username": "temp", "full_name": "Temp", "role": "staff"})  # not active
    assert one(a, "SELECT status, assigned_to FROM tasks WHERE id=%s", (t2,)) == {"status": "Unassigned",
                                                                                   "assigned_to": None}
