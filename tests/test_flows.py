"""Part 3 of the audit fixes: small flows. Profile saves all or nothing; Tasks opens on the tab with work; a record
edit returns to the filtered list; return addresses stay inside the app; an account that is kept says why instead
of offering Remove; a visitor is told to log in; a failed login keeps the username."""
import html
import re

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from conftest import Browser, beside, farm_today, login


def text(r):
    return html.unescape(r.get_data(as_text=True))


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        add = "INSERT INTO users (username, password_hash, full_name, role, phone, address, city, pincode)" \
              " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        for name, role in (("staff", "staff"), ("asha", "customer"), ("bhim", "customer"), ("chetan", "customer")):
            ids[name] = a.ex(add, (name, generate_password_hash(name + "123"), name.title(), role, "98220 11111",
                                   "Main road", "Sangli", "416416"))
        a.ex("INSERT INTO orders (user_id, status, total) VALUES (%s, 'Delivered', 120)", (ids["asha"],))
        a.ex("INSERT INTO milk_payments (customer_id, date, amount, mode) VALUES (%s, %s, 500, 'UPI')",
             (ids["bhim"], farm_today()))
        ids["cow"] = a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('GIR-7', 'Gauri', 'Cow', 'Female')")
        ids["milk"] = a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 5)",
                           (ids["cow"], farm_today()))
    return ids


def user_row(a, uid):
    with a.app.app_context():
        return a.q("SELECT * FROM users WHERE id=%s", (uid,), one=True)


# ------------------------------------------------------------------ profile: all or nothing (C-27)

def test_a_wrong_current_password_saves_nothing(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    form = {"full_name": "Staff Changed", "phone": "99999 00000", "old_password": "wrong", "new_password": "newpass1"}
    r = b.post("/profile", form)
    page = text(r)
    assert r.status_code == 200 and "Nothing was saved: please correct the fields marked below." in page
    assert '<span class="field-error" id="err-old_password" role="alert">Current password is wrong.</span>' in page
    assert 'aria-invalid="true" aria-describedby="err-old_password"' in page
    assert 'value="Staff Changed"' in page and 'value="99999 00000"' in page  # what was typed comes back
    u = user_row(a, farm["staff"])
    assert (u["full_name"], u["phone"]) == ("Staff", "98220 11111")  # nothing saved
    assert check_password_hash(u["password_hash"], "staff123")


def test_a_short_new_password_saves_nothing_and_a_good_one_saves_everything(fresh_db, farm):
    a = fresh_db
    b = login(a, "chetan", "chetan123")
    base = {"full_name": "Chetan K", "phone": "98220 22222", "address": "Main road", "city": "Sangli",
            "pincode": "416416", "old_password": "chetan123"}
    page = text(b.post("/profile", {**base, "new_password": "abc"}))
    assert 'id="err-new_password" role="alert">New password must be at least 6 characters.' in page
    assert user_row(a, farm["chetan"])["full_name"] == "Chetan"
    r = b.post("/profile", {**base, "new_password": "chetan456"}, follow_redirects=True)
    assert "Profile saved." in text(r)
    u = user_row(a, farm["chetan"])
    assert (u["full_name"], u["phone"]) == ("Chetan K", "98220 22222") and check_password_hash(u["password_hash"],
                                                                                               "chetan456")
    page = text(b.post("/profile", {**base, "old_password": "", "pincode": "4161"}))  # a bad pincode, beside its field
    assert 'id="err-pincode" role="alert">The pincode must be 6 digits, like 416416.' in page
    assert user_row(a, farm["chetan"])["pincode"] == "416416"
    with a.app.app_context():
        a.ex("UPDATE users SET full_name='Chetan', password_hash=%s WHERE id=%s",
             (generate_password_hash("chetan123"), farm["chetan"]))


def test_the_profile_problems_are_in_marathi_too(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    b.get("/lang/mr")
    page = text(b.post("/profile", {"full_name": "Staff", "old_password": "wrong", "new_password": "newpass1"}))
    assert "काहीही जतन झाले नाही" in page and "सध्याचा पासवर्ड चुकीचा आहे." in page
    b.get("/lang/en")


# ------------------------------------------------------------------ tasks: the first tab with work (T-01, D-04)

def open_tab(page):
    return re.search(r'class="on" aria-current="page">([^(<]+)\(', page)[1].strip()


def test_tasks_open_on_the_first_tab_with_work(fresh_db, farm):
    a = fresh_db
    admin = login(a, "admin", "admin123")
    assert open_tab(text(admin.get("/tasks"))) == "Submitted for review"  # nothing anywhere: as before
    with a.app.app_context():
        todo = a.ex("INSERT INTO tasks (title, kind, due_date, status) VALUES ('Fix the fence', 'other', %s,"
                    " 'Unassigned')", (farm_today(),))
    page = text(admin.get("/tasks"))
    assert open_tab(page) == "To assign" and "Fix the fence" in page
    assert 'href="/tasks/export.xlsx?tab=to_assign"' in page  # the export follows the open tab
    with a.app.app_context():
        done = a.ex("INSERT INTO tasks (title, kind, due_date, assigned_to, status) VALUES ('Clean the shed', 'other',"
                    " %s, %s, 'Submitted')", (farm_today(), farm["staff"]))
    assert open_tab(text(admin.get("/tasks"))) == "Submitted for review"  # review first
    assert open_tab(text(admin.get("/tasks?tab=all"))) == "All"  # a tab asked for is kept
    dash = text(admin.get("/dashboard"))
    assert re.search(r'<a class="tile" href="/tasks"><span class="k">Waiting for review</span>', dash)  # D-04
    with a.app.app_context():
        a.ex("DELETE FROM tasks WHERE id IN (%s, %s)", (todo, done))


# ------------------------------------------------------------------ records: back to the filtered list (R-04)

def test_a_record_edit_returns_to_the_filtered_list(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    listing = f"/records/milk?cattle_id={farm['cow']}&from={farm_today()}"
    page = b.get(listing).get_data(as_text=True)
    edit = re.search(rf'href="(/records/milk/{farm["milk"]}/edit\?[^"]+)"', page)[1].replace("&amp;", "&")
    assert "back=" in edit
    form = text(b.get(edit))
    assert f'name="back" value="{listing}"' in form
    r = b.post(edit, {"cattle_id": str(farm["cow"]), "date": str(farm_today()), "session": "Morning", "litres": "6",
                      "back": listing})
    assert r.status_code == 302 and r.headers["Location"].endswith(listing)


# ------------------------------------------------------------------ return addresses stay inside the app

@pytest.mark.parametrize("url, kept", [("/records/milk?cattle_id=1", True), ("//evil.example", False),
                                       ("/\\evil.example", False), ("https://evil.example/x", False),
                                       ("javascript:alert(1)", False), ("/ok\r\nSet-Cookie: x", False),
                                       ("http://localhost/cattle?q=gir", True)])
def test_safe_local_url(fresh_db, url, kept):
    with fresh_db.app.test_request_context("/", base_url="http://localhost"):
        got = fresh_db.safe_local_url(url, "/default")
    assert (got != "/default") == kept, got
    if kept:
        assert got.startswith("/") and not got.startswith("//")


def test_login_language_and_deletes_never_send_you_to_another_site(fresh_db, farm):
    a = fresh_db
    b = Browser(a.app.test_client())
    b.get("/login")
    r = b.post("/login?next=//evil.example", {"username": "staff", "password": "staff123"})
    assert r.status_code == 302 and r.headers["Location"] == "/"
    for nxt in ("https://evil.example", "/\\evil.example", "/cattle?q=gir"):
        loc = b.get(f"/lang/en?next={nxt}").headers["Location"]
        assert loc == ("/cattle?q=gir" if nxt.startswith("/c") else "/"), (nxt, loc)
    with a.app.app_context():
        rid = a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Evening', 2)",
                   (farm["cow"], farm_today()))
    r = b.post(f"/records/milk/{rid}/delete", {}, headers={"Referer": "https://evil.example/x"})
    assert r.headers["Location"] == "/records/milk"


# ------------------------------------------------------------------ users: why an account is kept (U-06)

def test_a_kept_account_says_why_instead_of_offering_remove(fresh_db, farm):
    a = fresh_db
    admin = login(a, "admin", "admin123")
    users = text(admin.get("/admin/users?role=customer"))

    def row(name):
        return re.search(rf"<tr>(?:(?!</tr>).)*{name}(?:(?!</tr>).)*</tr>", users, re.S)[0]
    assert "Kept: orders" in row("Asha") and f"/admin/users/{farm['asha']}/delete" not in row("Asha")
    assert "Kept: milk bills" in row("Bhim") and f"/admin/users/{farm['bhim']}/delete" not in row("Bhim")
    assert f"/admin/users/{farm['chetan']}/delete" in row("Chetan") and "Kept:" not in row("Chetan")
    form = text(admin.get(f"/admin/users/{farm['asha']}/edit"))
    assert "Kept: orders" in form and 'form="remove-user"' not in form and 'id="remove-user"' not in form
    assert 'form="remove-user"' in text(admin.get(f"/admin/users/{farm['chetan']}/edit"))
    r = admin.post(f"/admin/users/{farm['asha']}/delete", {}, follow_redirects=True)  # the server still refuses
    assert "so the account is kept for the order history" in text(r) and user_row(a, farm["asha"]) is not None
    admin.get("/lang/mr")
    assert "ठेवले: ऑर्डर" in text(admin.get("/admin/users?role=customer"))
    admin.get("/lang/en")


# ------------------------------------------------------------------ logging in (P-01, V-12)

def test_a_visitor_is_told_to_log_in(fresh_db):
    b = Browser(fresh_db.app.test_client())
    r = b.get("/dashboard", follow_redirects=True)
    assert "/login" in r.request.path and "Please log in to continue." in text(r)
    b.get("/lang/mr")
    assert "पुढे जाण्यासाठी कृपया लॉग इन करा." in text(b.get("/cattle", follow_redirects=True))
    b.get("/lang/en")
    r = b.get("/farm/milk", headers={"Accept": "application/json"})  # an inline button: no message left waiting
    assert r.status_code == 302
    assert "Please log in to continue." not in text(b.get("/login"))


def test_a_failed_login_keeps_the_username(fresh_db, farm):
    b = Browser(fresh_db.app.test_client())
    b.get("/login")
    page = text(b.post("/login", {"username": " staff ", "password": "nope"}))
    assert "Wrong username or password, or the account is disabled." in beside(page, "password")
    assert '<input name="username" value="staff" required>' in page
    assert re.search(r'<input name="password" type="password" required autofocus[^>]*>', page)  # straight to the password
    assert '<input name="username" value="" required autofocus>' in text(b.get("/login"))
