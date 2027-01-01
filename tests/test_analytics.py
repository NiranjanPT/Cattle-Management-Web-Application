"""Analytics (the admin's sales and cattle screen): the period rules, Indian money, the totals against the Bills tab,
Needs attention, the herd, and that only the admin can open it."""
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from werkzeug.security import generate_password_hash

from conftest import Browser, login
from services import analytics as an
from services import milk as msub


# ---------------------------------------------------------------- the rules, without the database

def test_period_today_is_partial_and_trends_a_week():
    T = date(2026, 12, 22)
    p = an.period("today", T)
    assert (p["start"], p["end"], p["prev_start"], p["prev_end"]) == (T, T, T - timedelta(1), T - timedelta(1))
    assert p["trend_start"] == date(2026, 12, 16) and p["bucket"] == "day" and p["partial"] is True
    assert an.period("7d", T)["partial"] is False


def test_period_days_and_the_same_length_before():
    T = date(2026, 12, 22)
    p = an.period("7d", T)
    assert (p["start"], p["prev_start"], p["prev_end"]) == (date(2026, 12, 16), date(2026, 12, 9), date(2026, 12, 15))
    p = an.period("30d", T)
    assert (p["start"], p["prev_start"], p["prev_end"]) == (date(2026, 11, 23), date(2026, 10, 24), date(2026, 11, 22))
    assert an.period("nonsense", T)["key"] == an.DEFAULT_PERIOD


def test_period_month_compares_the_same_days_clamped():
    p = an.period("month", date(2026, 3, 31))
    assert (p["start"], p["prev_start"], p["prev_end"]) == (date(2026, 3, 1), date(2026, 2, 1), date(2026, 2, 28))


def test_period_financial_year_and_calendar_year():
    p = an.period("fy", date(2026, 3, 15))
    assert (p["start"], p["prev_start"], p["prev_end"]) == (date(2025, 4, 1), date(2024, 4, 1), date(2025, 3, 15))
    assert p["bucket"] == "month"
    assert an.period("fy", date(2026, 4, 1))["start"] == date(2026, 4, 1)
    p = an.period("year", date(2026, 12, 22))
    assert (p["start"], p["prev_start"], p["prev_end"]) == (date(2026, 1, 1), date(2025, 1, 1), date(2025, 12, 22))


def test_period_custom_range_is_tidied():
    T = date(2026, 12, 22)
    p = an.period("custom", T, date(2026, 12, 10), date(2026, 12, 1))  # given the wrong way round
    assert (p["start"], p["end"], p["prev_start"], p["prev_end"]) == (date(2026, 12, 1), date(2026, 12, 10),
                                                                      date(2026, 11, 21), date(2026, 11, 30))
    assert an.period("custom", T, date(2026, 12, 1), date(2027, 5, 1))["end"] == T  # never past today
    p = an.period("custom", T, date(2010, 1, 1), T)
    assert (p["end"] - p["start"]).days + 1 == an.MAX_DAYS
    assert an.period("custom", T, T - timedelta(99), T)["bucket"] == "week"
    assert an.period("custom", T, None, T)["key"] == an.DEFAULT_PERIOD  # half a range: the default


def test_buckets_cover_every_day_once():
    weeks = an.buckets(date(2026, 1, 1), date(2026, 1, 20), "week")
    assert weeks == [(date(2026, 1, 1), date(2026, 1, 7)), (date(2026, 1, 8), date(2026, 1, 14)),
                     (date(2026, 1, 15), date(2026, 1, 20))]
    months = an.buckets(date(2026, 1, 15), date(2026, 3, 10), "month")
    assert months == [(date(2026, 1, 15), date(2026, 1, 31)), (date(2026, 2, 1), date(2026, 2, 28)),
                      (date(2026, 3, 1), date(2026, 3, 10))]


def test_change():
    assert an.change(110, 100) == {"pct": 10.0, "dir": "up", "good": True, "prev": 100.0}
    assert an.change(75, 100)["dir"] == "down" and an.change(75, 100)["good"] is False
    assert an.change(75, 100, lower_better=True)["good"] is True  # money still owed: less is better
    assert an.change(5, 0)["dir"] == "new" and an.change(5, 0)["pct"] is None
    assert an.change(0, 0)["dir"] == "flat"
    today = an.change(20, 100, partial=True)  # the day isn't over: no arrow colour, yesterday's figure instead
    assert today == {"pct": None, "dir": "partial", "good": None, "prev": 100.0}


def test_indian_money_and_numbers():
    assert an.inr(123456) == "₹1,23,456"
    assert an.inr(Decimal("1234567.5"), paise=True) == "₹12,34,567.50"
    assert an.inr(Decimal("1234567.5")) == "₹12,34,568"
    assert an.inr(0) == "₹0" and an.inr(999) == "₹999" and an.inr(None) == "₹0"
    assert an.inr(-1500) == "-₹1,500"
    assert an.number(Decimal("1240.5")) == "1,240.5" and an.number(1240) == "1,240"
    assert an.number(Decimal("12345678.25"), 0) == "1,23,45,678"


def test_cache_keeps_a_report_60_seconds():
    an.cache_clear()
    clock, calls = [1000.0], []
    compute = lambda: calls.append(1) or len(calls)  # noqa: E731
    assert an.cached("k", compute, now=lambda: clock[0]) == (1, False)
    clock[0] += 59
    assert an.cached("k", compute, now=lambda: clock[0]) == (1, True)
    clock[0] += 2
    assert an.cached("k", compute, now=lambda: clock[0]) == (2, False)
    an.cache_clear()


def test_attention_never_hides_a_kind():
    counts = {"calvings": 1, "heats": 2, "complaints": 3, "preg_checks": 4, "vaccines": 5, "sick": 6,
              "unpaid": {"n": 7, "amount": Decimal("100")}}
    rows = an.attention(counts)
    assert [r["key"] for r in rows] == an.ATTENTION and len(rows) == 7
    assert rows[2]["key"] == "complaints" and rows[-1] == {"key": "unpaid", "n": 7, "amount": 100.0}
    assert an.attention({**counts, "heats": 0, "unpaid": {"n": 0, "amount": 0}})[1]["key"] == "complaints"


# ---------------------------------------------------------------- with the database

def report(b, **params):
    r = b.get("/admin/analytics.json", query_string=params)
    assert r.status_code == 200 and r.is_json
    return r.get_json()


@pytest.fixture(autouse=True)
def no_cache():
    an.cache_clear()
    yield
    an.cache_clear()


# runs first, before `farm` adds anything: the database holds only the admin
def test_empty_database(fresh_db):
    admin = login(fresh_db, "admin", "admin123")
    for period in ["today", "7d", "30d", "month", "fy", "year"]:
        d = report(admin, period=period)
        assert {k: v["value"] for k, v in d["kpis"].items()} == {
            "sales": 0, "milk_sold": 0, "outstanding": 0, "customers": 0, "produced": 0, "herd": 0}
        assert d["kpis"]["sales"]["fmt"] == "₹0"
        assert d["attention"] == [] and d["charts"]["slices"] == [] and d["top"]["customers"] == []
        assert d["top"]["cows"] == [] and len(d["labels"]) == len(d["buckets"])
    html = admin.get("/admin/analytics").get_data(as_text=True)
    for text in ["No sales yet", "No milk recorded yet", "No cattle yet", "All clear: nothing needs attention.",
                 "An animal can be in more than one group.", "Needs attention"]:
        assert text in html, text


@pytest.fixture(scope="module")
def farm(fresh_db):
    """Two milk customers (one stopped 5 days ago), a shop-only customer, milk prices, deliveries settled up to
    yesterday, payments, delivered and other orders, and a small herd with something in every Needs attention kind."""
    a, T, ids = fresh_db, fresh_db.farm_today(), {}
    day = lambda n: T - timedelta(days=n)  # noqa: E731
    with a.app.app_context():
        for name, role in (("staff", "staff"), ("asha", "customer"), ("bala", "customer"), ("chitra", "customer")):
            ids[name] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s, %s, %s, %s)",
                             (name, generate_password_hash(name + "123"), name.title(), role))
        for key, name, cat, price in (("cow", "Cow A2 milk", "Milk", 70), ("buf", "Buffalo milk", "Milk", 80),
                                      ("ghee", "Ghee", "Ghee", 300), ("paneer", "Paneer", "Paneer", 200)):
            ids[key] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES (%s, %s, %s, 'pc', 50)",
                            (name, cat, price))
        for key, price in (("cow", 70), ("buf", 80)):
            a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, %s, %s)",
                 (ids[key], price, day(120)))

        def subscribe(who, milk, qty, start, end=None):
            sid = a.ex("INSERT INTO milk_subscriptions (customer_id, product_id, address, start_date, end_date, status)"
                       " VALUES (%s, %s, 'Lane 1', %s, %s, %s)", (ids[who], ids[milk], start, end,
                                                                 "Stopped" if end else "Active"))
            a.ex("INSERT INTO milk_subscription_terms (subscription_id, effective_from, qty, frequency, anchor)"
                 " VALUES (%s, %s, %s, 'daily', %s)", (sid, start, qty, start))
            return sid

        ids["s1"] = subscribe("asha", "cow", 1, day(70))
        ids["s2"] = subscribe("bala", "buf", 2, day(40), end=day(5))
        a.settle_deliveries(T)
        a.ex("INSERT INTO milk_payments (customer_id, date, amount, mode) VALUES (%s, %s, 500, 'Cash')", (ids["asha"], day(35)))
        a.ex("INSERT INTO milk_payments (customer_id, date, amount, mode) VALUES (%s, %s, 2000, 'UPI')", (ids["bala"], day(3)))

        def order(who, status, total, items=(), on_bill=0, expected=None):
            oid = a.ex("INSERT INTO orders (user_id, status, total, bill_with_milk, expected_delivery)"
                       " VALUES (%s, %s, %s, %s, %s)", (ids[who], status, total, on_bill, expected))
            for key, price, qty in items:
                a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s, %s, %s, %s, %s)",
                     (oid, ids[key], key, price, qty))
            return oid

        order("asha", "Delivered", 300, [("ghee", 300, 1)], on_bill=1, expected=day(2))
        order("chitra", "Delivered", 500, [("paneer", 200, 1), ("ghee", 300, 1)], expected=day(1))
        order("chitra", "Delivered", 100, expected=day(1))  # no items: counted under Other
        order("chitra", "Delivered", 200, [("ghee", 200, 1)], expected=day(45))  # the period before
        order("chitra", "Pending", 999, [("ghee", 300, 3)])  # not sold yet
        order("chitra", "Cancelled", 600, [("ghee", 300, 2)], expected=day(1))

        def animal(tag, sex="Female", species="Cow", dob=None, dam=None):
            ids[tag] = a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, dob, dam_id)"
                            " VALUES (%s, %s, %s, 'Gir', %s, %s, %s)", (tag, tag.title(), species, sex, dob, dam))
            return ids[tag]

        def serve(cid, served, pregnancy="Confirmed", **kw):
            row = {"cattle_id": cid, "date": served, "method": "Artificial insemination", "pregnancy": pregnancy, **kw}
            a.ex(f"INSERT INTO breedings ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))

        pm = animal("PM")                                                      # pregnant and milking
        animal("CALF-PM", sex="Male", species="Calf", dob=day(200), dam=pm)    # her calf: she has calved
        serve(pm, day(275), expected_calving=day(-5))                          # calving in 5 days
        milk2 = animal("MILK2")
        serve(milk2, day(400), actual_calving=day(100))
        animal("BULL", sex="Male", species="Bull")
        animal("OX", sex="Male", species="Ox")
        heifer = animal("HEIFER")
        animal("CALF", species="Calf", dob=day(60))
        serve(animal("HEAT-COW"), day(20), pregnancy="Pending")                # heat watch due
        serve(animal("CHECK-COW"), day(30), pregnancy="Pending")               # pregnancy check due
        for n in range(0, 41):
            a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 5)", (pm, day(n)))
            if n:
                a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 4)",
                     (milk2, day(n)))
        a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine, next_due) VALUES (%s, %s, 'FMD', %s)",
             (milk2, day(180), day(-3)))
        a.ex("INSERT INTO health_records (cattle_id, date, kind, diagnosis) VALUES (%s, %s, 'Illness', 'Fever')",
             (heifer, day(2)))
        a.ex("INSERT INTO milk_complaints (subscription_id, date, reported_qty, status) VALUES (%s, %s, 0, 'Open')",
             (ids["s1"], day(1)))
    return ids


@pytest.mark.parametrize("which", ["this month", "last month"])
def test_totals_match_the_bills_tab(fresh_db, farm, which):
    """Analytics and the Bills tab give the same sales, litres and balance. This month can be empty (on the 1st no
    delivery of the month is settled yet), so last month, always a whole month of deliveries, proves real amounts."""
    a, T = fresh_db, fresh_db.farm_today()
    admin = login(a, "admin", "admin123")
    if which == "this month":
        d, (first, last) = report(admin, period="month"), msub.month_of(None, T)
        p = an.period("month", T)
    else:
        last = T.replace(day=1) - timedelta(days=1)
        first = last.replace(day=1)
        d = report(admin, period="custom", **{"from": first.isoformat(), "to": last.isoformat()})
        p = an.period("custom", T, first, last)
    with a.app.app_context():
        bills = a._bill_summary(first, last)
        other_shop = a.q("SELECT COALESCE(SUM(total), 0) AS t FROM orders WHERE status='Delivered' AND bill_with_milk=0"
                         " AND COALESCE(expected_delivery, created_at::date) BETWEEN %s AND %s",
                         (first, min(last, T)), one=True)["t"]
    total = lambda k: sum((r[k] for r in bills), Decimal(0))  # noqa: E731
    k = d["kpis"]
    assert Decimal(str(k["sales"]["milk"])) == total("milk")
    assert Decimal(str(k["sales"]["shop"])) == total("products") + other_shop
    assert Decimal(str(k["sales"]["value"])) == total("milk") + total("products") + other_shop
    assert Decimal(str(k["milk_sold"]["value"])) == total("litres")
    assert Decimal(str(k["outstanding"]["value"])) == total("due") != 0
    if which == "last month":  # a whole month of Asha's daily litre: real amounts, not 0 = 0
        assert total("milk") > 0 and total("litres") >= 28
    assert k["outstanding"]["spark"][-1] == pytest.approx(k["outstanding"]["value"])
    with a.app.app_context():
        before = sum((r["due"] for r in a._bill_summary(p["prev_start"], p["prev_end"])), Decimal(0))
    assert Decimal(str(k["outstanding"]["change"]["prev"])) == before  # the period before, as its bill showed it
    assert sum(s["amount"] for s in d["charts"]["slices"]) == pytest.approx(k["sales"]["value"])


def test_thirty_days_sales_slices_and_change(fresh_db, farm):
    d = report(login(fresh_db, "admin", "admin123"), period="30d")
    k, c = d["kpis"], d["charts"]
    slices = {s["label"]: s["amount"] for s in c["slices"]}
    # Asha: 30 days of 1 L at ₹70; Bala: 2 L at ₹80 until 5 days ago (25 days); deliveries stop at yesterday
    assert slices["Cow A2 milk"] == 29 * 70 and slices["Buffalo milk"] == 2 * 80 * (40 - 5 + 1 - 11)
    assert slices["Ghee"] == 600 and slices["Paneer"] == 200 and slices["Other"] == 100  # Pending, Cancelled: no
    assert k["sales"]["shop"] == 900 and k["sales"]["fmt"] == an.inr(k["sales"]["value"])
    assert sum(sum(v) for v in c["trend"].values()) == pytest.approx(k["sales"]["value"])
    assert k["sales"]["spark"][-1] == 0  # nothing delivered today yet
    # litres sold: in the Milk sold tile and the produced-vs-sold chart only, not in the sales trend (rupees only)
    assert "litres" not in c and c["sold"] == k["milk_sold"]["spark"] and sum(c["sold"]) == k["milk_sold"]["value"]
    # produced: PM 5 L every day, MILK2 4 L every day but today; the 30 days before hold 11 days of each
    assert k["produced"]["value"] == 30 * 5 + 29 * 4
    assert k["produced"]["change"]["pct"] == round((266 - 99) / 99 * 100, 1)
    assert k["produced"]["change"]["dir"] == "up" and k["produced"]["change"]["good"] is True
    assert k["customers"]["value"] == 1 and k["customers"]["stopped"] == 1 and k["customers"]["started"] == 0
    tops = d["top"]
    assert [x["name"] for x in tops["customers"]][:1] == ["Bala"]
    assert tops["customers"][0]["href"].startswith("/admin/milk/bills/")
    chitra = next(x for x in tops["customers"] if x["name"] == "Chitra")
    assert chitra["href"].startswith("/admin/orders") and chitra["amount"] == 500 + 100
    ghee = next(s["key"] for s in c["slices"] if s["label"] == "Ghee")
    assert [x["name"] for x in tops["by_slice"][ghee]] == ["Asha", "Chitra"]  # ₹300 each: by name
    assert [x["tag"] for x in tops["cows"]] == ["PM", "MILK2"] and tops["cows"][0]["href"] == f"/cattle/{farm['PM']}"


def test_today_shows_yesterday_without_colour(fresh_db, farm):
    k = report(login(fresh_db, "admin", "admin123"), period="today")["kpis"]
    assert k["produced"]["change"]["dir"] == "partial" and k["produced"]["change"]["prev"] == 9
    assert k["produced"]["prev_fmt"] == "9" and k["produced"]["value"] == 5
    assert all(k[x]["change"]["good"] is None for x in ("sales", "milk_sold", "outstanding", "customers", "produced"))
    assert len(k["produced"]["spark"]) == 7


def test_herd_total_is_the_real_count(fresh_db, farm):
    """The stages overlap (PM is milking and pregnant) and males past calfhood are in none: the tile counts animals."""
    d = report(login(fresh_db, "admin", "admin123"), period="30d")
    h = d["kpis"]["herd"]
    assert h["value"] == 9  # PM, CALF-PM, MILK2, BULL, OX, HEIFER, CALF, HEAT-COW, CHECK-COW
    assert {k: h[k] for k in an.STAGE_KEYS} == {"milking": 2, "pregnant": 1, "dry": 0, "heifer": 3, "calf": 2}
    assert sum(h[k] for k in an.STAGE_KEYS) != h["value"]
    assert d["charts"]["herd"]["links"]["heifer"] == "/cattle?stage=heifer"
    b = login(fresh_db, "admin", "admin123")
    for stage, tags in {"milking": {"PM", "MILK2"}, "pregnant": {"PM"}, "heifer": {"HEIFER", "HEAT-COW", "CHECK-COW"},
                        "calf": {"CALF", "CALF-PM"}}.items():
        html = b.get(f"/cattle?stage={stage}").get_data(as_text=True)
        assert set(re.findall(r'<a href="/cattle/\d+"><b>([^<]+)</b></a>', html)) == tags, stage


def test_needs_attention_shows_all_seven(fresh_db, farm):
    rows = report(login(fresh_db, "admin", "admin123"))["attention"]
    assert [r["key"] for r in rows] == ["calvings", "heats", "complaints", "preg_checks", "vaccines", "sick", "unpaid"]
    n = {r["key"]: r["n"] for r in rows}
    assert n == {"calvings": 1, "heats": 1, "complaints": 1, "preg_checks": 1, "vaccines": 1, "sick": 1, "unpaid": 1}
    unpaid = rows[-1]
    assert unpaid["href"] == "/farm/milk/bills" and unpaid["amount_fmt"].startswith("₹") and unpaid["amount"] > 0
    assert rows[2]["href"] == "/farm/milk" and rows[0]["href"] == "/cattle?stage=pregnant"


def test_page_renders_with_data_and_in_marathi(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    html = admin.get("/admin/analytics").get_data(as_text=True)
    assert 'id="an"' in html and "chart.js@4.4.1" in html and 'data-sri="sha384-' in html
    assert "Litres sold" not in html and "Sales per period in rupees, milk and shop" in html
    assert html.count('class="an-tile"') == 6 and html.count('data-period=') == 7
    # F-06: a ← Back to the dashboard, like every page but the home page, the login page and the dashboard
    assert re.search(r'<a class="back"[^>]*href="/dashboard"', html)
    # the tiles' links are in the page itself (the script changes them with the period)
    assert re.search(r'data-kpi="produced" href="/records/milk\?from=\d{4}-\d\d-\d\d&amp;to=\d{4}-\d\d-\d\d"', html)
    assert 'data-kpi="herd" href="/cattle"' in html and 'href="#"' not in html.split('class="an-tiles"')[-1].split("</nav>")[0]
    assert "{n} new" in html and "+{n} new" not in html  # the sign comes only with a count above 0 (analytics.js)
    admin.client.set_cookie("lang", "mr")
    html = admin.get("/admin/analytics").get_data(as_text=True)
    assert "विश्लेषण" in html and "एक जनावर एकापेक्षा जास्त गटांत असू शकते." in html
    d = report(admin, period="30d")
    assert any(s["label"] == "तूप" for s in d["charts"]["slices"])  # Ghee, a product category, in Marathi
    admin.client.set_cookie("lang", "en")


def test_cache_answers_a_second_request(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    assert report(admin, period="7d")["cached"] is False
    assert report(admin, period="7d")["cached"] is True
    assert report(admin, period="30d")["cached"] is False


# ---------------------------------------------------------------- only the admin

def test_only_the_admin_can_open_it(fresh_db, farm):
    for who in ("staff", "asha"):
        b = login(fresh_db, who, who + "123")
        assert b.get("/admin/analytics").status_code == 403
        assert b.get("/admin/analytics.json").status_code == 403
    anon = Browser(fresh_db.app.test_client())
    for url in ("/admin/analytics", "/admin/analytics.json"):
        r = anon.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_menu_item_and_dashboard_link_for_the_admin_only(fresh_db, farm):
    menu = lambda html: re.search(r'<nav class="main".*?</nav>', html, re.S).group(0)  # noqa: E731
    admin = login(fresh_db, "admin", "admin123").get("/dashboard").get_data(as_text=True)
    staff = login(fresh_db, "staff", "staff123").get("/dashboard").get_data(as_text=True)
    customer = login(fresh_db, "asha", "asha123").get("/shop").get_data(as_text=True)
    assert 'href="/admin/analytics"' in menu(admin) and ">Analytics</a>" in menu(admin)
    assert "/admin/analytics" not in staff and "/admin/analytics" not in customer
    assert admin.count("data-analytics-link") == 1
    # the dashboard itself is as it was: its tiles and its six View all links
    assert admin.count('class="view-all"') == staff.count('class="view-all"') == 6
    assert '<nav class="tiles counts"' in admin and "Analytics" not in re.search(
        r'<nav class="tiles counts".*?</nav>', admin, re.S).group(0)
