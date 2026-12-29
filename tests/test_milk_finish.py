"""MILK_PLAN.md step 5, part B: the remaining parts.

1. Analytics counts one-time milk under its milk, not under the shop, never twice, and only once Delivered.
2. Customer orders: a filter that hides waiting orders still says how many wait in all, with a link to all.
3. Un-cancelling a rejected order takes its stock again once, and is refused when there is not enough.
4. From the plan: Subscribe in the shop and on the website; a visitor logs in or signs up and comes back to the same
   milk with the litres.
"""
import re
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, quote, urlsplit

import pytest
from werkzeug.security import generate_password_hash

from conftest import Browser, farm_today, login

D = Decimal


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        ids["meera"] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                            " VALUES ('meera', %s, 'Meera Kale', 'customer', 'Lane 7', 'Miraj', '416410', '98220 44444')",
                            (generate_password_hash("meera123"),))
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('staff', %s, 'Ravi Staff', 'staff')",
             (generate_password_hash("staff123"),))
        ids["cow"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Cow milk','Milk',90,'litre',0)")
        ids["ghee"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Bilona ghee','Ghee',110,'jar',10)")
        a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 90, '2026-01-01')",
             (ids["cow"],))
    return ids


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


def next_of(url):
    return parse_qs(urlsplit(url).query)["next"][0]


def order(a, uid, status, total, items, slot=None, day=None, **cols):
    """An order as the app saves it: items = [(product id, name, price, qty)]."""
    with a.app.app_context():
        extra = "".join(f", {k}" for k in cols)
        oid = a.ex(f"INSERT INTO orders (user_id, status, total, milk_slot, expected_delivery{extra})"
                   f" VALUES (%s,%s,%s,%s,%s{', %s' * len(cols)})", (uid, status, total, slot, day, *cols.values()))
        for pid, name, price, qty in items:
            a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,%s,%s,%s)",
                 (oid, pid, name, price, qty))
    return oid


# ------------------------------------------------------------------ 1. Analytics

def test_analytics_counts_one_time_milk_under_its_milk_once_delivered(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    y = farm_today() - timedelta(days=1)
    cow, ghee, uid = farm["cow"], farm["ghee"], farm["meera"]
    order(a, uid, "Delivered", D("290.00"), [(ghee, "Bilona ghee", D(110), 1), (cow, "Cow milk", D(90), 2)], "Morning", y)
    order(a, uid, "Confirmed", D("90.00"), [(cow, "Cow milk", D(90), 1)], "Evening", y)       # not delivered: no
    order(a, uid, "Cancelled", D("90.00"), [(cow, "Cow milk", D(90), 1)], "Evening", y)       # cancelled: no
    order(a, uid, "Delivered", D("50.00"), [(cow, "Cow milk", D(50), 1)], None, y)            # older: under the shop
    r = admin.get("/admin/analytics.json?period=30d")
    d = r.get_json()
    slices = {s["key"]: (s["label"], s["amount"]) for s in d["charts"]["slices"]}
    assert slices[f"milk:{cow}"] == ("Cow milk", 180)  # 2 L × ₹90, once
    assert slices["shop:Ghee"][1] == 110 and slices["shop:Milk"][1] == 50
    k = d["kpis"]
    assert k["sales"]["shop"] == 160 and k["sales"]["value"] == 340  # the orders' totals, not counted twice
    assert k["milk_sold"]["value"] == 2  # the delivered one-time litres; the older order is a shop sale
    with a.app.app_context():
        a.ex("DELETE FROM orders")


# ------------------------------------------------------------------ 2. waiting orders under a filter

def test_a_filter_that_hides_waiting_orders_still_shows_how_many_wait(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    oid = order(a, farm["meera"], "Pending", D("110.00"), [(farm["ghee"], "Bilona ghee", D(110), 1)])
    page = text(admin.get("/admin/orders"))
    assert "waiting-hidden" not in page and f'id="answer-{oid}"' in page
    for url in ("/admin/orders?city=Sangli", "/admin/orders?status=Delivered", "/admin/orders?q=nobody"):
        page = text(admin.get(url))
        note = re.search(r'<p class="card waiting-hidden">.*?</p>', page, re.S)[0]
        assert "1 order waits for approval in all." in note and '<a href="/admin/orders">Show all orders</a>' in note, url
        assert f'id="answer-{oid}"' not in page
    admin.get("/lang/mr")
    assert "एकूण 1 ऑर्डर मंजुरीच्या प्रतीक्षेत आहे." in text(admin.get("/admin/orders?city=Sangli"))
    admin.get("/lang/en")


# ------------------------------------------------------------------ 3. un-cancelling a rejected order

def stock(a, pid):
    return one(a, "SELECT stock FROM products WHERE id=%s", (pid,))["stock"]


def test_un_cancelling_a_rejected_order_takes_the_stock_once_and_only_if_there_is_enough(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    ghee = farm["ghee"]
    with a.app.app_context():
        a.ex("UPDATE products SET stock=6 WHERE id=%s", (ghee,))  # 4 jars taken by the order below
    oid = order(a, farm["meera"], "Pending", D("530.00"), [(ghee, "Bilona ghee", D(110), 4), (farm["cow"], "Cow milk", D(90), 1)],
                "Morning", farm_today() + timedelta(days=2))
    url = f"/admin/orders/{oid}/status"
    admin.post(url, {"answer": "1", "status": "Cancelled", "reason": "No jars"})
    assert stock(a, ghee) == 10 and stock(a, farm["cow"]) == 0
    with a.app.app_context():
        a.ex("UPDATE products SET stock=3 WHERE id=%s", (ghee,))  # sold meanwhile
    day = str(farm_today() + timedelta(days=2))
    page = follow(admin, admin.post(url, {"status": "Confirmed", "expected_delivery": day}))
    assert f"Not enough stock to restore order #{oid}: Bilona ghee. Nothing was changed." in flashes(page)
    o = one(a, "SELECT status, rejected FROM orders WHERE id=%s", (oid,))
    assert (o["status"], o["rejected"], stock(a, ghee)) == ("Cancelled", 1, 3)
    admin.get("/lang/mr")
    page = follow(admin, admin.post(url, {"status": "Confirmed", "expected_delivery": day}))
    assert "पुरेसा साठा नाही" in " ".join(flashes(page))
    admin.get("/lang/en")
    with a.app.app_context():
        a.ex("UPDATE products SET stock=10 WHERE id=%s", (ghee,))
    admin.post(url, {"status": "Confirmed", "expected_delivery": day})
    admin.post(url, {"status": "Confirmed", "expected_delivery": day})  # again: already confirmed, nothing taken
    o = one(a, "SELECT status, rejected FROM orders WHERE id=%s", (oid,))
    assert (o["status"], o["rejected"], stock(a, ghee), stock(a, farm["cow"])) == ("Confirmed", 0, 6, 0)


# ------------------------------------------------------------------ 4. Subscribe, and coming back after logging in

def test_the_shop_has_subscribe_for_customers_only(fresh_db, farm):
    page = text(login(fresh_db, "meera", "meera123").get("/shop"))
    card = re.search(r"Cow milk</h2>.*?</form>", page, re.S)[0]
    assert f'data-subscribe-link href="/milk/new?product_id={farm["cow"]}&amp;qty=1">Subscribe</a>' in card
    assert "Subscribe" not in re.search(r"Cow milk</h2>.*?</form>", text(login(fresh_db, "staff", "staff123").get("/shop")),
                                        re.S)[0]
    meera = login(fresh_db, "meera", "meera123")
    meera.get("/lang/mr")
    assert "सदस्यता घ्या" in text(meera.get("/shop"))


def test_a_visitor_logs_in_and_comes_back_to_the_same_milk_with_the_litres(fresh_db, farm):
    a, cow = fresh_db, farm["cow"]
    visitor = Browser(a.app.test_client())
    site = text(visitor.get("/products"))
    card = re.search(r"Cow milk</h2>.*?</form>", site, re.S)[0]
    assert '<form method="get" action="/shop"' in card and 'formaction="/milk/new"' in card and "csrf" not in card
    r = visitor.get(f"/shop?product_id={cow}&qty=2.5")  # Order once, 2.5 L
    assert next_of(r.headers["Location"]) == f"/shop?product_id={cow}&qty=2.5"
    visitor.get(r.headers["Location"])
    r = visitor.post(r.headers["Location"], {"username": "meera", "password": "meera123"})
    assert r.headers["Location"] == f"/shop?product_id={cow}&qty=2.5"
    page = text(visitor.get(r.headers["Location"]))
    card = re.search(r'<div class="card product chosen" id="product-%d">.*?</form>' % cow, page, re.S)[0]
    assert 'name="qty" value="2.5"' in card and f"qty=2.5\">Subscribe</a>" in card


def test_a_new_customer_signs_up_and_comes_back_to_subscribe_with_the_litres(fresh_db, farm):
    a, cow = fresh_db, farm["cow"]
    visitor = Browser(a.app.test_client())
    r = visitor.get(f"/milk/new?product_id={cow}&qty=3")  # Subscribe, 3 L
    login_page = text(visitor.get(r.headers["Location"]))
    nxt = f"/milk/new?product_id={cow}&qty=3"
    link = re.search(r'href="(/register\?[^"]+)"', login_page)[1].replace("&amp;", "&")
    assert next_of(link) == nxt  # the sign-up link keeps where to come back to
    visitor.get(f"/register?next={quote(nxt, safe='/')}")
    r = visitor.post(f"/register?next={quote(nxt, safe='/')}", {
        "username": "nisha", "password": "nisha123", "full_name": "Nisha Patil", "phone": "98220 55555",
        "address": "Lane 9", "city": "Sangli", "pincode": "416416"})
    assert r.headers["Location"] == nxt
    page = text(visitor.get(nxt))
    assert 'id="new-qty" name="qty" min="0.5" max="50" step="0.5" inputmode="decimal" value="3"' in page
    assert re.search(r'name="product_id" value="%d"[^>]*checked' % cow, page)
