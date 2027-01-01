"""Step 4E: the farm goes on filling the app's own exports and imports them again and again. The exports have empty
rows and formulas to fill; the import ignores empty rows, empty forms and formulas (with or without a stored value);
a milk file per year works; a file too large for Vercel is refused with a clear message. Made-up animals only."""
import io
import re
import zipfile
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook

from conftest import farm_today, login
from i18n import MR
from services import client_io
from test_import_again import confirm, diff_rows, ex, q, snapshot, summary, text

D = datetime
NAMES = {41: "Asha", 42: "Bela", 43: "Chanda", 44: "Damini", 45: "Ganga", 46: "Hira", 47: "Indu", 48: "Jui"}


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    today = farm_today()
    with a.app.app_context():
        for n, name in NAMES.items():
            ids[n] = a.ex("INSERT INTO cattle (tag_no, name, sex, species, dob, status) VALUES (%s, %s, 'Female', 'Cow',"
                          " '2019-01-01', 'Active')", (f"Cw {n}", name))
        for k in range(6, 11):  # Cw 41 gives milk; Cw 42 has calved and gives none yet
            for session, litres in (("Morning", 8), ("Evening", 7)):
                a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, %s, %s)",
                     (ids[41], today - timedelta(days=k), session, litres))
        a.ex("INSERT INTO calvings (cattle_id, date, kind) VALUES (%s, '2026-06-01', 'Delivery')", (ids[42],))
        a.ex("INSERT INTO heats (cattle_id, date) VALUES (%s, '2026-05-01')", (ids[43],))
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy, expected_calving) VALUES"
             " (%s, '2026-05-22', 'Artificial insemination', 'AI-N', 'Pending', '2027-03-01')", (ids[43],))
        a.ex("INSERT INTO health_records (cattle_id, date, kind, treatment) VALUES (%s, '2025-03-01', 'Treatment',"
             " 'Tonic')", (ids[46],))
    return ids


def book(data):
    return load_workbook(io.BytesIO(data))


def saved(wb):
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def with_stored_values(data, value=b"45000"):
    """The workbook as Excel saves it: every formula cell with a stored value (here a number, a date of 2023 where
    the cell shows dates)."""
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            body = src.read(item.filename)
            if item.filename.startswith("xl/worksheets/"):
                body = re.sub(rb"(<f>[^<]*</f>)(?:<v>[^<]*</v>|<v\s*/>)?", rb"\1<v>" + value + rb"</v>", body)
            dst.writestr(item, body)
    return out.getvalue()


def counts(page):
    return (re.search(r"(\d+) new records?", page).group(1), "Different from the app" in page,
            "not saved" in page)


def milk_export(b, start, end):
    r = b.get("/import/farm/milk.xlsx", query_string={"from": start.isoformat(), "to": end.isoformat()})
    assert r.status_code == 200, text(r)
    return r.get_data()


# ---------------------------------------------------------------- the milk file

def test_the_milk_export_imported_as_it_is_then_with_three_values_added(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    today = farm_today()
    data = milk_export(b, today - timedelta(days=10), today + timedelta(days=5))
    ws = book(data).active
    heads = [c.value for c in ws[1]]
    assert "Cw 41 (Asha)" in heads and "Cw 42 (Bela)" in heads  # Cw 42 has calved: in the file to fill
    assert "Cw 47 (Indu)" not in heads and ws.max_row == 2 + 16  # every day, also those to come
    for variant in (data, with_stored_values(data)):  # as written, and as Excel saves it
        nonce, page = summary(b, variant, "milk")
        assert counts(page) == ("0", False, False)
        b.post(f"/import/farm/{nonce}/cancel")
    wb = book(data)
    ws = wb.active
    col = {c.value: c.column for c in ws[1] if c.value}
    row = {ws.cell(row=r, column=2).value.date(): r for r in range(3, ws.max_row + 1)}
    ws.cell(row=row[today - timedelta(days=3)], column=col["Cw 42 (Bela)"], value=4)       # M
    ws.cell(row=row[today - timedelta(days=3)], column=col["Cw 42 (Bela)"] + 1, value=3.5)  # E
    ws.cell(row=row[today - timedelta(days=2)], column=col["Cw 41 (Asha)"], value=8.25)
    ws.cell(row=row[today + timedelta(days=2)], column=col["Cw 41 (Asha)"], value=9)        # a day to come: not read
    nonce, page = summary(b, saved(wb), "milk")
    assert counts(page) == ("3", False, False)
    confirm(b, nonce)
    assert q(a, "SELECT count(*) AS n FROM milk_records WHERE cattle_id=%s", (farm[42],), one=True)["n"] == 2


def test_the_milk_export_defaults_to_this_year_and_is_refused_when_too_large(farm, monkeypatch):
    b = login(farm["a"], "admin", "admin123")
    year = farm_today().year
    page = text(b.get("/import"))
    assert f'value="{year}-01-01"' in page and f'value="{year}-12-31"' in page
    ws = book(b.get("/import/farm/milk.xlsx").get_data()).active
    assert ws.cell(row=3, column=2).value.date() == date(year, 1, 1)
    assert ws.cell(row=ws.max_row, column=2).value.date() == date(year, 12, 31)
    mt = [c.value for c in ws[3]][-3]
    assert mt.startswith("=IF(COUNT($C3:INDEX($3:$3,COLUMN()-1))")  # up to the column before MT: a new cow counts
    monkeypatch.setattr(client_io, "EXPORT_MAX_BYTES", 100)
    r = b.get("/import/farm/milk.xlsx")
    assert r.status_code == 200 and "Choose a shorter period." in text(r) and "larger than 4.4 MB" in text(r)
    r = b.get("/import/farm/heats.xlsx", follow_redirects=True)
    assert "The heat and calving file would be larger than 4.4 MB, which can't be downloaded." in text(r)
    r = b.get("/import/farm/cows.xlsx", follow_redirects=True)
    assert "The Cow Details file would be larger than 4.4 MB, which can't be downloaded." in text(r)


def test_a_new_cows_columns_added_in_the_exported_milk_file(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    today = farm_today()
    wb = book(milk_export(b, today - timedelta(days=5), today))
    ws = wb.active
    mt = next(c.column for c in ws[1] if c.value == "MT")
    ws.insert_cols(mt, 3)  # her M / E / T beside the other animals, before the day's totals
    ws.cell(row=1, column=mt, value="Cw 47 (Indu)")
    for k, letter in enumerate("MET"):
        ws.cell(row=2, column=mt + k, value=letter)
    for r in (5, 6, 7):
        ws.cell(row=r, column=mt, value=6)
        ws.cell(row=r, column=mt + 1, value=5)
    nonce, page = summary(b, saved(wb), "milk")
    assert counts(page) == ("6", False, False) and "name left out" not in page
    confirm(b, nonce)
    assert [(r["session"], r["litres"]) for r in q(a, "SELECT session, litres FROM milk_records WHERE cattle_id=%s"
                                                      " ORDER BY date, session", (farm[47],))] == \
        [("Evening", 5), ("Morning", 6)] * 3


def milk_sheet(ws, days, blocks, empty_rows=0):
    """A sheet in the farm's milk layout: blocks [(name, [(m, e), ...])], one pair a day; then rows with nothing but
    the T formulas, as the farm keeps them filled in ahead."""
    ws.append([None, "Date"] + [x for name, _ in blocks for x in (name, None, None)] + ["MT", "ET", "T Collection"])
    ws.append([None, None] + ["M", "E", "T"] * len(blocks))
    for i, d in enumerate(days):
        ws.append([None, d] + [x for _, vals in blocks for x in (*vals[i], None)])
    for r in range(len(days) + 3, len(days) + 3 + empty_rows):
        ws.append([None, None] + [x for k in range(len(blocks)) for x in (None, None, f"=C{r}+D{r}")])


def test_a_new_years_sheet_with_three_days_and_two_sheets_in_one_file():
    today = farm_today()
    wb = Workbook()
    ws = wb.active
    ws.title = "This year"
    days = [D.combine(today - timedelta(days=k), D.min.time()) for k in (2, 1, 0)]
    milk_sheet(ws, days, [("Cw 41 (Asha)", [(8, 7)] * 3)], empty_rows=40)  # was refused: 3 dates in 43 rows
    milk = client_io.read_milk(saved(wb), today)
    assert len(milk.records) == 6 and milk.problems == []
    last = wb.create_sheet("Last year", 0)
    milk_sheet(last, [D.combine(today - timedelta(days=k), D.min.time()) for k in (20, 19)],
               [("Cw 41 (Asha)", [(8, 8)] * 2), ("Cw 44 (Damini)", [(5, 5)] * 2)])
    milk = client_io.read_milk(saved(wb), today)  # both sheets are read, in their order
    assert [(b.label, b.sheet_no, len(b.records)) for b in milk.blocks] == [
        ("Cw 41 (Asha)", 0, 4), ("Cw 44 (Damini)", 0, 4), ("Cw 41 (Asha)", 1, 6)]


def test_two_milk_sheets_import_as_one_file(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    today = farm_today()
    wb = Workbook()
    milk_sheet(wb.active, [D.combine(today - timedelta(days=k), D.min.time()) for k in (40, 39)],
               [("Cw 45 (Ganga)", [(4, 4)] * 2)])
    milk_sheet(wb.create_sheet("2027"), [D.combine(today - timedelta(days=k), D.min.time()) for k in (1, 0)],
               [("Cw 45 (Ganga)", [(5, 5)] * 2)], empty_rows=30)
    nonce, page = summary(b, saved(wb), "milk")
    assert counts(page) == ("8", False, False) and "name left out" not in page
    confirm(b, nonce)
    assert q(a, "SELECT count(*) AS n FROM milk_records WHERE cattle_id=%s", (farm[45],), one=True)["n"] == 8


def test_milk_not_in_the_file_is_looked_for_only_on_the_files_days(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    today = farm_today()
    with a.app.app_context():
        for k in (400, 399, 5, 4, 3):  # a year earlier too
            for session in ("Morning", "Evening"):
                a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, %s, 6)",
                     (farm[48], today - timedelta(days=k), session))
    wb = Workbook()
    milk_sheet(wb.active, [D.combine(today - timedelta(days=k), D.min.time()) for k in (5, 4, 3)],
               [("Cw 48 (Jui)", [(6, 6), (None, 6), (6, 6)])])
    nonce, _ = summary(b, saved(wb), "milk")
    done = confirm(b, nonce)
    part = done.split('id="not-in-file"')[1].split("</details>")[0]
    assert "In the app, not in this file (1)" in part
    assert (today - timedelta(days=4)).strftime("%d %b %Y") in part
    assert all((today - timedelta(days=k)).strftime("%d %b %Y") not in part for k in (400, 399))


# ---------------------------------------------------------------- the heat file

def test_the_heat_export_imported_as_it_is_then_with_three_rows_added(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    r = b.get("/import/farm/heats.xlsx")
    assert r.status_code == 200
    data = r.get_data()
    wb = book(data)
    obs = wb[client_io.OBSERVATION]
    assert obs.max_row >= 1 + 1 + client_io.EMPTY_ROWS  # rows ready to fill, with their formulas
    assert obs.cell(row=obs.max_row, column=5).value == f'=IF(D{obs.max_row}="","",D{obs.max_row}+21)'
    assert wb["After Delivery waiting Heat"].max_row >= 2 + client_io.EMPTY_ROWS
    before = snapshot(a)
    for variant in (data, with_stored_values(data)):
        nonce, page = summary(b, variant, "heats")
        assert counts(page) == ("0", False, False) and "get their result" not in page
        confirm(b, nonce)
    assert snapshot(a) == before  # nothing new, nothing changed
    wb = book(data)
    wb["Astrogen Cycle"].append(["Cw 44 (Damini)", D(2026, 9, 1)])
    wb["Semens"].append(["Cw 44 (Damini)", D(2026, 9, 22), "AI-N"])
    dd = wb["Delivery Details"]
    free = next(r for r in range(3, dd.max_row + 1) if dd.cell(row=r, column=3).value is None)
    for col, v in zip(range(1, 5), (free - 2, D(2026, 10, 1), "Cw 45 (Ganga)", "Female")):
        dd.cell(row=free, column=col, value=v)
    nonce, page = summary(b, saved(wb), "heats")
    assert counts(page) == ("3", False, False)
    confirm(b, nonce)
    assert [h["date"] for h in q(a, "SELECT date FROM heats WHERE cattle_id=%s", (farm[44],))] == [date(2026, 9, 1)]
    assert [c["calf_sex"] for c in q(a, "SELECT calf_sex FROM calvings WHERE cattle_id=%s", (farm[45],))] == ["Female"]


# ---------------------------------------------------------------- Cow Details

def test_the_cow_details_export_and_two_new_animal_forms(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    data = b.get("/import/farm/cows.xlsx").get_data()
    wb = book(data)
    assert wb.sheetnames[-1] == "New animal"
    assert [r[0].value for r in wb["New animal"].iter_rows()] == list(client_io.FORM_LABELS)
    for variant in (data, with_stored_values(data)):
        nonce, page = summary(b, variant, "cows")
        assert counts(page) == ("0", False, False) and "0 new animals" in page
        b.post(f"/import/farm/{nonce}/cancel")

    # two new cows: the form filled in, and a copy of it
    wb = book(data)
    form = wb["New animal"]
    copy = wb.copy_worksheet(form)
    copy.title = "New animal (2)"
    medicine = client_io.FORM_LABELS.index("MEDICINE") + 1
    form.cell(row=1, column=2, value="Cw 200 Radha")
    form.insert_rows(medicine + 1, 2)
    for k, (day, what) in enumerate(((D(2026, 7, 1), "Calcium"), (D(2026, 7, 5), "Tonic"), (D(2026, 8, 1), "Mahavit"))):
        form.cell(row=medicine + k, column=2, value=day)
        form.cell(row=medicine + k, column=5, value=what)
    copy.cell(row=1, column=2, value="Lalita")
    copy.cell(row=medicine, column=2, value=D(2026, 9, 1))
    copy.cell(row=medicine, column=5, value="Digestol")
    two = saved(wb)
    nonce, page = summary(b, two, "cows")
    assert "2 new animals" in page and "4 new records" in page and "name left out" not in page
    confirm(b, nonce)
    rows = {r["tag_no"]: r for r in q(a, "SELECT id, tag_no, name FROM cattle WHERE tag_no IN ('Cw 200', 'Lalita')")}
    assert (rows["Cw 200"]["name"], rows["Lalita"]["name"]) == ("Radha", "Lalita")
    assert q(a, "SELECT count(*) AS n FROM health_records WHERE cattle_id=%s", (rows["Cw 200"]["id"],), one=True)["n"] == 3
    before = snapshot(a)
    nonce, page = summary(b, two, "cows")  # the same file again
    assert "0 new animals" in page and "0 new records" in page and not diff_rows(page)
    confirm(b, nonce)
    assert snapshot(a) == before


def test_a_filled_form_without_a_name_is_not_saved(farm):
    b = login(farm["a"], "admin", "admin123")
    wb = book(b.get("/import/farm/cows.xlsx").get_data())
    form = wb["New animal"]
    medicine = client_io.FORM_LABELS.index("MEDICINE") + 1
    form.cell(row=medicine, column=2, value=D(2026, 7, 1))
    form.cell(row=medicine, column=5, value="Calcium")
    nonce, page = summary(b, saved(wb), "cows")
    assert "0 new animals" in page and "1 row not saved" in page
    done = confirm(b, nonce)
    assert "Sheet New animal: fill in NAME, or the animal is not saved." in done


# ---------------------------------------------------------------- the page

def test_a_file_too_large_is_refused_and_the_guide(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    page = text(b.get("/import"))
    assert 'data-max-bytes="4400000"' in page and 'data-too-big="This file is larger than 4.4 MB.' in page
    assert "Excel file (.xlsx, up to 4.4 MB)" in page
    guide = page.split('<details class="card" id="guide">')[1].split("</details>")[0]  # closed
    assert "How to keep the files" in guide and guide.count("<li>") == 4 and 'copy the "New animal" sheet' in guide
    before = q(a, "SELECT count(*) AS n FROM import_files", one=True)["n"]
    r = b.post("/import/farm", {"format": "milk", "client_file": (io.BytesIO(b"x" * 4_400_001), "milk.xlsx")},
               content_type="multipart/form-data")
    assert ("This file is larger than 4.4 MB. Start a new milk file: download this year's milk file below and go on "
            "in that one. Nothing was saved.") in text(r)
    assert q(a, "SELECT count(*) AS n FROM import_files", one=True)["n"] == before
    b.get("/lang/mr")
    page = text(b.get("/import"))
    assert MR["How to keep the files"] in page and "How to keep the files" not in page
    b.get("/lang/en")
