"""Wrong data is refused on the server, with the message beside its field and what was typed kept, the same way in the
forms and in CSV imports (services/checks.py); one milk record per animal, day and session; the cart and stock."""
import csv
import html
import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from werkzeug.security import generate_password_hash

from conftest import login

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture(scope="module")
def farm(fresh_db):
    """Staff, a customer, a cow, a buffalo cow and a bull, and two products (one with 3 in stock)."""
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role in [("staff", "staff"), ("cust", "customer")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, phone, address, city, pincode, role)"
                          " VALUES (%s,%s,%s,'98220 00000','Lane 1','Sangli','416416',%s)",
                          (u, generate_password_hash(u + "123"), u.title(), role))
        add = "INSERT INTO cattle (tag_no, name, species, sex) VALUES (%s, %s, %s, %s)"
        ids["cow"] = a.ex(add, ("GIR-001", "Gauri", "Cow", "Female"))
        ids["buff"] = a.ex(add, ("MUR-002", "Kali", "Buffalo", "Female"))
        ids["bull"] = a.ex(add, ("KHL-003", "Nandi", "Bull", "Male"))
        ids["ghee"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Ghee','Ghee',500,'jar',3)")
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))  # can&#39;t → can't


def today(a):
    return a.farm_today()


def field_error(page, name):
    m = re.search(rf'<span class="field-error" id="err-{name}" role="alert">([^<]*)</span>', page)
    return m.group(1) if m else None


def count(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)["n"]


def animal(**kw):
    return {"species": "Cow", "sex": "Female", "status": "Active", "source": "Born on farm", **kw}


# ------------------------------------------------------------------ cattle form

@pytest.mark.parametrize("tag", ["gir-001", "GIR-001 ", "gir - 001", " Gir-001"])
def test_a_tag_differing_only_in_case_or_spaces_is_refused(fresh_db, farm, tag):
    b = login(fresh_db, "staff", "staff123")
    r = b.post("/cattle/new", animal(tag_no=tag, name="Copy"))
    page = text(r)
    assert r.status_code == 200 and field_error(page, "tag_no") == "Another animal already has that tag number."
    assert 'value="Copy"' in page  # what was typed is kept
    assert count(fresh_db, "SELECT COUNT(*) AS n FROM cattle WHERE name='Copy'") == 0


@pytest.mark.parametrize("field, value, message", [
    ("weight_kg", "-5", "Weight (kg): must be more than 0."),
    ("weight_kg", "0", "Weight (kg): must be more than 0."),
    ("dob", "2030-01-01", "Date of birth: can't be after today."),
    ("purchase_date", "2099-05-05", "Purchase date: can't be after today."),
])
def test_cattle_wrong_values_are_refused_beside_the_field(fresh_db, farm, field, value, message):
    b = login(fresh_db, "staff", "staff123")
    page = text(b.post("/cattle/new", animal(tag_no="BAD-1", name="Typed name", **{field: value})))
    assert field_error(page, field) == message
    assert f'name="{field}" value="{value}"' in page and 'value="Typed name"' in page
    assert 'aria-invalid="true" aria-describedby="err-' + field in page
    assert count(fresh_db, "SELECT COUNT(*) AS n FROM cattle WHERE tag_no='BAD-1'") == 0


def test_a_future_birth_date_is_refused_in_india_time(fresh_db, farm, monkeypatch):
    a = fresh_db
    # 00:30 on 1 Jan 2027 in India is still 31 Dec in UTC: 1 Jan is today, 2 Jan is the future
    monkeypatch.setattr(a, "farm_now", lambda: datetime(2027, 1, 1, 0, 30, tzinfo=IST))
    b = login(a, "staff", "staff123")
    assert field_error(text(b.post("/cattle/new", animal(tag_no="IST-2", dob="2027-01-02"))), "dob")
    r = b.post("/cattle/new", animal(tag_no="IST-1", dob="2027-01-01"))
    assert r.status_code == 302
    # 23:30 on 31 Dec in India: 1 Jan is the future
    monkeypatch.setattr(a, "farm_now", lambda: datetime(2026, 12, 31, 23, 30, tzinfo=IST))
    assert field_error(text(b.post("/cattle/new", animal(tag_no="IST-3", dob="2027-01-01"))), "dob")


def test_the_mother_must_be_a_female_and_the_father_a_male(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    page = text(b.post("/cattle/new", animal(tag_no="CALF-1", dam_id=str(farm["bull"]))))
    assert field_error(page, "dam_id") == "Mother (dam): KHL-003 is not a female."
    page = text(b.post("/cattle/new", animal(tag_no="CALF-1", sire="gir-001")))
    assert field_error(page, "sire") == "Father (sire / semen): GIR-001 is not a male."
    page = text(b.post(f"/cattle/{farm['cow']}/edit", animal(tag_no="GIR-001", dam_id=str(farm["cow"]))))
    assert field_error(page, "dam_id") == "Mother (dam): an animal can't be its own mother."
    r = b.post("/cattle/new", animal(tag_no="CALF-1", dam_id=str(farm["cow"]), sire="KHL-003"))
    assert r.status_code == 302


def test_blank_mother_father_weight_and_birth_date_are_allowed(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    r = b.post("/cattle/new", animal(tag_no="BLANK-1", dam_id="", sire="", weight_kg="", dob=""))
    assert r.status_code == 302
    r = b.post("/cattle/new", animal(tag_no="SEMEN-1", sire="Gir semen GS-118"))  # a straw, not an animal
    assert r.status_code == 302


def test_editing_an_animal_keeps_its_own_tag(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    r = b.post(f"/cattle/{farm['buff']}/edit", animal(tag_no="MUR-002", name="Kali", species="Buffalo"))
    assert r.status_code == 302


# ------------------------------------------------------------------ the same rules in a CSV import

def csv_file(rows):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


def preview(b, kind, rows):
    r = b.post("/import/lists", {"kind": kind, "file": (io.BytesIO(csv_file(rows)), "f.csv")},
               content_type="multipart/form-data")
    return text(r)


def payload(page):
    return re.search(r'name="payload" value="([^"]+)"', page).group(1)


CATTLE_HEAD = ["Tag number", "Sex", "Date of birth", "Weight (kg)", "Mother (dam)", "Father (sire / semen)"]


def test_import_check_shows_problems_first_and_leaves_out_empty_columns(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    rows = [CATTLE_HEAD, ["COL-1", "Female", "", "", "", ""], ["COL-2", "Female", "", "0", "", ""]]
    page = preview(b, "cattle", rows)
    heads = re.findall(r"<th>(.*?)</th>", page)
    assert heads[:3] == ["Row", "Problems", "Tag number *"]
    assert "Weight (kg)" in heads  # 0 is a value
    assert "Date of birth" not in heads and "Mother (dam)" not in heads
    left_out = re.search(r"Columns with nothing filled in: (.*?)</p>", page)[1]
    assert "Date of birth" in left_out and "Mother (dam)" in left_out and "Weight (kg)" not in left_out
    cells = [re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r'<tr class="row-(?:ok|bad)">.*?</tr>', page, re.S)]
    assert all(len(c) == len(heads) for c in cells)
    assert cells[1][heads.index("Weight (kg)")] == "0" and "must be more than 0" in cells[1][1]
    # the file of skipped rows still has every column, and Problems last
    done = text(b.post("/import/confirm", {"payload": payload(page)}))
    skipped = b.post("/import/skipped", {"payload": payload(done)}).get_data().decode("utf-8-sig")
    head = next(csv.reader(io.StringIO(skipped)))
    assert head[0] == "Row" and head[-1] == "Problems" and "Date of birth" in head
    # a required column is shown even when it is empty in every row
    page = preview(b, "cattle", [["Tag number", "Sex"], ["", "Female"]])
    assert "Tag number *" in re.findall(r"<th>(.*?)</th>", page)
    b.get("/lang/mr")
    assert "काहीही न भरलेले स्तंभ" in preview(b, "cattle", rows)


# ------------------------------------------------------------------ the admin's user form

TYPED = {"full_name": "Typed Name", "username": "typed", "password": "typed-secret-1", "phone": "98220 77777",
         "email": "typed@example.com", "address": "Typed lane 9", "city": "Miraj", "pincode": "416410", "active": "on"}


@pytest.mark.parametrize("wrong, field, message", [
    ({"username": "cust"}, "username", "That username is taken."),
    ({"password": "abc"}, "password", "Password must be at least 6 characters."),
    ({"pincode": "12"}, "pincode", "The pincode must be 6 digits, like 416416."),
])
def test_add_staff_keeps_what_was_typed_except_the_password(fresh_db, farm, wrong, field, message):
    a = fresh_db
    b = login(a, "admin", "admin123")
    f = {**TYPED, **wrong}
    before = count(a, "SELECT COUNT(*) AS n FROM users")
    r = b.post("/admin/users/new", f)
    page = text(r)
    assert r.status_code == 200 and field_error(page, field) == message
    assert "Please correct the fields marked below." in page
    for k in ("full_name", "username", "phone", "email", "city", "pincode"):
        assert re.search(rf'name="{k}"[^>]*value="{re.escape(f[k])}"', page), k
    assert ">Typed lane 9</textarea>" in page and re.search(r'name="active" checked', page)
    assert f["password"] not in page and not re.search(r'name="password"[^>]*value=', page)
    assert count(a, "SELECT COUNT(*) AS n FROM users") == before
    del f["active"]  # an unticked box comes back unticked
    assert not re.search(r'name="active" checked', text(b.post("/admin/users/new", f)))


def test_edit_user_keeps_what_was_typed_after_a_taken_username(fresh_db, farm):
    a = fresh_db
    b = login(a, "admin", "admin123")
    url = f"/admin/users/{farm['staff']}/edit"
    f = {k: v for k, v in TYPED.items() if k not in ("password", "active")}
    page = text(b.post(url, {**f, "username": "cust", "role": "customer"}))
    assert field_error(page, "username") == "That username is taken."
    assert 'value="Typed Name"' in page and ">Typed lane 9</textarea>" in page
    assert re.search(r'<option value="customer" selected>', page) and not re.search(r'name="active" checked', page)
    assert count(a, "SELECT COUNT(*) AS n FROM users WHERE username='staff' AND role='staff' AND active=1") == 1
    page = text(b.get(url))  # opened again: the saved details
    assert 'value="Staff"' in page and "Typed" not in page


def test_cattle_import_uses_the_same_rules(fresh_db, farm):
    b = login(fresh_db, "staff", "staff123")
    future = str(today(fresh_db) + timedelta(days=3))
    page = preview(b, "cattle", [CATTLE_HEAD,
                                 ["gir - 001", "Female", "", "", "", ""],        # GIR-001 with spaces, other case
                                 ["IMP-W", "Female", "", "0", "", ""],             # -5 is refused already as "not a number (0 or more)"
                                 ["IMP-D", "Female", future, "", "", ""],
                                 ["IMP-S", "Female", "", "", "", "MUR-002"],     # a cow as the father
                                 ["IMP-OK", "Female", "", "", "", ""]])
    assert "an animal with this tag number is already in the register" in page
    assert "Weight (kg): must be more than 0." in page
    assert "Date of birth: can't be after today." in page
    assert "Father (sire / semen): MUR-002 is not a male." in page
    assert "1 ready to import" in page


def test_cattle_import_accepts_parents_in_the_same_file_and_blank_values(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    page = preview(b, "cattle", [CATTLE_HEAD,
                                 ["FILE-COW", "Female", "", "", "", ""],
                                 ["FILE-BULL", "Male", "", "", "", ""],
                                 ["FILE-CALF", "Female", "", "", "FILE-COW", "FILE-BULL"],
                                 ["FILE-BAD", "Female", "", "", "", "FILE-COW"],  # a cow of the file as father
                                 ["FILE-BLANK", "Male", "", "", "", ""]])
    assert "4 ready to import" in page and "Father (sire / semen): FILE-COW is not a male." in page
    b.post("/import/confirm", {"payload": payload(page)})
    with a.app.app_context():
        calf = a.q("SELECT c.sire, d.tag_no AS dam FROM cattle c JOIN cattle d ON d.id=c.dam_id"
                   " WHERE c.tag_no='FILE-CALF'", one=True)
    assert (calf["dam"], calf["sire"]) == ("FILE-COW", "FILE-BULL")


MILK_HEAD = ["Tag number", "Date", "Session", "Litres"]


def test_milk_import_rules(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    t = str(today(a) - timedelta(days=40))
    with a.app.app_context():
        a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Evening', 4)",
             (farm["cow"], t))
    page = preview(b, "milk", [MILK_HEAD,
                               ["GIR-001", t, "Evening", "4"],                   # already in the register
                               ["GIR-001", t, "Morning", "3"], ["GIR-001", t, "Morning", "3.5"],  # twice in the file
                               ["MUR-002", t, "Morning", "0"], ["MUR-002", t, "Evening", "51"],
                               ["MUR-002", str(today(a) + timedelta(days=1)), "Morning", "5"],
                               ["KHL-003", t, "Morning", "5"]])
    assert "Tag GIR-001: the Evening milk record for " in page and "is already in the register" in page
    assert "appears more than once in this file" in page
    assert "Litres: must be more than 0." in page and "Litres: at most 50 litres in one session." in page
    assert "Date: can't be after today." in page
    assert "1 ready to import" in page


def test_an_import_with_a_row_saved_meanwhile_saves_nothing(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    t = str(today(a) - timedelta(days=50))
    page = preview(b, "milk", [MILK_HEAD, ["GIR-001", t, "Morning", "4"], ["MUR-002", t, "Morning", "5"]])
    assert "2 ready to import" in page
    with a.app.app_context():  # someone records Kali's milk between the preview and Confirm
        a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 5)",
             (farm["buff"], t))
    before = count(a, "SELECT COUNT(*) AS n FROM milk_records")
    # the check before saving sees it: the row is skipped, the other saved; but if the index is what refuses it
    # (a save at the very same moment), nothing at all is saved
    a_validate = a.bulk_io.validate
    try:
        a.bulk_io.validate = lambda spec, rows, found, animals, today=None, milk_taken=None: a_validate(
            spec, rows, found, animals, today, None)
        r = b.post("/import/confirm", {"payload": payload(page)})
    finally:
        a.bulk_io.validate = a_validate
    assert "Nothing was imported: a milk record in this file was saved meanwhile" in text(b.get(r.headers["Location"]))
    assert count(a, "SELECT COUNT(*) AS n FROM milk_records") == before


# ------------------------------------------------------------------ record forms

def milk_form(a, cid, **kw):
    return {"cattle_id": str(cid), "date": str(today(a) - timedelta(days=2)), "session": "Morning",
            "litres": "4.5", **kw}


def test_a_second_milk_record_for_the_same_session_is_refused_with_a_link(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    assert b.post("/records/milk/new", milk_form(a, farm["buff"])).status_code == 302
    rid = count(a, "SELECT max(id) AS n FROM milk_records WHERE cattle_id=%s", (farm["buff"],))
    page = text(b.post("/records/milk/new", milk_form(a, farm["buff"], litres="6")))
    assert "MUR-002 already has the Morning milk record for" in field_error(page, "session")
    assert f'href="/records/milk/{rid}/edit"' in page and 'value="6"' in page
    # editing that record does not clash with itself
    r = b.post(f"/records/milk/{rid}/edit", milk_form(a, farm["buff"], litres="5"))
    assert r.status_code == 302
    # the evening is another session
    assert b.post("/records/milk/new", milk_form(a, farm["buff"], session="Evening")).status_code == 302


def test_two_saves_at_the_same_moment_give_the_message_not_a_500(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    form = milk_form(a, farm["cow"], date=str(today(a) - timedelta(days=5)))
    assert b.post("/records/milk/new", form).status_code == 302
    calls = []

    def first_look_misses(*args):  # the check before saving runs before the other save is written
        calls.append(args)
        return None if len(calls) == 1 else real(*args)
    real = a._milk_taken
    monkeypatch.setattr(a, "_milk_taken", first_look_misses)
    r = b.post("/records/milk/new", {**form, "litres": "7"})
    assert r.status_code == 409 and "already has the Morning milk record" in text(r)
    assert count(a, "SELECT COUNT(*) AS n FROM milk_records WHERE cattle_id=%s AND date=%s AND session='Morning'",
                 (farm["cow"], form["date"])) == 1


def test_a_group_entry_with_one_duplicate_saves_none(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    d = str(today(a) - timedelta(days=9))
    assert b.post("/records/milk/new", milk_form(a, farm["cow"], date=d)).status_code == 302
    r = b.post("/records/milk/new", {"cattle_id": [str(farm["buff"]), str(farm["cow"])], "date": d,
                                     "session": "Morning", "litres": "3"})
    assert r.status_code == 200 and "GIR-001 already has the Morning milk record" in text(r)
    assert count(a, "SELECT COUNT(*) AS n FROM milk_records WHERE date=%s", (d,)) == 1


@pytest.mark.parametrize("kind, form, field, message", [
    ("milk", {"litres": "0"}, "litres", "Litres: must be more than 0."),
    ("milk", {"litres": "51"}, "litres", "Litres: at most 50 litres in one session."),
    ("milk", {"date": "2030-01-01"}, "date", "Date: can't be after today."),
    ("feeding", {"feed_type": "Green fodder", "quantity_kg": "0"}, "quantity_kg", "Quantity (kg): must be more than 0."),
    ("vaccinations", {"vaccine": "FMD (Foot and Mouth)", "next_due": "2020-01-01"}, "next_due",
     "Next due: can't be before the date given."),
    ("health", {"kind": "=1+1"}, "kind", "Type: choose one of the list."),
    ("breeding", {"method": "Natural service"}, "pregnancy", "Choose the pregnancy status."),
])
def test_record_rules_beside_the_field(fresh_db, farm, kind, form, field, message):
    a = fresh_db
    b = login(a, "staff", "staff123")
    date_field = {"vaccinations": "date_given"}.get(kind, "date")
    data = {"cattle_id": str(farm["cow"]), date_field: str(today(a) - timedelta(days=1)), "session": "Morning",
            "litres": "4", **form}
    before = count(a, f"SELECT COUNT(*) AS n FROM {a.RECORDS[kind]['table']}")
    r = b.post(f"/records/{kind}/new", data)
    assert r.status_code == 200, r.status_code  # never a 500
    assert field_error(text(r), field) == message
    assert count(a, f"SELECT COUNT(*) AS n FROM {a.RECORDS[kind]['table']}") == before


def test_a_dose_given_the_same_day_is_no_longer_due(fresh_db, farm):
    """D-06: a later record of the same vaccine for the same animal, even on the same day, means the dose was given;
    another vaccine or another animal does not."""
    a = fresh_db
    t = today(a)
    with a.app.app_context():
        due = a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine, next_due) VALUES (%s,%s,%s,%s)",
                   (farm["cow"], t, "HS (Haemorrhagic Septicaemia)", t))
        a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine) VALUES (%s,%s,'FMD (Foot and Mouth)')",
             (farm["cow"], t))  # another vaccine
        a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine) VALUES (%s,%s,'HS (Haemorrhagic Septicaemia)')",
             (farm["buff"], t))  # another animal
    b = login(a, "staff", "staff123")
    assert f"given={due}" in text(b.get("/records/vaccinations"))
    with a.app.app_context():
        a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine) VALUES (%s,%s,'HS (Haemorrhagic Septicaemia)')",
             (farm["cow"], t))
    assert f"given={due}" not in text(b.get("/records/vaccinations"))


# ------------------------------------------------------------------ products

@pytest.mark.parametrize("form, field, message", [
    ({"name": ""}, "name", "Name: required."),
    ({"price": "-10"}, "price", "Price: must be more than 0."),
    ({"price": "0"}, "price", "Price: must be more than 0."),
    ({"stock": "-5"}, "stock", "Stock: can't be less than 0."),
    ({"category": "Not a category"}, "category", "Category: choose one of the list."),
])
def test_product_rules_beside_the_field(fresh_db, farm, form, field, message):
    a = fresh_db
    b = login(a, "admin", "admin123")  # only the admin adds products
    data = {"name": "Typed ghee", "category": "Ghee", "price": "500", "unit": "jar", "stock": "2", **form}
    before = count(a, "SELECT COUNT(*) AS n FROM products")
    page = text(b.post("/admin/products/new", data))
    assert field_error(page, field) == message
    if field != "name":
        assert 'value="Typed ghee"' in page
    assert count(a, "SELECT COUNT(*) AS n FROM products") == before


# ------------------------------------------------------------------ the cart and the stock

def cart_qty(b, pid):
    with b.client.session_transaction() as s:
        return s.get("cart", {}).get(str(pid), 0)


def test_the_cart_never_holds_more_than_the_stock(fresh_db, farm):
    a = fresh_db
    b = login(a, "cust", "cust123")
    pid = farm["ghee"]  # 3 in stock
    b.post(f"/cart/add/{pid}", {"qty": "2"})
    assert cart_qty(b, pid) == 2
    r = b.post(f"/cart/add/{pid}", {"qty": "2"})  # 4 in all: too many
    assert cart_qty(b, pid) == 2
    assert "Only 3 of Ghee in stock; 2 already in your cart." in text(b.get(r.headers["Location"]))
    assert cart_qty(b, pid) == 2 and b.post(f"/cart/add/{pid}", {"qty": "0"}).status_code == 302
    assert cart_qty(b, pid) == 2
    # Update quantities: 10 is refused, the cart keeps what fits
    r = b.post("/cart", {f"qty_{pid}": "10", "action": "update"})
    assert cart_qty(b, pid) == 2 and "Only 3 of Ghee in stock." in text(b.get(r.headers["Location"]))
    b.post("/cart", {f"qty_{pid}": "3", "action": "update"})
    assert cart_qty(b, pid) == 3
    # the check at checkout stays: stock sold meanwhile
    with a.app.app_context():
        a.ex("UPDATE products SET stock=1 WHERE id=%s", (pid,))
    r = b.post("/cart", {f"qty_{pid}": "3", "action": "checkout", "phone": "98220 00000", "address": "Lane 1"})
    assert count(a, "SELECT COUNT(*) AS n FROM orders") == 0
    with a.app.app_context():
        a.ex("UPDATE products SET stock=3 WHERE id=%s", (pid,))


def orders_and_stock(a, pid):
    with a.app.app_context():
        return (a.q("SELECT COUNT(*) AS n FROM orders", one=True)["n"],
                a.q("SELECT stock FROM products WHERE id=%s", (pid,), one=True)["stock"])


def set_stock(a, pid, n):
    with a.app.app_context():
        a.ex("UPDATE products SET stock=%s WHERE id=%s", (n, pid))


CHECKOUT = {"action": "checkout", "phone": "98220 00000", "address": "Lane 1"}


@pytest.mark.parametrize("left", [1, 0])
def test_place_order_with_too_little_stock_orders_nothing_and_cuts_the_cart(fresh_db, farm, left):
    """The jars are in the cart, then sold to someone else before Place order: nothing is ordered, no stock is taken,
    the cart is cut to what is left (or the product taken out), the customer is told, and must press Place order
    again."""
    a, pid = fresh_db, farm["ghee"]
    set_stock(a, pid, 3)
    b = login(a, "cust", "cust123")
    b.post("/cart", {f"qty_{pid}": "0", "action": "update"})  # an empty cart to start
    b.post(f"/cart/add/{pid}", {"qty": "3"})
    set_stock(a, pid, left)
    before = orders_and_stock(a, pid)
    r = b.post("/cart", {f"qty_{pid}": "3", **CHECKOUT})
    assert r.headers["Location"].endswith("/cart")  # back to the cart, not to an order
    page = text(b.get("/cart"))
    assert orders_and_stock(a, pid) == before  # no order, stock unchanged
    assert "Not enough stock for: Ghee" in page
    assert "Nothing was ordered yet. Check your cart and press Place order again." in page
    if left:
        assert "Ghee: only 1 in stock, so your cart now has 1." in page and cart_qty(b, pid) == 1
        r = b.post("/cart", {f"qty_{pid}": "1", f"price_{pid}": "500", **CHECKOUT})  # pressed again: now it is ordered
        assert "/orders/" in r.headers["Location"]
        assert orders_and_stock(a, pid) == (before[0] + 1, 0)
    else:
        assert "Ghee is out of stock and was taken out of your cart." in page and cart_qty(b, pid) == 0
    set_stock(a, pid, 3)


def test_the_last_jar_sold_in_the_same_instant_orders_nothing(fresh_db, farm, monkeypatch):
    """The locked check at checkout: another customer takes the stock between the first check and the lock."""
    a, pid = fresh_db, farm["ghee"]
    set_stock(a, pid, 3)
    b = login(a, "cust", "cust123")
    b.post("/cart", {f"qty_{pid}": "0", "action": "update"})
    b.post(f"/cart/add/{pid}", {"qty": "2"})
    real = a._cart_lines

    def someone_else_buys(*args):
        lines = real(*args)
        set_stock(a, pid, 1)  # after this request's first look at the stock, before its lock
        return lines
    monkeypatch.setattr(a, "_cart_lines", someone_else_buys)
    before = orders_and_stock(a, pid)
    r = b.post("/cart", {f"qty_{pid}": "2", **CHECKOUT})
    monkeypatch.undo()
    assert r.headers["Location"].endswith("/cart")
    assert orders_and_stock(a, pid) == (before[0], 1)  # no order; only the other customer's jars left the stock
    page = text(b.get("/cart"))
    assert "Ghee: only 1 in stock, so your cart now has 1." in page and cart_qty(b, pid) == 1
    assert "press Place order again" in page
    set_stock(a, pid, 3)
