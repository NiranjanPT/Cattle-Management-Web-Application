"""MILK_PLAN.md step 2, part 1: milk is added and changed in the Milk module, and has one price everywhere.

- Milk > Settings has its own milk form (name, price per litre, short description, available): no stock, no photo,
  and saving stays in the Milk module. No milk link opens the general product form.
- Only the admin adds milk or changes its price; the server refuses staff and customers.
- One price: subscriptions, bills, the shop, the website, the cart and Products & stock read milk_prices.
  Old bills keep their price.
- Products & stock: milk shows "Not needed" for stock; its Edit opens the milk form and comes back to that page.

The farm's clock is fixed (app.farm_now replaced) at 10 Dec 2026. The tests run in order and build on each other.
"""
import html
import re
from datetime import date, datetime
from decimal import Decimal

from urllib.parse import parse_qs, urlsplit

import pytest
from werkzeug.security import generate_password_hash

from conftest import beside, login

IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
D = Decimal


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role, name in [("staff", "staff", "Ravi Staff"), ("meera", "customer", "Meera Kale")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address, city, pincode, phone)"
                          " VALUES (%s,%s,%s,%s,'Plot 4, Vishrambag','Sangli','416416','98220 11111')",
                          (u, generate_password_hash(u + "123"), name, role))
        ids["ghee"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Bilona ghee','Ghee',110,'jar',7)")
    return ids


@pytest.fixture(autouse=True)
def clock(fresh_db, monkeypatch):
    """The farm's time: 10 Dec 2026, 10:00 India time, unless a test moves it."""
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


def milk_id(a, name):
    return one(a, "SELECT id FROM products WHERE name=%s", (name,))["id"]


def prices(a, pid):
    with a.app.app_context():
        return [(r["effective_from"], r["price_per_litre"])
                for r in a.q("SELECT * FROM milk_prices WHERE product_id=%s ORDER BY effective_from", (pid,))]


def in_marathi(b):
    b.get("/lang/mr")
    return b


def in_english(b):
    b.get("/lang/en")
    return b


FORM = {"name": "Cow A2 milk", "price": "90", "description": "From our Gir cows", "active": "on"}


# ------------------------------------------------------------------ the milk form in Milk > Settings

def test_with_no_milk_the_links_open_the_milk_form_not_the_product_form(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    for url in ("/farm/milk/settings", "/admin/milk/subscriptions/new"):
        page = text(admin.get(url))
        assert "Add your milk (Cow A2, Buffalo...) first." in page and 'href="/farm/milk/settings/milk/new"' in page
        assert "/admin/products/new" not in page
        mr = text(in_marathi(admin).get(url))
        assert "आधी तुमचे दूध (गाय A2, म्हैस...) जोडा." in mr and "दूध जोडा" in mr
        in_english(admin)


def test_the_form_has_name_price_description_and_available_only(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    page = text(admin.get("/farm/milk/settings/milk/new"))
    form = page[page.index('<form method="post" class="stack"'):]
    form = form[:form.index("</form>")]
    assert set(re.findall(r'name="([^"]+)"', form)) == {"csrf", "name", "price", "active", "description"}
    assert 'type="file"' not in form and "Stock" not in form and "Unit" not in form
    assert 'aria-current="page">Settings</a>' in page  # still inside the Milk module, on its Settings tab
    mr = text(in_marathi(admin).get("/farm/milk/settings/milk/new"))
    assert all(w in mr for w in ("दूध जोडा", "प्रति लिटर दर (₹)", "थोडक्यात माहिती", "उपलब्ध", "आजपासून लागू."))
    in_english(admin)


@pytest.mark.parametrize("lang, typed, field, message", [
    ("en", {"name": "  "}, "name", "Please enter the name of the milk."),
    ("mr", {"name": ""}, "name", "कृपया दुधाचे नाव लिहा."),
    ("en", {"name": "x" * 81}, "name", "Keep the name to 80 characters or fewer."),
    ("en", {"price": "0"}, "price", "Enter the price per litre, like 90 or 92.50."),
    ("en", {"price": "abc"}, "price", "Enter the price per litre, like 90 or 92.50."),
    ("en", {"price": "90.555"}, "price", "Enter the price per litre, like 90 or 92.50."),
    ("en", {"price": "100000"}, "price", "The price per litre must be below ₹1,000.00."),
    ("en", {"price": "1000"}, "price", "The price per litre must be below ₹1,000.00."),  # a slip like 9225 for 92.25
    ("mr", {"price": "9225"}, "price", "लिटरचा दर ₹1,000.00 पेक्षा कमी असावा."),
    ("mr", {"price": "-5"}, "price", "प्रति लिटर दर भरा, उदा. 90 किंवा 92.50."),
    ("en", {"description": "y" * 301}, "description", "Keep the description to 300 characters or fewer."),
    ("mr", {"description": "y" * 301}, "description", "माहिती जास्तीत जास्त 300 अक्षरांची ठेवा."),
])
def test_problems_are_shown_beside_their_field_and_nothing_is_saved(fresh_db, farm, lang, typed, field, message):
    admin = login(fresh_db, "admin", "admin123")
    admin.get(f"/lang/{lang}")
    r = admin.post("/farm/milk/settings/milk/new", {**FORM, **typed})
    assert r.status_code == 200
    page = text(r)
    assert beside(page, field) == message
    assert one(fresh_db, "SELECT COUNT(*) n FROM products WHERE category='Milk'")["n"] == 0
    assert one(fresh_db, "SELECT COUNT(*) n FROM milk_prices")["n"] == 0


def test_adding_milk_saves_it_with_its_price_from_today_and_stays_in_milk(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    r = admin.post("/farm/milk/settings/milk/new", FORM)
    assert r.headers["Location"] == "/farm/milk/settings"
    page = follow(admin, r)
    assert "Cow A2 milk added: ₹90.00 per litre from today." in page and "From our Gir cows" in page
    p = one(a, "SELECT * FROM products WHERE name='Cow A2 milk'")
    assert (p["category"], p["unit"], p["stock"], p["active"], p["price"]) == ("Milk", "litre", 0, 1, D("90.00"))
    assert prices(a, p["id"]) == [(date(2026, 12, 10), D("90.00"))]
    assert 'href="/farm/milk/settings/milk/%d"' % p["id"] in page  # Edit on its price card
    # the same name again (in other capitals) is refused
    r = admin.post("/farm/milk/settings/milk/new", {**FORM, "name": "cow a2  MILK"})
    assert beside(text(r), "name") == "There is already a milk with this name."
    # in Marathi
    in_marathi(admin)
    page = follow(admin, admin.post("/farm/milk/settings/milk/new", {**FORM, "name": "Buffalo milk", "price": "75"}))
    assert "Buffalo milk जोडले: आजपासून प्रति लिटर ₹75.00." in page
    in_english(admin)


def test_editing_a_price_applies_from_today_and_an_unchanged_price_adds_nothing(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    pid = milk_id(a, "Buffalo milk")
    page = text(admin.get(f"/farm/milk/settings/milk/{pid}"))
    assert 'value="75.00"' in page and "Applies from today. Days before today keep their price." in page
    page = follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "name": "Buffalo milk", "price": "75.00",
                                                                        "description": "Thick and creamy"}))
    assert "Buffalo milk saved." in page and "Thick and creamy" in page
    assert prices(a, pid) == [(date(2026, 12, 10), D("75.00"))]  # unchanged: nothing added
    in_marathi(admin)
    page = follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "name": "Buffalo milk", "price": "80"}))
    assert "Buffalo milk जतन केले: आजपासून प्रति लिटर ₹80.00. आजच्या आधीच्या दिवसांचा दर तोच राहतो." in page
    in_english(admin)
    assert prices(a, pid) == [(date(2026, 12, 10), D("80.00"))]  # same day: replaced
    assert one(a, "SELECT price FROM products WHERE id=%s", (pid,))["price"] == D("80.00")


def test_unknown_milk_and_a_product_that_is_not_milk_are_not_found(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    assert admin.get("/farm/milk/settings/milk/99999").status_code == 404
    assert admin.get(f"/farm/milk/settings/milk/{farm['ghee']}").status_code == 404
    assert admin.post(f"/farm/milk/settings/milk/{farm['ghee']}", FORM).status_code == 404
    assert one(fresh_db, "SELECT category FROM products WHERE id=%s", (farm["ghee"],))["category"] == "Ghee"


def test_an_unsafe_back_address_is_ignored(fresh_db, farm):
    admin = login(fresh_db, "admin", "admin123")
    pid = milk_id(fresh_db, "Buffalo milk")
    for back in ("//evil.example/x", "https://evil.example/x"):
        r = admin.post(f"/farm/milk/settings/milk/{pid}?back={back}", {**FORM, "name": "Buffalo milk", "price": "80"})
        assert r.headers["Location"] == "/farm/milk/settings"


# ------------------------------------------------------------------ only the admin

def test_staff_and_customers_cannot_add_milk_or_change_its_price(fresh_db, farm):
    a = fresh_db
    pid = milk_id(a, "Cow A2 milk")
    before = (one(a, "SELECT * FROM products WHERE id=%s", (pid,)), prices(a, pid))
    for who in ("staff", "meera"):
        b = login(a, who, who + "123")
        assert b.get("/farm/milk/settings/milk/new").status_code == 403
        assert b.post("/farm/milk/settings/milk/new", {**FORM, "name": "Staff milk"}).status_code == 403
        assert b.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "price": "1"}).status_code == 403
        assert b.post("/admin/milk/prices", {"product_id": pid, "price": "1", "effective_from": "2026-12-10"}).status_code == 403
    staff = login(a, "staff", "staff123")
    # nor through the general product form: a milk there is refused, and Milk is not a category of it
    assert staff.get(f"/admin/products/{pid}/edit").status_code == 403
    assert staff.post(f"/admin/products/{pid}/edit", {"name": "Cow A2 milk", "category": "Milk", "price": "1",
                                                      "unit": "litre", "stock": "5"}).status_code == 403
    assert staff.post("/admin/products/new", {"name": "Staff milk", "category": "Milk", "price": "1",
                                              "unit": "litre", "stock": "5"}).status_code == 403  # admin only
    assert before == (one(a, "SELECT * FROM products WHERE id=%s", (pid,)), prices(a, pid))
    assert one(a, "SELECT COUNT(*) n FROM products WHERE name='Staff milk'")["n"] == 0


def test_the_general_product_form_has_no_milk(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    page = text(admin.get("/admin/products/new"))
    assert '<option value="Milk"' not in page and '<option value="Ghee"' in page
    assert "Milk is added and changed in Milk &gt; Settings." in page and "/farm/milk/settings/milk/new" in page
    page = text(admin.post("/admin/products/new", {"name": "Goat milk", "category": "Milk", "price": "60",
                                                   "unit": "litre", "stock": "5"}))
    assert beside(page, "category") == "Category: choose one of the list."
    # a product that is not milk cannot be turned into milk either
    page = text(admin.post(f"/admin/products/{farm['ghee']}/edit", {"name": "Bilona ghee", "category": "Milk",
                                                                    "price": "110", "unit": "jar", "stock": "7"}))
    assert beside(page, "category") == "Category: choose one of the list."
    assert one(a, "SELECT category FROM products WHERE id=%s", (farm["ghee"],))["category"] == "Ghee"
    assert one(a, "SELECT COUNT(*) n FROM products WHERE name='Goat milk'")["n"] == 0
    mr = text(in_marathi(admin).get("/admin/products/new"))
    assert "दूध «दूध &gt; सेटिंग्ज» मध्ये जोडले व बदलले जाते." in mr
    in_english(admin)
    # an old link to a milk in the product form opens the milk form, keeping where to come back to
    pid = milk_id(a, "Cow A2 milk")
    r = admin.get(f"/admin/products/{pid}/edit?back=/admin/products?page=1")
    assert r.status_code == 302 and r.headers["Location"].startswith(f"/farm/milk/settings/milk/{pid}?back=")
    assert "Cow A2 milk" in text(admin.get(r.headers["Location"]))


# ------------------------------------------------------------------ Products & stock

def edit_link(page, pid):
    m = re.search(r'href="(/farm/milk/settings/milk/%d\?back=[^"]+)"' % pid, page)
    return html.unescape(m[1]) if m else None


def test_products_and_stock_milk_needs_no_stock_and_its_edit_comes_back(fresh_db, farm):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    pid = milk_id(a, "Cow A2 milk")
    page = text(admin.get("/admin/products?q=milk&page=1"))
    row = re.search(r'<tr><td class="title">Cow A2 milk</td>.*?</tr>', page, re.S)[0]
    assert '<span class="muted">Not needed</span>' in row and "₹90.00" in row
    assert f"/admin/products/{pid}/edit" not in page
    link = edit_link(page, pid)
    assert link.startswith(f"/farm/milk/settings/milk/{pid}?")
    assert parse_qs(urlsplit(link).query) == {"back": ["/admin/products?q=milk&page=1"]}
    form = text(admin.get(link))
    assert 'value="Cow A2 milk"' in form and 'href="/admin/products?q=milk&amp;page=1">Cancel</a>' in form
    r = admin.post(link, {**FORM, "price": "90"})
    assert r.headers["Location"] == "/admin/products?q=milk&page=1"
    assert "Cow A2 milk saved." in text(admin.get(r.headers["Location"]))
    # other products keep their stock and their own form
    page = text(admin.get("/admin/products"))
    ghee = re.search(r'<tr><td class="title">Bilona ghee</td>.*?</tr>', page, re.S)[0]
    assert ">7<" in ghee and f'href="/admin/products/{farm["ghee"]}/edit"' in ghee and "Not needed" not in ghee
    # in Marathi
    mr = text(in_marathi(admin).get("/admin/products"))
    assert "गरज नाही" in mr
    in_english(admin)


def test_staff_see_milk_in_products_and_stock_without_an_edit_link(fresh_db, farm):
    staff = login(fresh_db, "staff", "staff123")
    pid = milk_id(fresh_db, "Cow A2 milk")
    page = text(staff.get("/admin/products"))
    row = re.search(r'<tr><td class="title">Cow A2 milk</td>.*?</tr>', page, re.S)[0]
    assert "Not needed" in row and "₹90.00" in row and "href" not in row
    assert f'href="/admin/products/{farm["ghee"]}/edit"' in page


# ------------------------------------------------------------------ one price everywhere

def shown_prices(a, pid, customer, admin):
    """The price of milk pid on each page that shows it, as text: shop, website, Products & stock, cart, subscribe."""
    name = one(a, "SELECT name FROM products WHERE id=%s", (pid,))["name"]
    out = {}
    m = re.search(r'%s</h2>.*?<div class="price">(₹[\d,.]+)' % name, text(customer.get("/shop")), re.S)
    out["shop"] = m and m[1]
    m = re.search(r'%s</h2>.*?<div class="price">(₹[\d,.]+)' % name, text(customer.get("/products")), re.S)
    out["website"] = m and m[1]
    m = re.search(r'<td class="title">%s</td>.*?data-label="Price">(.*?)</td>' % name, text(admin.get("/admin/products")), re.S)
    out["products"] = m and m[1]
    m = re.search(r'<td class="title">%s</td>.*?data-price-text>(₹[\d,.]+) / litre' % name, text(customer.get("/cart")), re.S)
    out["cart"] = m and m[1]
    m = re.search(r'<b>%s</b> – <span data-price-text>(₹[\d,.]+) / litre' % name, text(customer.get("/milk/new")))
    out["subscribe"] = m and m[1]
    return out


def test_milk_has_one_price_in_the_shop_website_cart_products_and_subscriptions(fresh_db, farm, clock):
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    pid = milk_id(a, "Cow A2 milk")
    with a.app.app_context():  # an old shop price and stock are never shown or used for milk
        a.ex("UPDATE products SET stock=0, price=1 WHERE id=%s", (pid,))
    meera.post(f"/cart/add/{pid}", {"qty": "1"})
    assert set(shown_prices(a, pid, meera, admin).values()) == {"₹90.00"}
    follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "price": "95"}))
    assert set(shown_prices(a, pid, meera, admin).values()) == {"₹95.00"}
    assert one(a, "SELECT price FROM products WHERE id=%s", (pid,))["price"] == D("95.00")  # the copy for the old code
    # a price from a later date starts by itself on that day, everywhere. The subscribe form and the cart show the
    # price on the milk's day (the first possible one is tomorrow)
    admin.post("/admin/milk/prices", {"product_id": pid, "price": "99", "effective_from": "2026-12-11",
                                      "confirm": "2026-12-11|99.00"})
    assert shown_prices(a, pid, meera, admin) == {**dict.fromkeys(("shop", "website", "products"), "₹95.00"),
                                                  "cart": "₹99.00", "subscribe": "₹99.00"}
    clock("2026-12-11 10:00")
    assert set(shown_prices(a, pid, meera, admin).values()) == {"₹99.00"}
    assert text(admin.get(f"/farm/milk/settings/milk/{pid}")).count('value="99.00"') == 1
    clock("2026-12-10 10:00")
    with a.app.app_context():
        a.ex("DELETE FROM milk_prices WHERE product_id=%s AND effective_from='2026-12-11'", (pid,))


def test_milk_with_no_price_yet_cannot_be_ordered_and_its_form_offers_the_old_shop_price(fresh_db, farm):
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    with a.app.app_context():  # milk added before this update, with a shop price and stock but no milk price
        pid = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Desi milk','Milk',70,'litre',20)")
    for page in (text(meera.get("/shop")), text(meera.get("/products")), text(admin.get("/admin/products"))):
        assert re.search(r"Desi milk</(h2|td)>.*?Price not set yet", page, re.S)
        assert "₹70.00" not in page
    assert f"/cart/add/{pid}" not in text(meera.get("/shop"))
    r = meera.post(f"/cart/add/{pid}", {"qty": "1"})
    assert "Price not set yet for Desi milk. Please choose another milk or ask the farm." in follow(meera, r)
    with meera.client.session_transaction() as s:
        assert str(pid) not in s.get("cart", {})
    with meera.client.session_transaction() as s:  # a cart from before: the milk is named, nothing breaks
        s["cart"] = {**s.get("cart", {}), str(pid): 2}
    page = text(meera.get("/cart"))
    assert re.search(r"Desi milk <span class=\"badge bad\">Cannot be ordered now: Price not set yet", page)
    meera.post(f"/cart/remove/{pid}")
    mr = text(in_marathi(meera).get("/shop"))
    assert "दर अजून ठरलेला नाही" in mr
    in_english(meera)
    form = text(admin.get(f"/farm/milk/settings/milk/{pid}"))
    assert 'value="70.00"' in form and "Price not set yet" in form
    follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "name": "Desi milk", "price": "70.00"}))
    assert prices(a, pid) == [(date(2026, 12, 10), D("70.00"))]  # one Save sets it
    assert re.search(r'Desi milk</h2>.*?<div class="price">₹70.00', text(meera.get("/shop")), re.S)


def test_milk_not_available_is_hidden_but_running_subscriptions_continue(fresh_db, farm):
    a, admin, meera = fresh_db, login(fresh_db, "admin", "admin123"), login(fresh_db, "meera", "meera123")
    pid = milk_id(a, "Desi milk")
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["meera"], "product_id": pid, "qty": "1",
                                                 "frequency": "daily", "slot": "Morning", "start_date": "2026-12-11"})
    follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {"name": "Desi milk", "price": "70"}))  # no "active"
    assert one(a, "SELECT active FROM products WHERE id=%s", (pid,))["active"] == 0
    assert "Desi milk</h2>" not in text(meera.get("/shop")) and "Desi milk</h2>" not in text(meera.get("/products"))
    settings = text(admin.get("/farm/milk/settings"))
    assert re.search(r"Desi milk <span class=\"badge\">Not for sale</span>", settings)
    with a.app.test_request_context():
        assert [r["sub"]["product_id"] for r in a.milk_plan(date(2026, 12, 11))] == [pid]
    assert "Desi milk" not in [p["name"] for p in one_offer(a, farm)]


def one_offer(a, farm):
    with a.app.test_request_context():
        user = a.q("SELECT * FROM users WHERE id=%s", (farm["staff"],), one=True)  # someone with no subscription
        return a._subscribe_offer(user, a.farm_now())["products"]


# ------------------------------------------------------------------ old bills keep their price

def test_a_new_price_leaves_the_days_before_today_and_old_bills_alone(fresh_db, farm, clock):
    a, admin = fresh_db, login(fresh_db, "admin", "admin123")
    pid = milk_id(a, "Buffalo milk")
    admin.post("/admin/milk/prices", {"product_id": pid, "price": "70", "effective_from": "2026-11-01",
                                      "confirm": "2026-11-01|70.00"})
    clock("2026-11-28 10:00")
    admin.post("/admin/milk/subscriptions/new", {"customer_id": farm["meera"], "product_id": pid, "qty": "2",
                                                 "frequency": "daily", "slot": "Evening", "start_date": "2026-11-28"})
    clock("2026-12-10 10:00")

    def bills():
        with a.app.test_request_context():
            a.settle_deliveries()
            nov = a.customer_bill(farm["meera"], date(2026, 11, 1), date(2026, 11, 30))
            days = a.q("SELECT d.date, d.rate, d.amount FROM milk_deliveries d JOIN milk_subscriptions s"
                       " ON s.id=d.subscription_id WHERE s.product_id=%s ORDER BY d.date", (pid,))
            return nov["totals"], [(d["date"], d["rate"], d["amount"]) for d in days]

    nov_before, days_before = bills()
    assert len(days_before) == 12 and {d[1:] for d in days_before} == {(D("70.00"), D("140.00"))}  # 28 Nov to 9 Dec
    follow(admin, admin.post(f"/farm/milk/settings/milk/{pid}", {**FORM, "name": "Buffalo milk", "price": "85"}))
    nov_after, days_after = bills()
    assert nov_after == nov_before  # last month's bill is the same
    assert days_after == days_before  # every day before today keeps its price
    assert prices(a, pid)[-1] == (date(2026, 12, 10), D("85.00"))
    clock("2026-12-12 10:00")  # today and later are billed at the new price
    _, days = bills()
    assert [d[1:] for d in days if d[0] >= date(2026, 12, 10)] == [(D("85.00"), D("170.00"))] * 2
