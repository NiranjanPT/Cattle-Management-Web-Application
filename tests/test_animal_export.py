"""The animal export with filters (CUSTOM_EXPORT_PLAN.md): the address read into filters (services/animal_export.py),
the one query for the page and the file, the page and its Excel file. Made-up animals only; each group of tests has
its own tag prefix and finds its animals with the search box."""
import html
import io
import re
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

from conftest import farm_today, login
from i18n import MR
from services import animal_export as ax
from services import client_io


def years_before(d, n):
    """d minus n years, 29 Feb on 28 Feb (as Postgres does it)."""
    try:
        return d.replace(year=d.year - n)
    except ValueError:
        return d.replace(year=d.year - n, day=28)


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    t = farm_today()
    ids = {"a": a}
    with a.app.app_context():
        for u, role in (("staff", "staff"), ("cust", "customer")):
            a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s, %s, %s, %s)",
                 (u, generate_password_hash("pass1234"), u.title(), role))

        def cow(tag, **kw):
            vals = {"name": tag.title(), "sex": "Female", "species": "Cow", "status": "Active", **kw}
            cols = ["tag_no", *vals]
            ids[tag] = a.ex(f"INSERT INTO cattle ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                            [tag, *vals.values()])
            return ids[tag]
        # age: "2 to 3 years" on its border days, a sold cow's age at the day it left, one without that day
        cow("AGE-3", dob=years_before(t, 3))
        cow("AGE-3X", dob=years_before(t, 3) - timedelta(days=1))
        cow("AGE-2", dob=years_before(t, 2))
        cow("AGE-2X", dob=years_before(t, 2) + timedelta(days=1))
        cow("AGE-SOLD", dob=years_before(t, 9), status="Sold", left_on=years_before(t, 6))
        cow("AGE-GONE", dob=years_before(t, 9), status="Dead")
        cow("AGE-NONE")
        # nakshatra and breed, some not known
        cow("NAK-1", nakshatra="rohini", breed="Gir", dob=date(2020, 5, 1))
        cow("NAK-2", nakshatra="hasta", breed="Sahiwal", dob=date(2021, 5, 1))
        cow("NAK-3", nakshatra="revati", breed="Other", notes="Client's file: TYPE Rathi cross")
        cow("NAK-4")
        # services: only the mix of two would fit; only the latest; semen words
        s1 = cow("SVC-MIX")
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
             " (%s, '2026-03-01', 'Artificial insemination', 'AI-Baif Wing', 'Pending'),"
             " (%s, '2026-06-01', 'Natural service', 'N-Bull', 'Pending')", (s1, s1))
        s2 = cow("SVC-LAST")
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
             " (%s, '2025-01-01', 'Artificial insemination', 'AI-Sahiwal', 'Pending'),"
             " (%s, '2026-02-01', 'Artificial insemination', 'AI-Sahiwal', 'Not pregnant')", (s2, s2))
        s3 = cow("SVC-PCT")
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
             " (%s, '2026-04-01', 'Artificial insemination', %s, 'Pending')", (s3, "50% Gir_A"))
        s4 = cow("SVC-50")
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
             " (%s, '2026-04-01', 'Artificial insemination', %s, 'Pending')", (s4, "501 GirXA"))
        # calvings: an abortion is no calving; a calved service
        c1 = cow("CALV-ABORT")
        a.ex("INSERT INTO calvings (cattle_id, date, kind) VALUES (%s, '2026-05-01', 'Abortion')", (c1,))
        c2 = cow("CALV-YES")
        b = a.ex("INSERT INTO breedings (cattle_id, date, method, pregnancy, actual_calving) VALUES"
                 " (%s, '2025-08-01', 'Artificial insemination', 'Confirmed', '2026-05-10')", (c2,))
        a.ex("INSERT INTO calvings (cattle_id, date, kind, calf_sex, breeding_id) VALUES"
             " (%s, '2026-05-10', 'Delivery', 'Female', %s)", (c2, b))
        # expected calving: confirmed services without a date (283 days a cow, 310 a buffalo) and with one
        for tag, species, days_ago, expected in (("EXP-COW", "Cow", 270, None), ("EXP-BUF", "Buffalo", 290, None),
                                                 ("EXP-LATE", "Cow", 100, t + timedelta(days=100))):
            cid = cow(tag, species=species)
            a.ex("INSERT INTO breedings (cattle_id, date, method, pregnancy, expected_calving) VALUES"
                 " (%s, %s, 'Artificial insemination', 'Confirmed', %s)", (cid, t - timedelta(days=days_ago), expected))
        # milk in a period; search with % and _; a name that looks like a formula
        m1 = cow("MILK-1")
        for k in (3, 4, 5):
            a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 8)",
                 (m1, t - timedelta(days=k)))
        cow("MILK-2")
        cow("Q-1", name="Lata_1")
        cow("Q-2", name="Lata21")
        cow("Q-3", name="=SUM(1+1)")
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def admin(farm):
    return login(farm["a"], "admin", "admin123")


def count(page):
    m = re.search(r"(\d+) animals? match", page)
    return int(m.group(1)) if m else None


def tags(page):
    part = page.split('id="found"')[1].split("</table>")[0] if "<table" in page.split('id="found"')[1] else ""
    return sorted(re.findall(r"<b>([\w=+()%-]+)</b></a>", part))


def page(b, **args):
    r = b.get("/cattle/export", query_string=MultiDict(args.pop("_multi", [])) if "_multi" in args else args)
    assert r.status_code == 200, r.status_code
    return text(r)


def sheet(b, args, name=None):
    r = b.get("/cattle/export/filtered.xlsx", query_string=args)
    assert r.status_code == 200 and r.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", text(r)
    wb = load_workbook(io.BytesIO(r.get_data()))
    ws = wb[name] if name else wb.worksheets[0]
    return [[c.value for c in row] for row in ws.iter_rows()], wb


# ---------------------------------------------------------------- the address, read (no database)

def test_parse_each_field_bad_values_and_unknown_values_dropped():
    t = date(2027, 1, 1)
    f, errors = ax.parse(MultiDict([("dob_from", "2020-01-01"), ("dob_to", "2021-01-01"), ("age_from", "2"),
                                    ("age_unit", "months"), ("nak", "rohini"), ("nak", "nonsense"), ("breed", "Gir"),
                                    ("breed", "Zebu"), ("result", "Calved"), ("result", "Maybe"), ("method", "x"),
                                    ("status", "Lost"), ("stage", "heifer"), ("col", "tag"), ("col", "purchase_price"),
                                    ("svc_latest", "1"), ("semen", "  baif   wing ")]), t, ["Gir", "Sahiwal"])
    assert errors == {}
    assert (f.dob_from, f.dob_to, f.months, f.naks, f.breeds, f.results) == (
        date(2020, 1, 1), date(2021, 1, 1), (2, None), ["rohini"], ["Gir"], ["Calved"])
    assert (f.method, f.status, f.stage, f.cols, f.svc_latest, f.words) == (None, "Active", "heifer", ["tag"], True,
                                                                           ["baif", "wing"])
    f, errors = ax.parse(MultiDict([("dob_from", "2021-05-01"), ("dob_to", "2021-01-01"), ("age_from", "abc"),
                                    ("svc_to", "31-12-2026"), ("exp_from", "2027-02-01"), ("exp_to", "2027-01-01")]),
                         t, [])
    assert {k: m.text for k, m in errors.items()} == {
        "dob_to": "The end date can't be before the start date.", "age_from": "Type a whole number.",
        "svc_to": "Choose a date.", "exp_to": "The end date can't be before the start date."}
    _, errors = ax.parse(MultiDict([("age_from", "6"), ("age_to", "3")]), t, [])
    assert errors["age_to"].text == "The upper age can't be below the lower age."
    f, _ = ax.parse(MultiDict([("milk_from", "2026-01-01"), ("col", "litres"), ("col", "tag")]), t, [], milk_allowed=False)
    assert (f.milk_from, f.uses_milk, f.cols) == (None, False, ["tag"])  # staff: milk dropped without a message
    assert set(ax.STAGE_SQL) == set(__import__("services.breeding", fromlist=["STAGES"]).STAGES)


def test_the_columns_a_filter_ticks_and_the_age_in_months():
    f, _ = ax.parse(MultiDict([("svc_from", "2026-01-01"), ("calv_from", "2026-01-01")]), date(2027, 1, 1), [])
    assert f.cols == [k for k in ax.KEYS if k in set(ax.DEFAULT) | set(ax.SERVICE_COLS) | {"last_calving"}]
    assert ax.age_months(date(2024, 2, 29), date(2025, 2, 28)) == 11  # 29 Feb is reached on 1 Mar
    assert ax.age_months(date(2024, 2, 29), date(2025, 3, 1)) == 12
    assert ax.like("50%_a\\") == "%50\\%\\_a\\\\%"


def test_29_february_in_the_query(farm):
    a = farm["a"]
    with a.app.app_context():
        cid = a.ex("INSERT INTO cattle (tag_no, sex, dob) VALUES ('LEAP-1', 'Female', '2024-02-29')")
        f, _ = ax.parse(MultiDict([("age_from", "1"), ("q", "LEAP-")]), date(2025, 2, 28), [])
        for day, found in ((date(2025, 2, 28), []), (date(2025, 3, 1), [cid])):
            sql, args = ax.query(a._CATTLE_SQL, [day, day], f, day)
            assert [r["id"] for r in a.q(sql, args)] == found
        a.ex("DELETE FROM cattle WHERE id=%s", (cid,))


# ---------------------------------------------------------------- each filter, through the page

def test_age_on_its_border_days_and_a_sold_animals_age(farm):
    b = admin(farm)
    p = page(b, q="AGE-", age_from="2", age_to="3")
    assert tags(p) == ["AGE-2", "AGE-3"] and count(p) == 2
    assert "3 to 6 years: from the 3rd birthday up to the 6th birthday" in p
    # sold: its age on the day it left (3 years then), never today's; dead without that day: no age
    assert tags(page(b, q="AGE-", status="", age_from="3", age_to="3")) == ["AGE-3", "AGE-SOLD"]
    assert "AGE-GONE" not in tags(page(b, q="AGE-", status="", age_from="0", age_to="50"))
    p = page(b, q="AGE-", age_from="2", age_to="3")  # the note on unknown birth dates and its link
    assert "1 animal has no birth date and is not in this list." in p
    link = re.search(r'no birth date and is not in this list\. <a href="([^"]+)"', p).group(1)
    assert "dob_unknown=1" in link and tags(text(b.get(html.unescape(link)))) == ["AGE-2", "AGE-3", "AGE-NONE"]
    assert tags(page(b, q="AGE-", dob_unknown="1")) == ["AGE-NONE"]  # "Not known" alone


def test_birth_date_nakshatra_and_breed_with_not_known(farm):
    b = admin(farm)
    assert tags(page(b, q="NAK-", dob_from="2020-05-01", dob_to="2021-04-30")) == ["NAK-1"]
    assert tags(page(b, q="NAK-", dob_from="2020-05-01", dob_to="2021-05-01")) == ["NAK-1", "NAK-2"]
    p = page(b, _multi=[("q", "NAK-"), ("nak", "rohini"), ("nak", "revati")])
    assert tags(p) == ["NAK-1", "NAK-3"] and "1 animal has no nakshatra and is not in this list." in p
    assert tags(page(b, _multi=[("q", "NAK-"), ("nak", "hasta"), ("nak_unknown", "1")])) == ["NAK-2", "NAK-4"]
    assert tags(page(b, q="NAK-", nak_unknown="1")) == ["NAK-4"]
    p = page(b, _multi=[("q", "NAK-"), ("breed", "Gir"), ("breed", "Other")])
    assert tags(p) == ["NAK-1", "NAK-3"] and "1 animal has no breed and is not in this list." in p
    assert tags(page(b, q="NAK-", breed_unknown="1")) == ["NAK-4"]
    rows, _ = sheet(b, {"q": "NAK-3", "col": ["tag", "breed", "nak_basis"]})
    assert rows[1] == ["NAK-3", "Other (Rathi cross)", "Typed"]  # the client's own words for Other


def test_one_service_must_fit_every_service_condition(farm):
    b = admin(farm)
    # 1 Mar has the semen, 1 Jun the date: only the mix would fit, so she is not listed
    assert tags(page(b, q="SVC-", svc_from="2026-05-01", semen="baif")) == []
    assert tags(page(b, q="SVC-", svc_from="2026-02-15", semen="WING baif")) == ["SVC-MIX"]  # any order and case
    assert tags(page(b, q="SVC-", method="Natural service")) == ["SVC-MIX"]
    assert "SVC-LAST" in tags(page(b, q="SVC-", result="Pending"))          # an old service is Pending
    assert "SVC-LAST" not in tags(page(b, q="SVC-", result="Pending", svc_latest="1"))  # the latest is not
    rows, wb = sheet(b, {"q": "SVC-MIX", "svc_from": "2026-01-01"})
    head = rows[0]
    assert head[head.index("Service date")] and rows[1][head.index("Service date")].date() == date(2026, 6, 1)  # the newest
    assert rows[1][head.index("Number of services that fit")] == 2
    services = [[c.value for c in r] for r in wb["Services"].iter_rows()]
    assert [r[0] for r in services[1:]] == ["SVC-MIX", "SVC-MIX"] and services[0][:3] == ["Tag", "Name", "Service date"]


def test_percent_and_underscore_are_plain_characters(farm):
    b = admin(farm)
    assert tags(page(b, q="_1")) == ["Q-1"]            # not Lata21
    assert tags(page(b, q="SVC-", semen="50%")) == ["SVC-PCT"]   # not 501
    assert tags(page(b, q="SVC-", semen="gir_a")) == ["SVC-PCT"]  # not GirXA


def test_calvings_an_abortion_is_no_calving_and_calved_as_a_result(farm):
    b = admin(farm)
    assert tags(page(b, q="CALV-", calv_from="2026-04-01", calv_to="2026-06-01")) == ["CALV-YES"]
    assert tags(page(b, q="CALV-", result="Calved")) == ["CALV-YES"]
    rows, _ = sheet(b, {"q": "CALV-", "col": ["tag", "last_calving", "calvings", "calf_sex"]})
    assert [r[0] for r in rows[1:]] == ["CALV-ABORT", "CALV-YES"]
    assert rows[0] == ["Tag", "Last calving", "Calf's sex", "Number of calvings"]  # always in the columns' order
    assert rows[1][1:] == [None, None, 0] and rows[2][1].date() == date(2026, 5, 10) and rows[2][2:] == ["Female", 1]


def test_calving_in_the_next_30_days_without_an_expected_date(farm):
    b = admin(farm)
    t = farm_today()
    ready = page(b)
    link = html.unescape(re.search(r'<a href="([^"]+)">Calving in the next 30 days</a>', ready).group(1))
    p = text(b.get(link))
    assert tags(p) == ["EXP-BUF", "EXP-COW"]  # 283 days for a cow, 310 for a buffalo; EXP-LATE is in 100 days
    rows, _ = sheet(b, {"exp_from": t.isoformat(), "exp_to": (t + timedelta(days=30)).isoformat(),
                        "col": ["tag", "expected"]})
    assert [(r[0], r[1].date()) for r in rows[1:]] == [("EXP-BUF", t + timedelta(days=20)),
                                                      ("EXP-COW", t + timedelta(days=13))]
    assert "Inseminated, result pending" in ready and "Heifers over 18 months" in ready


def test_milk_is_for_the_admin_only(farm):
    t = farm_today()
    milk = {"q": "MILK-", "milk_from": (t - timedelta(days=10)).isoformat(), "milk_to": t.isoformat()}
    b = admin(farm)
    p = page(b, **milk)
    assert tags(p) == ["MILK-1"] and "Milk in a period" in p and "Litres per day with milk" in p
    rows, _ = sheet(b, milk)
    head = rows[0]
    assert rows[1][head.index("Litres")] == 24 and rows[1][head.index("Days with milk")] == 3
    assert rows[1][head.index("Litres per day with milk")] == 8
    s = login(farm["a"], "staff", "pass1234")
    p = page(s, **milk)  # the milk period is dropped: both cows, no milk filter, no milk columns
    assert tags(p) == ["MILK-1", "MILK-2"] and "Milk in a period" not in p and "Litres" not in p
    rows, _ = sheet(s, {**milk, "col": ["tag", "litres", "milk_days"]})
    assert rows == [["Tag"], ["MILK-1"], ["MILK-2"]]


# ---------------------------------------------------------------- the file

def test_the_file_has_the_pages_animals_the_chosen_columns_and_its_sheets(farm):
    b = admin(farm)
    p = page(b, q="AGE-", status="")
    rows, wb = sheet(b, {"q": "AGE-", "status": ""})
    assert len(rows) - 1 == count(p) == 7 and [r[0] for r in rows[1:]] == sorted(r[0] for r in rows[1:])
    assert rows[0] == ["Tag", "Name", "Sex", "Breed", "Date of birth", "Age", "Age in months", "Nakshatra", "Status"]
    assert wb.sheetnames == ["Animals", "Filters"]  # no insemination filter: no Services sheet
    ws = wb["Animals"]
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    filters = [[c.value for c in r] for r in wb["Filters"].iter_rows()]
    assert ["Animals", 7] in filters and ["Search", "AGE-"] in filters and ["Status", "All"] in filters
    assert any("A report, not for importing" in str(r[1]) for r in filters)
    rows, _ = sheet(b, {"q": "AGE-3", "col": ["breed", "nonsense", "tag"]})  # an unknown column is ignored
    assert rows[0] == ["Tag", "Breed"]
    r = b.get("/cattle/export/filtered.xlsx", query_string={"q": "Q-3"})
    ws = load_workbook(io.BytesIO(r.get_data())).active
    assert ws["B2"].value == "=SUM(1+1)" and ws["B2"].data_type == "s"  # text, never run as a formula


def test_wrong_dates_give_a_message_and_no_list(farm):
    b = admin(farm)
    p = page(b, dob_from="2021-05-01", dob_to="2021-01-01", age_from="x")
    assert "The end date can't be before the start date." in p and "Type a whole number." in p
    assert count(p) is None and 'id="columns"' not in p
    r = b.get("/cattle/export/filtered.xlsx", query_string={"dob_from": "2021-05-01", "dob_to": "2021-01-01"})
    assert r.status_code == 302 and "/cattle/export?" in r.headers["Location"]


def test_a_file_over_the_limit_gives_the_message(farm, monkeypatch):
    b = admin(farm)
    monkeypatch.setattr(client_io, "EXPORT_MAX_BYTES", 100)
    r = b.get("/cattle/export/filtered.xlsx", query_string={"q": "AGE-"}, follow_redirects=True)
    assert "The file would be larger than 4.4 MB, which can't be downloaded. Choose fewer animals or columns." in text(r)


def test_marathi_who_may_use_it_and_the_register(farm):
    b = admin(farm)
    b.get("/lang/mr")
    p = page(b, q="NAK-1")
    assert MR["Export with filters"] in p and MR["More filters"] in p and "More filters" not in p
    rows, wb = sheet(b, {"q": "NAK-1"})
    assert rows[0][:3] == [MR["Tag"], MR["Name"], MR["Sex"]] and rows[1][2] == MR["Female"]
    assert wb.sheetnames == [MR["Animals"], MR["Filters"]]
    b.get("/lang/en")
    assert login(farm["a"], "staff", "pass1234").get("/cattle/export").status_code == 200
    c = login(farm["a"], "cust", "pass1234")
    assert c.get("/cattle/export").status_code == 403 and c.get("/cattle/export/filtered.xlsx").status_code == 403
    reg = text(b.get("/cattle"))
    assert 'href="/cattle/export"' in reg and "Export with filters" in reg and 'name="q"' in reg  # its filters stay
    assert "/cattle/export.xlsx" in reg
