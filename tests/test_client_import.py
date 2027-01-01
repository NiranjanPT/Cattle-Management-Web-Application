"""The farm's own milk file on the Import page (admin only): "Which animal is this?", the preview, confirm once, the
same file again, and the file written back. Small workbooks with made-up animals."""
import html
import io
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from openpyxl import Workbook
from werkzeug.security import generate_password_hash

from conftest import farm_today, login
from services import bulk_io, client_io


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        for u, role in [("staff", "staff"), ("boss2", "admin")]:
            ids[u] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
                          (u, generate_password_hash(u + "123"), u.title(), role))
        add = "INSERT INTO cattle (tag_no, name, sex) VALUES (%s, %s, %s)"
        ids["cw1"] = a.ex(add, ("Cw 1", "Bakula", "Female"))
        ids["five"] = a.ex(add, ("5", "Ketaki", "Female"))    # a tag that is only a number: not the farm's Cw 5
        ids["k7"] = a.ex(add, ("CwK 7", "Surabhi", "Female"))
        ids["bull"] = a.ex(add, ("Cw 8", "Nandi", "Male"))
    return ids


def day(n):
    """n days before today at the farm."""
    return farm_today() - timedelta(days=n)


def milk_file(blocks, first):
    """The farm's layout: blocks [(name, [(morning, evening), ...])], one pair a day from the day `first` days ago."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Each Cow Vertical"
    ws.append([None, "Date"] + [x for name, _ in blocks for x in (name, None, None)] + ["MT", "ET", "T Collection"])
    ws.append([None, None] + ["M", "E", "T"] * len(blocks))
    for i in range(max(len(v) for _, v in blocks)):
        row = [None, day(first - i)]
        for _, vals in blocks:
            row += [*(vals[i] if i < len(vals) else (None, None)), None]
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def upload(b, data, name="Milk Details.xlsx"):
    return b.post("/import/farm", {"format": "milk", "client_file": (io.BytesIO(data), name)},
                  content_type="multipart/form-data")


def text(r):
    return html.unescape(r.get_data(as_text=True))


def nonce_of(r):
    return re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)


def count(a, sql, args=()):
    with a.app.app_context():
        return a.q(sql, args, one=True)["n"]


def litres_of(a, cid):
    with a.app.app_context():
        return [(r["date"], r["session"][0], r["litres"]) for r in
                a.q("SELECT date, session, litres FROM milk_records WHERE cattle_id=%s ORDER BY date, session DESC", (cid,))]


def test_staff_are_refused(farm):
    b = login(farm["a"], "staff", "staff123")
    assert b.get("/import").status_code == 403
    assert upload(b, milk_file([("Cow 1", [(1, 1)])], 3)).status_code == 403
    assert b.get("/import/farm/milk.xlsx").status_code == 403
    assert b.get("/import/farm/anything").status_code == 403
    assert b.post("/import/farm/anything/confirm").status_code == 403


def test_milk_by_the_sure_rules_then_a_choice_adds_the_rest(farm):
    a = farm["a"]
    blocks = [("Cow 1", [(2.426, 2.25), (5, 0), ("1..45", 60)]),   # a mistyped number, and more than 50 L
              ("Cow 5", [(3, 3.5)]),                               # only the bare-number tag 5 exists: not sure
              ("K 7", [("closed", 4)]),                            # the K series: CwK 7
              ("Cow 8", [(4, 4)]),                                 # a male in the app: not saved
              ("Mogra", [(1, 1)])]                                  # a name nobody has: left out
    b = login(a, "admin", "admin123")
    assert 'id="farm-files"' in text(b.get("/import"))
    r = upload(b, milk_file(blocks, 12))
    assert r.status_code == 302
    nonce = nonce_of(r)
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import: Milk" in page and "Which animal is this?" not in page
    assert "4 new records" in page and "3 names left out" in page and "2 rows not saved" in page
    assert re.search(r'href="/import"[^>]*>\s*Import from a file', page)  # Back and the breadcrumbs lead there
    assert count(a, "SELECT count(*) AS n FROM milk_records") == 0  # nothing saved before Import

    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "4 records saved" in done
    left = done.split('id="left-out"')[1]
    assert "1..45 is not a number of litres." in left and "60 L is more than 50 L in one session" in left
    assert "Cw 8 is not a female, so its milk is not saved." in left
    assert re.findall(r"<legend><b>(.*?)</b></legend>", left) == ["Cow 5", "Cow 8", "Mogra"]
    assert litres_of(a, farm["cw1"]) == [(day(12), "M", Decimal("2.426")), (day(12), "E", Decimal("2.25")),
                                         (day(11), "M", Decimal("5"))]
    assert litres_of(a, farm["k7"]) == [(day(12), "E", Decimal(4))]
    assert litres_of(a, farm["bull"]) == [] and count(a, "SELECT count(*) AS n FROM import_files") == 0
    again = b.post(f"/import/farm/{nonce}/confirm", follow_redirects=True)  # Import pressed twice
    assert "This file has already been imported." in text(again)
    assert count(a, "SELECT count(*) AS n FROM milk_records") == 4

    i = re.findall(r"<legend><b>(.*?)</b></legend>", left).index("Cow 5")  # Cow 5 is the animal with tag 5
    assert b.post("/import/farm/names", {"count": "3", f"tag_{i}": "5", f"names_{i}": "Cow 5"}).status_code == 302
    with a.app.app_context():
        assert a.q("SELECT name_key, name, cattle_id FROM animal_names") == [
            {"name_key": "cow 5", "name": "Cow 5", "cattle_id": farm["five"]}]
    nonce = nonce_of(upload(b, milk_file(blocks, 12)))
    assert "2 new records" in text(b.get(f"/import/farm/{nonce}"))
    b.post(f"/import/farm/{nonce}/confirm")
    assert litres_of(a, farm["five"]) == [(day(12), "M", Decimal(3)), (day(12), "E", Decimal("3.5"))]

    listed = text(b.get("/records/milk"))  # the exact saved litres, to compare with the farm's Excel
    for shown in ("2.426", "2.25", "3.5"):
        assert re.search(rf">\s*{re.escape(shown)}\s*</td>", listed), shown
    assert re.search(r'data-label="Litres">\s*5\s*</td>', listed)


def test_the_same_file_again_adds_nothing_and_a_change_is_listed_not_saved(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    before = count(a, "SELECT count(*) AS n FROM milk_records")
    data = milk_file([("CW 01 (Bakula)", [(2, 3), (2.5, 3.5)]), ("Cwk 7", [(1, 1)])], 40)
    nonce = nonce_of(upload(b, data))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import" in page and "6 new records" in page  # both found by their numbers
    b.post(f"/import/farm/{nonce}/confirm")
    assert count(a, "SELECT count(*) AS n FROM milk_records") == before + 6

    nonce = nonce_of(upload(b, data))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "0 new records" in page and "6 already in the app, skipped" in page
    assert "Nothing was imported" not in text(b.post(f"/import/farm/{nonce}/confirm"))
    assert count(a, "SELECT count(*) AS n FROM milk_records") == before + 6

    changed = milk_file([("CW 01 (Bakula)", [(2, 3.1), (2.5, 3.5)]), ("Cwk 7", [(1, 1)])], 40)
    nonce = nonce_of(upload(b, changed))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "1 row not saved" in page and "5 already in the app, skipped" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert f"CW 01 (Bakula), {day(40).isoformat()}, Evening: 3.1 in the file, 3 in the app; the app keeps its value." \
        in done
    assert (day(40), "E", Decimal(3)) in litres_of(a, farm["cw1"])  # not overwritten
    assert count(a, "SELECT count(*) AS n FROM milk_records") == before + 6


def test_an_unusually_high_value_is_left_out_and_can_be_added_by_hand(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    data = milk_file([("Cow 1", [(2, None), (2, None), (9, None), (2, None), (2, None)])], 80)
    nonce = nonce_of(upload(b, data))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "4 new records" in page and "1 row not saved" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert f"Cow 1, {day(78).isoformat()}, Morning: 9 litres is unusually high, so it is not saved." in done
    assert 'href="/records/milk/new">Add milk by hand</a>' in done
    assert [x[2] for x in litres_of(a, farm["cw1"]) if x[0] >= day(80) and x[0] <= day(76)] == [2, 2, 2, 2]


def test_only_the_admin_who_sent_the_file_can_open_it_and_cancel_removes_it(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    nonce = nonce_of(upload(b, milk_file([("Cow 1", [(1, 1)])], 100)))
    other = login(a, "boss2", "boss2123")
    assert other.get(f"/import/farm/{nonce}").status_code == 404
    assert "This preview has expired" in text(other.post(f"/import/farm/{nonce}/confirm", follow_redirects=True))
    assert "The file was removed. Nothing was imported." in text(b.post(f"/import/farm/{nonce}/cancel",
                                                                        follow_redirects=True))
    assert count(a, "SELECT count(*) AS n FROM import_files") == 0
    assert b.get(f"/import/farm/{nonce}").status_code == 404


@pytest.mark.parametrize("name, data, problem", [
    ("milk.csv", b"Date,Cow 1\n", "Choose the farm's Excel file (.xlsx)."),
    ("milk.xlsx", b"not a workbook", "The file is not a valid Excel .xlsx file."),
])
def test_a_wrong_file_is_refused_on_the_import_page(farm, name, data, problem):
    b = login(farm["a"], "admin", "admin123")
    r = upload(b, data, name)
    assert r.status_code == 200 and problem in text(r)
    assert count(farm["a"], "SELECT count(*) AS n FROM import_files") == 0


def test_a_workbook_that_is_not_the_milk_file(farm):
    wb = Workbook()
    wb.active.append(["Tag number", "Date", "Litres"])
    out = io.BytesIO()
    wb.save(out)
    r = upload(login(farm["a"], "admin", "admin123"), out.getvalue())
    assert "This is not one of the farm's files" in text(r)


def test_the_milk_file_for_a_chosen_period(farm, monkeypatch):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    r = b.get(f"/import/farm/milk.xlsx?from={day(13)}&to={day(10)}")
    assert r.status_code == 200 and r.mimetype == bulk_io.XLSX
    milk = client_io.read_milk(r.get_data(), farm_today())
    assert [bl.label for bl in milk.blocks][:2] == ["5 (Ketaki)", "Cw 1 (Bakula)"]
    assert [(x.day, x.session[0], x.litres) for x in milk.blocks[1].records] == [
        (day(12), "M", Decimal("2.426")), (day(12), "E", Decimal("2.25")), (day(11), "M", Decimal(5))]
    bad = b.get(f"/import/farm/milk.xlsx?from={day(1)}&to={day(5)}")
    assert "The end date can't be before the start date." in text(bad)
    monkeypatch.setattr(client_io, "EXPORT_MAX_BYTES", 100)
    assert "Choose a shorter period." in text(b.get(f"/import/farm/milk.xlsx?from={day(13)}&to={day(10)}"))


def test_the_milk_form_and_the_list_import_keep_three_decimals(farm):
    a = farm["a"]
    b = login(a, "staff", "staff123")
    r = b.post("/records/milk/new", {"cattle_id": farm["k7"], "date": day(200).isoformat(), "session": "Morning",
                                     "litres": "2.426"})
    assert r.status_code == 302
    csv = f"Tag number,Date,Session,Litres\nCwK 7,{day(200)},Evening,1.235\n".encode()
    page = text(b.post("/import/lists", {"kind": "milk", "file": (io.BytesIO(csv), "m.csv")}, content_type="multipart/form-data"))
    payload = re.search(r'name="payload" value="([^"]+)"', page).group(1)
    b.post("/import/confirm", {"payload": payload})
    assert [x for x in litres_of(a, farm["k7"]) if x[0] == day(200)] == [
        (day(200), "M", Decimal("2.426")), (day(200), "E", Decimal("1.235"))]
