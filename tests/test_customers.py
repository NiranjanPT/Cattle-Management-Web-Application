"""Customers' address, city and pincode: sign-up, profile, and the admin's filters and sorting."""
import re
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import Browser, beside, farm_today, login


@pytest.fixture(scope="module")
def town(fresh_db):
    """Staff and five customers in four towns, two with orders."""
    a, ids = fresh_db, {}
    with a.app.app_context():
        ids["staff"] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('staff', %s, 'Staff', 'staff')",
                            (generate_password_hash("staff123"),))
        for u, name, city, pin in [("asha", "Asha Kulkarni", "Pune", "411038"), ("bala", "Bala Joshi", "Pune", "411001"),
                                   ("chitra", "Chitra More", "Sangli", "416416"), ("deepak", "Deepak Pawar", "Miraj", "416410"),
                                   ("esha", "Esha Shah", None, None)]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode)"
                          " VALUES (%s,%s,%s,'customer','Main road',%s,%s)", (u, generate_password_hash(u + "123"), name, city, pin))
        for u in ("asha", "chitra"):
            a.ex("INSERT INTO orders (user_id, total, address) VALUES (%s, 100, 'Main road')", (ids[u],))
    return ids


def text(r):
    return r.get_data(as_text=True)


def names(page):
    """Customer names in the order the Users list shows them."""
    return re.findall(r'<tr><td class="title">([A-Z][a-z]+ [A-Z][a-z]+)</td>', page)


def sign_up(b, **fields):
    form = {"full_name": "Kiran Patil", "username": "kiran", "password": "kiran123", "phone": "98220 11111",
            "address": "Plot 4, Vishrambag", "city": "Sangli", "pincode": "416416"}
    return b.post("/register", {**form, **fields})


def user(a, username):
    with a.app.app_context():
        return a.q("SELECT * FROM users WHERE username=%s", (username,), one=True)


# ------------------------------------------------------------------ signing up and the profile

def test_sign_up_takes_address_city_and_pincode(fresh_db, town):
    b = Browser(fresh_db.app.test_client())
    b.get("/register")
    form = text(b.get("/register"))
    for field in ('name="address"', 'name="city"', 'name="pincode"'):
        assert re.search(field + r'[^>]*required', form), field
    r = sign_up(b, username="navi", city="  navi   mumbai ", pincode="400 703")
    assert r.status_code == 302
    u = user(fresh_db, "navi")
    assert (u["address"], u["city"], u["pincode"], u["role"]) == ("Plot 4, Vishrambag", "Navi Mumbai", "400703", "customer")


@pytest.mark.parametrize("fields, message", [
    ({"city": ""}, "Please enter your city."),
    ({"pincode": ""}, "Please enter your pincode."),
    ({"address": "  "}, "Please enter your address."),
    ({"pincode": "12345"}, "The pincode must be 6 digits, like 416416."),
    ({"pincode": "041641"}, "The pincode must be 6 digits, like 416416."),
    ({"pincode": "41641a"}, "The pincode must be 6 digits, like 416416."),
])
def test_sign_up_refuses_a_missing_or_wrong_address(fresh_db, town, fields, message):
    b = Browser(fresh_db.app.test_client())
    b.get("/register")
    page = text(sign_up(b, username="wrong", **fields))
    assert message in beside(page, *fields) and user(fresh_db, "wrong") is None
    assert 'value="Kiran Patil"' in page  # what was typed stays
    assert ("Plot 4, Vishrambag" in page) == ("address" not in fields)


def test_a_customer_keeps_city_and_pincode_on_the_profile(fresh_db, town):
    b = login(fresh_db, "esha", "esha123")
    profile = {"full_name": "Esha Shah", "address": "Main road"}
    r = b.post("/profile", profile, follow_redirects=True)
    assert "Please enter your city." in beside(text(r), "city") and "Please enter your pincode." in beside(text(r), "pincode")
    assert user(fresh_db, "esha")["city"] is None
    b.post("/profile", {**profile, "city": "kolhapur", "pincode": "416 003"})
    assert (user(fresh_db, "esha")["city"], user(fresh_db, "esha")["pincode"]) == ("Kolhapur", "416003")
    staff = login(fresh_db, "staff", "staff123")  # staff may leave them blank
    assert "Profile saved." in text(staff.post("/profile", {"full_name": "Staff"}, follow_redirects=True))


# ------------------------------------------------------------------ the admin's filters and sorting

def test_admin_filters_customers_by_city_and_pincode(fresh_db, town):
    admin = login(fresh_db, "admin", "admin123")
    page = text(admin.get("/admin/users?role=customer&city=pune"))  # any case
    assert sorted(names(page)) == ["Asha Kulkarni", "Bala Joshi"] and "2 accounts" in page
    assert re.search(r'<option value="Pune" selected>Pune \(2\)</option>', page)  # the city list counts them
    assert sorted(names(text(admin.get("/admin/users?role=customer&pincode=416")))) == [  # a whole district
        "Chitra More", "Deepak Pawar", "Esha Shah"]
    assert names(text(admin.get("/admin/users?role=customer&pincode=416%20416"))) == ["Chitra More"]
    assert names(text(admin.get("/admin/users?role=customer&q=sangli"))) == ["Chitra More"]  # search finds the city
    # a city in the list is a link to everyone there
    assert 'href="/admin/users?role=customer&amp;city=Sangli"' in text(admin.get("/admin/users?role=customer"))


def test_admin_sorts_customers(fresh_db, town):
    admin = login(fresh_db, "admin", "admin123")
    by = lambda sort: names(text(admin.get(f"/admin/users?role=customer&sort={sort}")))  # noqa: E731
    # by now: Esha moved to Kolhapur 416003 (profile test) and Kiran Patil signed up in Navi Mumbai 400703
    assert by("city") == ["Esha Shah", "Deepak Pawar", "Kiran Patil", "Asha Kulkarni", "Bala Joshi", "Chitra More"]
    assert by("pincode") == ["Kiran Patil", "Bala Joshi", "Asha Kulkarni", "Esha Shah", "Deepak Pawar", "Chitra More"]
    assert by("name") == sorted(by("name"))
    assert by("new")[0] == "Kiran Patil" and by("old")[-1] == "Kiran Patil"  # the newest account
    # a filter and a sort together, kept by the role tabs and the page links
    page = text(admin.get("/admin/users?role=customer&city=Pune&sort=name"))
    assert names(page) == ["Asha Kulkarni", "Bala Joshi"]
    assert 'href="/admin/users?city=Pune&amp;sort=name"' in page  # the All tab keeps them
    staff = login(fresh_db, "staff", "staff123")
    assert staff.get("/admin/users?city=Pune").status_code == 403  # only admins


def test_orders_by_the_customers_city(fresh_db, town):
    staff = login(fresh_db, "staff", "staff123")
    page = text(staff.get("/admin/orders?city=Sangli"))
    assert "Chitra More" in page and "Asha Kulkarni" not in page and "416416" in page
    assert "Asha Kulkarni" in text(staff.get("/admin/orders?pincode=411"))
    assert "No orders found." in text(staff.get("/admin/orders?city=Miraj"))
    assert 'name="city"' in text(staff.get("/admin/orders"))  # the filters are staff's, not on a customer's own list
    my_orders = text(login(fresh_db, "asha", "asha123").get("/orders"))
    assert 'name="city"' not in my_orders and 'class="tabs' not in my_orders


def test_the_cart_fills_in_the_delivery_address(fresh_db, town):
    """Milk is delivered, so its cart fills in the customer's address; products alone are collected at the farm and
    ask for none."""
    b = login(fresh_db, "chitra", "chitra123")
    with fresh_db.app.app_context():
        pid = fresh_db.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Ghee', 'Ghee', 500, 'jar', 5)")
        milk = fresh_db.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Cow milk', 'Milk', 0, 'litre', 0)")
        fresh_db.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 90, '2026-01-01')", (milk,))
    b.post(f"/cart/add/{pid}", {"qty": "1"})
    page = text(b.get("/cart"))
    assert 'name="address"' not in page and "<b>Collect at the farm.</b>" in page and "Your details" in page
    b.post(f"/cart/add/{milk}", {"qty": "1"})
    page = text(b.get("/cart"))
    assert "Main road\nSangli - 416416</textarea>" in page and "Delivery details" in page
    assert "Your other products come with the milk." in page and "Collect at the farm." not in page
    with fresh_db.app.app_context():
        fresh_db.ex("UPDATE products SET active=0 WHERE id IN (%s, %s)", (pid, milk))


# ------------------------------------------------------------------ the expected delivery date

def order_row(a, oid):
    with a.app.app_context():
        return a.q("SELECT status, expected_delivery FROM orders WHERE id=%s", (oid,), one=True)


def test_confirming_an_order_needs_an_expected_delivery_date(fresh_db, town):
    a, staff = fresh_db, login(fresh_db, "admin", "admin123")  # only the admin confirms orders
    today = farm_today()
    with a.app.app_context():
        oid = a.ex("INSERT INTO orders (user_id, total, address) VALUES (%s, 250, 'Main road')", (town["bala"],))
    url = f"/admin/orders/{oid}/status"
    assert 'name="expected_delivery"' in text(staff.get("/admin/orders"))
    assert 'name="expected_delivery"' in text(staff.get(f"/orders/{oid}"))

    r = staff.post(url, {"status": "Confirmed"}, follow_redirects=True)
    assert "Please enter the expected delivery date" in text(r) and order_row(a, oid)["status"] == "Pending"
    r = staff.post(url, {"status": "Confirmed", "expected_delivery": "not a date"}, follow_redirects=True)
    assert "Please enter the expected delivery date" in text(r) and order_row(a, oid)["status"] == "Pending"
    r = staff.post(url, {"status": "Confirmed", "expected_delivery": str(today - timedelta(days=2))}, follow_redirects=True)
    assert "cannot be in the past" in text(r) and order_row(a, oid)["status"] == "Pending"

    when = today + timedelta(days=3)
    r = staff.post(url, {"status": "Confirmed", "expected_delivery": str(when)}, follow_redirects=True)
    assert f"approved: expected delivery {when:%d %b %Y}" in text(r)
    assert order_row(a, oid) == {"status": "Confirmed", "expected_delivery": when}

    later = today + timedelta(days=5)  # staff can change it
    staff.post(url, {"status": "Confirmed", "expected_delivery": str(later)})
    assert order_row(a, oid)["expected_delivery"] == later
    with a.app.app_context():  # a date that has since passed can stay when the order is saved again
        a.ex("UPDATE orders SET expected_delivery=%s WHERE id=%s", (today - timedelta(days=2), oid))
    staff.post(url, {"status": "Confirmed", "expected_delivery": str(today - timedelta(days=2))})
    assert order_row(a, oid)["status"] == "Confirmed"
    staff.post(url, {"status": "Confirmed", "expected_delivery": str(later)})


def test_customer_sees_the_expected_delivery_date(fresh_db, town):
    a, staff = fresh_db, login(fresh_db, "admin", "admin123")  # only the admin confirms orders
    customer = login(a, "deepak", "deepak123")
    with a.app.app_context():
        oid = a.ex("INSERT INTO orders (user_id, total, address) VALUES (%s, 250, 'Main road')", (town["deepak"],))
    when = farm_today() + timedelta(days=2)
    shown = f"{when:%a %d %b %Y}"
    assert shown not in text(customer.get("/orders"))  # pending: no date yet
    assert "Expected delivery</dt>" not in text(customer.get(f"/orders/{oid}"))
    staff.post(f"/admin/orders/{oid}/status", {"status": "Confirmed", "expected_delivery": str(when)})
    assert shown in text(customer.get("/orders"))
    detail = text(customer.get(f"/orders/{oid}"))
    assert f"Expected delivery</dt><dd><b>{shown}</b>" in detail and 'name="expected_delivery"' not in detail
    staff.post(f"/admin/orders/{oid}/status", {"status": "Delivered"})  # no date needed; it is no longer "expected"
    assert order_row(a, oid) == {"status": "Delivered", "expected_delivery": when}
    assert shown not in text(customer.get("/orders"))


def test_an_order_can_be_confirmed_with_delivery_unavailable(fresh_db, town):
    a, staff = fresh_db, login(fresh_db, "admin", "admin123")  # only the admin confirms orders
    customer = login(a, "deepak", "deepak123")
    with a.app.app_context():
        oid = a.ex("INSERT INTO orders (user_id, total, address) VALUES (%s, 90, 'Main road')", (town["deepak"],))
    url = f"/admin/orders/{oid}/status"
    r = staff.post(url, {"status": "Confirmed", "delivery_unavailable": "1"}, follow_redirects=True)
    assert f"Order #{oid} approved: delivery unavailable." in text(r)
    assert order_row(a, oid) == {"status": "Confirmed", "expected_delivery": None}
    assert "Expected delivery</dt><dd><b>Delivery unavailable</b>" in text(customer.get(f"/orders/{oid}"))
    assert re.search(r'<td class="nw" data-label="[^"]+">Delivery unavailable</td>', text(customer.get("/orders")))
    when = farm_today() + timedelta(days=4)  # later a date is given: it replaces "unavailable"
    staff.post(url, {"status": "Confirmed", "expected_delivery": str(when)})
    assert order_row(a, oid)["expected_delivery"] == when
    detail = text(customer.get(f"/orders/{oid}"))
    assert f"<b>{when:%a %d %b %Y}</b>" in detail and "<b>Delivery unavailable</b>" not in detail
    staff.post(url, {"status": "Confirmed", "delivery_unavailable": "1", "expected_delivery": str(when)})  # tick wins
    assert order_row(a, oid)["expected_delivery"] is None


def test_there_is_no_home_delivery_switch(fresh_db, town):
    """Milk is always delivered and other products always collected at the farm: the owner's on/off switch is gone,
    no page says home delivery is unavailable, and the old saved setting makes no difference."""
    a, admin, staff = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "staff", "staff123")
    customer = login(a, "chitra", "chitra123")
    visitor = Browser(a.app.test_client())
    gone = ("Start accepting home delivery", "Stop home delivery", "No home delivery", "We are accepting home delivery",
            "सध्या घरपोच सेवा उपलब्ध नाही", "घरपोच सेवा सुरू करा", "घरपोच सेवा बंद करा", "/admin/home-delivery")
    note = "Milk is delivered to your home, morning or evening. Other products: collect them at the farm."
    pages = [(visitor, u) for u in ("/", "/products", "/about", "/contact")] + \
            [(customer, u) for u in ("/shop", "/cart", "/orders")] + [(b, "/admin/orders") for b in (admin, staff)]
    for setting in ("off", "on", None):
        with a.app.app_context():
            if setting:
                a.get_db().execute("INSERT INTO settings (key, value) VALUES ('home_delivery', %s) ON CONFLICT (key)"
                                   " DO UPDATE SET value=EXCLUDED.value", (setting,))
            else:
                a.get_db().execute("DELETE FROM settings WHERE key='home_delivery'")
        for lang in ("en", "mr"):
            for b, u in pages:
                b.get(f"/lang/{lang}")
                page = text(b.get(u))
                assert not any(g in page for g in gone), (setting, lang, u)
        for b, _u in pages:
            b.get("/lang/en")
        assert note in text(visitor.get("/")) and note in text(customer.get("/shop"))
    for b in (admin, staff, customer):
        assert b.post("/admin/home-delivery", {"value": "on"}).status_code in (404, 405)
    # an old home-delivery order still waits with its old choice: "Delivery unavailable", ticked at first
    assert re.search(r'name="delivery_unavailable" value="1" checked', text(admin.get("/admin/orders?status=Pending")))
