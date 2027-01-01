"""The fixes of BACKEND_AUDIT.md and UI_AUDIT_2.md (29 Dec 2026), see FIX_PLAN.md.

Part 2: a stock edit never overwrites sales made meanwhile; one confirmed import is saved once, also for two clicks at
the same moment; the bills are read in one pass and give the same amounts as before.
"""
import csv
import io
import re
import threading
import time
from datetime import date, timedelta
from decimal import Decimal

import pytest
from werkzeug.security import generate_password_hash

from conftest import beside, login

D = Decimal


def text(r):
    return r.get_data(as_text=True)


def one(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)


def run(a, sql, args=()):
    with a.app.app_context():
        return a.ex(sql, args)


def follow(b, r):
    assert r.status_code == 302, r.status_code
    return text(b.get(r.headers["Location"]))


def flashes(page):
    return [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r'<div class="flash[^"]*"[^>]*>(.*?)</div>', page, re.S)]


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name in [("staff", "staff", "Ravi Staff"), ("meera", "customer", "Meera Kale"),
                              ("gopal", "customer", "Gopal Rao")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Lane 7','Sangli','416410','98220 22222')",
                          (u, generate_password_hash(u + "123"), name, role))
        ids["ghee"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES"
                           " ('Bilona ghee', 'Ghee', 650, 'jar', 5)")
        ids["cow"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES"
                          " ('Cow milk', 'Milk', 90, 'litre', 0)")
        a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 90, '2026-01-01')",
             (ids["cow"],))
        ids["gir"] = a.ex("INSERT INTO cattle (tag_no, name, species, sex, status) VALUES"
                          " ('GIR-1', 'Gauri', 'Cow', 'Female', 'Active')")
    return ids


# ------------------------------------------------------------------ part 2, problem 4: stock

def product_form(page):
    """The product form's values, as the page sends them."""
    vals = dict(re.findall(r'<input[^>]*name="(\w+)"[^>]*value="([^"]*)"', page))
    vals.pop("csrf", None)
    vals["category"] = re.search(r'<option value="([^"]*)" selected', page).group(1)
    vals["description"] = re.search(r'<textarea[^>]*name="description"[^>]*>(.*?)</textarea>', page, re.S).group(1)
    vals["active"] = "on"
    return vals


def test_a_stock_edit_never_overwrites_sales_made_meanwhile(fresh_db, farm):
    """The audit's case: the form shows 5, a customer buys 2 (stock 3), staff type 6 because a jar arrived: refused,
    the current stock is shown, the typed values stay; saved again it is 6 only when they mean it."""
    a, staff, ghee = fresh_db, login(fresh_db, "staff", "staff123"), farm["ghee"]
    form = product_form(text(staff.get(f"/admin/products/{ghee}/edit")))
    assert form["stock_seen"] == "5.00" or D(form["stock_seen"]) == 5
    run(a, "UPDATE products SET stock=3 WHERE id=%s", (ghee,))  # sold meanwhile
    r = staff.post(f"/admin/products/{ghee}/edit", {**form, "stock": "6", "name": "Bilona ghee 500 g"})
    page = text(r)
    assert r.status_code == 200
    assert beside(page, "stock") == ("The stock changed to 3 since you opened this form (orders or returns). "
                                     "Check the stock and save again.")
    typed = product_form(page)
    assert typed["name"] == "Bilona ghee 500 g" and typed["stock"] == "6"  # what was typed stays
    assert one(a, "SELECT stock, name FROM products WHERE id=%s", (ghee,)) == {"stock": 3, "name": "Bilona ghee"}
    # saved again from the form drawn with the current stock: now it is meant
    again = product_form(page)
    assert D(again["stock_seen"]) == 3
    assert staff.post(f"/admin/products/{ghee}/edit", {**again, "stock": "4"}).status_code == 302
    assert one(a, "SELECT stock, name FROM products WHERE id=%s", (ghee,)) == {"stock": 4, "name": "Bilona ghee 500 g"}


def test_an_untouched_stock_box_keeps_the_stock_the_database_has(fresh_db, farm):
    a, staff, ghee = fresh_db, login(fresh_db, "staff", "staff123"), farm["ghee"]
    run(a, "UPDATE products SET stock=5, name='Bilona ghee' WHERE id=%s", (ghee,))
    form = product_form(text(staff.get(f"/admin/products/{ghee}/edit")))
    run(a, "UPDATE products SET stock=2 WHERE id=%s", (ghee,))  # 3 sold meanwhile
    r = staff.post(f"/admin/products/{ghee}/edit", {**form, "description": "Made from A2 milk"})
    assert r.status_code == 302
    assert one(a, "SELECT stock, description FROM products WHERE id=%s", (ghee,)) == {
        "stock": 2, "description": "Made from A2 milk"}


def test_a_stock_change_without_sales_meanwhile_is_saved(fresh_db, farm):
    a, admin, ghee = fresh_db, login(fresh_db, "admin", "admin123"), farm["ghee"]
    form = product_form(text(admin.get(f"/admin/products/{ghee}/edit")))
    assert admin.post(f"/admin/products/{ghee}/edit", {**form, "stock": "12"}).status_code == 302
    assert one(a, "SELECT stock FROM products WHERE id=%s", (ghee,))["stock"] == 12


def test_a_form_without_the_opened_stock_saves_only_the_same_stock(fresh_db, farm):
    """An old cached page or a hand-made form has no stock_seen: it cannot tell a sale from a change, so a stock
    other than the current one is refused and the form comes back with the current stock to save again."""
    a, admin, ghee = fresh_db, login(fresh_db, "admin", "admin123"), farm["ghee"]
    run(a, "UPDATE products SET stock=7 WHERE id=%s", (ghee,))
    form = product_form(text(admin.get(f"/admin/products/{ghee}/edit")))
    del form["stock_seen"]
    page = text(admin.post(f"/admin/products/{ghee}/edit", {**form, "stock": "9"}))
    assert "The stock changed to 7" in beside(page, "stock")
    assert one(a, "SELECT stock FROM products WHERE id=%s", (ghee,))["stock"] == 7
    assert admin.post(f"/admin/products/{ghee}/edit", {**form, "stock": "7", "unit": "jar of 1 kg"}).status_code == 302
    assert one(a, "SELECT unit FROM products WHERE id=%s", (ghee,))["unit"] == "jar of 1 kg"
    assert admin.post(f"/admin/products/{ghee}/edit", product_form(page) | {"stock": "9"}).status_code == 302
    assert one(a, "SELECT stock FROM products WHERE id=%s", (ghee,))["stock"] == 9


def test_milk_has_no_stock_and_never_gets_the_stock_message(fresh_db, farm):
    """Milk: "Not needed" in Products & stock; its form (Milk > Settings) has no stock and no stock_seen."""
    a, admin, cow = fresh_db, login(fresh_db, "admin", "admin123"), farm["cow"]
    r = admin.post(f"/admin/products/{cow}/edit", {"name": "Cow milk", "category": "Milk", "price": "90",
                                                  "unit": "litre", "stock": "4"})
    assert r.status_code == 302 and "/farm/milk/settings/milk/" in r.headers["Location"]
    page = text(admin.get(f"/farm/milk/settings/milk/{cow}"))
    assert 'name="stock_seen"' not in page
    r = admin.post(f"/farm/milk/settings/milk/{cow}", {"name": "Cow milk", "price": "90", "description": "A2",
                                                      "active": "on"})
    assert r.status_code == 302
    page = follow(admin, r)
    assert "The stock changed" not in page
    assert one(a, "SELECT description FROM products WHERE id=%s", (cow,))["description"] == "A2"


# ------------------------------------------------------------------ part 2, problem 2: an import saved once

def csv_file(rows):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


def preview(b, rows):
    page = text(b.post("/import/lists", {"kind": "health", "file": (io.BytesIO(csv_file(rows)), "health.csv")},
                       content_type="multipart/form-data"))
    assert "data-once" in re.search(r'<form[^>]*action="/import/confirm"[^>]*>', page).group(0)
    return re.search(r'name="payload" value="([^"]+)"', page).group(1)


def health(a, diagnosis):
    return one(a, "SELECT COUNT(*) AS n FROM health_records WHERE diagnosis=%s", (diagnosis,))["n"]


def test_an_import_confirmed_twice_is_saved_once(fresh_db, farm):
    a, staff = fresh_db, login(fresh_db, "staff", "staff123")
    token = preview(staff, [["Tag number", "Date", "Type", "Diagnosis / symptoms"],
                            ["GIR-1", str(a.farm_today()), "Illness", "Twice-sent"]])
    assert staff.post("/import/confirm", {"payload": token}).status_code == 200
    # the same preview from another browser (the session check cannot see it): the database can
    other = login(a, "admin", "admin123")
    page = follow(other, other.post("/import/confirm", {"payload": token}))
    assert "This file has already been imported." in page
    assert health(a, "Twice-sent") == 1


def test_two_confirms_at_the_same_moment_save_the_import_once(fresh_db, farm, monkeypatch):
    """Two real connections: both requests run at once; the one that comes second waits on the first's nonce row
    (seen waiting on a lock in pg_stat_activity) and then saves nothing."""
    a = fresh_db
    browsers = [login(a, "staff", "staff123"), login(a, "admin", "admin123")]
    token = preview(browsers[0], [["Tag number", "Date", "Type", "Diagnosis / symptoms"],
                                  ["GIR-1", str(a.farm_today()), "Illness", "At-once"]])
    save = a.bulk_io.save

    def slow_save(*args, **kw):  # as a slow Neon round trip: the first keeps its transaction open a while
        n = save(*args, **kw)
        time.sleep(1.0)
        return n
    monkeypatch.setattr(a.bulk_io, "save", slow_save)
    start, answers, waited = threading.Barrier(3), {}, []

    def send(i, b):
        start.wait()
        answers[i] = b.post("/import/confirm", {"payload": token})

    def watch():
        start.wait()
        with a.pool.connection() as c:
            for _ in range(40):
                n = c.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE wait_event_type='Lock'"
                              " AND query LIKE 'INSERT INTO settings%%'").fetchone()
                n = n["count"] if isinstance(n, dict) else n[0]
                if n:
                    waited.append(n)
                    break
                time.sleep(0.05)
            c.rollback()
    threads = [threading.Thread(target=send, args=(i, b)) for i, b in enumerate(browsers)] + [threading.Thread(target=watch)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert waited == [1]  # the second request really waited for the first
    assert health(a, "At-once") == 1
    assert sorted(r.status_code for r in answers.values()) == [200, 302]
    second = next(i for i, r in answers.items() if r.status_code == 302)
    assert "This file has already been imported." in follow(browsers[second], answers[second])


def test_an_import_refused_by_the_database_can_be_confirmed_again(fresh_db, farm, monkeypatch):
    """The nonce is saved in the same transaction as the rows: a rolled-back import keeps no nonce."""
    a, staff = fresh_db, login(fresh_db, "staff", "staff123")
    token = preview(staff, [["Tag number", "Date", "Type", "Diagnosis / symptoms"],
                            ["GIR-1", str(a.farm_today()), "Illness", "Refused-once"]])
    save = a.bulk_io.save

    def refuse(*args, **kw):
        raise a.psycopg.errors.CheckViolation("refused")
    monkeypatch.setattr(a.bulk_io, "save", refuse)
    page = follow(staff, staff.post("/import/confirm", {"payload": token}))
    assert "Nothing was imported: the database refused one of the rows." in page
    monkeypatch.setattr(a.bulk_io, "save", save)
    assert staff.post("/import/confirm", {"payload": token}).status_code == 200
    assert health(a, "Refused-once") == 1


# ------------------------------------------------------------------ part 2, problem 8: bills in one pass

# The query before the fix (correlated subqueries, once per customer): the oracle the new one must match exactly.
OLD_BILL_SQL = (
    "WITH charges AS ("
    " SELECT s.customer_id AS uid, d.date AS day, COALESCE(d.amount, 0) AS milk, 0::numeric AS products"
    "  FROM milk_deliveries d JOIN milk_subscriptions s ON s.id=d.subscription_id"
    " UNION ALL SELECT o.user_id, COALESCE(o.expected_delivery, o.created_at::date), 0, o.total FROM orders o"
    "  WHERE o.bill_with_milk=1 AND o.status='Delivered'),"
    " people AS (SELECT uid FROM charges UNION SELECT customer_id FROM milk_payments"
    "  UNION SELECT customer_id FROM milk_subscriptions WHERE approval='Approved')"
    " SELECT u.id, u.full_name, u.username, u.phone, u.city, u.pincode,"
    "  COALESCE((SELECT SUM(c.milk + c.products) FROM charges c WHERE c.uid=u.id AND c.day<%(first)s), 0)"
    "  - COALESCE((SELECT SUM(p.amount) FROM milk_payments p WHERE p.customer_id=u.id AND p.date<%(first)s), 0)"
    "   AS opening,"
    "  COALESCE((SELECT SUM(c.milk) FROM charges c WHERE c.uid=u.id AND c.day BETWEEN %(first)s AND %(last)s), 0)"
    "   AS milk,"
    "  COALESCE((SELECT SUM(c.products) FROM charges c WHERE c.uid=u.id AND c.day BETWEEN %(first)s AND %(last)s),"
    "   0) AS products,"
    "  COALESCE((SELECT SUM(p.amount) FROM milk_payments p WHERE p.customer_id=u.id"
    "   AND p.date BETWEEN %(first)s AND %(last)s), 0) AS paid,"
    "  COALESCE((SELECT SUM(d.qty) FROM milk_deliveries d JOIN milk_subscriptions s ON s.id=d.subscription_id"
    "   WHERE s.customer_id=u.id AND d.date BETWEEN %(first)s AND %(last)s), 0) AS litres"
    " FROM users u WHERE u.id IN (SELECT uid FROM people)")


def old_bill(a, first, last, uid=None):
    with a.app.app_context():
        rows = a.q(OLD_BILL_SQL + (" AND u.id=%(uid)s" if uid else ""), {"first": first, "last": last, "uid": uid})
    return {r["id"]: {**r, **a.msub.bill_totals(r["opening"], r["milk"], r["products"], r["paid"])} for r in rows}


def make_bills(a, customers, days, end, pay_every=10, order_every=9, kinds=3):
    """customers with a subscription each, a delivery every day for `days` days up to `end` (some not delivered,
    some not priced yet), a payment every 10 days, billed shop orders and orders not on the bill; plus a customer
    with only a payment and one with only an approved subscription that has not started."""
    with a.app.app_context():
        db = a.get_db()
        with db.transaction():
            cow = one(a, "SELECT id FROM products WHERE name='Cow milk'")["id"]
            start = end - timedelta(days=days - 1)
            db.execute(
                "INSERT INTO users (username, password_hash, full_name, role)"
                " SELECT 'bill' || i, 'x', 'Bill customer ' || lpad(i::text, 3, '0'), 'customer'"
                " FROM generate_series(1, %s) i", (customers + 2,))
            db.execute(
                "INSERT INTO milk_subscriptions (customer_id, product_id, address, start_date, settled_through)"
                " SELECT id, %s, 'Lane', %s, %s FROM users WHERE username LIKE 'bill%%'"
                " AND username NOT IN (%s, %s)",
                (cow, start, end, f"bill{customers + 1}", f"bill{customers + 2}"))
            db.execute(
                "INSERT INTO milk_subscriptions (customer_id, product_id, address, start_date, settled_through)"
                " SELECT id, %s, 'Lane', %s, NULL FROM users WHERE username=%s",
                (cow, end + timedelta(days=5), f"bill{customers + 2}"))
            db.execute(
                "INSERT INTO milk_deliveries (subscription_id, date, qty, rate, amount, status, source)"
                " SELECT s.id, d::date, q.qty, CASE WHEN q.priced THEN 92.25 END,"
                "  CASE WHEN q.qty = 0 THEN 0 WHEN q.priced THEN round(q.qty * 92.25, 2) END,"
                "  CASE WHEN q.qty = 0 THEN 'Not delivered' ELSE 'Delivered' END, 'Auto'"
                " FROM milk_subscriptions s CROSS JOIN generate_series(%s::date, %s::date, '1 day') d"
                " CROSS JOIN LATERAL (SELECT ((s.id + extract(doy FROM d)::int) %% 4) * 0.5 AS qty,"
                "  (s.id + extract(doy FROM d)::int) %% 37 <> 0 AS priced) q"
                " WHERE s.start_date <= %s", (start, end, end))
            db.execute(
                "INSERT INTO milk_payments (customer_id, date, amount, mode)"
                " SELECT u.id, d::date, 100 + (u.id %% 7) * 33.33, 'Cash' FROM users u"
                " CROSS JOIN generate_series(%s::date, %s::date, %s::interval) d"
                " WHERE u.username LIKE 'bill%%' AND u.username <> %s",
                (start, end, f"{pay_every} days", f"bill{customers + 2}"))
            db.execute(
                "INSERT INTO orders (user_id, created_at, status, total, bill_with_milk, expected_delivery)"
                " SELECT u.id, d, st, 123.45 + u.id %% 5, b, CASE WHEN extract(day FROM d)::int %% 2 = 0"
                "  THEN (d + interval '2 days')::date END"
                " FROM users u CROSS JOIN generate_series(%s::timestamptz, %s::timestamptz, %s::interval) d"
                " CROSS JOIN (VALUES ('Delivered', 1), ('Delivered', 0), ('Cancelled', 1)) x(st, b)"
                " WHERE u.username LIKE 'bill%%' AND u.username NOT IN (%s, %s) AND (%s = 3 OR (x.st, x.b) = ('Delivered', 1))",
                (start, end, f"{order_every} days", f"bill{customers + 1}", f"bill{customers + 2}", kinds))


def periods(end):
    first_this = end.replace(day=1)
    last_month_end = first_this - timedelta(days=1)
    return [(first_this, end), (last_month_end.replace(day=1), last_month_end),
            (date(end.year - 1, 6, 1), date(end.year - 1, 6, 30)), (date(end.year - 1, 1, 1), date(end.year - 1, 12, 31)),
            (end + timedelta(days=40), end + timedelta(days=70))]


def test_the_bills_in_one_pass_give_the_same_amounts_as_before(fresh_db, farm):
    a, end = fresh_db, date(2026, 12, 20)
    make_bills(a, 30, 400, end)
    assert one(a, "SELECT COUNT(*) AS n FROM milk_deliveries")["n"] == 30 * 400
    for first, last in periods(end):
        with a.app.app_context():
            new = {r["id"]: r for r in a._bill_summary(first, last)}
            assert [r["id"] for r in a._bill_summary(first, last)] == [r["id"] for r in sorted(
                new.values(), key=lambda r: r["full_name"].lower())]
        old = old_bill(a, first, last)
        assert set(new) == set(old)
        for uid in old:
            for k in ("opening", "milk", "products", "paid", "litres", "month", "due", "full_name", "phone"):
                assert new[uid][k] == old[uid][k], (first, uid, k, new[uid][k], old[uid][k])
        some = sorted(old)[3]
        with a.app.app_context():
            only = a._bill_summary(first, last, some)
        assert len(only) == 1 and {k: only[0][k] for k in old[some]} == old[some]
    with a.app.app_context():
        assert a._bill_summary(end, end, 999999) == []


def test_the_bills_read_each_table_once_not_once_per_customer(fresh_db, farm, monkeypatch):
    a, seen = fresh_db, []
    q = a.q

    def spy(sql, args=(), **kw):
        seen.append((sql, args))
        return q(sql, args, **kw)
    monkeypatch.setattr(a, "q", spy)
    with a.app.app_context():
        a._bill_summary(date(2026, 12, 1), date(2026, 12, 31))
        sql, args = seen[-1]
        plan = str(a.get_db().execute("EXPLAIN (FORMAT JSON) " + sql, args).fetchone())
    assert "SubPlan" not in plan and "milk_deliveries" in plan


# ------------------------------------------------------------------ part 1 and part 3: the pages (UI_AUDIT_2)

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))


def source(*parts):
    return open(__import__("os").path.join(ROOT, *parts), encoding="utf-8").read()


def css_rule(selector):
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", source("static", "style.css"))
    assert m, selector
    return m.group(1)


def test_the_milk_card_row_wraps_inside_the_card_in_the_shop_and_on_the_website(fresh_db, farm):
    """UI 1: − litres + / Order once / Subscribe stuck out of the card (page 470-502 px wide at 390 px)."""
    assert "flex-wrap: wrap" in css_rule(".product form.milk-once")
    assert "flex: 1 0 100%" in css_rule(".product form.milk-once .stepper")
    assert "min-width: 0" in css_rule(".product")
    meera = login(fresh_db, "meera", "meera123")
    for b, url in [(meera, "/shop"), (fresh_db.app.test_client(), "/products")]:
        page = text(b.get(url))
        assert re.search(r'<form[^>]*class="milk-once"', page) and "Subscribe" in page, url


def test_a_page_seen_while_logged_in_is_not_kept_for_the_back_button(fresh_db, farm):
    """UI 2: after Log out, Back showed the last farm page from the browser's memory."""
    staff = login(fresh_db, "staff", "staff123")
    assert staff.get("/cattle").headers.get("Cache-Control") == "no-store"
    assert "no-store" not in (staff.get("/static/style.css").headers.get("Cache-Control") or "")
    assert "no-store" not in (fresh_db.app.test_client().get("/products").headers.get("Cache-Control") or "")
    staff.get("/logout")
    r = staff.get("/cattle")  # what Back asks the server for now that the page was not kept
    assert r.status_code == 302 and "/login" in r.headers["Location"]


@pytest.mark.parametrize("qty", ["", "  ", "abc", "1.5", "-2"])
def test_an_empty_or_odd_quantity_adds_nothing_and_says_why(fresh_db, farm, qty):
    """UI 3: an emptied box added 1 without saying so."""
    meera = login(fresh_db, "meera", "meera123")
    page = follow(meera, meera.post(f"/cart/add/{farm['ghee']}", {"qty": qty}))
    assert "Choose a quantity of 1 or more." in page
    with meera.client.session_transaction() as s:
        assert not s.get("cart")


def test_remove_and_both_withdraw_buttons_ask_first(fresh_db, farm):
    """UI 4 and 5: the cart's Remove, Withdraw report and Withdraw (a request for more milk) were sent at once."""
    meera = login(fresh_db, "meera", "meera123")
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    page = text(meera.get("/cart"))
    assert re.search(r'formaction="/cart/remove/\d+" formnovalidate\s+data-confirm="Remove [^"]+ from your cart\?"', page)
    meera.client.set_cookie("lang", "mr")
    assert "कार्टमधून काढायचे?" in text(meera.get("/cart"))
    my = source("templates", "milk_my.html")
    assert re.search(r"milk_plan_withdraw[^>]*data-confirm=\"\{\{ _\('Withdraw this request\?'\) \}\}\"", my)
    assert re.search(r"data-sec=\"withdraw\"[^>]*data-confirm=\"\{\{ _\('Withdraw this report\?'\) \}\}\"", my)
    js = source("static", "app.js")  # the shared question also reads the pressed button's data-confirm
    assert "e.submitter.dataset.confirm" in js and "let question = by || form.dataset.confirm;" in js


def test_dashboard_buttons_are_44_px_on_a_phone():
    """UI 6: the 34 px buttons (and 13.5 px text) are for a mouse on a wide screen only."""
    css = source("static", "style.css")
    assert "@media (pointer: fine) and (min-width: 701px) { .dash-page { --tap: 34px; } }" in css
    assert "@media (pointer: fine) { .dash-page" not in css
    assert ".btn.sm" not in re.search(r"(?m)^\.dash-page \.small[^{]*\{", css).group(0)


def test_calendar_month_links_are_in_marathi_in_marathi(fresh_db, farm):
    """UI 7: the year table's month links read Chaitra, Vaishakha... in English letters in Marathi."""
    staff = login(fresh_db, "staff", "staff123")
    page = text(staff.get("/calendar?year=2026"))
    assert re.search(r'm=0">Chaitra</a></td><td class="title-more">चैत्र</td>', page)
    staff.client.set_cookie("lang", "mr")
    page = text(staff.get("/calendar?year=2026"))
    assert re.search(r'm=0">चैत्र</a></td><td class="title-more">Chaitra</td>', page)


def test_the_answer_row_lines_up_at_the_bottom():
    """UI 8: the date box (label above) sat 15 px lower than Approve and the reason box."""
    assert "align-items: flex-end" in css_rule(".answer-form")
    assert "min-height: 46px" in css_rule(".answer-form input[type=text]")


def test_a_task_saved_without_a_title_is_named_after_its_kind(fresh_db, farm):
    """Task #98 of the UI audit ('Vaccination'): the audit's 'save an empty form' step. Not a task without a name:
    an empty Title is made from What and Item, as the form's hint says."""
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    form = text(admin.get("/tasks/new"))
    assert "(blank = made from what and item)" in form
    r = admin.post("/tasks/new", {"kind": "vaccinations", "due_date": str(a.farm_today()), "repeat": "none",
                                  "title": "", "item": ""})
    assert r.status_code == 302
    assert one(a, "SELECT title FROM tasks ORDER BY id DESC LIMIT 1")["title"] == "Vaccination"
    admin.post("/tasks/new", {"kind": "vaccinations", "due_date": str(a.farm_today()), "item": "FMD"})
    assert one(a, "SELECT title FROM tasks ORDER BY id DESC LIMIT 1")["title"] == "Vaccination: FMD"


# ------------------------------------------------------------------ part 4: backend, low (BACKEND_AUDIT 1, 3, 6, 7, 9-12)

def prices(a, pid):
    with a.app.app_context():
        return [(r["effective_from"], r["price_per_litre"]) for r in
                a.q("SELECT * FROM milk_prices WHERE product_id=%s ORDER BY effective_from", (pid,))]


def test_a_milk_price_of_1000_or_more_is_refused_in_both_forms(fresh_db, farm):
    """1: a slip like 9225 for 92.25 was saved and billed every delivery from that date."""
    a, admin, cow = fresh_db, login(fresh_db, "admin", "admin123"), farm["cow"]
    before = prices(a, cow)
    for price in ("1000", "9225", "99999999.99"):
        page = follow(admin, admin.post("/admin/milk/prices", {"product_id": cow, "price": price,
                                                               "effective_from": str(a.farm_today())}))
        assert "The price per litre must be below ₹1,000.00." in page
        page = text(admin.post(f"/farm/milk/settings/milk/{cow}", {"name": "Cow milk", "price": price, "active": "on"}))
        assert beside(page, "price") == "The price per litre must be below ₹1,000.00."
    assert prices(a, cow) == before
    assert 'max="999.99"' in text(admin.get("/farm/milk/settings"))


def test_a_price_from_a_past_date_asks_first_for_exactly_that_date_and_price(fresh_db, farm):
    a, admin, cow = fresh_db, login(fresh_db, "admin", "admin123"), farm["cow"]
    past = a.farm_today() - timedelta(days=10)
    before = prices(a, cow)
    r = admin.post("/admin/milk/prices", {"product_id": cow, "price": "95.5", "effective_from": str(past)})
    page = follow(admin, r)
    assert f"From {a.fdate(past)}: ₹90.00 → ₹95.50 per litre. The deliveries from that date will be billed again." \
           " Press Save price again to confirm." in page
    assert prices(a, cow) == before  # nothing saved yet
    # the form is drawn again with that date, that price and the answer for exactly them
    confirm = re.search(r'name="confirm" value="([^"]+)"', page).group(1)
    assert confirm == f"{past.isoformat()}|95.50"
    assert re.search(r'name="price" min="0.01" max="999.99" step="0.01" inputmode="decimal" value="95.50"', page)
    assert f'name="effective_from" value="{past.isoformat()}"' in page
    # changed the price, or the date, after the question: asked again, nothing saved
    for changed in ({"price": "96"}, {"effective_from": str(past - timedelta(days=1))}):
        form = {"product_id": cow, "price": "95.50", "effective_from": str(past), "confirm": confirm, **changed}
        assert "Press Save price again to confirm." in follow(admin, admin.post("/admin/milk/prices", form))
        assert prices(a, cow) == before
    # the answer for this date and price: saved
    page = follow(admin, admin.post("/admin/milk/prices", {"product_id": cow, "price": "95.50",
                                                           "effective_from": str(past), "confirm": confirm}))
    assert f"Deliveries from {a.fdate(past)} have been billed again at the new price." in page
    assert (past, D("95.50")) in prices(a, cow)
    # the same price again from that date changes no bill: no question
    assert admin.post("/admin/milk/prices", {"product_id": cow, "price": "95.50",
                                             "effective_from": str(past)}).headers["Location"].endswith("/farm/milk/settings")
    # today or later: no question
    assert admin.post("/admin/milk/prices", {"product_id": cow, "price": "90", "effective_from": str(a.farm_today())}) \
        .headers["Location"].endswith("/farm/milk/settings")
    admin.client.set_cookie("lang", "mr")
    page = follow(admin, admin.post("/admin/milk/prices", {"product_id": cow, "price": "91",
                                                           "effective_from": str(past)}))
    assert "त्या तारखेपासूनच्या डिलिव्हरीचे बिल पुन्हा केले जाईल." in page


def test_two_people_taking_the_same_new_username_at_once_get_a_message_not_an_error(fresh_db, farm, monkeypatch):
    """3: the second 'Create account' gave a 500 (UniqueViolation). Both pass the 'taken?' check together here."""
    a = fresh_db
    slow = a.generate_password_hash

    def hash_slowly(pw):  # between the check and the INSERT, as a slow network would
        time.sleep(0.4)
        return slow(pw)
    monkeypatch.setattr(a, "generate_password_hash", hash_slowly)
    start, answers = threading.Barrier(2), {}
    form = {"username": "sameday", "password": "secret1", "full_name": "Same Day", "phone": "98220 11111",
            "address": "Lane 1", "city": "Sangli", "pincode": "416416"}

    def send(i):
        b = __import__("conftest").Browser(a.app.test_client())
        b.get("/register")
        start.wait()
        answers[i] = b.post("/register", form)
    threads = [threading.Thread(target=send, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in answers.values()) == [200, 302]
    refused = next(r for r in answers.values() if r.status_code == 200)
    assert beside(text(refused), "username") == "That username is taken."
    assert one(a, "SELECT COUNT(*) AS n FROM users WHERE username='sameday'")["n"] == 1


def copy_of(a, b):
    """Another browser with a copy of b's login cookie (a copied browser profile, a shared phone)."""
    other = __import__("conftest").Browser(a.app.test_client())
    with b.client.session_transaction() as s:
        saved = dict(s)
    with other.client.session_transaction() as s:
        s.update(saved)
    return other


def logged_in(b, url="/dashboard"):
    return b.get(url).status_code == 200


def test_logging_out_ends_every_login_of_that_user(fresh_db, farm):
    """6 and the missing test 'logging out': the cart is emptied, farm pages ask for the login, and a copy of the
    cookie taken before, or the user's other phone, is logged out too. Logging in again works."""
    a = fresh_db
    phone, pc = login(a, "staff", "staff123"), login(a, "staff", "staff123")
    copy = copy_of(a, phone)
    assert logged_in(phone) and logged_in(pc) and logged_in(copy)
    phone.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    assert phone.get("/logout").headers["Location"].endswith("/login")
    with phone.client.session_transaction() as s:
        assert "user_id" not in s and not s.get("cart") and not s.get("milk_cart")
    for b in (phone, pc, copy):
        for url in ("/cart", "/farm/milk", "/cattle"):
            r = b.get(url)
            assert r.status_code == 302 and "/login" in r.headers["Location"], url
    again = login(a, "staff", "staff123")
    assert logged_in(again) and not logged_in(pc)
    meera = login(a, "meera", "meera123")
    meera.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    meera.get("/logout")
    assert meera.get("/cart").status_code == 302


def test_a_password_change_ends_the_other_logins_and_keeps_this_one(fresh_db, farm):
    a = fresh_db
    here, there = login(a, "gopal", "gopal123"), login(a, "gopal", "gopal123")
    form = {"full_name": "Gopal Rao", "phone": "98220 22222", "address": "Lane 7", "city": "Sangli",
            "pincode": "416410", "old_password": "gopal123", "new_password": "gopal456"}
    assert here.post("/profile", form).status_code == 302
    assert logged_in(here, "/profile") and not logged_in(there, "/profile")
    back = login(a, "gopal", "gopal456")
    back.post("/profile", {**form, "old_password": "gopal456", "new_password": "gopal123"})  # as the other tests expect


def test_an_admin_password_reset_logs_the_staff_member_out(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    staff = login(a, "staff", "staff123")
    admin.post(f"/admin/users/{farm['staff']}/password", {"new_password": "staff123", "confirm_password": "staff123"})
    assert not logged_in(staff) and logged_in(admin)
    assert logged_in(login(a, "staff", "staff123"))


def test_a_login_from_before_the_update_stays_logged_in(fresh_db, farm):
    """No login count yet, neither in the settings table nor in the session: both count as 0."""
    a = fresh_db
    uid = one(a, "SELECT id FROM users WHERE username='admin'")["id"]
    run(a, "DELETE FROM settings WHERE key=%s", (f"login:{uid}",))
    old = __import__("conftest").Browser(a.app.test_client())
    old.get("/login")
    with old.client.session_transaction() as s:  # a cookie made by the app before this change
        s["user_id"] = uid
        s.pop("login_count", None)
    assert logged_in(old)
    assert one(a, "SELECT value FROM settings WHERE key=%s", (f"login:{uid}",)) is None
    # a login made after a logout elsewhere keeps working; an old cookie without the count does not
    fresh = login(a, "admin", "admin123")
    login(a, "admin", "admin123").get("/logout")
    assert not logged_in(old) and not logged_in(fresh)


def test_browser_safety_headers(fresh_db, farm):
    """7: no frames from other sites, no type guessing, no page address sent to other sites; the cookie is Lax."""
    a = fresh_db
    for r in (a.app.test_client().get("/"), login(a, "admin", "admin123").get("/dashboard"),
              a.app.test_client().get("/static/style.css")):
        assert r.headers["X-Frame-Options"] == "DENY"
        assert r.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["Referrer-Policy"] == "same-origin"
    assert a.app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    b = a.app.test_client()
    b.get("/login")
    cookie = b.get_cookie("session")
    assert cookie is not None and cookie.same_site == "Lax"


def subscription(a, uid, start, qty="1"):
    with a.app.app_context():
        sid = a.ex("INSERT INTO milk_subscriptions (customer_id, product_id, address, start_date, settled_through)"
                   " VALUES (%s, (SELECT id FROM products WHERE name='Cow milk'), 'Lane 7', %s, %s)",
                   (uid, start, start - timedelta(days=1)))
        a.ex("INSERT INTO milk_subscription_terms (subscription_id, effective_from, qty, frequency, anchor)"
             " VALUES (%s, %s, %s, 'daily', %s)", (sid, start, qty, start))
    return sid


def test_milk_today_plans_all_waiting_days_in_one_go(fresh_db, farm):
    """9: _open_requests built the whole plan again for each waiting day (about 4 queries a day)."""
    a, today = fresh_db, fresh_db.farm_today()
    sids = [subscription(a, farm[u], today) for u in ("meera", "gopal")]
    with a.app.app_context():
        a.ex("INSERT INTO milk_pauses (subscription_id, from_date, to_date) VALUES (%s, %s, %s)",
             (sids[1], today + timedelta(days=3), today + timedelta(days=4)))

    def ask(days):
        with a.app.app_context():
            a.get_db().execute("DELETE FROM milk_day_requests")
            for n in range(1, days + 1):
                for sid in sids:
                    a.ex("INSERT INTO milk_day_requests (subscription_id, date, kind, qty, status)"
                         " VALUES (%s, %s, 'Extra', %s, 'Pending')", (sid, today + timedelta(days=n), 1 + n % 3))

    def queries(days):
        ask(days)
        with a.app.test_request_context():
            rows = a._open_requests(today)
            return a.flask.g.get("qcount", 0), rows
    n2, _ = queries(2)
    n8, rows = queries(8)
    assert n2 == n8 <= 4  # not more queries for more waiting days
    with a.app.test_request_context():  # the same rows as planning each day on its own, as before
        before = []
        for d in sorted({r["date"] for r in rows}):
            by_sid = {p["sub"]["id"]: p for p in a.milk_plan(d)}
            before += [{**r, "p": by_sid[r["subscription_id"]]} for r in rows if r["date"] == d]
    assert len(rows) == 16 and rows == before


def test_analytics_with_a_range_in_year_1_gives_a_page_not_an_error(fresh_db, farm):
    """10: OverflowError (date value out of range) for a custom range typed in year 1."""
    admin = login(fresh_db, "admin", "admin123")
    r = admin.get("/admin/analytics.json?period=custom&from=0001-01-01&to=0001-01-31")
    assert r.status_code == 200 and r.get_json()["period"]["start"] == "2000-01-01"
    assert fresh_db.analytics.period("custom", date(2026, 12, 20), date(1, 1, 1), date(1, 1, 2))["start"] == date(2000, 1, 1)


def test_a_new_animal_without_a_type_gets_a_message_not_an_error(fresh_db, farm):
    """11: NotNullViolation on species (a hand-made form, an old cached page)."""
    a, staff = fresh_db, login(fresh_db, "staff", "staff123")
    n = one(a, "SELECT COUNT(*) AS n FROM cattle")["n"]
    for species in (None, "", "Dragon"):
        form = {"tag_no": "NEW-1", "sex": "Female", "status": "Active", **({"species": species} if species is not None else {})}
        r = staff.post("/cattle/new", form)
        assert r.status_code in (200, 400)
        assert beside(text(r), "species") == "Type: choose one of the list."
    assert one(a, "SELECT COUNT(*) AS n FROM cattle")["n"] == n
    staff.client.set_cookie("lang", "mr")
    assert beside(text(staff.post("/cattle/new", {"tag_no": "NEW-1", "sex": "Female"})), "species").endswith("यादीतील एक निवडा.")
    # an animal saved earlier with a type no longer in the list keeps it when edited
    old = run(a, "INSERT INTO cattle (tag_no, species, sex, status) VALUES ('OLD-9', 'Yak', 'Female', 'Active')")
    staff.client.set_cookie("lang", "en")
    assert staff.post(f"/cattle/{old}/edit", {"tag_no": "OLD-9", "species": "Yak", "sex": "Female", "status": "Active",
                                              "name": "Kept"}).status_code == 302
    assert one(a, "SELECT name, species FROM cattle WHERE id=%s", (old,)) == {"name": "Kept", "species": "Yak"}


def test_an_unexpected_error_shows_the_apps_page_even_with_the_database_down(fresh_db, farm, monkeypatch, caplog):
    """12: with production settings a bug gave Werkzeug's bare English page. The page needs no database."""
    a = fresh_db
    admin = login(a, "admin", "admin123")

    def bug():
        raise RuntimeError("a bug")

    def no_database(*args, **kw):
        raise RuntimeError("the database is down")
    monkeypatch.setitem(a.app.config, "PROPAGATE_EXCEPTIONS", False)
    monkeypatch.setitem(a.app.view_functions, "site_about", bug)
    monkeypatch.setattr(a, "get_db", no_database)  # any read of user, menu counts, settings or translations fails
    for b in (admin, a.app.test_client()):
        r = b.get("/about")
        page = text(r)
        assert r.status_code == 500
        assert "Something went wrong on our side. Please go back and try again; if it happens again, tell the farm." in page
        assert '<header class="top' in page and "Go home" in page
    admin.client.set_cookie("lang", "mr")
    assert "आमच्याकडून काहीतरी चुकले." in text(admin.get("/about"))
    assert any("unexpected error: GET /about: RuntimeError: a bug" in m for m in caplog.messages)


# ------------------------------------------------------------------ part 5: rules that had no test (BACKEND_AUDIT part 7)

def test_every_form_without_its_security_token_is_refused(fresh_db, farm):
    """Every POST route, as admin (who may send them all): without the csrf token 400, and nothing is saved."""
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    counts = lambda: [one(a, f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in  # noqa: E731
                      ("users", "cattle", "products", "orders", "tasks", "milk_payments", "milk_prices", "settings")]
    before, routes = counts(), []
    for rule in a.app.url_map.iter_rules():
        if "POST" not in rule.methods:
            continue
        url = re.sub(r"<(?:int:)?(\w+)>", "1", rule.rule)
        routes.append(url)
        r = admin.client.post(url, data={"name": "x", "price": "1", "amount": "5", "username": "nobody"})
        assert r.status_code == 400, url
        r = admin.client.post(url, data={"csrf": "wrong"})
        assert r.status_code == 400, url
    assert len(routes) >= 58 and "/admin/milk/payments" in routes and "/logout" not in routes
    assert counts() == before


def test_the_admin_removes_a_payment_and_the_balance_goes_back_up(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    today, meera = a.farm_today(), farm["meera"]
    first = today.replace(day=1)

    def due():
        with a.app.app_context():
            return a._bill_summary(first, today, meera)[0]["due"]
    if not one(a, "SELECT 1 AS x FROM milk_subscriptions WHERE customer_id=%s", (meera,)):
        subscription(a, meera, today)
    before = due()
    admin.post("/admin/milk/payments", {"customer_id": meera, "date": str(today), "amount": "250", "mode": "Cash",
                                        "request_id": "paymenttoremove0001"})
    pid = one(a, "SELECT id FROM milk_payments WHERE request_id='paymenttoremove0001'")["id"]
    assert due() == before - 250
    for who in (login(a, "staff", "staff123"), login(a, "meera", "meera123")):
        assert who.post(f"/admin/milk/payments/{pid}/delete").status_code == 403
    assert one(a, "SELECT COUNT(*) AS n FROM milk_payments WHERE id=%s", (pid,))["n"] == 1
    assert "Payment deleted." in follow(admin, admin.post(f"/admin/milk/payments/{pid}/delete"))
    assert one(a, "SELECT COUNT(*) AS n FROM milk_payments WHERE id=%s", (pid,))["n"] == 0
    assert due() == before


def test_a_customer_withdraws_only_their_own_open_report(fresh_db, farm):
    a = fresh_db
    today = a.farm_today()
    sid = one(a, "SELECT id FROM milk_subscriptions WHERE customer_id=%s", (farm["meera"],))
    sid = sid["id"] if sid else subscription(a, farm["meera"], today)

    def report(day, status):
        return run(a, "INSERT INTO milk_complaints (subscription_id, date, reported_qty, status) VALUES (%s,%s,0,%s)",
                   (sid, day, status))
    open_one = report(today - timedelta(days=1), "Open")
    answered = report(today - timedelta(days=2), "Accepted")
    gopal = login(a, "gopal", "gopal123")
    assert gopal.post(f"/milk/complaint/{open_one}/delete").status_code == 404  # another customer's
    meera = login(a, "meera", "meera123")
    assert meera.post(f"/milk/complaint/{answered}/delete").status_code == 302
    assert one(a, "SELECT status FROM milk_complaints WHERE id=%s", (answered,))["status"] == "Accepted"  # kept
    assert "Report withdrawn." in follow(meera, meera.post(f"/milk/complaint/{open_one}/delete"))
    assert one(a, "SELECT 1 AS x FROM milk_complaints WHERE id=%s", (open_one,)) is None
    assert login(a, "staff", "staff123").post(f"/milk/complaint/{answered}/delete").status_code == 403
