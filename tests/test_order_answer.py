"""MILK_PLAN.md step 4: the admin's answer to orders, and approved one-time milk on Milk > Today.

1. Customer orders lists the orders waiting for approval first, with a count and what each needs.
2. Only the admin approves or rejects; rejecting needs a reason, saves Cancelled + the rejected mark, returns stock once.
3. Approving can change the day and Morning/Evening; prices and total stay.
4. Farm pickup: approving needs a collection time (from, to) and can have a message; changeable until delivered.
5. The customer's order page: Waiting for approval, Approved, Rejected with the reason, Delivered; the day; pickup time.
6. One answer only: a double click or two admins; an answered order says so.
7. Approved one-time milk on Milk > Today ("One time" / "Farm pickup"), in the litres, never on a monthly bill.

The farm's clock is fixed (app.farm_now replaced) at 10 Dec 2026, 10:00 India time. Cow milk ₹90 a litre (₹99 from
18 Dec, added after the orders). The tests run in order and build on each other.
"""
import re
import threading
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from conftest import beside, login

IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
D = Decimal
DETAILS = {"phone": "98220 22222", "address": "Lane 7, Miraj"}


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name, city in [("staff", "staff", "Ravi Staff", "Sangli"), ("meera", "customer", "Meera Kale", "Miraj"),
                                    ("gopal", "customer", "Gopal Rao", "Sangli")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Lane 7',%s,'416410','98220 22222')",
                          (u, generate_password_hash(u + "123"), name, role, city))
        for key, name, cat, stock in [("cow", "Cow milk", "Milk", 0), ("ghee", "Bilona ghee", "Ghee", 50)]:
            ids[key] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES (%s,%s,110,%s,%s)",
                            (name, cat, "litre" if cat == "Milk" else "jar", stock))
        a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 90, '2026-12-01')",
             (ids["cow"],))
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


def follow(b, r):
    assert r.status_code == 302, r.status_code
    return text(b.get(r.headers["Location"]))


def order(a, oid):
    return one(a, "SELECT * FROM orders WHERE id=%s", (oid,))


def stock(a, pid):
    return one(a, "SELECT stock FROM products WHERE id=%s", (pid,))["stock"]


def saved_before(a, who, lines, **cols):
    """An order as the version with the home-delivery switch saved it (the cart can't make it any more), waiting
    for approval: lines = [(product id, name, price, qty)]; cols: its other columns (farm_pickup, milk_slot...)."""
    with a.app.app_context():
        uid = a.q("SELECT id FROM users WHERE username=%s", (who,), one=True)["id"]
        row = {"user_id": uid, "status": "Pending", "total": sum(D(str(p)) * D(str(n)) for _, _, p, n in lines),
               **DETAILS, **cols}
        oid = a.ex(f"INSERT INTO orders ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))
        for pid, name, price, qty in lines:
            a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,%s,%s,%s)",
                 (oid, pid, name, price, qty))
    return oid


def cart_form(b):
    page = text(b.get("/cart"))
    return {**dict(re.findall(r'<input type="hidden" name="(price_\d+|last_order)" value="([^"]*)"', page)),
            **dict(re.findall(r'name="((?:qty|litres)_\d+)" value="([^"]*)"', page))}


def buy(a, who, things, day=None, slot=None):
    """An order placed through the cart: things = {product id: quantity}; returns its id. With milk it is delivered
    (with everything in it); products alone are collected at the farm."""
    b = login(a, who, who + "123")
    for pid, qty in things.items():
        b.post(f"/cart/add/{pid}", {"qty": str(qty)})
    when = {"milk_date": day, "milk_slot": slot} if day else {}
    b.post("/cart", {**cart_form(b), "action": "update", **when})
    r = b.post("/cart", {**cart_form(b), "action": "checkout", **when, **DETAILS})
    assert r.status_code == 302 and "/orders/" in r.headers["Location"], (flashes(text(r)), re.findall(r'role="alert">([^<]*)', text(r)))
    return int(r.headers["Location"].rsplit("/", 1)[1])


def answer(b, oid, **form):
    return b.post(f"/admin/orders/{oid}/status", {"answer": "1", **form})


def flashes(page):
    return [re.sub(r"<[^>]+>", "", m) for m in re.findall(r'<div class="flash[^"]*"[^>]*>(.*?)</div>', page, re.S)]


@pytest.fixture(scope="module")
def placed(fresh_db, farm):
    """A: Meera, cow milk 1.5 L and ghee 2, home delivery, Wed 16 Dec evening. B: Gopal, cow milk 2 L, farm pickup,
    Thu 17 Dec morning: an order of the earlier version (milk can't be collected any more), still waiting when this
    version went live. C: Gopal, ghee 3 alone: collected at the farm. Placed in that order."""
    a, mp = fresh_db, pytest.MonkeyPatch()  # module fixtures run before the clock fixture: the same farm time here
    mp.setattr(a, "farm_now", lambda: datetime(2026, 12, 10, 10, 0, tzinfo=IST))
    ids = {"A": buy(a, "meera", {farm["cow"]: "1.5", farm["ghee"]: 2}, "2026-12-16", "Evening"),
           "B": saved_before(a, "gopal", [(farm["cow"], "Cow milk", 90, 2)], farm_pickup=1, milk_slot="Morning",
                             expected_delivery=date(2026, 12, 17)),
           "C": buy(a, "gopal", {farm["ghee"]: 3})}
    with a.app.app_context():  # a new price after the orders: what was ordered keeps its price
        a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 99, '2026-12-18')",
             (farm["cow"],))
    mp.undo()
    return ids


# ------------------------------------------------------------------ 1. waiting orders first

def waiting_block(page):
    m = re.search(r'<section class="card waiting-orders".*?</section>', page, re.S)
    return m[0] if m else ""


def test_waiting_orders_come_first_with_a_count_and_what_each_needs(fresh_db, farm, placed):
    admin = login(fresh_db, "admin", "admin123")
    page = text(admin.get("/admin/orders"))
    block = waiting_block(page)
    assert page.index("waiting-orders") < page.index('<nav class="tabs no-print"')  # before the list
    assert 'Waiting for approval <span class="badge warn">3</span></h2>' in block
    a_, b_, c_ = (block.index(f'id="answer-{placed[k]}"') for k in "ABC")
    assert a_ < b_ < c_  # oldest first
    first = block[a_:b_]
    assert "Meera Kale" in first and "Cow milk 1.5 L" in first and "Bilona ghee × 2" in first
    assert "Milk day: <b>Wed 16 Dec 2026, Evening</b>" in first and "Home delivery" in first and "98220 22222" in first
    second = block[b_:c_]
    assert "Farm pickup" in second and "Thu 17 Dec 2026, Morning" in second and 'name="collect_from"' in second
    assert 'name="reason"' in second and "✓ Approve" in second and "✕ Reject" in second
    third = block[c_:]
    assert "Milk day" not in third and 'name="delivery_unavailable"' not in third  # no milk: collected at the farm
    assert "Collection day" in third and 'name="collect_from"' in third and "Farm pickup" in third
    # the list below: a waiting order has no status box, only a link to its answer
    row = re.search(r'<tr><td class="title"><a href="/orders/%d">.*?</tr>' % placed["A"], page, re.S)[0]
    assert "<select" not in row and "Waiting for approval" in row and f'href="#answer-{placed["A"]}"' in row
    # the area filter applies to it too; another status hides it
    assert "Meera Kale" not in waiting_block(text(admin.get("/admin/orders?city=Sangli")))
    assert waiting_block(text(admin.get("/admin/orders?status=Delivered"))) == ""
    # staff see what waits, with no way to answer
    staff_block = waiting_block(text(login(fresh_db, "staff", "staff123").get("/admin/orders")))
    assert "Meera Kale" in staff_block and "<form" not in staff_block
    admin.get("/lang/mr")
    block = waiting_block(text(admin.get("/admin/orders")))
    assert all(w in block for w in ("मंजुरीच्या प्रतीक्षेत", "घरपोच", "फार्मवरून घेणे", "नाकारण्याचे कारण", "दुधाचा दिवस"))
    admin.get("/lang/en")


# ------------------------------------------------------------------ 2. only the admin; rejecting

def test_only_the_admin_approves_or_rejects(fresh_db, farm, placed):
    a = fresh_db
    for who in ("staff", "meera"):
        b = login(a, who, who + "123")
        assert answer(b, placed["C"], status="Confirmed", expected_delivery="2026-12-12").status_code == 403
        assert answer(b, placed["C"], status="Cancelled", reason="No").status_code == 403
    assert order(a, placed["C"])["status"] == "Pending"


def test_a_waiting_order_cannot_jump_to_delivered(fresh_db, farm, placed):
    admin = login(fresh_db, "admin", "admin123")
    page = follow(admin, admin.post(f"/admin/orders/{placed['C']}/status", {"status": "Delivered"}))
    assert f"Approve order #{placed['C']} before it is delivered." in page
    assert order(fresh_db, placed["C"])["status"] == "Pending"


@pytest.mark.parametrize("lang, reason, message", [
    ("en", "", "Write the reason for rejecting the order."),
    ("en", "   ", "Write the reason for rejecting the order."),
    ("en", "x" * 201, "Keep the reason to 200 characters or fewer."),
    ("mr", "", "ऑर्डर नाकारण्याचे कारण लिहा."),
])
def test_rejecting_needs_a_short_reason(fresh_db, farm, placed, lang, reason, message):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    admin.get(f"/lang/{lang}")
    ghee = stock(a, farm["ghee"])
    page = follow(admin, answer(admin, placed["C"], status="Cancelled", reason=reason))
    assert message in flashes(page)
    assert order(a, placed["C"])["status"] == "Pending" and stock(a, farm["ghee"]) == ghee


def test_a_rejected_order_is_cancelled_with_the_mark_and_its_stock_returns_once(fresh_db, farm, placed):
    a, admin, gopal = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "gopal", "gopal123")
    oid, ghee = placed["C"], stock(a, farm["ghee"])
    page = follow(admin, answer(admin, oid, status="Cancelled", reason="Ghee  is  sold out"))
    assert f"Order #{oid} rejected: Ghee is sold out" in flashes(page)
    o = order(a, oid)
    assert (o["status"], o["rejected"], o["owner_remark"]) == ("Cancelled", 1, "Ghee is sold out")
    assert o["decided_by"] == 1 and o["decided_at"] is not None
    assert stock(a, farm["ghee"]) == ghee + 3
    # pressed again: one answer only, the stock is not returned twice
    page = follow(admin, answer(admin, oid, status="Cancelled", reason="Again"))
    assert f"Order #{oid} was already answered: Rejected. Nothing was changed." in flashes(page)
    assert stock(a, farm["ghee"]) == ghee + 3 and order(a, oid)["owner_remark"] == "Ghee is sold out"
    # the customer sees Rejected with the reason
    page = text(gopal.get(f"/orders/{oid}"))
    assert "<dt>Status</dt><dd><b>Rejected</b>: Ghee is sold out</dd>" in page
    assert re.search(r'<span class="badge bad">Rejected</span>', text(gopal.get("/orders")))
    gopal.get("/lang/mr")
    assert "<dd><b>नामंजूर</b>: Ghee is sold out</dd>" in text(gopal.get(f"/orders/{oid}"))
    gopal.get("/lang/en")
    assert "Rejected" in text(admin.get("/admin/orders?status=Cancelled"))
    # un-cancelled by the admin: the mark goes, the stock is taken again; a later cancel is a plain Cancelled
    admin.post(f"/admin/orders/{oid}/status", {"status": "Confirmed", "expected_delivery": "2026-12-12"})
    o = order(a, oid)
    assert (o["status"], o["rejected"], o["owner_remark"]) == ("Confirmed", 0, None) and stock(a, farm["ghee"]) == ghee
    admin.post(f"/admin/orders/{oid}/status", {"status": "Cancelled"})
    assert (order(a, oid)["rejected"], stock(a, farm["ghee"])) == (0, ghee + 3)
    assert "<dd><b>Cancelled</b></dd>" in text(gopal.get(f"/orders/{oid}"))


# ------------------------------------------------------------------ 3. approving: the day and Morning/Evening

@pytest.mark.parametrize("form, field, message", [
    ({"expected_delivery": ""}, "expected_delivery", "Please enter the expected delivery date to confirm this order."),
    ({"expected_delivery": "2026-12-09"}, "expected_delivery", "The expected delivery date cannot be in the past."),
    ({"milk_slot": "Night"}, "milk_slot", "Choose Morning or Evening."),
])
def test_approving_checks_the_day_and_the_slot(fresh_db, farm, placed, form, field, message):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    page = follow(admin, answer(admin, placed["A"], status="Confirmed",
                                **{"expected_delivery": "2026-12-16", "milk_slot": "Evening", **form}))
    assert message in flashes(page) and order(a, placed["A"])["status"] == "Pending"


def test_approving_can_move_the_day_and_slot_and_keeps_the_prices(fresh_db, farm, placed):
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    oid = placed["A"]
    total = order(a, oid)["total"]
    with a.app.app_context():
        before = [(i["name"], i["qty"], i["price"]) for i in a.q("SELECT * FROM order_items WHERE order_id=%s ORDER BY id",
                                                              (oid,))]
    assert meera.get(f"/orders/{oid}").status_code == 200
    assert "<dd><b>Waiting for approval</b></dd>" in text(meera.get(f"/orders/{oid}"))
    page = follow(admin, answer(admin, oid, status="Confirmed", expected_delivery="2026-12-18", milk_slot="Morning"))
    assert f"Order #{oid} approved: milk on 18 Dec 2026, Morning." in flashes(page)
    o = order(a, oid)
    assert (o["status"], o["expected_delivery"], o["milk_slot"], o["total"]) == ("Confirmed", date(2026, 12, 18),
                                                                                 "Morning", total)
    with a.app.app_context():  # ₹99 from 18 Dec does not change what was ordered at ₹90
        assert [(i["name"], i["qty"], i["price"]) for i in a.q("SELECT * FROM order_items WHERE order_id=%s ORDER BY id",
                                                               (oid,))] == before
    page = text(meera.get(f"/orders/{oid}"))
    assert "<dd><b>Approved</b></dd>" in page and "Milk day</dt><dd><b>Fri 18 Dec 2026, Morning</b>" in page
    assert "<dd>Home delivery</dd>" in page
    meera.get("/lang/mr")
    page = text(meera.get(f"/orders/{oid}"))
    assert "मंजूर" in page and "सकाळ" in page
    meera.get("/lang/en")
    # answered: a second Approve changes nothing
    page = follow(admin, answer(admin, oid, status="Confirmed", expected_delivery="2026-12-20", milk_slot="Evening"))
    assert f"Order #{oid} was already answered: Approved. Nothing was changed." in flashes(page)
    assert order(a, oid)["expected_delivery"] == date(2026, 12, 18)


# ------------------------------------------------------------------ 4. farm pickup: the collection time

@pytest.mark.parametrize("form, field, message", [
    ({}, "collect_from", "Enter the collection time: from when."),
    ({"collect_from": "06:00"}, "collect_to", "Enter the collection time: until when."),
    ({"collect_from": "08:00", "collect_to": "06:00"}, "collect_to", "The collection time must end after it starts."),
    ({"collect_from": "08:00", "collect_to": "08:00"}, "collect_to", "The collection time must end after it starts."),
    ({"collect_from": "6 am", "collect_to": "08:00"}, "collect_from", "Enter the collection time: from when."),
    ({"collect_from": "06:00", "collect_to": "08:00", "pickup_message": "y" * 201}, "pickup_message",
     "Keep the message to 200 characters or fewer."),
])
def test_approving_a_pickup_needs_a_collection_time(fresh_db, farm, placed, form, field, message):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    page = follow(admin, answer(admin, placed["B"], status="Confirmed", expected_delivery="2026-12-17",
                                milk_slot="Morning", **form))
    assert message in flashes(page) and order(a, placed["B"])["status"] == "Pending"


def test_a_pickup_is_approved_with_its_time_and_message_and_changed_until_delivered(fresh_db, farm, placed):
    a, admin, gopal = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "gopal", "gopal123")
    oid, msg = placed["B"], "Please collect the milk from the farm between 6:00 and 8:00 AM"
    page = follow(admin, answer(admin, oid, status="Confirmed", expected_delivery="2026-12-17", milk_slot="Morning",
                                collect_from="06:00", collect_to="08:00", pickup_message=msg))
    assert "Collection from the farm: 6:00 AM to 8:00 AM." in flashes(page)
    o = order(a, oid)
    assert (o["status"], o["collect_from"], o["collect_to"], o["pickup_message"]) == \
        ("Confirmed", time(6), time(8), msg)
    page = text(gopal.get(f"/orders/{oid}"))
    assert re.search(r'<dd><b>Collect from the farm</b>\s*<p class="collect-where small">.*?<a href="/contact">Address and '
                     r'phone on the Contact page</a></p></dd>', page, re.S)  # and where
    assert f"Collection time</dt><dd><b>6:00 AM to 8:00 AM</b><br>{msg}</dd>" in page
    gopal.get("/lang/mr")
    assert "सकाळी 6:00 ते सकाळी 8:00" in text(gopal.get(f"/orders/{oid}"))
    gopal.get("/lang/en")
    # the admin changes it on the order's page; the list's row (no time in it) keeps it
    detail = text(admin.get(f"/orders/{oid}"))
    assert 'name="collect_from" value="06:00"' in detail
    admin.post(f"/admin/orders/{oid}/status", {"status": "Confirmed", "expected_delivery": "2026-12-17",
                                               "milk_slot": "Morning", "collect_from": "07:00", "collect_to": "09:30",
                                               "pickup_message": ""})
    o = order(a, oid)
    assert (o["collect_from"], o["collect_to"], o["pickup_message"]) == (time(7), time(9, 30), None)
    admin.post(f"/admin/orders/{oid}/status", {"status": "Confirmed", "expected_delivery": "2026-12-17"})
    assert order(a, oid)["collect_from"] == time(7)
    assert admin.post(f"/admin/orders/{oid}/status", {"status": "Confirmed", "expected_delivery": "2026-12-17",
                                                      "collect_from": "07:00", "collect_to": "06:00"}).status_code == 302
    assert order(a, oid)["collect_to"] == time(9, 30)  # refused: to before from


# ------------------------------------------------------------------ 6. one answer only

def test_two_admins_answering_at_once_give_one_answer(fresh_db, farm):
    a = fresh_db
    oid = buy(a, "meera", {farm["ghee"]: 4})
    ghee = stock(a, farm["ghee"])
    admins = [login(a, "admin", "admin123") for _ in range(2)]
    forms = [{"status": "Confirmed", "expected_delivery": "2026-12-12", "collect_from": "10:00", "collect_to": "12:00"},
             {"status": "Cancelled", "reason": "No ghee"}]
    start, answers = threading.Barrier(2), []

    def send(b, form):
        start.wait()
        answers.append(answer(b, oid, **form))
    threads = [threading.Thread(target=send, args=(b, f)) for b, f in zip(admins, forms)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    o = order(a, oid)
    assert o["status"] in ("Confirmed", "Cancelled")
    told = [m for b, r in zip(admins, answers) for m in flashes(follow(b, r)) if "was already answered" in m]
    assert len(told) == 1  # the second one is told, and changed nothing
    assert stock(a, farm["ghee"]) == (ghee + 4 if o["status"] == "Cancelled" else ghee)


# ------------------------------------------------------------------ 7. Milk > Today

def test_approved_one_time_milk_is_on_milk_today_for_its_day_and_slot(fresh_db, farm, placed, clock):
    a, admin, staff = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "staff", "staff123")
    pending = buy(a, "meera", {farm["cow"]: "5"}, "2026-12-17", "Morning")  # not approved: not on the list
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["gopal"], "product_id": farm["cow"], "qty": "1",
                                                 "frequency": "daily", "slot": "Morning", "start_date": "2026-12-11"})
    clock("2026-12-16 10:00")  # tomorrow is 17 Dec: Gopal's pickup, 2 L, and his subscription, 1 L
    for b in (admin, staff):
        page = text(b.get("/farm/milk?show=morning"))
        once = re.search(r"<h3>One-time milk</h3>.*?</table>", page, re.S)[0]
        assert "Gopal Rao" in once and '<span class="badge warn">Farm pickup</span>' in once and "2 L</b> Cow milk" in once
        assert "Collect from the farm: 7:00 AM to 9:30 AM" in once and f"#{pending}" not in once
        assert "₹" not in page.split('aria-labelledby="list-title"')[1]  # no prices on the delivery list
        assert "<b>Cow milk</b>: Morning 3 L · Evening 0 L · Total <b>3 L</b>" in page
    assert "One-time milk" not in text(staff.get("/farm/milk?show=evening"))
    page = text(admin.get("/farm/milk?date=2026-12-18"))  # Meera's, moved to 18 Dec morning at approval
    assert re.search(r"Meera Kale</b>.*?<span class=\"badge warn\">One time</span>", page, re.S)
    assert "Bilona ghee × 2" in re.search(r"<h3>One-time milk</h3>.*?</table>", page, re.S)[0]
    staff.get("/lang/mr")
    page = text(staff.get("/farm/milk?show=morning"))
    assert "एकदाच मागवलेले दूध" in page and "फार्मवरून घेणे" in page
    staff.get("/lang/en")
    # the Excel list and the dashboard's milk tile count it too
    book = load_workbook(BytesIO(admin.get("/milk/delivery.xlsx?date=2026-12-17").data))
    cells = [[c.value for c in row] for row in book.active.iter_rows()]
    assert any(r[:2] == ["Morning", "Gopal Rao"] and r[3] == "Farm pickup" and r[7] == 2 and r[8] == "Farm pickup"
               for r in cells)
    assert re.search(r'Milk for tomorrow</span><span class="v">3 L</span>', text(admin.get("/dashboard")))
    assert re.search(r'Milk for tomorrow</span><span class="v">3 L</span>', text(staff.get("/dashboard")))


def test_one_time_milk_is_marked_delivered_on_the_day_and_never_billed(fresh_db, farm, placed, clock):
    a, staff = fresh_db, login(fresh_db, "staff", "staff123")
    oid = placed["B"]
    clock("2026-12-16 10:00")
    r = staff.post(f"/farm/milk/orders/{oid}/delivered")  # not yet its day
    assert r.status_code in (302, 409) and order(a, oid)["status"] == "Confirmed"
    clock("2026-12-17 09:00")
    page = text(staff.get("/farm/milk?show=today"))
    assert f'action="/farm/milk/orders/{oid}/delivered"' in page
    follow(staff, staff.post(f"/farm/milk/orders/{oid}/delivered"))
    assert order(a, oid)["status"] == "Delivered"
    page = text(staff.get("/farm/milk?show=today"))
    assert '<span class="badge ok">✓ Delivered</span>' in page  # still on the day's list, done
    with a.app.test_request_context():
        b = a.customer_bill(farm["gopal"], date(2026, 12, 1), date(2026, 12, 31))
    assert all(o["id"] != oid for o in b["orders"])  # paid on delivery: not on the monthly milk bill
    assert order(a, oid)["bill_with_milk"] == 0
    gopal = login(a, "gopal", "gopal123")
    page = text(gopal.get(f"/orders/{oid}"))
    assert "<dd><b>Collected</b></dd>" in page and "Collection time" in page  # Delivered, as a collection says it
    assert order(a, oid)["status"] == "Delivered"  # the saved value stays
    # delivered: the collection time can no longer be changed
    admin = login(a, "admin", "admin123")
    assert 'name="collect_from"' not in text(admin.get(f"/orders/{oid}"))
    admin.post(f"/admin/orders/{oid}/status", {"status": "Delivered", "collect_from": "05:00", "collect_to": "06:00"})
    assert order(a, oid)["collect_from"] == time(7)


def test_a_subscribers_extra_milk_day_is_called_extra_day():
    import i18n
    from services import milk
    assert milk.KINDS["One-time"] == milk.REASONS["One-time"] == "Extra day" and i18n.MR["Extra day"] == "जादा दिवस"


# ------------------------------------------------------------------ 8. orders from before the home-delivery switch went

def test_orders_waiting_from_before_are_approved_and_rejected_with_their_own_fields(fresh_db, farm):
    """Orders the earlier version saved and still waiting when this version goes live: a product order saved for
    home delivery (Expected delivery, or "Delivery unavailable") and a milk order saved for collection (milk day,
    Morning/Evening, collection time and message). Each is answered with the fields it was ordered with."""
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    ghee = [(farm["ghee"], "Bilona ghee", 110, 1)]
    milk = [(farm["cow"], "Cow milk", 90, 2)]
    dated, unavailable, refused = (saved_before(a, "meera", ghee, farm_pickup=0) for _ in range(3))
    collect = saved_before(a, "meera", milk, farm_pickup=1, milk_slot="Morning", expected_delivery=date(2026, 12, 20))
    refused_milk = saved_before(a, "meera", milk, farm_pickup=1, milk_slot="Evening", expected_delivery=date(2026, 12, 21))
    block = waiting_block(text(admin.get("/admin/orders")))

    def part(oid):
        start = block.index(f'id="answer-{oid}"')
        nxt = [block.index(f'id="answer-{o}"') for o in (dated, unavailable, refused, collect, refused_milk)
               if block.index(f'id="answer-{o}"') > start]
        return block[start:min(nxt) if nxt else len(block)]
    assert 'name="delivery_unavailable"' in part(dated) and "Expected delivery" in part(dated)  # its old fields
    assert "Collection day" not in part(dated) and 'name="collect_from"' not in part(dated)
    assert 'name="milk_slot"' in part(collect) and 'name="collect_from"' in part(collect)
    assert 'name="delivery_unavailable"' not in part(collect)
    # the product order for home delivery: a date, or "Delivery unavailable", as then
    page = follow(admin, answer(admin, dated, status="Confirmed", expected_delivery="2026-12-14"))
    assert f"Order #{dated} approved: expected delivery 14 Dec 2026." in flashes(page)
    assert (order(a, dated)["status"], order(a, dated)["expected_delivery"]) == ("Confirmed", date(2026, 12, 14))
    shown = text(meera.get(f"/orders/{dated}"))
    assert "<dd>Home delivery</dd>" in shown and "Expected delivery</dt><dd><b>Mon 14 Dec 2026</b>" in shown
    page = follow(admin, answer(admin, unavailable, status="Confirmed", delivery_unavailable="1"))
    assert f"Order #{unavailable} approved: delivery unavailable." in flashes(page)
    assert order(a, unavailable)["delivery_unavailable"] == 1
    ghee_stock = stock(a, farm["ghee"])
    follow(admin, answer(admin, refused, status="Cancelled", reason="No ghee this week"))
    o = order(a, refused)
    assert (o["status"], o["rejected"], o["owner_remark"]) == ("Cancelled", 1, "No ghee this week")
    assert stock(a, farm["ghee"]) == ghee_stock + 1  # its stock returns, as for any rejected order
    # the milk order saved for collection: its day, Morning/Evening and the collection time, as then
    page = follow(admin, answer(admin, collect, status="Confirmed", expected_delivery="2026-12-20", milk_slot="Morning"))
    assert "Enter the collection time: from when." in flashes(page) and order(a, collect)["status"] == "Pending"
    page = follow(admin, answer(admin, collect, status="Confirmed", expected_delivery="2026-12-20", milk_slot="Morning",
                                collect_from="06:30", collect_to="08:00", pickup_message="At the gate"))
    assert "Collection from the farm: 6:30 AM to 8:00 AM." in flashes(page)
    o = order(a, collect)
    assert (o["status"], o["farm_pickup"], o["milk_slot"], o["collect_from"], o["pickup_message"]) == \
        ("Confirmed", 1, "Morning", time(6, 30), "At the gate")
    shown = text(meera.get(f"/orders/{collect}"))
    assert "<b>Collect from the farm</b>" in shown and "6:30 AM to 8:00 AM</b><br>At the gate" in shown
    follow(admin, answer(admin, refused_milk, status="Cancelled", reason="Milk not available that day"))
    assert (order(a, refused_milk)["status"], order(a, refused_milk)["rejected"]) == ("Cancelled", 1)
    assert "Rejected" in text(meera.get(f"/orders/{refused_milk}"))
    # and both kinds still open for the admin afterwards, with their details
    for oid in (dated, unavailable, refused, collect, refused_milk):
        assert admin.get(f"/orders/{oid}").status_code == 200 and meera.get(f"/orders/{oid}").status_code == 200


def test_a_new_collection_is_approved_with_its_day_and_time_and_shows_collected(fresh_db, farm):
    """Products alone, ordered now: collected at the farm. Approving needs the collection day (not "Delivery
    unavailable") and the collection time; the customer sees them and where; once Delivered it says Collected."""
    a, admin, staff = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "staff", "staff123")
    oid = buy(a, "gopal", {farm["ghee"]: 1})
    assert order(a, oid)["farm_pickup"] == 1
    page = follow(admin, answer(admin, oid, status="Confirmed", delivery_unavailable="1", collect_from="10:00",
                                collect_to="12:00"))
    assert "Please enter the collection day to confirm this order." in flashes(page)  # no "unavailable" for it
    page = follow(admin, answer(admin, oid, status="Confirmed", expected_delivery="2026-12-09", collect_from="10:00",
                                collect_to="12:00"))
    assert "The collection day cannot be in the past." in flashes(page) and order(a, oid)["status"] == "Pending"
    page = follow(admin, answer(admin, oid, status="Confirmed", expected_delivery="2026-12-12", collect_from="10:00",
                                collect_to="12:00"))
    assert f"Order #{oid} approved: collection on 12 Dec 2026." in flashes(page)
    gopal = login(a, "gopal", "gopal123")
    shown = text(gopal.get(f"/orders/{oid}"))
    assert "Collection day</dt><dd><b>Sat 12 Dec 2026</b>" in shown and "10:00 AM to 12:00 PM" in shown
    assert 'href="/contact"' in shown and "Total (pay when you collect)" in shown
    assert "✓ Mark collected" in text(staff.get(f"/orders/{oid}"))
    follow(staff, staff.post(f"/admin/orders/{oid}/status", {"status": "Delivered"}))
    assert order(a, oid)["status"] == "Delivered"  # saved as ever
    assert "<dd><b>Collected</b></dd>" in text(gopal.get(f"/orders/{oid}"))
    assert re.search(r'<span class="badge ok">Collected</span>', text(gopal.get("/orders")))
    gopal.get("/lang/mr")
    assert "घेऊन गेले" in text(gopal.get(f"/orders/{oid}"))
    gopal.get("/lang/en")
