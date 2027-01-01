"""Milk subscriptions with the database: a December of milk for one customer, step by step on the farm's clock
(app.farm_now is replaced, so the 8:30 PM cutoff is tested in India time whatever the server's zone), then the bill.

Kiran: 2 L of cow milk every day from 1 December, at ₹90 a litre (₹100 from 16 December, added late).
  3 Dec extra 3 L accepted · 4 Dec extra 4 L declined · 5 Dec extra 5 L never answered · 6 Dec less (1 L)
  7 Dec skip · 8 Dec not delivered (staff) · 9 Dec 1.5 L (staff) · every other day as planned, nobody marking.
Bala signs up himself for buffalo milk every 2 days; there is no buffalo price yet.

The tests run in order and build on each other.
"""
import html
import io
import json
import re
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from conftest import beside, login

IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
D = Decimal


def day(n, month=12, year=2026):
    return date(year, month, n)


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name in [("staff", "staff", "Ravi Staff"), ("kiran", "customer", "Kiran Patil"),
                              ("bala", "customer", "Bala Joshi"), ("other", "customer", "Other Person")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Plot 4, Vishrambag','Sangli','416416','98220 11111')",
                          (u, generate_password_hash(u + "123"), name, role))
        for key, name, cat, price in [("cow", "A2 cow milk", "Milk", 90), ("buffalo", "Buffalo milk", "Milk", 75),
                                      ("ghee", "Bilona ghee", "Ghee", 110)]:
            ids[key] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES (%s,%s,%s,'litre',100)",
                            (name, cat, price))
    return ids


@pytest.fixture
def clock(fresh_db, monkeypatch):
    """clock("2026-12-02 21:00"): the farm's time (India) from now on in this test."""
    def set_to(when):
        now = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        monkeypatch.setattr(fresh_db, "farm_now", lambda: now)
    return set_to


def text(r):
    return r.get_data(as_text=True)


def one(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)


def rows(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args)


def delivery(a, sid, d):
    return one(a, "SELECT * FROM milk_deliveries WHERE subscription_id=%s AND date=%s", (sid, d))


def bill(a, uid, month="2026-12"):
    with a.app.test_request_context():
        first, last = a.msub.month_of(month, a.farm_today())
        return a.customer_bill(uid, first, last)


def days_of(client, sid, month="2026-12"):
    """The My milk calendar's month for a subscription, from month.json: {day of the month: day}."""
    r = client.get(f"/milk/{sid}/month.json?month={month}")
    assert r.status_code == 200
    return {date.fromisoformat(x["date"]).day: x for x in r.get_json()["days"]}


def kiran_sid(a, farm):
    return one(a, "SELECT id FROM milk_subscriptions WHERE customer_id=%s", (farm["kiran"],))["id"]


# ------------------------------------------------------------------ prices and the owner's subscription

def test_owner_sets_a_price_and_a_subscription(fresh_db, farm, clock):
    clock("2026-12-01 06:00")
    admin = login(fresh_db, "admin", "admin123")
    r = admin.post("/admin/milk/prices", {"product_id": farm["cow"], "price": "90", "effective_from": "2026-11-01",
                                              "confirm": "2026-11-01|90.00"})
    assert r.status_code == 302
    assert 'name="price" min="0.01" max="999.99" step="0.01" inputmode="decimal" value="90.00"' in text(admin.get("/farm/milk/settings"))
    r = admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["kiran"], "product_id": farm["cow"], "qty": "2",
                                                      "frequency": "daily", "slot": "Morning", "start_date": "2026-12-01",
                                                      "address": ""})  # blank: the customer's own address
    assert r.status_code == 302
    sub = one(fresh_db, "SELECT * FROM milk_subscriptions WHERE customer_id=%s", (farm["kiran"],))
    assert (sub["start_date"], sub["status"], sub["address"]) == (day(1), "Active", "Plot 4, Vishrambag\nSangli - 416416")
    # a second subscription for the same milk is refused
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["kiran"], "product_id": farm["cow"], "qty": "1",
                                                 "frequency": "daily", "slot": "Evening", "start_date": "2026-12-05"})
    assert one(fresh_db, "SELECT COUNT(*) n FROM milk_subscriptions WHERE customer_id=%s", (farm["kiran"],))["n"] == 1


# ------------------------------------------------------------------ tomorrow's milk: requests and the owner's answers

def test_extra_waits_for_the_owner_who_accepts_it(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-02 10:00")
    kiran = login(a, "kiran", "kiran123")
    assert "This month so far" in text(kiran.get("/milk"))
    tomorrow = days_of(kiran, sid)[3]
    assert (tomorrow["qty"], tomorrow["state"], tomorrow["editable"]) == (2, "normal", True)
    kiran.post(f"/milk/{sid}/tomorrow", {"action": "set", "qty": "3"})
    req = one(a, "SELECT * FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, day(3)))
    assert (req["kind"], req["qty"], req["status"]) == ("Extra", D("3"), "Pending")
    clock("2026-12-02 21:00")  # after the cutoff the owner can still answer
    admin = login(a, "admin", "admin123")
    inbox = text(admin.get("/farm/milk"))  # Today: "Needs your answer"
    assert re.search(r"Needs your answer.*?Kiran Patil.*?Wants 3 L.*?regular 2 L", inbox, re.S)
    assert re.search(r'>Milk <span class="badge bad" data-milk-badge[^>]*><span aria-hidden="true">1</span>', inbox)
    admin.post(f"/admin/milk/requests/{req['id']}/decide", {"action": "accept", "remark": "Sure"})
    assert one(a, "SELECT status FROM milk_day_requests WHERE id=%s", (req["id"],))["status"] == "Accepted"
    # the delivery list for tomorrow shows the extra, highlighted
    sheet = text(admin.get("/farm/milk"))  # tomorrow morning's list
    assert re.search(r'<tr class="changed" data-row>.*?Kiran Patil.*?Extra milk.*?<b>3 L</b>', sheet, re.S)
    clock("2026-12-03 07:00")
    mark = text(login(a, "staff", "staff123").get("/farm/milk?show=today"))
    assert re.search(rf'id="gave-{sid}"[^>]*value="3"', mark)  # the planned 3 L, ready to keep or change


def test_declined_and_unanswered_extras(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-03 10:00")
    kiran = login(a, "kiran", "kiran123")
    kiran.post(f"/milk/{sid}/tomorrow", {"action": "set", "qty": "4"})
    clock("2026-12-03 22:00")
    rid = one(a, "SELECT id FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, day(4)))["id"]
    login(a, "admin", "admin123").post(f"/admin/milk/requests/{rid}/decide", {"action": "decline", "remark": "No milk spare"})
    clock("2026-12-04 10:00")
    kiran.post(f"/milk/{sid}/tomorrow", {"action": "set", "qty": "5"})  # nobody answers this one
    days = days_of(kiran, sid)
    assert (days[5]["state"], days[5]["reason_label"]) == ("waiting", "Request pending: regular for now")
    assert days[5]["request"]["status"] == "Pending" and days[5]["qty"] == 2  # the regular milk until answered
    assert (days[4]["state"], days[4]["request"]["remark"]) == ("declined", "No milk spare")


def test_less_and_skip_are_accepted_at_once(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-05 10:00")
    kiran = login(a, "kiran", "kiran123")
    kiran.post(f"/milk/{sid}/tomorrow", {"action": "set", "qty": "1"})
    clock("2026-12-06 10:00")
    kiran.post(f"/milk/{sid}/tomorrow", {"action": "skip"})
    kiran.get("/milk")  # pages settle the days gone by
    got = {r["date"]: (r["kind"], r["qty"], r["status"]) for r in rows(
        a, "SELECT * FROM milk_day_requests WHERE subscription_id=%s AND date IN (%s, %s)", (sid, day(6), day(7)))}
    assert got == {day(6): ("Less", D("1"), "Accepted"), day(7): ("Skip", D("0"), "Accepted")}
    # the unanswered extra for the 5th is declined now that the day has passed
    r5 = one(a, "SELECT * FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, day(5)))
    assert (r5["status"], r5["owner_remark"]) == ("Declined", "Not answered before delivery")


# ------------------------------------------------------------------ deliveries: billed by default, staff mark exceptions

def test_staff_mark_only_the_exceptions(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-08 09:00")
    staff = login(a, "staff", "staff123")
    # one row at a time, as the Milk page's delivery list does (the old form that marked many at once is gone)
    staff.post(f"/farm/milk/deliveries/{sid}", {"date": "2026-12-08", "status": "Not delivered"})
    clock("2026-12-10 09:00")
    staff.post(f"/farm/milk/deliveries/{sid}", {"date": "2026-12-09", "qty": "1.5"})
    d8, d9 = delivery(a, sid, day(8)), delivery(a, sid, day(9))
    assert (d8["status"], d8["qty"], d8["amount"], d8["source"]) == ("Not delivered", 0, 0, "Staff")
    assert (d9["qty"], d9["amount"], d9["source"]) == (D("1.5"), D("135.00"), "Staff")
    # a future day can't be marked
    assert staff.post(f"/farm/milk/deliveries/{sid}", {"date": "2026-12-11", "qty": "2"}).status_code == 302
    assert delivery(a, sid, day(11)) is None
    assert staff.post("/milk/deliveries", {"date": "2026-12-09"}).status_code == 405  # the old bulk form: gone


def test_customer_sets_up_their_own_subscription(fresh_db, farm, clock):
    a = fresh_db
    clock("2026-12-10 18:00")
    bala, admin = login(a, "bala", "bala123"), login(a, "admin", "admin123")
    page = text(bala.get("/milk"))  # the subscribe form, with each milk's price on the first possible day
    assert "A2 cow milk</b> – <span data-price-text>₹90.00 / litre" in page
    assert "Buffalo milk</b> – <span data-price-text>Price not set yet" in page
    assert "1 L × ₹90.00 = ₹90.00 per day, about ₹2,700.00 per month" in page
    form = {"product_id": farm["buffalo"], "qty": "1", "frequency": "every_2", "slot": "Evening",
            "address": "Gaonbhag, Sangli"}
    r = bala.post("/milk/new", {**form, "start_date": "2026-12-11"})  # no buffalo price: refused
    assert r.status_code == 200 and "Price not set yet for Buffalo milk" in beside(text(r), "product_id")
    assert one(a, "SELECT COUNT(*) n FROM milk_subscriptions WHERE customer_id=%s", (farm["bala"],))["n"] == 0
    admin.post("/admin/milk/prices", {"product_id": farm["buffalo"], "price": "75", "effective_from": "2026-12-01",
                                      "confirm": "2026-12-01|75.00"})
    assert "Buffalo milk</b> – <span data-price-text>₹75.00 / litre" in text(bala.get("/milk"))
    r = bala.post("/milk/new", {**form, "start_date": "2026-12-11", "frequency": "weekdays"})
    assert r.status_code == 200  # no weekday chosen: the form comes back as it was filled in
    page = text(r)
    assert "Choose at least one weekday." in beside(page, "weekdays") and "Gaonbhag, Sangli</textarea>" in page and '<option value="weekdays" selected>' in page
    bala.post("/milk/new", {**form, "start_date": "2026-12-10"})  # today: too soon
    assert one(a, "SELECT COUNT(*) n FROM milk_subscriptions WHERE customer_id=%s", (farm["bala"],))["n"] == 0
    r = bala.post("/milk/new", {**form, "start_date": "2026-12-11"})
    assert r.status_code == 302
    # a customer's subscription waits for the owner: nothing planned until it is approved (MILK_PLAN.md step 5)
    sid = one(a, "SELECT id, approval FROM milk_subscriptions WHERE customer_id=%s", (farm["bala"],))
    assert sid["approval"] == "Waiting" and "Bala Joshi" not in text(admin.get("/farm/milk?date=2026-12-11")).split("list-title")[1]
    admin.post(f"/admin/milk/subscriptions/{sid['id']}/answer", {"action": "approve", "start_date": "2026-12-11"})
    # the owner takes the price away again: Bala's milk then has no price (see the "no price" bill test below)
    pid = one(a, "SELECT id FROM milk_prices WHERE product_id=%s", (farm["buffalo"],))["id"]
    admin.post(f"/admin/milk/prices/{pid}/delete")
    sub = one(a, "SELECT * FROM milk_subscriptions WHERE customer_id=%s", (farm["bala"],))
    assert (sub["start_date"], sub["slot"]) == (day(11), "Evening")
    sheet = text(login(a, "staff", "staff123").get("/farm/milk?date=2026-12-11"))
    assert re.search(r"Bala Joshi.*?New customer", sheet, re.S)


@pytest.mark.parametrize("hhmm, accepted", [("20:31", False), ("20:29", True)])  # the 20:29 request stays, unanswered
def test_cutoff_at_8_30_pm_india_time(fresh_db, farm, clock, hhmm, accepted):
    a = fresh_db
    sid = one(a, "SELECT id FROM milk_subscriptions WHERE customer_id=%s", (farm["bala"],))["id"]
    a_req = "SELECT * FROM milk_day_requests WHERE subscription_id=%s AND date=%s"
    with a.app.app_context():
        a.ex("DELETE FROM milk_day_requests WHERE subscription_id=%s", (sid,))
    clock(f"2026-12-11 {hhmm}")
    bala = login(a, "bala", "bala123")
    day12 = days_of(bala, sid)[12]
    assert day12["editable"] is accepted
    assert (day12["locked"] == "Changes for tomorrow closed at 8:30 PM.") is not accepted
    bala.post(f"/milk/{sid}/tomorrow", {"action": "set", "qty": "2"})  # the 12th is not one of his delivery days
    req = one(a, a_req, (sid, day(12)))
    if accepted:
        assert (req["kind"], req["status"]) == ("One-time", "Pending")
    else:
        assert req is None


def test_a_mid_month_price_change_and_the_bill(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 10:00")
    admin = login(a, "admin", "admin123")
    with a.app.app_context():
        # shop orders: only those on the milk bill and delivered count
        for status, on_bill, total in [("Delivered", 1, 110), ("Delivered", 0, 999), ("Confirmed", 1, 555)]:
            oid = a.ex("INSERT INTO orders (user_id, total, status, bill_with_milk, expected_delivery)"
                       " VALUES (%s,%s,%s,%s,%s)", (farm["kiran"], total, status, on_bill, day(12)))
            a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,%s,%s,1)",
                 (oid, farm["ghee"], f"Bilona ghee {total}", total))
        a.ex("INSERT INTO milk_payments (customer_id, date, amount, mode) VALUES (%s, %s, 500, 'Cash')",
             (farm["kiran"], day(20, 11)))
    admin.post("/admin/milk/payments", {"customer_id": farm["kiran"], "date": "2026-12-15", "amount": "2000",
                                        "mode": "UPI", "note": "December part"})
    b = bill(a, farm["kiran"])
    litres = {d["date"].day: d["qty"] for d in b["days"]}
    # every day up to yesterday: planned days nobody marked are billed (7th skipped: no row; 8th not delivered: 0)
    assert litres == {1: 2, 2: 2, 3: 3, 4: 2, 5: 2, 6: 1, 8: 0, 9: D("1.5"), **{n: 2 for n in range(10, 20)}}
    assert {d["source"] for d in b["days"] if d["date"].day not in (8, 9)} == {"Auto"}
    assert b["totals"]["milk"] == D("2295") + 4 * D("180")  # all at ₹90
    # ₹100 a litre from the 16th, added late: those days are billed again
    admin.post("/admin/milk/prices", {"product_id": farm["cow"], "price": "100", "effective_from": "2026-12-16",
                                      "confirm": "2026-12-16|100.00"})
    b = bill(a, farm["kiran"])
    rates = {d["date"].day: d["rate"] for d in b["days"]}
    assert (rates[15], rates[16], rates[19]) == (90, 100, 100)
    t = b["totals"]
    assert (t["opening"], t["milk"], t["products"], t["paid"]) == (D("-500"), D("3095"), D("110"), D("2000"))
    assert t["due"] == D("-500") + D("3095") + D("110") - D("2000")
    page = text(admin.get(f"/admin/milk/bills/{farm['kiran']}?month=2026-12"))
    assert "₹705.00" in page and "Bilona ghee 110" in page and "Bilona ghee 999" not in page and "555" not in page


def test_settling_twice_changes_nothing(fresh_db, farm, clock):
    a = fresh_db
    clock("2026-12-20 11:00")
    before = one(a, "SELECT COUNT(*) n, SUM(amount) s FROM milk_deliveries")
    with a.app.test_request_context():
        assert a.settle_deliveries() == 0 and a.settle_deliveries() == 0
    assert one(a, "SELECT COUNT(*) n, SUM(amount) s FROM milk_deliveries") == before


def test_unpaid_balance_carries_forward(fresh_db, farm, clock):
    clock("2026-12-20 11:00")
    december = bill(fresh_db, farm["kiran"])["totals"]["due"]
    assert bill(fresh_db, farm["kiran"], "2027-01")["totals"]["opening"] == december


def test_one_time_milk_nobody_accepted_is_not_billed_and_no_price_shows_no_amount(fresh_db, farm, clock):
    clock("2026-12-20 11:00")
    b = bill(fresh_db, farm["bala"])
    assert [d["date"].day for d in b["days"]] == [11, 13, 15, 17, 19]  # every 2 days; not the 12th
    assert b["missing_price"] and b["totals"]["milk"] == 0
    assert "Some days have no milk price yet" in text(login(fresh_db, "bala", "bala123").get("/milk/bill?month=2026-12"))


# ------------------------------------------------------------------ "milk not received"

def test_complaints(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 12:00")
    kiran, admin = login(a, "kiran", "kiran123"), login(a, "admin", "admin123")
    days = days_of(kiran, sid)
    assert [n for n, x in days.items() if x["reportable"]] == [17, 18, 19, 20]  # today and the 3 days before
    kiran.post("/milk/complaint", {"day": f"{sid}:2026-12-16", "qty": "0"})  # 4 days ago: too old
    kiran.post("/milk/complaint", {"day": f"{sid}:2026-12-18", "qty": "0", "note": "No bottle at the door"})
    kiran.post("/milk/complaint", {"day": f"{sid}:2026-12-17", "qty": "1"})
    kiran.post("/milk/complaint", {"day": f"{sid}:2026-12-19", "qty": "2"})  # not less than billed: refused
    got = {r["date"].day: (r["reported_qty"], r["status"]) for r in rows(
        a, "SELECT * FROM milk_complaints WHERE subscription_id=%s", (sid,))}
    assert got == {18: (0, "Open"), 17: (1, "Open")}
    # while open, the day is still billed and shown as under review
    b = bill(a, farm["kiran"])
    assert next(d for d in b["days"] if d["date"] == day(18))["amount"] == 200
    assert re.search(r"Fri 18 Dec</td>(?:(?!</tr>).)*Under review", text(kiran.get("/milk/bill")), re.S)
    milk_before = b["totals"]["milk"]
    # the owner sees each beside what was recorded, and answers
    inbox = text(admin.get("/farm/milk"))
    assert "No bottle at the door" in inbox and "Planned (not marked)" in inbox
    ids = {r["date"].day: r["id"] for r in rows(a, "SELECT * FROM milk_complaints WHERE subscription_id=%s", (sid,))}
    admin.post(f"/admin/milk/complaints/{ids[18]}/decide", {"action": "accept"})
    admin.post(f"/admin/milk/complaints/{ids[17]}/decide", {"action": "reject", "remark": "Delivered at 6:10, photo taken"})
    d18, d17 = delivery(a, sid, day(18)), delivery(a, sid, day(17))
    assert (d18["qty"], d18["status"], d18["amount"], d18["source"]) == (0, "Not delivered", 0, "Complaint")
    assert (d17["qty"], d17["amount"]) == (2, 200)
    assert bill(a, farm["kiran"])["totals"]["milk"] == milk_before - 200
    page = text(kiran.get("/milk/bill"))
    assert "Complaint approved" in page and "Delivered at 6:10, photo taken" in page
    # answered: final
    kiran.post("/milk/complaint", {"day": f"{sid}:2026-12-17", "qty": "0"})
    assert one(a, "SELECT status FROM milk_complaints WHERE id=%s", (ids[17],))["status"] == "Rejected"
    # staff can't change a day an accepted complaint has fixed
    with a.app.test_request_context():
        assert next(r for r in a._mark_rows(day(18)) if r["sub"]["id"] == sid)["locked"]


def test_the_calendar_and_the_bill_agree(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 12:00")
    kiran = login(a, "kiran", "kiran123")
    month = kiran.get(f"/milk/{sid}/month.json?month=2026-12").get_json()
    days = {date.fromisoformat(x["date"]): x for x in month["days"]}
    b = bill(a, farm["kiran"])
    billed = {d["date"]: d for d in b["days"]}
    for d, x in days.items():
        if d in billed:  # every day on the bill: the same litres, rate and amount
            got = (x["qty"], x["rate"], x["amount"])
            assert got == tuple(float(billed[d][k]) for k in ("qty", "rate", "amount")), d
        elif d < day(20):  # a past day not on the bill: nothing delivered, nothing to pay
            assert (x["qty"], x["amount"]) == (0, None), d
    assert month["month_total"] == float(b["totals"]["milk"])
    assert (days[day(7)]["state"], days[day(8)]["state"], days[day(9)]["state"]) == ("paused", "not_delivered", "delivered")
    # the 18th: report accepted, billed at 0; the 17th: report rejected, billed as delivered
    assert days[day(18)]["state"] == "not_delivered" and days[day(18)]["complaint"]["status"] == "Accepted"
    assert days[day(17)]["state"] == "delivered" and days[day(17)]["complaint"]["status"] == "Rejected"
    assert days[day(22)]["amount"] == 200 and days[day(22)]["rate"] == 100  # coming days at the price valid then
    assert (month["prev"], month["next"]) == (None, "2027-01")  # nothing before the first month
    page = text(kiran.get("/milk"))
    assert f"This month so far: {a.money(b['totals']['milk'])}" in page and "₹100.00/L" in page


# ------------------------------------------------------------------ who sees what

def test_customers_see_only_their_own(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 12:00")
    other = login(a, "other", "other123")
    assert "Kiran" not in text(other.get("/milk")) and "Kiran" not in text(other.get("/milk/bill?month=2026-12"))
    for url, data in [(f"/milk/{sid}/tomorrow", {"action": "skip"}), (f"/milk/{sid}/change", {"qty": "5"}),
                      (f"/milk/{sid}/day", {"date": "2026-12-28", "qty": "0"}),
                      (f"/milk/{sid}/day", {"date": "2026-12-28", "action": "resume"}),
                      (f"/milk/{sid}/pause/1/end", {}),
                      (f"/milk/{sid}/pause", {"from_date": "2026-12-25"}), (f"/milk/{sid}/stop", {"from_date": "2026-12-25"}),
                      ("/milk/complaint", {"day": f"{sid}:2026-12-19", "qty": "0"})]:
        assert other.post(url, data).status_code == 404, url
    for url in (f"/milk/{sid}/month.json", f"/milk/{sid}/settings"):
        assert other.get(url).status_code == 404, url
    for url in ("/farm/milk", "/farm/milk/customers", "/farm/milk/bills", "/farm/milk/settings",
                f"/farm/milk/customers/{sid}/panel"):
        assert other.get(url).status_code == 403, url
    assert other.post(f"/farm/milk/deliveries/{sid}", {"date": "2026-12-20", "status": "Not delivered"}).status_code == 403
    for url in ("/admin/milk/bills", f"/admin/milk/bills/{farm['kiran']}", "/milk/delivery", "/milk/deliveries",
                "/admin/milk/prices"):
        assert other.get(url).status_code == 403, url
    assert one(a, "SELECT COUNT(*) n FROM milk_complaints WHERE subscription_id=%s AND date=%s", (sid, day(19)))["n"] == 0
    assert one(a, "SELECT COUNT(*) n FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, day(28)))["n"] == 0


def test_staff_deliver_but_never_see_prices_bills_requests_or_complaints(fresh_db, farm, clock):
    a = fresh_db
    clock("2026-12-20 12:00")
    staff = login(a, "staff", "staff123")
    for url in ("/admin/milk/prices", "/admin/milk/bills", f"/admin/milk/bills/{farm['kiran']}", "/admin/milk/requests",
                "/admin/milk/complaints", "/admin/milk/subscriptions", "/admin/milk/bills.xlsx", "/farm/milk/customers",
                "/farm/milk/bills", "/farm/milk/settings", f"/farm/milk/customers/{kiran_sid(a, farm)}/panel"):
        assert staff.get(url).status_code == 403, url
    assert staff.post("/admin/milk/payments", {"customer_id": farm["kiran"], "amount": "1"}).status_code == 403
    for url in ("/farm/milk", "/farm/milk?date=2026-12-19", "/farm/milk?show=today", "/milk/delivery?date=2026-12-19",
                "/milk/deliveries?date=2026-12-19", "/dashboard"):
        page = text(staff.get(url, follow_redirects=True))
        assert "₹" not in page and "Needs your answer" not in page and "/farm/milk/settings" not in page, url
        assert "/farm/milk/bills" not in page and "data-milk-badge" not in page, url
    sheet = load_workbook(io.BytesIO(staff.get("/milk/delivery.xlsx?date=2026-12-19").data)).active
    cells = [c for row in sheet.iter_rows(values_only=True) for c in row if c is not None]
    assert "Kiran Patil" in cells and not any(isinstance(c, str) and ("₹" in c or "Rate" in c) for c in cells)
    assert 90 not in cells and 100 not in cells  # no prices, only litres


def test_dashboard_milk_tile(fresh_db, farm, clock):
    clock("2026-12-20 12:00")
    admin = text(login(fresh_db, "admin", "admin123").get("/dashboard"))
    tile = re.search(r'<a class="tile" href="/farm/milk">.*?</a>', admin, re.S).group(0)
    assert "Milk for tomorrow" in tile and "3 L" in tile and "unpaid" in tile  # Kiran's 2 L and Bala's 1 (the 21st)


def test_bill_downloads_and_marathi(fresh_db, farm, clock):
    clock("2026-12-20 12:00")
    kiran = login(fresh_db, "kiran", "kiran123")
    book = load_workbook(io.BytesIO(kiran.get("/milk/bill.xlsx?month=2026-12").data)).active
    assert [c.value for c in book[1]][:5] == ["Date", "Item", "Litres / qty", "Rate", "Amount"]
    page = text(kiran.get("/milk/bill?month=2026-12"))
    assert "data-print" in page and "Download PDF" in page
    kiran.get("/lang/mr")
    assert "दुधाचे बिल" in text(kiran.get("/milk/bill?month=2026-12"))
    assert "या महिन्यात आतापर्यंत" in text(kiran.get("/milk"))


def test_a_customer_with_milk_records_is_kept(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    admin.post(f"/admin/users/{farm['kiran']}/delete")
    assert one(fresh_db, "SELECT id FROM users WHERE id=%s", (farm["kiran"],))


def test_change_pause_and_stop(fresh_db, farm, clock):
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 21:00")  # after the cutoff: the earliest change is the 22nd
    kiran = login(a, "kiran", "kiran123")

    def plan(n):
        with a.app.test_request_context():
            sub = a._subs("s.id=%s", (sid,))[0]
            return a._plan_rows([sub], day(n))[0]

    kiran.post(f"/milk/{sid}/change", {"qty": "1", "frequency": "every_2", "from_date": "2026-12-21"})  # too soon
    assert plan(21)["qty"] == 2
    kiran.post(f"/milk/{sid}/change", {"qty": "1", "frequency": "every_2", "from_date": "2026-12-23"})
    kiran.post(f"/milk/{sid}/change", {"qty": "1.5", "frequency": "every_2", "from_date": "2026-12-25"})  # litres only
    # more milk is a request (MILK_PLAN.md step 5): the plan stays until the owner approves it
    req = one(a, "SELECT * FROM milk_plan_requests WHERE subscription_id=%s AND status='Waiting'", (sid,))
    assert req["qty"] == D("1.5") and plan(25)["qty"] == 1
    login(a, "admin", "admin123").post(f"/admin/milk/plan-requests/{req['id']}/answer",
                                       {"action": "approve", "from_date": "2026-12-25"})
    terms = rows(a, "SELECT effective_from, qty, frequency, anchor FROM milk_subscription_terms WHERE subscription_id=%s"
                 " ORDER BY effective_from", (sid,))
    assert [(t["effective_from"].day, t["qty"], t["frequency"], t["anchor"].day) for t in terms] == [
        (1, 2, "daily", 1), (23, 1, "every_2", 23), (25, D("1.5"), "every_2", 23)]  # the rhythm stays: 23, 25, 27...
    assert [plan(n)["qty"] for n in (22, 23, 24, 25, 26)] == [2, 1, 0, D("1.5"), 0]
    kiran.post(f"/milk/{sid}/pause", {"from_date": "2026-12-27", "to_date": ""})  # a customer must give the last day
    kiran.post(f"/milk/{sid}/pause", {"from_date": "2026-12-27", "to_date": "2026-12-28"})
    assert (plan(27)["reason"], plan(29)["qty"]) == ("paused", D("1.5"))
    kiran.post(f"/milk/{sid}/stop", {"from_date": "2026-12-31"})
    sub = one(a, "SELECT status, end_date FROM milk_subscriptions WHERE id=%s", (sid,))
    assert (sub["status"], sub["end_date"]) == ("Stopped", day(30))
    assert (plan(29)["qty"], plan(31)["reason"]) == (D("1.5"), "stopped")
    page = text(kiran.get(f"/milk/{sid}/settings"))
    assert "Last delivery day: Wed 30 Dec 2026." in page and "Paused" in page


def test_admin_milk_pages_show_and_every_field_is_labelled(fresh_db, farm, clock):
    from test_ui import Page
    clock("2026-12-20 12:00")
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    admin, kiran = login(a, "admin", "admin123"), login(a, "kiran", "kiran123")
    pages = [(admin, u) for u in ("/farm/milk", "/farm/milk?show=evening", "/farm/milk?show=today",
                                  "/farm/milk?date=2026-12-19", "/farm/milk/customers", "/farm/milk/customers?status=Stopped",
                                  f"/farm/milk/customers?open={sid}", f"/farm/milk/customers/{sid}/panel",
                                  "/farm/milk/bills", "/farm/milk/bills?month=2026-11", "/farm/milk/settings",
                                  "/admin/milk/subscriptions/new", f"/admin/milk/bills/{farm['kiran']}")]
    pages += [(login(a, "staff", "staff123"), u) for u in ("/farm/milk", "/farm/milk?show=today")]
    pages += [(kiran, u) for u in ("/milk", f"/milk/{sid}/settings", "/milk/new", "/milk/bill",
                                   "/milk/bill?month=2026-11", "/cart", "/shop")]
    problems = {}
    for b, url in pages:
        r = b.get(url)
        assert r.status_code == 200, url
        p = Page()
        p.feed(text(r))
        if p.unlabelled():
            problems[url] = p.unlabelled()
    assert problems == {}
    assert admin.get("/admin/milk/bills.xlsx?month=2026-12").status_code == 200
    assert admin.get(f"/admin/milk/bills/{farm['kiran']}.xlsx").status_code == 200


# ------------------------------------------------------------------ the My milk calendar, in January
# Meera subscribes herself on 3 January: 2 L of cow milk every day from the 4th, at ₹100 a litre. These tests come
# last: they move the clock into January.

def meera(a, farm):
    if "meera" not in farm:
        with a.app.app_context():
            farm["meera"] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode)"
                                 " VALUES ('meera', %s, 'Meera Kulkarni', 'customer', 'Rajwada', 'Sangli', '416416')",
                                 (generate_password_hash("meera123"),))
    return login(a, "meera", "meera123")


def meera_sid(a, farm):
    return one(a, "SELECT id FROM milk_subscriptions WHERE customer_id=%s", (farm["meera"],))["id"]


def request_on(a, sid, d):
    return one(a, "SELECT kind, qty, status FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, d))


def jan(n):
    return day(n, 1, 2027)


def test_meera_subscribes_and_sees_her_calendar(fresh_db, farm, clock):
    a = fresh_db
    clock("2027-01-03 10:00")
    m = meera(a, farm)
    r = m.post("/milk/new", {"product_id": farm["cow"], "qty": "2", "frequency": "daily", "slot": "Morning",
                             "start_date": "2027-01-04", "address": "Rajwada, Sangli"})
    sid = meera_sid(a, farm)
    assert r.headers["Location"].endswith("/milk")  # a request: the owner approves it first (MILK_PLAN.md step 5)
    login(a, "admin", "admin123").post(f"/admin/milk/subscriptions/{sid}/answer",
                                       {"action": "approve", "start_date": "2027-01-04"})
    page = text(m.get("/milk"))
    assert "A2 cow milk</b> · 2 L · Daily · ₹100.00/L" in page and "This month so far: ₹0.00" in page
    assert f'href="/milk/{sid}/settings"' in page and "Tomorrow&#39;s milk" not in page
    assert "Tomorrow: 2 L" in text(m.get("/shop"))  # the customer's home page links to the day
    days = days_of(m, sid, "2027-01")
    assert (days[3]["state"], days[4]["state"], days[4]["amount"], days[4]["editable"]) == ("none", "normal", 200, True)


def test_a_day_next_week_can_be_changed_at_any_hour(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-04 23:00")  # after the cutoff
    m.post(f"/milk/{sid}/day", {"date": "2027-01-11", "qty": "0.5", "action": "set"})
    assert request_on(a, sid, jan(11)) == {"kind": "Less", "qty": D("0.5"), "status": "Accepted"}
    m.post(f"/milk/{sid}/day", {"date": "2027-01-06", "qty": "1", "action": "set"})  # the day after tomorrow: open
    assert request_on(a, sid, jan(6))["kind"] == "Less"
    m.post(f"/milk/{sid}/day", {"date": "2027-01-06", "action": "regular"})  # back to regular: the request goes
    assert request_on(a, sid, jan(6)) is None
    days = days_of(m, sid, "2027-01")
    assert (days[11]["state"], days[11]["qty"], days[11]["amount_text"]) == ("changed", 0.5, "₹50.00")


def test_zero_litres_says_no_milk(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-04 23:00")
    r = m.post(f"/milk/{sid}/day", {"date": "2027-01-12", "qty": "0", "action": "set"})
    page = text(m.get(r.headers["Location"]))
    assert "No milk on 12 Jan 2027." in page and "Done: 0 L" not in page
    assert request_on(a, sid, jan(12)) == {"kind": "Skip", "qty": D("0"), "status": "Accepted"}
    m.get("/lang/mr")
    r = m.post(f"/milk/{sid}/day", {"date": "2027-01-12", "qty": "0", "action": "set"})
    assert "12 जाने 2027 रोजी दूध नाही." in text(m.get(r.headers["Location"]))
    m.get("/lang/en")


@pytest.mark.parametrize("hhmm, allowed", [("20:31", False), ("20:29", True)])
def test_tomorrow_is_closed_after_8_30_pm(fresh_db, farm, clock, hhmm, allowed):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    with a.app.app_context():
        a.ex("DELETE FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, jan(5)))
    clock(f"2027-01-04 {hhmm}")
    tomorrow = days_of(m, sid, "2027-01")[5]
    assert tomorrow["editable"] is allowed
    assert tomorrow["locked"] == (None if allowed else "Changes for tomorrow closed at 8:30 PM.")
    r = m.post(f"/milk/{sid}/day", {"date": "2027-01-05", "qty": "1", "action": "set"})
    assert (request_on(a, sid, jan(5)) is not None) is allowed
    if not allowed:
        assert "Changes for tomorrow closed at 8:30 PM." in text(m.get(r.headers["Location"]))
    # today and the days before are never open
    m.post(f"/milk/{sid}/day", {"date": "2027-01-04", "qty": "0", "action": "set"})
    assert request_on(a, sid, jan(4)) is None


def test_an_extra_on_a_calendar_day_waits_for_the_owner(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-04 21:00")
    m.post(f"/milk/{sid}/day", {"date": "2027-01-09", "qty": "3", "action": "set"})
    assert request_on(a, sid, jan(9)) == {"kind": "Extra", "qty": D("3"), "status": "Pending"}
    d9 = days_of(m, sid, "2027-01")[9]
    assert (d9["state"], d9["label"], d9["qty"]) == ("waiting", "Waiting", 2)  # the regular 2 L until accepted
    assert "Meera Kulkarni" in text(login(a, "admin", "admin123").get("/farm/milk"))


def test_a_paused_range_is_not_billed(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-04 21:00")  # the earliest day is the 6th
    m.post(f"/milk/{sid}/day", {"date": "2027-01-07", "qty": "4", "action": "set"})  # an extra, then a pause
    back = f"/milk?sub={sid}&month=2027-01"
    r = m.post(f"/milk/{sid}/pause", {"from_date": "2027-01-06", "to_date": "2027-01-08", "back": back})
    assert r.headers["Location"].endswith(back)
    assert request_on(a, sid, jan(7)) is None  # off the owner's list: no milk that day anyway
    days = days_of(m, sid, "2027-01")
    assert [days[n]["state"] for n in (5, 6, 7, 8, 9)] == ["changed", "paused", "paused", "paused", "waiting"]
    assert days[7]["pauses"][0]["to"] == "2027-01-08"
    m.post(f"/milk/{sid}/day", {"date": "2027-01-08", "action": "resume"})  # milk again from the 8th
    assert days_of(m, sid, "2027-01")[8]["state"] == "normal"
    clock("2027-01-12 10:00")
    b = bill(a, farm["meera"], "2027-01")
    litres = {d["date"].day: d["qty"] for d in b["days"]}
    # the 5th: 1 L (asked at 20:29); 6th and 7th paused: not billed; the unanswered extra on the 9th: the regular
    # 2 L; the 11th: 0.5 L
    assert litres == {4: 2, 5: 1, 8: 2, 9: 2, 10: 2, 11: D("0.5")}
    assert b["totals"]["milk"] == D("950")
    month = m.get(f"/milk/{sid}/month.json?month=2027-01").get_json()
    assert month["month_total"] == 950 and month["days"][5]["state"] == "paused"  # the 6th, after the day
    assert "This month so far: ₹950.00" in text(m.get("/milk"))


def test_changing_the_plan_clears_later_day_changes(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    m.post(f"/milk/{sid}/day", {"date": "2027-01-20", "qty": "1", "action": "set"})
    m.post(f"/milk/{sid}/day", {"date": "2027-01-14", "qty": "1", "action": "set"})
    m.post(f"/milk/{sid}/change", {"qty": "1", "frequency": "every_2", "from_date": "2027-01-15"})
    assert request_on(a, sid, jan(20)) is None and request_on(a, sid, jan(14)) is not None


def test_a_customer_cannot_touch_another_customers_days(fresh_db, farm, clock):
    a = fresh_db
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    kiran = login(a, "kiran", "kiran123")
    assert kiran.get(f"/milk/{sid}/month.json?month=2027-01").status_code == 404
    assert kiran.get(f"/milk/{sid}/settings").status_code == 404
    assert kiran.post(f"/milk/{sid}/day", {"date": "2027-01-25", "qty": "0", "action": "set"}).status_code == 404
    assert kiran.post(f"/milk/{sid}/pause", {"from_date": "2027-01-25", "to_date": "2027-01-26"}).status_code == 404
    assert request_on(a, sid, jan(25)) is None
    assert one(a, "SELECT COUNT(*) n FROM milk_pauses WHERE subscription_id=%s AND from_date=%s", (sid, jan(25)))["n"] == 0


# ------------------------------------------------------------------ the farm's Milk page: tabs, old addresses, inline actions
# Still January. JSON = what the page's script asks for; without it the same endpoints flash and redirect.

JSON = {"Accept": "application/json"}


def waiting(a):
    r = one(a, "SELECT (SELECT COUNT(*) FROM milk_day_requests WHERE status='Pending' AND date>=%s)"
               " + (SELECT COUNT(*) FROM milk_complaints WHERE status='Open') AS n", (jan(12),))
    return r["n"]


def test_the_milk_page_has_four_tabs_and_staff_see_today_only(fresh_db, farm, clock):
    a = fresh_db
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    admin, staff = login(a, "admin", "admin123"), login(a, "staff", "staff123")
    today = text(admin.get("/farm/milk"))
    for href in ('href="/farm/milk"', 'href="/farm/milk/customers"', 'href="/farm/milk/bills"', 'href="/farm/milk/settings"'):
        assert href in today, href
    # tomorrow (the 13th): Meera's 2 L of cow milk, the only delivery left
    assert re.search(r"Tomorrow: 2 L</b> \(A2 cow milk 2 L\)\s+·\s+1 customer\s+·\s+\d+ paused", today)
    assert "Meera Kulkarni" in today and "Tomorrow morning" in today
    customers = text(admin.get("/farm/milk/customers"))
    assert re.search(rf'data-panel="/farm/milk/customers/{sid}/panel"><b>Meera Kulkarni</b>', customers)
    assert "Kiran Patil" in customers and "Bala Joshi" in customers
    assert "Meera" in text(admin.get("/farm/milk/customers?q=rajwada")) and \
        "Kiran Patil" not in text(admin.get("/farm/milk/customers?q=rajwada"))
    bills = text(admin.get("/farm/milk/bills?month=2027-01"))
    assert "<tfoot><tr><th>Total</th>" in bills and "Meera Kulkarni" in bills and "9.5 L" in bills
    settings = text(admin.get("/farm/milk/settings"))
    assert 'class="big-input" name="price"' in settings and "Price not set yet" in settings  # buffalo has none
    assert "<summary>History</summary>" in settings
    # staff: Today only, no prices, no answers, no other tabs
    page = text(staff.get("/farm/milk"))
    assert "Meera Kulkarni" in page and 'href="/farm/milk/customers"' not in page and "₹" not in page
    for url in ("/farm/milk/customers", "/farm/milk/bills", "/farm/milk/settings", f"/farm/milk/customers/{sid}/panel"):
        assert staff.get(url).status_code == 403, url


def test_the_old_addresses_go_to_their_tab(fresh_db, farm, clock):
    a = fresh_db
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    admin, staff = login(a, "admin", "admin123"), login(a, "staff", "staff123")
    for old, new in [("/milk/delivery", "/farm/milk"), ("/milk/delivery?date=2027-01-10", "/farm/milk?date=2027-01-10"),
                     ("/milk/deliveries", "/farm/milk?show=today"),
                     ("/milk/deliveries?date=2027-01-10", "/farm/milk?date=2027-01-10"),
                     ("/admin/milk/requests", "/farm/milk"), ("/admin/milk/complaints", "/farm/milk"),
                     ("/admin/milk/subscriptions", "/farm/milk/customers"),
                     ("/admin/milk/subscriptions?status=Stopped", "/farm/milk/customers?status=Stopped"),
                     (f"/admin/milk/subscriptions/{sid}", f"/farm/milk/customers?open={sid}"),
                     ("/admin/milk/bills?month=2026-12", "/farm/milk/bills?month=2026-12"),
                     ("/admin/milk/prices", "/farm/milk/settings")]:
        r = admin.get(old)
        assert r.status_code == 302 and r.headers["Location"].endswith(new), (old, r.headers.get("Location"))
        assert admin.get(old, follow_redirects=True).status_code == 200, old
    assert staff.get("/milk/delivery").headers["Location"].endswith("/farm/milk")
    assert staff.get("/admin/milk/requests").status_code == 403  # the owner's addresses stay the owner's
    assert admin.get("/admin/milk/subscriptions/99999").status_code == 404
    # the customer's sheet: on the page with ?open=, or loaded by itself; its calendar is the customer's own
    assert "data-sheet-inline" in text(admin.get(f"/farm/milk/customers?open={sid}"))
    panel = text(admin.get(f"/farm/milk/customers/{sid}/panel"))
    assert "Meera Kulkarni" in panel and f'data-milk-cal="/milk/{sid}/month.json"' in panel and "Record payment" in panel
    m = meera(a, farm)
    assert admin.get(f"/milk/{sid}/month.json?month=2027-01").get_json() == \
        m.get(f"/milk/{sid}/month.json?month=2027-01").get_json()


def test_requests_and_reports_are_answered_inline(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")  # every 2 days from the 15th: the 21st is a delivery day, the 20th is not
    m.post(f"/milk/{sid}/day", {"date": "2027-01-21", "qty": "3", "action": "set"})
    m.post(f"/milk/{sid}/day", {"date": "2027-01-20", "qty": "1", "action": "set"})
    m.post("/milk/complaint", {"day": f"{sid}:2027-01-11", "qty": "0", "note": "Nobody came"})
    admin = login(a, "admin", "admin123")
    page = text(admin.get("/farm/milk"))
    assert re.search(r"Needs your answer <span class=\"badge bad\" data-answer-count>3</span>", page)
    assert "Nobody came" in page and "Wants 3 L" in page and "Wants 1 L" in page
    rid21 = one(a, "SELECT id FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, jan(21)))["id"]
    rid20 = one(a, "SELECT id FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, jan(20)))["id"]
    before = waiting(a)
    r = admin.post(f"/admin/milk/requests/{rid21}/decide", {"action": "accept"}, headers=JSON)
    assert r.status_code == 200 and r.get_json()["ok"] and r.get_json()["waiting"] == before - 1
    assert request_on(a, sid, jan(21))["status"] == "Accepted"
    r = admin.post(f"/admin/milk/requests/{rid21}/decide", {"action": "decline"}, headers=JSON)  # answered already
    assert r.status_code == 409 and not r.get_json()["ok"] and request_on(a, sid, jan(21))["status"] == "Accepted"
    r = admin.post(f"/admin/milk/requests/{rid20}/decide", {"action": "decline", "remark": "No van that day"})
    assert r.status_code == 302  # a plain form: flash and back to the page
    assert request_on(a, sid, jan(20))["status"] == "Declined"
    cid = one(a, "SELECT id FROM milk_complaints WHERE subscription_id=%s AND date=%s", (sid, jan(11)))["id"]
    r = admin.post(f"/admin/milk/complaints/{cid}/decide", {"action": "accept"}, headers=JSON)
    assert r.get_json()["ok"] and r.get_json()["waiting"] == waiting(a)
    d11 = delivery(a, sid, jan(11))
    assert (d11["qty"], d11["status"], d11["source"], d11["amount"]) == (0, "Not delivered", "Complaint", 0)
    assert "Needs your answer" not in text(admin.get("/farm/milk"))  # nothing left: the block is gone


def test_delivery_exceptions_are_noted_inline(fresh_db, farm, clock):
    a = fresh_db
    sid = meera_sid(a, farm)
    clock("2027-01-13 09:00")  # today Meera gets 2 L
    staff, admin = login(a, "staff", "staff123"), login(a, "admin", "admin123")
    page = text(staff.get("/farm/milk?show=today"))
    assert f'action="/farm/milk/deliveries/{sid}"' in page
    assert f'action="/farm/milk/deliveries/{sid}"' not in text(staff.get("/farm/milk"))  # tomorrow can't be marked
    url = f"/farm/milk/deliveries/{sid}"
    r = staff.post(url, {"date": "2027-01-13", "status": "Not delivered"}, headers=JSON)
    assert r.get_json() == {"ok": True, "message": "Meera Kulkarni: not delivered on 13 Jan 2027.",
                            "cells": {"note": "Not delivered"}, "exception": True}
    d = delivery(a, sid, jan(13))
    assert (d["qty"], d["status"], d["source"], d["amount"]) == (0, "Not delivered", "Staff", 0)
    r = staff.post(url, {"date": "2027-01-13", "qty": "1.5", "action": "qty"}, headers=JSON)
    assert r.get_json()["cells"] == {"note": "Gave 1.5 L"}
    assert (delivery(a, sid, jan(13))["qty"], delivery(a, sid, jan(13))["amount"]) == (D("1.5"), 150)
    assert re.search(r'class="[^"]*exception[^"]*" data-row>.*?Meera Kulkarni.*?Gave 1.5 L',
                     text(staff.get("/farm/milk?show=today")), re.S)
    r = staff.post(url, {"date": "2027-01-13", "action": "undo"}, headers=JSON)
    assert r.get_json()["exception"] is False
    assert (delivery(a, sid, jan(13))["qty"], delivery(a, sid, jan(13))["status"]) == (2, "Delivered")
    # not a future day; not a day an accepted report fixed (staff), but the owner may
    r = staff.post(url, {"date": "2027-01-14", "status": "Not delivered"}, headers=JSON)
    assert r.status_code == 400 and delivery(a, sid, jan(14)) is None
    r = staff.post(url, {"date": "2027-01-11", "qty": "2", "action": "qty"}, headers=JSON)
    assert r.status_code == 403 and delivery(a, sid, jan(11))["qty"] == 0
    assert staff.post(url, {"date": "2027-01-13", "qty": "1.25", "action": "qty"}, headers=JSON).status_code == 400
    r = staff.post(url, {"date": "2027-01-13", "status": "Not delivered"})  # a plain form: back to the list
    assert r.status_code == 302 and r.headers["Location"].endswith("/farm/milk?show=today")
    staff.post(url, {"date": "2027-01-13", "action": "undo"})
    # a shop order on the milk bill, brought along today
    with a.app.app_context():
        oid = a.ex("INSERT INTO orders (user_id, total, status, bill_with_milk, expected_delivery)"
                   " VALUES (%s, 110, 'Confirmed', 1, %s)", (farm["meera"], jan(13)))
        a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,'Bilona ghee',110,1)",
             (oid, farm["ghee"]))
    assert f'action="/farm/milk/orders/{oid}/delivered"' in text(staff.get("/farm/milk?show=today"))
    r = staff.post(f"/farm/milk/orders/{oid}/delivered", {}, headers=JSON)
    assert r.get_json()["ok"] and one(a, "SELECT status FROM orders WHERE id=%s", (oid,))["status"] == "Delivered"
    assert staff.post(f"/farm/milk/orders/{oid}/delivered", {}, headers=JSON).status_code == 409
    assert bill(a, farm["meera"], "2027-01")["totals"]["products"] == 110


def test_a_payment_is_recorded_inline(fresh_db, farm, clock):
    a = fresh_db
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    form = {"customer_id": farm["meera"], "amount": "500", "mode": "UPI", "date": "2027-01-13", "month": "2027-01"}
    r = admin.post("/admin/milk/payments", form, headers=JSON)
    t = bill(a, farm["meera"], "2027-01")["totals"]
    assert r.get_json()["ok"] and r.get_json()["cells"] == {"paid": "₹500.00", "due": a.money(t["due"])}
    # the Bills tab's totals row, and the customer's balance in the Customers table (beside the open sheet)
    assert set(r.get_json()["page_cells"]) == {"total-paid", "total-due", f"due-{farm['meera']}"}
    assert r.get_json()["page_cells"][f"due-{farm['meera']}"] == a.money(t["due"])
    assert t["paid"] == 500
    r = admin.post("/admin/milk/payments", {**form, "amount": "0"}, headers=JSON)
    assert r.status_code == 400 and not r.get_json()["ok"]
    r = admin.post("/admin/milk/payments", {**form, "amount": "1"})  # a plain form: flash, back to the Bills tab
    assert r.status_code == 302 and r.headers["Location"].endswith("/farm/milk/bills")
    assert bill(a, farm["meera"], "2027-01")["totals"]["paid"] == 501
    row = re.search(r"Meera Kulkarni</a>.*?</tr>", text(admin.get("/farm/milk/bills?month=2027-01")), re.S).group(0)
    assert 'data-cell="paid" data-label="Paid">₹501.00' in row


def test_one_milk_menu_item_with_one_badge(fresh_db, farm, clock):
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-13 10:00")
    m.post(f"/milk/{sid}/day", {"date": "2027-01-23", "qty": "4", "action": "set"})  # one request waiting
    admin, staff = login(a, "admin", "admin123"), login(a, "staff", "staff123")
    page = text(admin.get("/dashboard"))
    assert len(re.findall(r'<a href="/farm/milk"[^>]*>Milk', page)) == 1
    n = waiting(a)
    assert re.search(rf'>Milk <span class="badge bad" data-milk-badge[^>]*><span aria-hidden="true">{n}</span>', page)
    assert "Delivery list</a>" not in page and "Milk requests" not in page  # the old drop-down is gone
    assert re.search(r'<a class="tile" href="/farm/milk">', page)
    staff_page = text(staff.get("/dashboard"))
    assert '<a href="/farm/milk"' in staff_page and "data-milk-badge" not in staff_page


def test_my_milk_carries_its_first_month_with_fewer_queries(fresh_db, farm, clock, monkeypatch):
    """The page brings the month it shows (no second request), the same data month.json gives, so the calendar and
    the bill still agree (test_the_calendar_and_the_bill_agree); and both answers stay under a query ceiling."""
    import json
    a, sid = fresh_db, kiran_sid(fresh_db, farm)
    clock("2026-12-20 12:00")
    kiran = login(a, "kiran", "kiran123")
    for month in ("2026-12", "2027-01"):
        page = text(kiran.get(f"/milk?sub={sid}&month={month}"))
        first = json.loads(re.search(r'<script type="application/json" data-cal-first>(.*?)</script>', page, re.S)[1])
        assert first == kiran.get(f"/milk/{sid}/month.json?month={month}").get_json(), month
    monkeypatch.setattr(a, "QUERY_STATS", True)
    for url, most in [(f"/milk?sub={sid}", 12), (f"/milk/{sid}/month.json?month=2026-12", 10)]:
        r = kiran.get(url)
        n = int(re.search(r'"(\d+) queries"', r.headers["Server-Timing"])[1])
        assert n <= most, (url, n)  # 7f5898d: /milk 10 + month.json 11 for one look at the calendar


# ------------------------------------------------------------------ Part 3: ask first, and the Today tab after an answer

def test_remove_payment_remove_price_and_stop_ask_first(fresh_db, farm, clock):
    """The three actions that change money or deliveries say exactly what will happen and wait for OK (app.js
    form[data-confirm]); in Marathi too. The stop question names the date chosen in the form ({from}, {last})."""
    a = fresh_db
    meera(a, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    admin.post("/admin/milk/payments", {"customer_id": farm["meera"], "amount": "500", "mode": "UPI",
                                        "date": "2027-01-13", "month": "2027-01"})
    bill = html.unescape(text(admin.get(f"/admin/milk/bills/{farm['meera']}?month=2027-01")))
    assert 'data-confirm="Delete the payment of ₹500.00 on 13 Jan 2027? The balance due goes up by ₹500.00."' in bill
    settings = html.unescape(text(admin.get("/farm/milk/settings")))
    assert re.search(r'data-confirm="Delete the price of ₹[\d,.]+ per litre from \d\d \w{3} \d{4}\? Deliveries from that'
                     r' date are billed at the price before it\."', settings)
    def months_of(raw):  # the attribute as sent (quotes escaped), then read as the browser does
        return json.loads(html.unescape(re.search(r'data-months="([^"]+)"', raw)[1]))
    # the admin's sheet and the customer's own milk settings (the same card)
    for raw in (text(admin.get(f"/farm/milk/customers/{sid}/panel")),
                text(meera(a, farm).get(f"/milk/{sid}/settings"))):
        assert ('data-confirm="Stop the milk from {from}? The last delivery day is {last}. Bills and payments are'
                ' kept."') in html.unescape(raw)
        months = months_of(raw)
        assert months[0] == "Jan" and months[11] == "Dec" and len(months) == 12
    admin.get("/lang/mr")
    raw = text(admin.get(f"/farm/milk/customers/{sid}/panel"))
    assert "पासून दूध बंद करायचे? शेवटचा वितरण दिवस: {last}." in html.unescape(raw)
    assert months_of(raw) == [a.i18n.MONTHS_MR[i] for i in range(12)]
    bill = html.unescape(text(admin.get(f"/admin/milk/bills/{farm['meera']}?month=2027-01")))
    assert "चा ₹500.00 भरणा हटवायचा? भरायची बाकी ₹500.00 ने वाढेल." in bill
    admin.get("/lang/en")


def test_an_answer_redraws_tomorrows_line_and_the_waiting_count(fresh_db, farm, clock):
    """M-02: after Approve, the Today tab's "Tomorrow" line comes back drawn by the same macro as the page, and the
    menu badge's screen-reader text comes with its number, in the visitor's language."""
    a, m = fresh_db, meera(fresh_db, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    admin = login(a, "admin", "admin123")
    before = re.search(r'data-html="milk-top">(.*?)</p>', text(admin.get("/farm/milk")), re.S)[1]
    regular = re.search(r"Tomorrow: ([\d.]+) L</b>", before)[1]
    m.post(f"/milk/{sid}/day", {"date": "2027-01-13", "qty": str(int(float(regular)) + 3), "action": "set"})
    m.post(f"/milk/{sid}/day", {"date": "2027-01-20", "qty": "1", "action": "set"})
    rid13 = one(a, "SELECT id FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, jan(13)))["id"]
    rid20 = one(a, "SELECT id FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, jan(20)))["id"]
    r = admin.post(f"/admin/milk/requests/{rid13}/decide", {"action": "accept"}, headers=JSON).get_json()
    assert r["ok"] and r["page_html"]["milk-top"].startswith(f"<b>Tomorrow: {int(float(regular)) + 3} L</b>")
    assert r["page_html"]["milk-top"] != before
    now = re.search(r'data-html="milk-top">(.*?)</p>', text(admin.get("/farm/milk")), re.S)[1]
    assert now == r["page_html"]["milk-top"]  # the page after a reload shows the same line
    assert r["waiting_text"] == f"Waiting for an answer: {r['waiting']}"
    admin.get("/lang/mr")
    r = admin.post(f"/admin/milk/requests/{rid20}/decide", {"action": "decline"}, headers=JSON).get_json()
    assert r["ok"] and r["waiting_text"] == f"उत्तराच्या प्रतीक्षेत: {r['waiting']}"
    admin.get("/lang/en")
    r = admin.post(f"/admin/milk/requests/{rid20}/decide", {"action": "decline"})  # a plain form: no line worked out
    assert r.status_code == 302


def test_the_customers_table_has_each_balance_as_a_cell(fresh_db, farm, clock):
    """M-10: the payment reply's page_cells["due-<id>"] (test_a_payment_is_recorded_inline) has a cell to land in."""
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    page = text(login(a, "admin", "admin123").get("/farm/milk/customers"))
    assert f'data-cell="due-{farm["meera"]}">₹' in page


# ------------------------------------------------------------------ a payment is saved once (the form's request_id)

def _payments(a, uid, amount=None):
    with a.app.app_context():
        sql, args = "SELECT count(*) AS n FROM milk_payments WHERE customer_id=%s", [uid]
        if amount is not None:
            sql, args = sql + " AND amount=%s", args + [amount]
        return a.q(sql, args, one=True)["n"]


def _pay_form(farm, rid, amount="500", day="2027-01-13"):
    return {"customer_id": farm["meera"], "amount": amount, "mode": "UPI", "date": day, "month": "2027-01",
            "request_id": rid}


def test_a_payment_form_sent_twice_saves_one_payment(fresh_db, farm, clock):
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    page = text(admin.get(f"/admin/milk/bills/{farm['meera']}?month=2027-01"))
    rid = re.search(r'name="request_id" value="([A-Za-z0-9_-]{16,})"', page)[1]  # drawn with the page
    before = _payments(a, farm["meera"])
    first = admin.post("/admin/milk/payments", _pay_form(farm, rid, "321"), headers=JSON).get_json()
    again = admin.post("/admin/milk/payments", _pay_form(farm, rid, "321"), headers=JSON)  # a double click
    assert first["ok"] and again.status_code == 200 and again.get_json()["ok"]
    assert again.get_json()["message"] == "This payment was already recorded."
    assert again.get_json()["cells"] == first["cells"]  # the balance as it really is
    assert _payments(a, farm["meera"]) == before + 1
    r = admin.post("/admin/milk/payments", _pay_form(farm, rid, "321"))  # a plain form sent again: the same
    assert r.status_code == 302 and _payments(a, farm["meera"]) == before + 1
    # each answer brings a fresh id, also "already recorded": the next real payment from that row is saved
    fresh = again.get_json()["request_id"]
    assert fresh not in (rid, first["request_id"])
    assert admin.post("/admin/milk/payments", _pay_form(farm, fresh, "321"), headers=JSON).get_json()["message"] == \
        "Payment of ₹321.00 recorded."
    assert _payments(a, farm["meera"]) == before + 2
    # two forms with the same details are two real payments: never refused
    admin.post("/admin/milk/payments", _pay_form(farm, "another-form-0000001", "321"), headers=JSON)
    assert _payments(a, farm["meera"]) == before + 3


def test_the_same_form_with_changed_details_says_what_was_saved(fresh_db, farm, clock):
    """The first press saved 400 but its answer was lost; the amount was then changed to 450 and pressed again."""
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    rid = "lost-answer-0000000001"
    admin.post("/admin/milk/payments", _pay_form(farm, rid, "400"), headers=JSON)
    n = _payments(a, farm["meera"])
    r = admin.post("/admin/milk/payments", _pay_form(farm, rid, "450"), headers=JSON)
    body = r.get_json()
    assert r.status_code == 409 and not body["ok"] and _payments(a, farm["meera"]) == n
    assert body["message"] == ("A payment of ₹400.00 on 13 Jan 2027 was already saved from this form. The new values"
                               " were not saved: check the bill, then record it again if it is a new payment.")
    assert body["request_id"] != rid and _payments(a, farm["meera"], 450) == 0
    admin.get("/lang/mr")
    body = admin.post("/admin/milk/payments", _pay_form(farm, rid, "450"), headers=JSON).get_json()
    assert "या फॉर्ममधून" in body["message"] and "₹400.00" in body["message"] and "नवीन माहिती जतन झाली नाही" in body["message"]
    admin.get("/lang/en")
    assert admin.post("/admin/milk/payments", _pay_form(farm, body["request_id"], "450"), headers=JSON
                      ).get_json()["ok"]  # with the fresh id it is a new payment
    assert _payments(a, farm["meera"], 450) == 1


def test_a_payment_refused_for_a_mistake_is_saved_once_when_corrected(fresh_db, farm, clock):
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    rid = "mistake-then-fixed-01"
    n = _payments(a, farm["meera"])
    r = admin.post("/admin/milk/payments", _pay_form(farm, rid, "0"), headers=JSON)
    assert r.status_code == 400 and _payments(a, farm["meera"]) == n and r.get_json()["request_id"]
    assert admin.post("/admin/milk/payments", _pay_form(farm, rid, "275"), headers=JSON).get_json()["message"] == \
        "Payment of ₹275.00 recorded."
    again = admin.post("/admin/milk/payments", _pay_form(farm, rid, "275"), headers=JSON).get_json()
    assert again["message"] == "This payment was already recorded." and _payments(a, farm["meera"]) == n + 1


def test_two_presses_at_the_same_moment_save_one_payment(fresh_db, farm, clock):
    import threading
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    one, two = login(a, "admin", "admin123"), login(a, "admin", "admin123")
    rid, answers, gate = "same-moment-000000001", [], threading.Barrier(2)

    def press(b):
        gate.wait()
        answers.append(b.post("/admin/milk/payments", _pay_form(farm, rid, "333"), headers=JSON).get_json())
    threads = [threading.Thread(target=press, args=(b,)) for b in (one, two)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert _payments(a, farm["meera"], 333) == 1  # the unique index lets one through
    assert sorted(x["message"] for x in answers) == ["Payment of ₹333.00 recorded.", "This payment was already recorded."]


def test_a_retry_after_a_busy_page_saves_nothing_more(fresh_db, farm, clock, monkeypatch):
    """The payment was saved, then the page failed (the connection lost while the balance was read): the user saw
    'could not confirm' and pressed again. Still one payment."""
    a = fresh_db
    meera(a, farm)
    clock("2027-01-13 10:00")
    admin = login(a, "admin", "admin123")
    rid = "busy-then-retry-00001"
    real = a._bill_summary

    def lost(*args, **kw):
        raise a.psycopg.OperationalError("server closed the connection unexpectedly")
    monkeypatch.setattr(a, "_bill_summary", lost)
    r = admin.post("/admin/milk/payments", _pay_form(farm, rid, "444"), headers=JSON)
    assert r.status_code == 503 and r.get_json()["message"] == \
        "We could not confirm that this was saved. Please check before trying again."
    monkeypatch.setattr(a, "_bill_summary", real)
    again = admin.post("/admin/milk/payments", _pay_form(farm, rid, "444"), headers=JSON).get_json()
    assert again["ok"] and again["message"] == "This payment was already recorded."
    assert _payments(a, farm["meera"], 444) == 1


def test_the_delivery_list_shows_the_pincode_once(fresh_db, farm, clock):
    """M-05: an address made at sign-up already ends with the pincode; it was shown a second time beside it."""
    a = fresh_db
    meera(a, farm)
    sid = meera_sid(a, farm)
    clock("2027-01-12 10:00")
    admin = login(a, "admin", "admin123")

    def area():
        page = text(admin.get("/farm/milk"))
        return re.search(r'<td class="where" data-label="Area">(.*?)</td>', page, re.S)[1]
    with a.app.app_context():
        old = a.q("SELECT address FROM milk_subscriptions WHERE id=%s", (sid,), one=True)["address"]
        a.ex("UPDATE milk_subscriptions SET address='Rajwada, Sangli - 416416' WHERE id=%s", (sid,))
    try:
        assert area().count("416416") == 1
        with a.app.app_context():
            a.ex("UPDATE milk_subscriptions SET address='Rajwada' WHERE id=%s", (sid,))
        assert area().count("416416") == 1 and "Rajwada" in area()  # no pincode in the address: shown beside it
    finally:
        with a.app.app_context():
            a.ex("UPDATE milk_subscriptions SET address=%s WHERE id=%s", (old, sid))


# ------------------------------------------------------------------ the cutoff for tomorrow: a Milk Settings value

@pytest.fixture
def cut_customer(fresh_db, farm):
    """A customer with 1 L of cow milk every day from 1 Jan 2027, for the cutoff tests (their own rows only)."""
    a = fresh_db
    with a.app.app_context():
        if not a.q("SELECT 1 FROM users WHERE username='cutoff1'"):
            uid = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode) VALUES"
                       " ('cutoff1', %s, 'Cut Off', 'customer', 'Lane 1', 'Sangli', '416416')",
                       (generate_password_hash("cutoff123"),))
            sid = a.ex("INSERT INTO milk_subscriptions (customer_id, product_id, address, start_date) VALUES"
                       " (%s, %s, 'Lane 1', '2027-01-01')", (uid, farm["cow"]))
            a.ex("INSERT INTO milk_subscription_terms (subscription_id, effective_from, qty, frequency, anchor) VALUES"
                 " (%s, '2027-01-01', 1, 'daily', '2027-01-01')", (sid,))
        sid = a.q("SELECT s.id FROM milk_subscriptions s JOIN users u ON u.id=s.customer_id WHERE u.username='cutoff1'",
                  one=True)["id"]
        a.ex("DELETE FROM milk_day_requests WHERE subscription_id=%s", (sid,))
        a.ex("DELETE FROM milk_pauses WHERE subscription_id=%s", (sid,))
    return sid


def _set_cutoff(a, value):
    admin = login(a, "admin", "admin123")
    r = admin.post("/farm/milk/settings", {"cutoff": value})
    assert r.status_code == 302, value
    return admin


def _tomorrow_open(a, sid, b, now_day, tomorrow):
    """Whether the customer may change tomorrow: the calendar says so, and the server agrees (a row is written)."""
    month = tomorrow.strftime("%Y-%m")
    days = {d["date"]: d for d in b.get(f"/milk/{sid}/month.json?month={month}").get_json()["days"]}
    editable = days[tomorrow.isoformat()]["editable"]
    b.post(f"/milk/{sid}/day", {"date": tomorrow.isoformat(), "qty": "2", "action": "set"})
    changed = one(a, "SELECT count(*) AS n FROM milk_day_requests WHERE subscription_id=%s AND date=%s",
                  (sid, tomorrow))["n"] > 0
    b.post(f"/milk/{sid}/pause", {"from_date": tomorrow.isoformat(), "to_date": tomorrow.isoformat()})
    paused = one(a, "SELECT count(*) AS n FROM milk_pauses WHERE subscription_id=%s AND from_date=%s",
                 (sid, tomorrow))["n"] > 0
    with a.app.app_context():
        a.ex("DELETE FROM milk_day_requests WHERE subscription_id=%s", (sid,))
        a.ex("DELETE FROM milk_pauses WHERE subscription_id=%s", (sid,))
    assert editable == changed == paused, (now_day, editable, changed, paused)  # the page and the server agree
    return editable


@pytest.mark.parametrize("cutoff, before, at, after", [("20:30", "20:29", "20:30", "20:31"),
                                                       ("18:00", "17:59", "18:00", "18:01")])
def test_tomorrow_can_be_changed_until_the_cutoff_set_on_milk_settings(fresh_db, farm, clock, cut_customer, cutoff,
                                                                        before, at, after):
    a, sid = fresh_db, cut_customer
    clock("2027-01-14 10:00")
    _set_cutoff(a, cutoff)
    b = login(a, "cutoff1", "cutoff123")
    tomorrow = date(2027, 1, 15)
    results = {}
    for when in (before, at, after):
        clock(f"2027-01-14 {when}")
        results[when] = _tomorrow_open(a, sid, b, when, tomorrow)
    assert results == {before: True, at: False, after: False}  # open only before the cutoff
    clock(f"2027-01-14 {after}")
    day = date(2027, 1, 16)  # the day after tomorrow: open at any hour
    assert b.post(f"/milk/{sid}/day", {"date": day.isoformat(), "qty": "2", "action": "set"}).status_code == 302
    assert one(a, "SELECT count(*) AS n FROM milk_day_requests WHERE subscription_id=%s AND date=%s",
               (sid, day))["n"] == 1
    _set_cutoff(a, "20:30")


@pytest.mark.parametrize("cutoff", ["20:30", "18:00"])
def test_around_midnight_the_new_tomorrow_opens(fresh_db, farm, clock, cut_customer, cutoff):
    a, sid = fresh_db, cut_customer
    clock("2027-01-14 10:00")
    _set_cutoff(a, cutoff)
    b = login(a, "cutoff1", "cutoff123")
    clock("2027-01-14 23:59")
    assert _tomorrow_open(a, sid, b, "23:59", date(2027, 1, 15)) is False  # still after the cutoff
    for when in ("00:00", "00:01"):
        clock(f"2027-01-15 {when}")
        assert _tomorrow_open(a, sid, b, when, date(2027, 1, 16)) is True  # a new day: its tomorrow is open
        days = {d["date"]: d for d in b.get(f"/milk/{sid}/month.json?month=2027-01").get_json()["days"]}
        assert days["2027-01-15"]["editable"] is False  # the old tomorrow is today now
        assert days["2027-01-15"]["locked"] == "Today's milk is already on its way."
    _set_cutoff(a, "20:30")


def test_the_cutoff_setting_changes_the_texts_and_refuses_a_bad_time(fresh_db, farm, clock, cut_customer):
    a, sid = fresh_db, cut_customer
    clock("2027-01-14 19:00")
    admin = _set_cutoff(a, "18:00")
    settings = text(admin.get("/farm/milk/settings"))
    assert 'name="cutoff" value="18:00"' in settings and "Now: 6:00 PM." in settings
    b = login(a, "cutoff1", "cutoff123")
    assert "tomorrow until 6:00 PM." in text(b.get(f"/milk?sub={sid}"))
    days = {d["date"]: d for d in b.get(f"/milk/{sid}/month.json?month=2027-01").get_json()["days"]}
    assert days["2027-01-15"]["locked"] == "Changes for tomorrow closed at 6:00 PM."
    b.get("/lang/mr")
    assert "उद्याचे बदल सायंकाळी 6:00 ला बंद झाले." in b.get(f"/milk/{sid}/month.json?month=2027-01").get_json()[
        "days"][14]["locked"]
    b.get("/lang/en")
    for bad in ("11:55", "23:35", "18:03", "six", ""):
        r = admin.post("/farm/milk/settings", {"cutoff": bad})
        page = text(r)
        assert r.status_code == 200 and 'id="err-cutoff" role="alert">Choose a time from 12:00 noon to 11:30 PM' in page
        assert one(a, "SELECT value FROM settings WHERE key='milk_cutoff'", ())["value"] == "18:00"  # not saved
    assert login(a, "staff", "staff123").post("/farm/milk/settings", {"cutoff": "19:00"}).status_code == 403
    _set_cutoff(a, "20:30")
