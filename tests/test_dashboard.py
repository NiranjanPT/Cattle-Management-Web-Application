"""The farm dashboard: one screen of count tiles and three cards, each card short when empty."""
import re
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import login


def page(b, url="/dashboard"):
    r = b.get(url)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def tiles(html):
    """{label: (link, value)} of the count tiles."""
    block = re.search(r'<nav class="tiles counts".*?</nav>', html, re.S).group(0)
    return {k: (href.replace("&amp;", "&"), v) for href, k, v in
            re.findall(r'<a class="tile" href="([^"]+)"><span class="k">([^<]+)</span><span class="v">([^<]+)</span>', block)}


# runs first, before the `farm` fixture adds anything: the database holds only the admin
def test_empty_farm_shows_short_lines(fresh_db):
    html = page(login(fresh_db, "admin", "admin123"))
    assert {k: v for k, (_, v) in tiles(html).items()} == {
        "Active cattle": "0", "Pregnant": "0", "Milking": "0", "Dry": "0", "Milk today": "0 L", "Waiting for review": "0",
        "Milk for tomorrow": "0 L", "Pending orders": "0"}
    for line in ["No heat watch, pregnancy check or drying off due today.", "Nothing scheduled for the next 7 days.",
                 "No calvings or vaccines due soon.", "No events recorded yet."]:
        assert line in html, line


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, T, ids = fresh_db, fresh_db.farm_today(), {}
    with a.app.app_context():
        for name, role in (("staff", "staff"), ("cust", "customer")):
            ids[name] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s, %s, %s, %s)",
                             (name, generate_password_hash(name + "123"), name.title(), role))

        def animal(tag, sex="Female", dam=None):
            ids[tag] = a.ex("INSERT INTO cattle (tag_no, name, species, sex, dam_id) VALUES (%s, 'Gauri', 'Cow', %s, %s)",
                            (tag, sex, dam))
            return ids[tag]

        def serve(cid, served, **kw):
            row = {"cattle_id": cid, "date": served, "method": "Artificial insemination", "pregnancy": "Confirmed", **kw}
            a.ex(f"INSERT INTO breedings ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))

        serve(animal("PREG-H"), T - timedelta(days=273), expected_calving=T + timedelta(days=10))
        pm = animal("PM")
        animal("CALF-PM", sex="Male", dam=pm)
        serve(pm, T - timedelta(days=243), expected_calving=T + timedelta(days=40))   # beyond 30 days: not listed
        serve(animal("DRY-1"), T - timedelta(days=500), actual_calving=T - timedelta(days=220))
        milk = animal("MILK-1")
        serve(milk, T - timedelta(days=400), actual_calving=T - timedelta(days=100))
        for cid in (pm, milk):
            a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 5)", (cid, T))
        a.ex("INSERT INTO health_records (cattle_id, date, kind, diagnosis) VALUES (%s, %s, 'Illness', 'Fever')",
             (milk, T - timedelta(days=2)))
        a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine) VALUES (%s, %s, 'FMD')",
             (ids["PREG-H"], T - timedelta(days=1)))
        for title, due in (("Deworm calves", T - timedelta(days=1)), ("Fix the fence", T + timedelta(days=20))):
            a.ex("INSERT INTO tasks (title, kind, due_date, assigned_to, status) VALUES (%s, 'other', %s, %s, 'Assigned')",
                 (title, due, ids["staff"]))
        ids["delivery"] = a.ex("INSERT INTO orders (user_id, status, total, expected_delivery)"
                               " VALUES (%s, 'Confirmed', 120, %s)", (ids["cust"], T))
        a.ex("INSERT INTO orders (user_id, status, total) VALUES (%s, 'Pending', 80)", (ids["cust"],))
    return ids


def test_admin_and_staff_see_the_dashboard_customers_do_not(fresh_db, farm):
    for who in ("admin", "staff"):
        assert "Farm dashboard" in page(login(fresh_db, who, who + "123"))
    cust = login(fresh_db, "cust", "cust123")
    assert cust.get("/dashboard").status_code == 403
    assert cust.get("/").headers["Location"].endswith("/shop")


def test_tiles_show_counts_and_open_their_lists(fresh_db, farm):
    T = fresh_db.farm_today()
    html = page(login(fresh_db, "staff", "staff123"))
    assert tiles(html) == {
        "Active cattle": ("/cattle", "5"),
        "Pregnant": ("/cattle?stage=pregnant", "2"),
        "Milking": ("/cattle?stage=milking", "2"),
        "Dry": ("/cattle?stage=dry", "1"),
        "Milk today": (f"/records/milk?from={T}&to={T}", "10 L"),
        "My tasks": ("/tasks", "2"),  # staff: their own tasks still to do
        "Milk for tomorrow": ("/farm/milk", "0 L"),  # milk subscriptions: tests/test_milk.py
        "Pending orders": ("/admin/orders?status=Pending", "1"),
    }
    with fresh_db.app.test_request_context():
        counts = fresh_db._stage_counts("")
    assert (counts["pregnant"], counts["milking"], counts["dry"]) == (2, 2, 1)  # the same counts as the quick filters
    assert "1 overdue" in html and "Deliveries due: 1" in html


def test_tiles_then_two_rows_of_cards(fresh_db, farm):
    html = page(login(fresh_db, "admin", "admin123"))
    # first row: the milk chart and the tasks; second row: breeding reminders, coming up and recent events;
    # then the Nakshatra cattle wheel
    order = ['class="tiles counts"', 'class="grid dash pair top"', 'id="milk-title"', 'id="tasks-title"',
             'class="grid dash trio"', 'id="breeding-title"', 'id="upcoming-title"', 'id="recent-title"',
             'class="card nak-card"']
    positions = [html.index(x) for x in order]
    assert positions == sorted(positions)
    assert html.count('<section class="card') == 6
    for gone in ("shop-title", "health-title", "Sales this month"):  # on their own pages now
        assert gone not in html
    assert 'class="dash-today" href="/calendar"' in html  # the panchang, one line by the title


def test_coming_up_lists_calvings_in_30_days(fresh_db, farm):
    html = page(login(fresh_db, "staff", "staff123"))
    coming = re.search(r'id="upcoming-title".*?</section>', html, re.S).group(0)
    assert "PREG-H" in coming and "Calving" in coming and "PM<" not in coming  # PM calves in 40 days


def test_recent_events_of_every_kind_newest_first(fresh_db, farm):
    html = page(login(fresh_db, "staff", "staff123"))
    recent = re.search(r'id="recent-title".*?</section>', html, re.S).group(0)
    events = [re.sub(r"\s+", " ", e).strip() for e in re.findall(r"<td class=\"what\">(?:🩺|💉|🐂|🐄)(.*?)</td>", recent, re.S)]
    assert events[:3] == ["Vaccinated: FMD", "Illness: Fever", "Calved"]  # yesterday, 2 days ago, 100 days ago
    assert "Artificial insemination" in recent  # the services too
    tags = re.findall(r'<a href="/cattle/\d+">([^<]+)</a>', recent)
    assert tags[:3] == ["PREG-H", "MILK-1", "MILK-1"]


def test_marathi_tiles(fresh_db, farm):
    b = login(fresh_db, "admin", "admin123")
    b.get("/lang/mr")
    html = page(b)
    assert {"गाभण", "दुभती", "आटलेली", "तपासणीच्या प्रतीक्षेत", "आजचे दूध", "प्रलंबित ऑर्डर"} <= set(tiles(html))
    assert "लवकरच येणारे" in html


def test_the_dashboard_sends_its_own_reads_together(fresh_db, farm, monkeypatch):
    """The page's own reads go in one round trip (q_many), so it holds its connection for less time; the tiles and
    cards above stay the same (the other tests here). 7f5898d: 24 statements, one after another."""
    monkeypatch.setattr(fresh_db, "QUERY_STATS", True)
    sent = []
    many = fresh_db.q_many
    monkeypatch.setattr(fresh_db, "q_many", lambda *qs: sent.append(len(qs)) or many(*qs))
    for who in ("admin", "staff"):
        sent.clear()
        r = login(fresh_db, who, who + "123").get("/dashboard")
        n = int(re.search(r'"(\d+) queries"', r.headers["Server-Timing"])[1])
        assert n <= 20, (who, n)
        assert sent and max(sent) >= 10, sent
