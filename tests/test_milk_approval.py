"""MILK_PLAN.md step 5, part A: the admin approves milk subscriptions and requests for more milk.

1. A customer's new subscription waits (saved as Stopped, ending before its first day): no delivery, no bill. One
   the admin adds is approved at once.
2. Only the admin approves (from a first day, never in the past) or rejects (with a reason; the customer can ask again).
3. More milk on a running plan is a request; the old plan goes on until it is approved. Less, pause and stop: at once.
4. The customer withdraws a waiting request; lowering, pausing, stopping or a new request withdraws it too.
5. A plan changed after the request (plan_before, or a later pause) cannot be approved: only rejected.
6. The Milk page shows everything waiting, with a count, old and new litres; the customer sees the answer.
7. One answer only: double clicks and two admins.

The farm's clock is fixed (app.farm_now replaced) at 10 Dec 2026, 10:00 India time. The tests run in order.
"""
import re
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from werkzeug.security import generate_password_hash

from conftest import login

IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
D = Decimal


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name in [("staff", "staff", "Ravi Staff"), ("meera", "customer", "Meera Kale"),
                              ("gopal", "customer", "Gopal Rao"), ("asha", "customer", "Asha More")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Lane 7','Sangli','416416','98220 33333')",
                          (u, generate_password_hash(u + "123"), name, role))
        for key, name, price in [("cow", "Cow milk", 90), ("buffalo", "Buffalo milk", 70)]:
            ids[key] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES (%s,'Milk',%s,'litre',0)",
                            (name, price))
            a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s,%s,'2026-12-01')",
                 (ids[key], price))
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


def flashes(page):
    return [re.sub(r"<[^>]+>", "", m) for m in re.findall(r'<div class="flash[^"]*"[^>]*>(.*?)</div>', page, re.S)]


def sub_of(a, uid, pid):
    return one(a, "SELECT * FROM milk_subscriptions WHERE customer_id=%s AND product_id=%s ORDER BY id DESC LIMIT 1",
               (uid, pid))


def ask(b, pid, start="2026-12-12", qty="2", frequency="daily", slot="Morning"):
    return b.post("/milk/new", {"product_id": pid, "qty": qty, "frequency": frequency, "slot": slot,
                                "start_date": start, "address": "Lane 7, Sangli"})


def planned(a, sid, d):
    """What the delivery list plans for the subscription on day d (None: not on it)."""
    with a.app.test_request_context():
        return next((r["qty"] for r in a.milk_plan(d) if r["sub"]["id"] == sid), None)


def answer_box(page):
    m = re.search(r'<section class="card answer-box[^"]*".*?</section>', page, re.S)
    return m[0] if m else ""


# ------------------------------------------------------------------ the rules, as functions

@pytest.mark.parametrize("old, new, more", [
    ((2, "daily", None), (3, "daily", None), True),       # more each delivery
    ((2, "daily", None), (2, "daily", None), False),      # the same
    ((2, "daily", None), (1.5, "daily", None), False),    # less
    ((2, "every_2", None), (2, "daily", None), True),     # same litres, more often: more a month
    ((1, "daily", None), (2, "every_2", None), True),     # the same a month, more each delivery
    ((2, "daily", None), (2, "weekdays", [0, 3]), False),
    ((2, "weekdays", [0]), (2, "weekdays", [0, 3]), True),
])
def test_more_milk_is_more_litres_a_delivery_or_a_month(app_module, old, new, more):
    o = {"qty": D(str(old[0])), "frequency": old[1], "weekdays": old[2]}
    assert app_module.msub.is_more(o, D(str(new[0])), new[1], new[2]) is more


def test_plan_text_has_one_fixed_form(app_module):
    pt = app_module.msub.plan_text
    assert pt({"qty": D("2"), "frequency": "daily", "weekdays": None}, "Morning", "Active") == "2.0|daily||Morning|Active"
    assert pt({"qty": D("1.5"), "frequency": "weekdays", "weekdays": [3, 0]}, "Evening", "Paused") == \
        "1.5|weekdays|0,3|Evening|Paused"
    assert pt({"qty": D("1"), "frequency": "every_2", "weekdays": [1]}, "Morning", "Active") == "1.0|every_2||Morning|Active"


# ------------------------------------------------------------------ 1. a customer's subscription waits

def test_a_customers_new_subscription_waits_and_is_never_delivered_or_billed(fresh_db, farm, clock):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    page = follow(meera, ask(meera, farm["cow"]))
    assert "Your request for Cow milk from 12 Dec 2026 is waiting for the farm&#39;s approval. No milk is delivered or " \
        "billed before that." in flashes(page)
    s = sub_of(a, farm["meera"], farm["cow"])
    assert (s["approval"], s["status"], s["end_date"], s["start_date"]) == \
        ("Waiting", "Stopped", date(2026, 12, 9), date(2026, 12, 12))
    # My milk: the request with Withdraw, and the form offers only the other milk
    assert re.search(r"Cow milk</b> · 2 L · Daily · Morning · from Sat 12 Dec\s*<span class=\"badge warn\">Waiting for "
                     r"approval</span>", page)
    assert f'action="/milk/requests/{s["id"]}/withdraw"' in page
    assert "Cow milk</b> – <span data-price-text>" not in page and "Buffalo milk</b> – <span data-price-text>" in page
    assert planned(a, s["id"], date(2026, 12, 12)) is None
    page = text(ask(meera, farm["cow"], start="2026-12-14"))  # asked again: one request at a time
    assert "A request for Cow milk is already waiting for the farm&#39;s answer." in page
    assert one(a, "SELECT COUNT(*) n FROM milk_subscriptions WHERE customer_id=%s", (farm["meera"],))["n"] == 1
    clock("2026-12-20 10:00")  # days later, still not answered: nothing was delivered or billed
    with a.app.test_request_context():
        a.settle_deliveries()
        assert a.is_milk_subscriber(farm["meera"]) is False
        assert farm["meera"] not in [r["id"] for r in a._bill_summary(date(2026, 12, 1), date(2026, 12, 31))]
    assert one(a, "SELECT COUNT(*) n FROM milk_deliveries WHERE subscription_id=%s", (s["id"],))["n"] == 0
    meera.get("/lang/mr")
    page = text(meera.get("/milk"))
    assert "तुमच्या विनंत्या" in page and "मंजुरीच्या प्रतीक्षेत" in page
    meera.get("/lang/en")


def test_a_subscription_the_admin_adds_is_approved_at_once(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["asha"], "product_id": farm["buffalo"], "qty": "1",
                                                 "frequency": "daily", "slot": "Evening", "start_date": "2026-12-10"})
    s = sub_of(a, farm["asha"], farm["buffalo"])
    assert (s["approval"], s["status"], s["end_date"]) == ("Approved", "Active", None)
    assert planned(a, s["id"], date(2026, 12, 11)) == 1


def test_create_subscription_always_says_its_approval(app_module):
    import inspect
    p = inspect.signature(app_module.create_subscription).parameters["approval"]
    assert p.kind is p.KEYWORD_ONLY and p.default is p.empty  # never the database's default


# ------------------------------------------------------------------ 2. only the admin answers

def test_only_the_admin_answers_a_subscription_request(fresh_db, farm):
    a, s = fresh_db, sub_of(fresh_db, farm["meera"], farm["cow"])
    for who in ("staff", "meera"):
        b = login(a, who, who + "123")
        assert b.post(f"/admin/milk/subscriptions/{s['id']}/answer", {"action": "approve"}).status_code == 403
    assert sub_of(a, farm["meera"], farm["cow"])["approval"] == "Waiting"


def test_the_milk_page_shows_every_request_with_a_count(fresh_db, farm, clock):
    admin = login(fresh_db, "admin", "admin123")
    clock("2026-12-13 10:00")  # the asked first day (12 Dec) has passed: tomorrow is suggested
    page = text(admin.get("/farm/milk"))
    box = answer_box(page)
    s = sub_of(fresh_db, farm["meera"], farm["cow"])
    item = re.search(r'<li data-row id="ask-sub-%d">.*?</li>' % s["id"], box, re.S)[0]
    assert "New subscription</b> · Meera Kale · Cow milk" in item
    assert "Asks for 2 L · Daily, Morning, from Sat 12 Dec" in item
    assert 'name="start_date" value="2026-12-14" min="2026-12-13"' in item
    assert re.search(r'Needs your answer <span class="badge bad" data-answer-count>1</span>', box)
    assert re.search(r'>Milk <span class="badge bad" data-milk-badge[^>]*><span aria-hidden="true">1</span>', page)
    admin.get("/lang/mr")
    assert "नवीन सदस्यता" in answer_box(text(admin.get("/farm/milk")))
    admin.get("/lang/en")


@pytest.mark.parametrize("reason, message", [("", "Write the reason for rejecting the request."),
                                             ("x" * 201, "Keep the reason to 200 characters or fewer.")])
def test_rejecting_needs_a_short_reason(fresh_db, farm, reason, message):
    admin = login(fresh_db, "admin", "admin123")
    s = sub_of(fresh_db, farm["meera"], farm["cow"])
    page = follow(admin, admin.post(f"/admin/milk/subscriptions/{s['id']}/answer", {"action": "reject", "reason": reason}))
    assert message in flashes(page) and sub_of(fresh_db, farm["meera"], farm["cow"])["approval"] == "Waiting"


def test_a_rejected_request_shows_its_reason_and_the_customer_can_ask_again(fresh_db, farm):
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    s = sub_of(a, farm["meera"], farm["cow"])
    url = f"/admin/milk/subscriptions/{s['id']}/answer"
    page = follow(admin, admin.post(url, {"action": "reject", "reason": "No  milk in that area"}))
    assert "Meera Kale: the subscription request was rejected." in flashes(page)
    r = sub_of(a, farm["meera"], farm["cow"])
    assert (r["approval"], r["owner_remark"], r["status"], r["decided_by"]) == ("Rejected", "No milk in that area", "Stopped", 1)
    page = follow(admin, admin.post(url, {"action": "approve"}))  # pressed again: one answer only
    assert "This request was already answered: Rejected. Nothing was changed." in flashes(page)
    page = text(meera.get("/milk"))
    assert re.search(r'<span class="badge bad">Rejected</span> No milk in that area', page)
    assert f'href="/milk/new?product_id={farm["cow"]}">Ask again</a>' in page
    meera.get("/lang/mr")
    assert "पुन्हा विचारा" in text(meera.get("/milk"))
    meera.get("/lang/en")
    follow(meera, ask(meera, farm["cow"], start="2026-12-15"))  # asked again: a new request
    assert sub_of(a, farm["meera"], farm["cow"])["approval"] == "Waiting"
    assert "No milk in that area" not in text(meera.get("/milk"))  # the old answer is no longer shown


def test_the_customer_withdraws_a_waiting_request(fresh_db, farm):
    a, gopal = fresh_db, login(fresh_db, "gopal", "gopal123")
    follow(gopal, ask(gopal, farm["buffalo"]))
    s = sub_of(a, farm["gopal"], farm["buffalo"])
    assert login(a, "meera", "meera123").post(f"/milk/requests/{s['id']}/withdraw").status_code == 302  # not hers
    assert sub_of(a, farm["gopal"], farm["buffalo"]) is not None
    page = follow(gopal, gopal.post(f"/milk/requests/{s['id']}/withdraw"))
    assert "Your request was withdrawn." in flashes(page) and sub_of(a, farm["gopal"], farm["buffalo"]) is None
    admin = login(a, "admin", "admin123")
    page = follow(admin, admin.post(f"/admin/milk/subscriptions/{s['id']}/answer", {"action": "approve"}))
    assert "This request was withdrawn by the customer." in flashes(page)


def test_approving_sets_the_first_day_never_in_the_past(fresh_db, farm, clock):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    clock("2026-12-13 10:00")
    s = sub_of(a, farm["meera"], farm["cow"])  # asked from 15 Dec
    url = f"/admin/milk/subscriptions/{s['id']}/answer"
    page = follow(admin, admin.post(url, {"action": "approve", "start_date": "2026-12-12"}))
    assert "The first day cannot be in the past." in flashes(page) and sub_of(a, farm["meera"], farm["cow"])["approval"] == "Waiting"
    page = follow(admin, admin.post(url, {"action": "approve", "start_date": "2026-12-16"}))
    assert "Meera Kale: the subscription is approved. The milk starts on 16 Dec 2026." in flashes(page)
    s = sub_of(a, farm["meera"], farm["cow"])
    assert (s["approval"], s["status"], s["end_date"], s["start_date"], s["decided_by"]) == \
        ("Approved", "Active", None, date(2026, 12, 16), 1)
    t = one(a, "SELECT * FROM milk_subscription_terms WHERE subscription_id=%s", (s["id"],))
    assert (t["effective_from"], t["anchor"]) == (date(2026, 12, 16), date(2026, 12, 16))  # moved with it
    assert planned(a, s["id"], date(2026, 12, 15)) is None and planned(a, s["id"], date(2026, 12, 16)) == 2
    clock("2026-12-18 10:00")
    with a.app.test_request_context():
        a.settle_deliveries()
    days = [r["date"] for r in _rows(a, "SELECT date FROM milk_deliveries WHERE subscription_id=%s ORDER BY date",
                                     (s["id"],))]
    assert days == [date(2026, 12, 16), date(2026, 12, 17)]  # nothing before the first day
    meera = login(a, "meera", "meera123")
    page = text(meera.get("/milk"))
    assert "Your requests" not in page and f'href="/milk/{s["id"]}/settings"' in page  # now a running subscription


def _rows(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args)


def test_a_subscription_running_meanwhile_blocks_the_approval(fresh_db, farm):
    """Asked in an older version of the app, or added by the admin meanwhile: two for one milk is refused."""
    a, admin, gopal = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "gopal", "gopal123")
    follow(gopal, ask(gopal, farm["cow"], start="2026-12-14"))
    waiting = sub_of(a, farm["gopal"], farm["cow"])
    page = text(admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["gopal"], "product_id": farm["cow"],
                                                             "qty": "1", "frequency": "daily", "slot": "Morning",
                                                             "start_date": "2026-12-11"}))
    assert "A request for Cow milk is already waiting for the farm&#39;s answer." in page  # answer it instead
    with a.app.app_context():  # as an older version of the app could save it
        a.ex("INSERT INTO milk_subscriptions (customer_id, product_id, slot, address, start_date) VALUES"
             " (%s, %s, 'Morning', 'Lane 7', '2026-12-11')", (farm["gopal"], farm["cow"]))
    page = follow(admin, admin.post(f"/admin/milk/subscriptions/{waiting['id']}/answer", {"action": "approve"}))
    assert "Gopal Rao already has a running subscription for this milk: reject this request." in flashes(page)
    assert one(a, "SELECT approval FROM milk_subscriptions WHERE id=%s", (waiting["id"],))["approval"] == "Waiting"
    admin.post(f"/admin/milk/subscriptions/{waiting['id']}/answer", {"action": "reject", "reason": "Already running"})


def test_two_admins_answering_at_once_give_one_answer(fresh_db, farm):
    a = fresh_db
    asha = login(a, "asha", "asha123")
    follow(asha, ask(asha, farm["cow"], start="2026-12-14"))
    sid = sub_of(a, farm["asha"], farm["cow"])["id"]
    admins = [login(a, "admin", "admin123") for _ in range(2)]
    forms = [{"action": "approve", "start_date": "2026-12-14"}, {"action": "reject", "reason": "No"}]
    start, answers = threading.Barrier(2), []

    def send(b, f):
        start.wait()
        answers.append(b.post(f"/admin/milk/subscriptions/{sid}/answer", f))
    threads = [threading.Thread(target=send, args=x) for x in zip(admins, forms)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert one(a, "SELECT approval FROM milk_subscriptions WHERE id=%s", (sid,))["approval"] in ("Approved", "Rejected")
    told = [m for b, r in zip(admins, answers) for m in flashes(follow(b, r)) if "already answered" in m]
    assert len(told) == 1


# ------------------------------------------------------------------ 3 and 4. more milk is a request

def meera_sid(a, farm):
    return sub_of(a, farm["meera"], farm["cow"])["id"]


def waiting_plan_request(a, sid):
    return one(a, "SELECT * FROM milk_plan_requests WHERE subscription_id=%s AND status='Waiting'", (sid,))


def test_more_milk_waits_and_the_old_plan_goes_on(fresh_db, farm, clock):
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    sid = meera_sid(a, farm)  # 2 L daily, Morning, from 16 Dec
    page = follow(meera, meera.post(f"/milk/{sid}/change", {"qty": "3", "frequency": "daily", "from_date": "2026-12-20"}))
    assert "Asked for 3 L, Daily, from 20 Dec 2026. The farm will approve or reject it; until then your plan stays as " \
           "it is." in flashes(page)
    r = waiting_plan_request(a, sid)
    assert (r["qty"], r["frequency"], r["from_date"], r["plan_before"]) == (D("3.0"), "daily", date(2026, 12, 20),
                                                                           "2.0|daily||Morning|Active")
    assert planned(a, sid, date(2026, 12, 20)) == 2  # the old plan goes on
    page = text(meera.get("/milk"))
    assert re.search(r"More milk asked: 3 L · Daily from 20 Dec\s*<span class=\"badge warn\">Waiting for approval", page)
    assert f'action="/milk/{sid}/plan-request/withdraw"' in page
    box = answer_box(text(admin.get("/farm/milk")))
    item = re.search(r'<li data-row id="ask-plan-%d">.*?</li>' % r["id"], box, re.S)[0]
    assert "More milk</b> · Meera Kale · Cow milk" in item and "Now 2 L · Daily; asks for 3 L · Daily from Sun 20 Dec" in item
    assert 'value="approve"' in item
    meera.get("/lang/mr")
    assert "जादा दूध मागितले" in text(meera.get("/milk"))
    meera.get("/lang/en")
    # a new request replaces the waiting one
    page = follow(meera, meera.post(f"/milk/{sid}/change", {"qty": "4", "frequency": "daily", "from_date": "2026-12-21"}))
    assert "It replaces your earlier request for more milk." in flashes(page)
    assert one(a, "SELECT COUNT(*) n FROM milk_plan_requests WHERE subscription_id=%s", (sid,))["n"] == 1
    assert waiting_plan_request(a, sid)["qty"] == D("4.0")


def test_less_milk_pause_and_stop_are_at_once_and_withdraw_the_request(fresh_db, farm, clock):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    sid = meera_sid(a, farm)
    page = follow(meera, meera.post(f"/milk/{sid}/change", {"qty": "1.5", "frequency": "daily", "from_date": "2026-12-22"}))
    assert "Your request for more milk was withdrawn." in flashes(page) and waiting_plan_request(a, sid) is None
    assert planned(a, sid, date(2026, 12, 22)) == D("1.5")  # less: at once
    meera.post(f"/milk/{sid}/change", {"qty": "2", "frequency": "daily", "from_date": "2026-12-24"})  # more again
    assert waiting_plan_request(a, sid) is not None
    page = follow(meera, meera.post(f"/milk/{sid}/pause", {"from_date": "2026-12-25", "to_date": "2026-12-26"}))
    assert "Your request for more milk was withdrawn." in flashes(page) and waiting_plan_request(a, sid) is None
    meera.post(f"/milk/{sid}/change", {"qty": "2", "frequency": "daily", "from_date": "2026-12-24"})
    rid = waiting_plan_request(a, sid)["id"]
    page = follow(meera, meera.post(f"/milk/{sid}/plan-request/withdraw"))
    assert "Your request for more milk was withdrawn." in flashes(page) and waiting_plan_request(a, sid) is None
    admin = login(a, "admin", "admin123")
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve"}))
    assert "This request was withdrawn by the customer." in flashes(page)


def test_a_change_by_the_admin_is_at_once_and_withdraws_the_request(fresh_db, farm):
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    sid = meera_sid(a, farm)
    meera.post(f"/milk/{sid}/change", {"qty": "3", "frequency": "daily", "from_date": "2026-12-28"})
    assert waiting_plan_request(a, sid) is not None
    admin.post(f"/milk/{sid}/change", {"qty": "5", "frequency": "daily", "from_date": "2026-12-28"})
    assert waiting_plan_request(a, sid) is None and planned(a, sid, date(2026, 12, 28)) == 5


# ------------------------------------------------------------------ 5. a plan changed after the request

def test_a_request_on_a_plan_changed_since_can_only_be_rejected(fresh_db, farm):
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    sid = meera_sid(a, farm)
    meera.post(f"/milk/{sid}/change", {"qty": "6", "frequency": "daily", "from_date": "2027-01-05"})
    rid = waiting_plan_request(a, sid)["id"]
    meera.post(f"/milk/{sid}/details", {"slot": "Evening", "address": "Lane 7, Sangli"})  # the plan changes: its slot
    item = re.search(r'<li data-row id="ask-plan-%d">.*?</li>' % rid, answer_box(text(admin.get("/farm/milk"))), re.S)[0]
    assert "The plan was changed after the request: it can only be rejected." in item and 'value="approve"' not in item
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve"}))
    assert "The plan was changed after the request: it can only be rejected." in flashes(page)
    assert waiting_plan_request(a, sid)["id"] == rid and planned(a, sid, date(2027, 1, 5)) == 5
    admin.get("/lang/mr")
    assert "विनंतीनंतर योजना बदलली" in answer_box(text(admin.get("/farm/milk")))
    admin.get("/lang/en")
    follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "reject", "reason": "Asked again"}))
    assert one(a, "SELECT status, owner_remark FROM milk_plan_requests WHERE id=%s", (rid,)) == \
        {"status": "Rejected", "owner_remark": "Asked again"}
    page = text(meera.get(f"/milk/{sid}/settings"))
    assert re.search(r'More milk asked: 6 L · Daily from 05 Jan\s*<span class="badge bad">Rejected</span> Asked again', page)


def test_a_pause_made_after_the_request_blocks_it_even_with_the_plan_text_the_same(fresh_db, farm):
    """A pause made in an older version, which did not withdraw the request: the status stays Active."""
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    sid = meera_sid(a, farm)
    meera.post(f"/milk/{sid}/change", {"qty": "6", "frequency": "daily", "from_date": "2027-01-06"})
    rid = waiting_plan_request(a, sid)["id"]
    with a.app.app_context():
        a.ex("INSERT INTO milk_pauses (subscription_id, from_date, to_date, created_at) VALUES"
             " (%s, '2027-01-10', '2027-01-11', now() + interval '1 second')", (sid,))
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve"}))
    assert "The plan was paused after the request: it can only be rejected." in flashes(page)
    admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "reject", "reason": "Paused"})
    with a.app.app_context():
        a.ex("DELETE FROM milk_pauses WHERE subscription_id=%s", (sid,))


def test_approving_more_milk_changes_the_plan_from_a_day_not_in_the_past(fresh_db, farm, clock):
    a, meera, admin = fresh_db, login(fresh_db, "meera", "meera123"), login(fresh_db, "admin", "admin123")
    sid = meera_sid(a, farm)  # 5 L daily from 28 Dec, Evening
    meera.post(f"/milk/{sid}/change", {"qty": "7", "frequency": "daily", "from_date": "2027-01-08"})
    rid = waiting_plan_request(a, sid)["id"]
    clock("2027-01-09 10:00")  # the asked day has passed: tomorrow is suggested
    item = re.search(r'<li data-row id="ask-plan-%d">.*?</li>' % rid, answer_box(text(admin.get("/farm/milk"))), re.S)[0]
    assert 'name="from_date" value="2027-01-10" min="2027-01-09"' in item
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve", "from_date": "2027-01-08"}))
    assert "The first day cannot be in the past." in flashes(page)
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve"}))
    assert "More milk approved: 7 L, Daily, from 10 Jan 2027." in flashes(page)
    r = one(a, "SELECT * FROM milk_plan_requests WHERE id=%s", (rid,))
    assert (r["status"], r["from_date"], r["decided_by"]) == ("Approved", date(2027, 1, 10), 1)
    assert planned(a, sid, date(2027, 1, 9)) == 5 and planned(a, sid, date(2027, 1, 10)) == 7
    page = follow(admin, admin.post(f"/admin/milk/plan-requests/{rid}/answer", {"action": "approve"}))
    assert "This request was already answered: Approved. Nothing was changed." in flashes(page)
    assert "More milk asked" not in text(meera.get("/milk"))  # approved: it is the plan now
    assert planned(a, sid, date(2027, 1, 11)) == 7


def test_only_the_admin_answers_more_milk(fresh_db, farm):
    a, meera = fresh_db, login(fresh_db, "meera", "meera123")
    sid = meera_sid(a, farm)
    meera.post(f"/milk/{sid}/change", {"qty": "9", "frequency": "daily", "from_date": "2027-01-20"})
    rid = waiting_plan_request(a, sid)["id"]
    for who in ("staff", "meera"):
        assert login(a, who, who + "123").post(f"/admin/milk/plan-requests/{rid}/answer",
                                               {"action": "approve"}).status_code == 403
    assert waiting_plan_request(a, sid)["id"] == rid
