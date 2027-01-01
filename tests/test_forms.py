"""Forms and lists as the user sees them: a problem is shown beside its field, what was typed is still there, a password
never comes back, nothing is saved; required fields have a *; every value on a card has its name; filters in Marathi."""
import re
from datetime import timedelta
from html.parser import HTMLParser

import pytest
from werkzeug.security import generate_password_hash

from conftest import Browser, beside, farm_today, login

SECRET = "never-shown-again-77"


@pytest.fixture(scope="module")
def farm(fresh_db):
    """One of everything: an animal with records, a task, an order, a milk subscription with a day, a price, a payment."""
    a, day = fresh_db, farm_today()
    ids = {"a": a}
    with a.app.app_context():
        for u, role in [("staff", "staff"), ("customer", "customer"), ("other", "customer")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role, address) VALUES (%s,%s,%s,%s,'Farm road')",
                          (u, generate_password_hash(u + "123"), u.title(), role))
        ids["cow"] = a.ex("INSERT INTO cattle (tag_no, name, sex) VALUES ('F-1', 'Gauri', 'Female')")
        a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s,%s,'Morning',5)", (ids["cow"], day))
        a.ex("INSERT INTO health_records (cattle_id, date, kind, diagnosis) VALUES (%s,%s,'Checkup','Fever')", (ids["cow"], day))
        ids["ghee"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Test ghee', 'Ghee', 100, 'kg', 5)")
        ids["milk"] = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Cow milk', 'Milk', 90, 'litre', 100)")
        a.ex("INSERT INTO milk_prices (product_id, price_per_litre, effective_from) VALUES (%s, 90, '2019-01-01')", (ids["milk"],))
        ids["order"] = a.ex("INSERT INTO orders (user_id, total) VALUES (%s, 100)", (ids["customer"],))
        a.ex("INSERT INTO order_items (order_id, product_id, name, qty, price) VALUES (%s,%s,'Test ghee',1,100)", (ids["order"], ids["ghee"]))
        ids["task"] = a.ex("INSERT INTO tasks (title, kind, due_date, assigned_to, status) VALUES ('Test task','other',%s,%s,'Assigned')",
                           (day, ids["staff"]))
    return ids


def text(r):
    return r.get_data(as_text=True)


def tables(a):
    """Every row of the tables that a form can write to."""
    names = ("users", "cattle", "tasks", "health_records", "milk_records", "products", "orders", "milk_subscriptions",
             "milk_subscription_terms", "milk_pauses", "milk_payments", "milk_prices", "settings")
    with a.app.app_context():
        return {t: [dict(r) for r in a.q(f"SELECT * FROM {t} ORDER BY 1")] for t in names}


class Fields(HTMLParser):
    """The boxes of a page: .value {name: [values]}, .required [(name, words of its label or group)], .passwords."""
    VOID = {"input", "br", "img", "meta", "link", "hr", "source"}

    def __init__(self, page):
        super().__init__()
        self.value, self.required, self.passwords, self.open = {}, [], [], []
        self.area = self.select = None
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag in ("label", "fieldset"):
            self.open.append([tag, "", []])
        if tag in ("input", "select", "textarea") and d.get("type") != "hidden":
            if "required" in d and self.open:
                for box in self.open:
                    box[2].append(d.get("name"))
            elif "required" in d:
                self.required.append((d.get("name"), d.get("aria-label") or ""))
        if tag == "input":
            if d.get("type") == "password":
                self.passwords.append(d.get("value"))
            if d.get("type") not in ("checkbox", "radio") or "checked" in d:
                self.value.setdefault(d.get("name"), []).append(d.get("value") or "")
        elif tag == "textarea":
            self.area = d.get("name")
            self.value.setdefault(self.area, []).append("")
        elif tag == "select":
            self.select = d.get("name")
        elif tag == "option" and "selected" in d:
            self.value.setdefault(self.select, []).append(d.get("value") or "")

    def handle_data(self, data):
        if self.area:
            self.value[self.area][-1] += data
        for box in self.open:
            box[1] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.area = None
        if tag in ("label", "fieldset") and self.open and self.open[-1][0] == tag:
            _, words, names = self.open.pop()
            if not self.open:
                self.required += [(n, words) for n in names]


# ------------------------------------------------------------------ after a problem

def problems():
    """name of the test: who, address, what is typed, the fields with a problem"""
    d = farm_today()
    soon, past = str(d + timedelta(days=5)), "2020-01-01"
    return {
        "task": ("admin", "/tasks/new", {"title": "Typed title", "kind": "other", "item": "Typed item", "repeat": "weekly",
                                         "due_date": "", "notes": "Typed notes"}, ["due_date"]),
        "user": ("admin", "/admin/users/new", {"username": "customer", "full_name": "Typed Name", "phone": "0000000001",
                                               "city": "Typed City", "password": SECRET}, ["username"]),
        "register": (None, "/register", {"username": "customer", "full_name": "Typed Name", "phone": "0000000001",
                                         "address": "Typed road 1", "city": "Typed City", "pincode": "41", "password": SECRET},
                     ["username", "pincode"]),
        "milk (farm)": ("admin", "/admin/milk/subscriptions/new", {"customer_id": "{customer}", "product_id": "{milk}", "qty": "0",
                        "frequency": "weekdays", "weekdays": ["1", "3"], "slot": "Evening", "start_date": soon,
                        "address": "Typed road 2"}, ["qty"]),
        "milk (customer)": ("customer", "/milk/new", {"product_id": "{milk}", "qty": "1.3", "frequency": "every_2",
                            "slot": "Evening", "start_date": soon, "address": "Typed road 3"}, ["qty"]),
        "milk (first day)": ("customer", "/milk/new", {"product_id": "{milk}", "qty": "1.5", "frequency": "daily",
                             "slot": "Evening", "start_date": past, "address": "Typed road 4"}, ["start_date"]),
    }


@pytest.mark.parametrize("lang", ["en", "mr"])
@pytest.mark.parametrize("name", list(problems()))
def test_after_a_problem_everything_typed_is_there_and_nothing_is_saved(farm, name, lang):
    a = farm["a"]
    who, url, typed, wrong = problems()[name]
    typed = {k: v.format(**farm) if isinstance(v, str) else v for k, v in typed.items()}
    b = login(a, who, who + "123") if who else Browser(a.app.test_client())
    b.get(f"/lang/{lang}")
    b.get(url)
    before = tables(a)
    page = text(b.post(url, typed, follow_redirects=True))
    assert tables(a) == before
    for field in wrong:
        message = beside(page, field)
        assert message, f"no message beside {field}"
        assert lang == "en" or re.search("[\u0900-\u097f]", message), message
    assert len(re.findall('class="field-error"', page)) == len(wrong)  # and beside no other field
    got = Fields(page)
    for field, value in typed.items():
        if field != "password":
            assert got.value.get(field) == ([value] if isinstance(value, str) else value), field
    assert SECRET not in page and not any(got.passwords)


@pytest.mark.parametrize("url,data,field", [
    ("/milk/{sub}/change", {"qty": "0", "frequency": "daily", "from_date": "{soon}"}, "qty"),
    ("/milk/{sub}/details", {"slot": "Evening", "address": ""}, "address"),
    ("/milk/{sub}/pause", {"from_date": "{soon}", "to_date": ""}, "to_date"),
    ("/milk/{sub}/stop", {"from_date": "2020-01-01"}, "from_date"),
])
def test_a_milk_form_inside_a_page_names_the_field_of_the_problem(farm, url, data, field):
    """app.js puts the message beside data-field; without JavaScript it is read at the top of the page."""
    a = farm["a"]
    b = login(a, "customer", "customer123")
    ids = {**farm, "sub": subscription(farm), "soon": farm_today() + timedelta(days=5)}
    before = tables(a)
    page = text(b.post(url.format(**ids), {k: v.format(**ids) for k, v in data.items()}, follow_redirects=True))
    assert re.findall(r'<div class="flash error" data-field="([^"]+)" role="alert">[^<]+</div>', page) == [field]
    assert tables(a) == before


def subscription(farm):
    """The customer's own milk subscription (made once)."""
    a = farm["a"]
    with a.app.app_context():
        found = a.q("SELECT id FROM milk_subscriptions WHERE customer_id = %s", (farm["customer"],), one=True)
    if found:
        return found["id"]
    b = login(a, "customer", "customer123")
    b.post("/milk/new", {"product_id": farm["milk"], "qty": "1", "frequency": "daily", "slot": "Morning",
                         "start_date": str(farm_today() + timedelta(days=3)), "address": "Farm road"})
    with a.app.app_context():
        sid = a.q("SELECT id FROM milk_subscriptions WHERE customer_id = %s", (farm["customer"],), one=True)["id"]
    login(a, "admin", "admin123").post(f"/admin/milk/subscriptions/{sid}/answer",  # a request: the admin approves it
                                       {"action": "approve", "start_date": str(farm_today() + timedelta(days=3))})
    return sid


# ------------------------------------------------------------------ required fields

FORMS = {"admin": ["/tasks/new", "/cattle/new", "/records/health/new", "/records/vaccinations/new", "/records/feeding/new",
                   "/records/breeding/new", "/records/milk/new", "/admin/products/new", "/admin/users/new", "/import",
                   "/admin/milk/subscriptions/new", "/farm/milk/settings", "/farm/milk/bills", "/profile",
                   "/farm/milk/settings/milk/new", "/farm/milk/settings/milk/{milk}",
                   "/admin/users/{staff}/edit", "/admin/milk/bills/{customer}", "/admin/analytics"],
         "customer": ["/milk/new", "/profile", "/milk/{sub}/settings", "/shop"],
         None: ["/register", "/login"]}


@pytest.mark.parametrize("who", list(FORMS))
def test_every_required_field_has_a_star(farm, who):
    a = farm["a"]
    ids = {**farm, "sub": subscription(farm)}
    b = login(a, who, who + "123") if who else Browser(a.app.test_client())
    seen = 0
    for url in FORMS[who]:
        r = b.get(url.format(**ids))
        assert r.status_code == 200, url
        for name, words in Fields(text(r)).required:
            seen += 1
            assert "*" in words, (url, name, words.strip()[:60])
    assert seen > 0


def test_the_delivery_date_of_an_order_has_a_star(farm):
    """It has no `required` in the page: app.js and the server ask for it once the order is Confirmed."""
    b = login(farm["a"], "admin", "admin123")
    for url in ("/admin/orders", f"/orders/{farm['order']}"):
        assert '<span class="when-text">Expected delivery *</span>' in text(b.get(url)), url


# ------------------------------------------------------------------ cards and filters

LISTS = {"admin": ["/cattle", "/records/health", "/records/milk", "/tasks?tab=all", "/admin/orders", "/admin/products",
                   "/admin/users", "/farm/milk", "/farm/milk/customers", "/farm/milk/bills", "/farm/milk/settings",
                   "/orders/{order}", "/admin/milk/bills/{customer}", "/cattle/{cow}", "/calendar/nakshatras"],
         "customer": ["/orders", "/orders/{order}", "/milk/bill", "/cart"]}


@pytest.mark.parametrize("lang", ["en", "mr"])
@pytest.mark.parametrize("who", list(LISTS))
def test_every_value_on_a_card_has_its_name(farm, who, lang):
    """On a phone a list has no head row: each cell carries the name of its column, except the title of the card, a
    cell of buttons, a row that is one message, the row's number and the main figure at the right of the title."""
    a = farm["a"]
    ids = {**farm, "sub": subscription(farm)}
    b = login(a, who, who + "123")
    b.get(f"/lang/{lang}")
    if who == "customer":
        b.post(f"/cart/add/{farm['ghee']}", {"qty": "1"})
    cells = 0
    for url in LISTS[who]:
        page = text(b.get(url.format(**ids)))
        for table in re.findall(r'<table class="[^"]*\bcards\b[^"]*".*?</table>', page, re.S):
            body = table[table.index("<tbody"):] if "<tbody" in table else re.sub(r"<thead.*?</thead>", "", table, flags=re.S)
            for attrs in re.findall(r"<td([^>]*)>", re.sub(r"<tfoot.*?</tfoot>", "", body, flags=re.S)):
                cells += 1
                label = re.search(r'data-label="([^"]*)"', attrs)
                own = re.search(r'class="[^"]*\b(title|acts|side|nr|mark-cell)\b', attrs) or "colspan" in attrs
                assert own or (label and label[1].strip()), (url, attrs)
    assert cells > 20 if who == "admin" else cells > 5


FILTERS = ["/cattle", "/records/health", "/tasks?tab=all", "/admin/orders", "/admin/products", "/admin/users", "/farm/milk/customers"]


@pytest.mark.parametrize("url", FILTERS)
def test_the_filter_bar_is_the_same_on_every_list_and_all_in_marathi(farm, url):
    a = farm["a"]
    subscription(farm)
    b = login(a, "admin", "admin123")
    bar = re.compile(r'<form class="row card filters no-print" method="get" role="search">.*?</form>', re.S)
    page = bar.findall(text(b.get(url)))
    assert len(page) == 1 and "<button>Filter</button>" in page[0]
    assert re.search(r'class="muted small"[^>]*>\s*1 [a-z]', page[0]) or re.search(r'class="muted small"[^>]*>\s*\d+ [a-z]+s\b', page[0])
    b.get("/lang/mr")
    shown = bar.findall(text(b.get(url)))[0]
    count = re.search(r'class="muted small"[^>]*>([^<]+)<', shown)[1]
    assert re.search("[\u0900-\u097f]", count) and not re.search("[A-Za-z]", count), count
    assert "<button>Filter</button>" not in shown


def test_the_record_form_shows_saved_litres_as_typed(farm):
    """milk_records.litres has 3 decimals since 0014; the form shows 2.25 and 5, not 2.250 and 5.000."""
    a, day = farm["a"], farm_today()
    with a.app.app_context():
        rid = {"2.25": a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s,%s,'Evening',2.25)",
                            (farm["cow"], day + timedelta(days=-400))),
               "5": a.q("SELECT id FROM milk_records WHERE cattle_id=%s AND litres=5", (farm["cow"],), one=True)["id"],
               "2.125": a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s,%s,'Evening',2.125)",
                             (farm["cow"], day + timedelta(days=-401)))}
    b = login(a, "staff", "staff123")
    for shown, i in rid.items():
        form = text(b.get(f"/records/milk/{i}/edit"))
        assert re.search(rf'<input name="litres" type="number" step=any min=0 value="{re.escape(shown)}"', form), shown
