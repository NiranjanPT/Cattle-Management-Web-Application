"""MILK_PLAN.md step 2b: ordering milk once, and the staff limits on products and orders.

A. Order once: the shop never shows, checks or takes stock for milk (other products keep their stock). Litres in half
   litres, one day and Morning/Evening for all milk in the cart. A price changed since the cart was shown: the new one
   is shown and nothing is ordered. Hidden milk or milk with no price cannot be ordered; old carts open. Home delivery
   off: the customer confirms collecting the order from the farm. The order waits (Pending); a double click makes one.
B. Only the admin adds products, changes prices, and confirms or cancels orders. Staff change stock and mark confirmed
   orders delivered. The server refuses the rest.

The farm's clock is fixed (app.farm_now replaced) at 10 Dec 2026, 10:00 India time; the cutoff is 8:30 PM.
Cow milk: ₹90 a litre from 1 Dec, ₹95 from 15 Dec. Buffalo milk: ₹70. The tests run in order and build on each other.
"""
import re
import threading
from datetime import date, datetime
from decimal import Decimal

import pytest
from werkzeug.security import generate_password_hash

from conftest import beside, login

IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
D = Decimal
DAY = "2026-12-16"  # a Wednesday: cow milk ₹95


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name in [("staff", "staff", "Ravi Staff"), ("meera", "customer", "Meera Kale"),
                              ("gopal", "customer", "Gopal Rao")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Plot 4, Vishrambag','Sangli','416416','98220 11111')",
                          (u, generate_password_hash(u + "123"), name, role))
        for key, name, cat, price, stock, active in [
                ("cow", "Cow milk", "Milk", 1, 0, 1), ("buffalo", "Buffalo milk", "Milk", 1, 0, 1),
                ("hidden", "Old milk", "Milk", 60, 0, 0), ("unpriced", "New milk", "Milk", 80, 0, 1),
                ("ghee", "Bilona ghee", "Ghee", 110, 50, 1)]:
            ids[key] = a.ex("INSERT INTO products (name, category, price, unit, stock, active) VALUES"
                            " (%s,%s,%s,%s,%s,%s)", (name, cat, price, "litre" if cat == "Milk" else "jar", stock, active))
        for key, price, start in [("cow", 90, "2026-12-01"), ("cow", 95, "2026-12-15"), ("buffalo", 70, "2026-12-01"),
                                  ("hidden", 60, "2026-12-01")]:
            a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s,%s,%s)",
                 (ids[key], price, start))
    return ids


@pytest.fixture(autouse=True)
def clock(fresh_db, monkeypatch):
    def set_to(when):
        now = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        monkeypatch.setattr(fresh_db, "farm_now", lambda: now)
    set_to("2026-12-10 10:00")
    return set_to


def text(r):
    return r.get_data(as_text=True)


def one(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)


def rows(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args)


def follow(b, r):
    assert r.status_code == 302, r.status_code
    return text(b.get(r.headers["Location"]))


def orders(a):
    return one(a, "SELECT COUNT(*) n FROM orders")["n"]


def stock(a, pid):
    return one(a, "SELECT stock FROM products WHERE id=%s", (pid,))["stock"]


def session_of(b):
    with b.client.session_transaction() as s:
        return {k: s.get(k) for k in ("cart", "milk_cart", "milk_when")}


def empty(b):
    with b.client.session_transaction() as s:
        for k in ("cart", "milk_cart", "milk_when"):
            s.pop(k, None)


def cart_form(b):
    """What the cart page sends back: the prices it shows, the newest order number and the quantity boxes."""
    page = text(b.get("/cart"))
    return {**dict(re.findall(r'<input type="hidden" name="(price_\d+|last_order)" value="([^"]*)"', page)),
            **dict(re.findall(r'name="((?:qty|litres)_\d+)" value="([^"]*)"', page))}


DETAILS = {"phone": "98220 11111", "address": "Plot 4, Vishrambag"}


def place(b, day=DAY, slot="Evening", **extra):
    """As a customer without JavaScript: choose the day (Update quantities shows its prices), then Place order."""
    b.post("/cart", {**cart_form(b), "action": "update", "milk_date": day, "milk_slot": slot})
    return b.post("/cart", {**cart_form(b), "action": "checkout", "milk_date": day, "milk_slot": slot, **DETAILS,
                            **extra})


def last_order(a):
    return one(a, "SELECT * FROM orders ORDER BY id DESC LIMIT 1")


def items(a, oid):
    return [(i["name"], i["qty"], i["price"]) for i in rows(a, "SELECT * FROM order_items WHERE order_id=%s ORDER BY id",
                                                            (oid,))]


# ------------------------------------------------------------------ A. the shop: litres, no stock

def test_the_shop_shows_milk_with_litres_and_order_once_and_never_its_stock(fresh_db, farm):
    meera = login(fresh_db, "meera", "meera123")
    page = text(meera.get("/shop"))
    cow = re.search(r"Cow milk</h2>.*?</form>", page, re.S)[0]
    assert "Order once" in cow and 'name="qty" value="1" min="0.5" max="50" step="0.5"' in cow and "data-stepper" in cow
    assert "stock" not in cow.lower() and "₹90.00" in cow  # stock 0, still for sale
    ghee = re.search(r"Bilona ghee</h2>.*?</form>", page, re.S)[0]
    assert "50 in stock" in ghee and "Add to cart" in ghee
    assert "Old milk" not in page  # not available
    site = text(meera.get("/products"))
    card = re.search(r"Cow milk</h2>.*?</form>", site, re.S)[0]  # litres, Order once and Subscribe (GET: no csrf)
    assert '<form method="get" action="/shop"' in card and "Order once" in card and 'formaction="/milk/new"' in card
    assert "Out of stock" not in card and 'name="csrf"' not in card
    meera.get("/lang/mr")
    assert "एकदाच ऑर्डर करा" in text(meera.get("/shop"))
    meera.get("/lang/en")


def test_order_once_puts_half_litres_in_the_cart_up_to_50(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    cow = farm["cow"]
    page = follow(meera, meera.post(f"/cart/add/{cow}", {"qty": "1.5"}))
    assert "Added 1.5 L of Cow milk to your cart." in page and "Cart (1)" in page  # a milk line counts as one
    assert session_of(meera)["milk_cart"] == {str(cow): "1.5"} and not session_of(meera)["cart"]
    for qty in ("0.25", "0", "abc", "-1", "51"):
        page = follow(meera, meera.post(f"/cart/add/{cow}", {"qty": qty}))
        assert "Choose 0.5 to 50 litres, in steps of half a litre." in page, qty
    page = follow(meera, meera.post(f"/cart/add/{cow}", {"qty": "49"}))
    assert "At most 50 L of each milk per order: your cart already has 1.5 L." in page
    meera.get("/lang/mr")
    page = follow(meera, meera.post(f"/cart/add/{cow}", {"qty": "0.3"}))
    assert "0.5 ते 50 लिटर निवडा, अर्ध्या लिटरच्या टप्प्याने." in page
    meera.get("/lang/en")
    assert session_of(meera)["milk_cart"] == {str(cow): "1.5"}
    assert stock(a, cow) == 0
    # hidden or unpriced milk is refused at the door too
    assert meera.post(f"/cart/add/{farm['hidden']}", {"qty": "1"}).status_code == 404
    page = follow(meera, meera.post(f"/cart/add/{farm['unpriced']}", {"qty": "1"}))
    assert "Price not set yet for New milk." in page
    empty(meera)


def test_the_cart_has_one_day_and_one_morning_or_evening_for_all_its_milk(fresh_db, farm, clock):
    meera = login(fresh_db, "meera", "meera123")
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "2"})
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    page = text(meera.get("/cart"))
    assert page.count('name="milk_date"') == 1 and page.count('name="milk_slot"') == 2
    assert '<input name="milk_date" value="2026-12-11" type="date" min="2026-12-11" max="2027-03-10" required>' in page
    assert "From Fri 11 Dec. Orders for tomorrow close at 8:30 PM." in page
    assert "₹90.00 / litre" in page and "₹180.00" in page and "₹250.00" in page  # 2 × 90 + 1 × 70
    assert 'data-prices="[[&#34;2026-12-01&#34;, &#34;90.00&#34;], [&#34;2026-12-15&#34;, &#34;95.00&#34;]]"' in page
    # the price follows the day: without JavaScript, Update quantities shows it
    meera.post("/cart", {"action": "update", "milk_date": DAY, "milk_slot": "Morning", f"litres_{farm['cow']}": "2.5"})
    page = text(meera.get("/cart"))
    assert "₹95.00 / litre" in page and "₹237.50" in page and 'value="Morning" checked' in page
    assert session_of(meera)["milk_when"] == {"date": DAY, "slot": "Morning"}
    assert session_of(meera)["milk_cart"][str(farm["cow"])] == "2.5"
    # litres in half litres; 0 takes the milk out
    r = meera.post("/cart", {"action": "update", f"litres_{farm['cow']}": "2.2"})
    assert "Choose 0.5 to 50 litres, in steps of half a litre." in follow(meera, r)
    meera.post("/cart", {"action": "update", f"litres_{farm['buffalo']}": "0"})
    assert set(session_of(meera)["milk_cart"]) == {str(farm["cow"])}
    # after the cutoff, tomorrow can no longer be chosen
    clock("2026-12-10 21:00")
    assert 'min="2026-12-12"' in text(meera.get("/cart"))
    meera.get("/lang/mr")
    page = text(meera.get("/cart"))
    assert "दुधाचा दिवस" in page and "सकाळ की संध्याकाळ" in page and "₹95.00 / लिटर" in page
    meera.get("/lang/en")
    empty(meera)


@pytest.mark.parametrize("when, day, slot, field, message", [
    ("2026-12-10 10:00", DAY, "", "milk_slot", "Choose Morning or Evening."),
    ("2026-12-10 10:00", DAY, "Night", "milk_slot", "Choose Morning or Evening."),
    ("2026-12-10 10:00", "", "Morning", "milk_date", "Choose the day for your milk."),
    ("2026-12-10 10:00", "2026-12-10", "Morning", "milk_date", "Choose a day from 11 Dec 2026."),
    ("2026-12-10 10:00", "2026-12-01", "Morning", "milk_date", "Choose a day from 11 Dec 2026."),
    ("2026-12-10 21:00", "2026-12-11", "Morning", "milk_date",
     "Milk for tomorrow can be ordered until 8:30 PM. Choose a later day."),
    ("2026-12-10 10:00", "2027-03-11", "Morning", "milk_date", "Milk can be ordered at most 90 days ahead."),
])
def test_the_milk_day_and_slot_are_checked_at_place_order(fresh_db, farm, clock, when, day, slot, field, message):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    clock(when)
    before = orders(a)
    r = place(meera, day=day, slot=slot)
    assert r.status_code == 200 and beside(text(r), field) == message
    assert orders(a) == before
    empty(meera)


def test_the_cutoff_message_in_marathi(fresh_db, farm, clock):
    meera = login(fresh_db, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    clock("2026-12-10 21:00")
    meera.get("/lang/mr")
    page = text(place(meera, day="2026-12-11", slot=""))
    assert beside(page, "milk_date") == "उद्याचे दूध रात्री 8:30 पर्यंत ऑर्डर करता येते. नंतरचा दिवस निवडा."
    assert beside(page, "milk_slot") == "सकाळ किंवा संध्याकाळ निवडा."
    meera.get("/lang/en")
    empty(meera)


# ------------------------------------------------------------------ A. placing the order

def test_milk_and_ghee_make_one_waiting_order_and_only_ghee_stock_is_taken(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "1.5"})
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "2"})
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "2"})
    cart = text(meera.get("/cart"))
    assert 'name="bill_with_milk"' not in cart and "The order waits for the farm to approve it." in cart
    assert 'name="pickup"' not in cart  # milk is always delivered: nothing to tick
    r = place(meera, notes="Ring twice")
    page = follow(meera, r)
    o = last_order(a)
    assert r.headers["Location"] == f"/orders/{o['id']}"
    assert (o["status"], o["milk_slot"], o["expected_delivery"], o["farm_pickup"], o["bill_with_milk"]) == \
        ("Pending", "Evening", date(2026, 12, 16), 0, 0)
    assert items(a, o["id"]) == [("Bilona ghee", D(2), D("110.00")), ("Cow milk", D("1.5"), D("95.00")),
                                 ("Buffalo milk", D(2), D("70.00"))]
    assert o["total"] == D("502.50")  # 220 + 142.50 + 140
    assert stock(a, farm["ghee"]) == 48 and stock(a, farm["cow"]) == 0 and stock(a, farm["buffalo"]) == 0
    assert f"Order #{o['id']} placed. We will confirm it soon." in page
    assert "Milk on Wed 16 Dec 2026, Evening. The order waits for the farm&#39;s approval." in page
    assert "Milk day</dt><dd><b>Wed 16 Dec 2026, Evening</b>" in page and "Collect from the farm" not in page
    assert session_of(meera) == {"cart": {}, "milk_cart": None, "milk_when": None}
    meera.get("/lang/mr")
    page = text(meera.get(f"/orders/{o['id']}"))
    assert "दुधाचा दिवस" in page and "संध्याकाळ" in page
    meera.get("/lang/en")


def test_a_changed_price_is_shown_and_nothing_is_ordered(fresh_db, farm):
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    empty(meera)
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    meera.post("/cart", {**cart_form(meera), "action": "update", "milk_date": DAY, "milk_slot": "Morning"})
    shown = cart_form(meera)  # the page the customer looks at
    admin.post("/admin/milk/prices", {"product_id": farm["buffalo"], "price": "72", "effective_from": DAY,
                                      "confirm": f"{DAY}|72.00"})
    admin.post(f"/admin/products/{farm['ghee']}/edit", {"name": "Bilona ghee", "category": "Ghee", "price": "120",
                                                        "unit": "jar", "stock": str(stock(a, farm["ghee"])), "active": "on"})
    before, ghee = orders(a), stock(a, farm["ghee"])
    r = meera.post("/cart", {**shown, "action": "checkout", "milk_date": DAY, "milk_slot": "Morning", **DETAILS})
    assert r.headers["Location"] == "/cart"
    page = text(meera.get("/cart"))
    assert "The price of Buffalo milk is now ₹72.00." in page and "The price of Bilona ghee is now ₹120.00." in page
    assert "Nothing was ordered yet. Check your cart and press Place order again." in page
    assert orders(a) == before and stock(a, farm["ghee"]) == ghee
    # a page that sends no price is refused the same way
    boxes = {k: v for k, v in shown.items() if not k.startswith("price_")}
    r = meera.post("/cart", {**boxes, "action": "checkout", "milk_date": DAY, "milk_slot": "Morning", **DETAILS})
    assert r.headers["Location"] == "/cart" and orders(a) == before
    # in Marathi
    admin.post("/admin/milk/prices", {"product_id": farm["buffalo"], "price": "73", "effective_from": DAY,
                                      "confirm": f"{DAY}|73.00"})
    meera.get("/lang/mr")
    r = meera.post("/cart", {**cart_form(meera), "price_%d" % farm["buffalo"]: "72.00", "action": "checkout",
                             "milk_date": DAY, "milk_slot": "Morning", **DETAILS})
    assert "Buffalo milk ची किंमत आता ₹73.00 आहे." in follow(meera, r)
    meera.get("/lang/en")
    # pressed again with the new prices: ordered at them
    follow(meera, place(meera, slot="Morning"))
    assert orders(a) == before + 1
    assert items(a, last_order(a)["id"]) == [("Bilona ghee", D(1), D("120.00")), ("Buffalo milk", D(1), D("73.00"))]
    with a.app.app_context():
        a.ex("DELETE FROM milk_prices WHERE product_id=%s AND effective_from=%s", (farm["buffalo"], DAY))


def test_hidden_or_unpriced_milk_is_named_and_cannot_be_ordered_and_old_carts_open(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    with meera.client.session_transaction() as s:  # a cart from before this update: milk in whole numbers, no day
        s["cart"] = {str(farm["unpriced"]): 2, str(farm["ghee"]): 1}
        s["milk_cart"] = {str(farm["hidden"]): "1"}
    r = meera.get("/cart")
    assert r.status_code == 200
    page = text(r)
    assert "New milk <span class=\"badge bad\">Cannot be ordered now: Price not set yet" in page
    assert "Old milk <span class=\"badge bad\">Cannot be ordered now: Not for sale" in page
    assert session_of(meera)["milk_cart"] == {str(farm["hidden"]): "1", str(farm["unpriced"]): "2"}
    assert session_of(meera)["cart"] == {str(farm["ghee"]): 1}  # milk moved out of the old cart
    before = orders(a)
    page = text(place(meera))
    assert "New milk cannot be ordered now (Price not set yet). Remove it from your cart to order the rest." in page
    assert "Old milk cannot be ordered now (Not for sale)." in page
    assert orders(a) == before
    meera.post(f"/cart/remove/{farm['unpriced']}")
    meera.post(f"/cart/remove/{farm['hidden']}")
    follow(meera, place(meera))  # the rest is ordered
    assert orders(a) == before + 1 and items(a, last_order(a)["id"]) == [("Bilona ghee", D(1), D("120.00"))]
    # milk hidden after the cart was shown
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    meera.post("/cart", {**cart_form(meera), "action": "update", "milk_date": DAY, "milk_slot": "Morning"})
    shown = cart_form(meera)
    with a.app.app_context():
        a.ex("UPDATE products SET active=0 WHERE id=%s", (farm["buffalo"],))
    r = meera.post("/cart", {**shown, "action": "checkout", "milk_date": DAY, "milk_slot": "Morning", **DETAILS})
    assert "Buffalo milk cannot be ordered now (Not for sale)." in text(r) and orders(a) == before + 1
    with a.app.app_context():
        a.ex("UPDATE products SET active=1 WHERE id=%s", (farm["buffalo"],))
    with meera.client.session_transaction() as s:
        s["milk_cart"] = {str(farm["hidden"]): "1"}
    meera.get("/lang/mr")
    assert "आता ऑर्डर करता येत नाही: विक्रीसाठी नाही" in text(meera.get("/cart"))
    meera.get("/lang/en")
    empty(meera)


def test_milk_is_delivered_products_alone_are_collected_and_both_come_with_the_milk(fresh_db, farm):
    """No switch: milk is always delivered home (the address needed, nothing to tick); an order with milk and
    products comes whole with the milk; products alone are collected at the farm (no address needed)."""
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    # milk alone
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "1"})
    page = text(meera.get("/cart"))
    assert "Delivered to your home, morning or evening." in page and 'name="pickup"' not in page
    assert "Your other products come with the milk." not in page and "No home delivery" not in page
    before = orders(a)
    page = text(meera.post("/cart", {**cart_form(meera), "action": "checkout", "milk_date": DAY, "milk_slot": "Evening",
                                      "phone": DETAILS["phone"], "address": ""}))
    assert beside(page, "address") == "Please enter the delivery address." and orders(a) == before  # a missing address
    page = follow(meera, place(meera))
    o = last_order(a)
    assert (o["farm_pickup"], o["milk_slot"], o["address"]) == (0, "Evening", DETAILS["address"])
    assert "Home delivery" in page and "Collect from the farm" not in page and "You will collect" not in page
    # milk and ghee together: one delivered order
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "1"})
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    assert "Your other products come with the milk." in text(meera.get("/cart"))
    follow(meera, place(meera))
    o = last_order(a)
    assert (o["farm_pickup"], o["milk_slot"]) == (0, "Evening") and len(items(a, o["id"])) == 2
    # ghee alone: collected at the farm, no address asked or needed
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    page = text(meera.get("/cart"))
    assert "<b>Collect at the farm.</b>" in page and 'href="/contact"' in page and 'name="address"' not in page
    assert "Pay when you collect. Phone is required." in page
    page = follow(meera, meera.post("/cart", {**cart_form(meera), "action": "checkout", "phone": DETAILS["phone"]}))
    o = last_order(a)
    assert (o["farm_pickup"], o["milk_slot"], o["expected_delivery"], o["address"]) == (1, None, None, None)
    assert "You will collect the order at the farm. The farm gives you the day and time when it approves it." in page
    assert "<b>Collect from the farm</b>" in page and "Total (pay when you collect)" in page
    meera.get("/lang/mr")
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    page = text(meera.get("/cart"))
    assert "फार्मवरून घेऊन जा." in page and "घेऊन जाताना पैसे द्या. फोन आवश्यक आहे." in page
    meera.get("/lang/en")
    empty(meera)


def test_a_double_click_makes_one_order(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    meera.post("/cart", {**cart_form(meera), "action": "update", "milk_date": DAY, "milk_slot": "Morning"})
    with meera.client.session_transaction() as s:
        saved = dict(s)  # the cookie both clicks carry
    form = {**cart_form(meera), "action": "checkout", "milk_date": DAY, "milk_slot": "Morning", **DETAILS}
    before = orders(a)
    first = meera.post("/cart", form)
    with meera.client.session_transaction() as s:  # the second click carries the same cart as the first
        s.update(saved)
    second = meera.post("/cart", form)
    assert orders(a) == before + 1
    oid = last_order(a)["id"]
    assert first.headers["Location"] == second.headers["Location"] == f"/orders/{oid}"
    assert f"Order #{oid} is already placed." in text(meera.get(second.headers["Location"]))
    # an old page sent after the cart changed is not a double click: nothing is ordered, the customer checks again
    with meera.client.session_transaction() as s:
        s.update(saved)
        s["milk_cart"] = {str(farm["buffalo"]): "2"}
    r = meera.post("/cart", {k: v for k, v in form.items() if not k.startswith("litres_")})
    assert r.headers["Location"] == "/cart" and orders(a) == before + 1
    assert "An order was placed since this page was opened. Check your cart and press Place order again." in follow(meera, r)
    empty(meera)


def test_two_clicks_at_the_same_moment_make_one_order(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "3"})
    meera.post("/cart", {**cart_form(meera), "action": "update", "milk_date": DAY, "milk_slot": "Evening"})
    form = {**cart_form(meera), "action": "checkout", "milk_date": DAY, "milk_slot": "Evening", **DETAILS}
    with meera.client.session_transaction() as s:
        form["csrf"] = s["csrf"]
    cookie = meera.client.get_cookie("session").value
    clients = [a.app.test_client() for _ in range(2)]
    for c in clients:
        c.set_cookie("session", cookie)
    start, answers = threading.Barrier(2), []

    def click(c):
        start.wait()
        answers.append(c.post("/cart", data=form).status_code)
    before = orders(a)
    threads = [threading.Thread(target=click, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == [302, 302] and orders(a) == before + 1


def test_an_order_with_milk_is_paid_on_delivery_never_on_the_milk_bill(fresh_db, farm):
    a, admin, gopal = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "gopal", "gopal123")
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["gopal"], "product_id": farm["cow"], "qty": "1",
                                                 "frequency": "daily", "slot": "Morning", "start_date": "2026-12-11"})
    gopal.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    assert 'name="bill_with_milk"' in text(gopal.get("/cart"))  # ghee alone: the tick is offered
    gopal.post(f"/cart/add/{farm['buffalo']}", {"qty": "1"})
    page = text(gopal.get("/cart"))
    assert 'name="bill_with_milk"' not in page and "Pay on delivery. Phone and address are required." in page
    follow(gopal, place(gopal, bill_with_milk="1"))
    assert last_order(a)["bill_with_milk"] == 0
    # a subscriber's ghee "with my milk": delivered with the subscription, so the address is needed; not ticked, it
    # is collected at the farm like anyone's
    gopal.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    page = text(gopal.get("/cart"))
    assert "Deliver with my milk and add to my monthly bill" in page and "Needed when it comes with your milk." in page
    before = orders(a)
    page = text(gopal.post("/cart", {**cart_form(gopal), "action": "checkout", "phone": DETAILS["phone"], "address": "",
                                      "bill_with_milk": "1"}))
    assert beside(page, "address") == "Please enter the delivery address." and orders(a) == before
    follow(gopal, gopal.post("/cart", {**cart_form(gopal), "action": "checkout", **DETAILS, "bill_with_milk": "1"}))
    o = last_order(a)
    assert (o["bill_with_milk"], o["farm_pickup"], o["address"]) == (1, 0, DETAILS["address"])
    gopal.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    follow(gopal, gopal.post("/cart", {**cart_form(gopal), "action": "checkout", "phone": DETAILS["phone"]}))
    assert (last_order(a)["bill_with_milk"], last_order(a)["farm_pickup"]) == (0, 1)


# ------------------------------------------------------------------ B. staff limits

def test_only_the_admin_adds_products_and_changes_prices(fresh_db, farm):
    a, staff, admin = fresh_db, login(fresh_db, "staff", "staff123"), login(fresh_db, "admin", "admin123")
    ghee = farm["ghee"]
    assert "+ Add product" not in text(staff.get("/admin/products")) and "+ Add product" in text(admin.get("/admin/products"))
    assert staff.get("/admin/products/new").status_code == 403
    assert staff.post("/admin/products/new", {"name": "Staff ghee", "category": "Ghee", "price": "10", "unit": "jar",
                                              "stock": "1"}).status_code == 403
    assert one(a, "SELECT COUNT(*) n FROM products WHERE name='Staff ghee'")["n"] == 0
    form = text(staff.get(f"/admin/products/{ghee}/edit"))
    assert re.search(r'name="price" value="120.00" type="number" step="0.01" min="0.01" readonly', form)
    assert "Only the admin can change prices." in form
    before = one(a, "SELECT * FROM products WHERE id=%s", (ghee,))
    data = {"name": "Bilona ghee", "category": "Ghee", "price": "99", "unit": "jar", "stock": "9", "active": "on",
            "stock_seen": str(before["stock"])}  # the stock the page was opened with, as the form sends it
    page = text(staff.post(f"/admin/products/{ghee}/edit", data))
    assert beside(page, "price") == "Only the admin can change prices."
    assert one(a, "SELECT * FROM products WHERE id=%s", (ghee,)) == before  # nothing saved, not even the stock
    staff.get("/lang/mr")
    page = text(staff.post(f"/admin/products/{ghee}/edit", data))
    assert beside(page, "price") == "किंमत फक्त ॲडमिन बदलू शकतात."
    staff.get("/lang/en")
    r = staff.post(f"/admin/products/{ghee}/edit", {**data, "price": "120.00"})  # stock: still staff's
    assert r.status_code == 302 and (stock(a, ghee), one(a, "SELECT price FROM products WHERE id=%s", (ghee,))["price"]) \
        == (9, D("120.00"))
    admin.post(f"/admin/products/{ghee}/edit", {**data, "price": "125"})
    assert one(a, "SELECT price FROM products WHERE id=%s", (ghee,))["price"] == D("125.00")


def test_only_the_admin_confirms_or_cancels_and_staff_mark_confirmed_orders_delivered(fresh_db, farm):
    a, staff, admin = fresh_db, login(fresh_db, "staff", "staff123"), login(fresh_db, "admin", "admin123")
    meera = login(a, "meera", "meera123")
    empty(meera)
    meera.post(f"/cart/add/{farm['cow']}", {"qty": "2"})
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "2"})
    follow(meera, place(meera))
    o = last_order(a)
    oid, url, ghee = o["id"], f"/admin/orders/{o['id']}/status", stock(a, farm["ghee"])
    # waiting: staff can't touch it, and see no form for it
    for status in ("Confirmed", "Cancelled", "Delivered", "Pending"):
        assert staff.post(url, {"status": status, "expected_delivery": DAY}).status_code == 403
    assert one(a, "SELECT status FROM orders WHERE id=%s", (oid,))["status"] == "Pending"
    page = text(staff.get("/admin/orders"))
    row = re.search(r'<tr><td class="title"><a href="/orders/%d">.*?</tr>' % oid, page, re.S)[0]
    assert "<select" not in row and "Waiting for approval" in row and "Wed 16 Dec 2026, Evening" in row
    detail = text(staff.get(f"/orders/{oid}"))
    assert 'name="status"' not in detail and "Mark delivered" not in detail
    # the admin confirms; "Delivery unavailable" does not take the milk's day away
    admin.post(url, {"status": "Confirmed", "delivery_unavailable": "1", "expected_delivery": DAY})
    assert (lambda r: (r["status"], r["expected_delivery"], r["delivery_unavailable"]))(
        one(a, "SELECT * FROM orders WHERE id=%s", (oid,))) == ("Confirmed", date(2026, 12, 16), 0)
    # confirmed: staff may only mark it delivered
    row = re.search(r'<tr><td class="title"><a href="/orders/%d">.*?</tr>' % oid, text(staff.get("/admin/orders")), re.S)[0]
    assert re.findall(r'<option value="(\w+)"', row) == ["Confirmed", "Delivered"]
    assert "Mark delivered" in text(staff.get(f"/orders/{oid}"))
    for status in ("Cancelled", "Pending"):
        assert staff.post(url, {"status": status}).status_code == 403
    assert staff.post(url, {"status": "Confirmed", "expected_delivery": "2026-12-20"}).status_code == 403  # no new date
    staff.get("/lang/mr")
    assert "दिले म्हणून नोंदवा" in text(staff.get(f"/orders/{oid}"))
    staff.get("/lang/en")
    assert staff.post(url, {"status": "Delivered"}).status_code == 302
    assert one(a, "SELECT status FROM orders WHERE id=%s", (oid,))["status"] == "Delivered"
    assert staff.post(url, {"status": "Confirmed", "expected_delivery": DAY}).status_code == 403  # delivered: done
    # the admin cancels: the ghee comes back to stock, milk (no stock) is left alone
    admin.post(url, {"status": "Cancelled"})
    assert stock(a, farm["ghee"]) == ghee + 2 and stock(a, farm["cow"]) == 0
    admin.post(url, {"status": "Confirmed", "expected_delivery": DAY})  # un-cancelled: taken again
    assert stock(a, farm["ghee"]) == ghee and stock(a, farm["cow"]) == 0
