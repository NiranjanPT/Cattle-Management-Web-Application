"""Step 4A: the farm's heat, semen and calving file (services/client_io.read_heats, plan_heats; the import pages).
Small workbooks with made-up animals in the farm's layout."""
import html
import io
import re
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook
from werkzeug.security import generate_password_hash

from conftest import login
from services import client_io as ci

TODAY = date(2026, 12, 20)
D = datetime

HEADERS = {
    "Astrogen Cycle - Table 1": [["Cow No.", " "]],
    "Semens": [["Cow No.", "AI Date"]],
    "Under Obervationafter AI": [["Sr.No.", "Cow No.", "Which Semens Given", "AI-date", "1st Cycle"]],
    "Delivery Details": [["Delivery Details"], [None, "Date", "Cow No.", "Product", "Semens", "From", "Nakshyatra"]],
    "After Delivery waiting Heat": [["Sr.No.", "Cow No.", "Delivery Date", "1st Cycle", "2nd Cycle"]],
    "Problems": [["Sr.No.", "Cow No.", "Delivery Date", "Problem"]],
    "Calfs": [["Sr.No.", "Cow No.", "Mother No.", "D.O.B"]],
}
SHORT = {"cycle": "Astrogen Cycle - Table 1", "semens": "Semens", "obs": "Under Obervationafter AI",
         "dd": "Delivery Details", "after": "After Delivery waiting Heat", "problems": "Problems", "calfs": "Calfs"}


def heat_book(**sheets):
    """The farm's layout: Export Summary, then the seven sheets with their headings; rows by short name."""
    wb = Workbook()
    wb.active.title = "Export Summary"
    wb.active.append([None, "This document was exported from Numbers."])
    for short, title in SHORT.items():
        ws = wb.create_sheet(title)
        for r in HEADERS[title] + list(sheets.get(short, [])):
            ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def read(**sheets):
    return ci.read_file(heat_book(**sheets), TODAY, "heats.xlsx")


def one(h, label):
    return next(e for e in h.entries if e.label == label)


def texts(problems):
    return [(m.text, m.values.get("value")) for m in problems]


def plan_of(h, app=None, have=None, today=TODAY, **chosen_by_ask):
    """Every question answered New (one new animal per animal), unless chosen_by_ask says an app id."""
    ids, chosen = {}, {}
    for n, e in enumerate(h.entries):
        chosen[n] = chosen_by_ask.get(e.ask.replace(":", "_")) or ids.setdefault(e.ask, -(len(ids) + 1))
    info = {v: {"tag": f"T{-v}", "sex": "Female"} for v in ids.values()}
    base = {"heats": set(), "breedings": {}, "calvings": {}, "calves": {}, "illness": set()}
    return ci.plan_heats(h, chosen, app or {}, info, {**base, **(have or {})}, today), chosen, ids


def cid_of(ids, ask):
    return ids[ask]


# ---------------------------------------------------------------- reading

def test_the_three_kinds_of_file_are_told_apart():
    assert read(cycle=[[5, D(2026, 1, 5)]]).kind == "heats"
    assert ci.is_heat_file([("Semens", [[1]]), ("Calfs", [[1]]), ("Problems", [[1]])])
    assert not ci.is_heat_file([("Semens", [[1]]), ("Sheet1", [[1]])])


def test_every_date_text_in_the_cycle_sheet():
    h = read(cycle=[
        [5, "Delivery (16-Aug-21)", D(2021, 9, 25), "1 NOV. 2021", "16Aug.23", "25oct.23", "27-1-25 may be",
         "21-Sept-25", "5-Oct–25", "16 0ct 2025", "2 - Jan - 26", "20Feb26", "Missing Data Till 27Aug. 23",
         "Delivery (March-21)", "Sell"],
        [6, D(2026, 12, 1), D(2022, 12, 22), D(2026, 12, 10)],   # a wrong year between two December 2026 dates
        [7, D(2026, 12, 30)]])                                     # after today
    e = one(h, "5")
    assert [(d, note) for d, _, _, note in e.heats] == [
        (date(2021, 9, 25), None), (date(2021, 11, 1), None), (date(2023, 8, 16), None), (date(2023, 10, 25), None),
        (date(2025, 1, 27), "may be"), (date(2025, 9, 21), None), (date(2025, 10, 5), None), (date(2025, 10, 16), None),
        (date(2026, 1, 2), None), (date(2026, 2, 20), None)]
    assert [(c.day, c.kind) for c in e.calvings] == [(date(2021, 8, 16), "Delivery")]
    assert e.sold and e.sold[0][0] == "Sell" and e.ask == "main:5"
    assert [d for d, *_ in one(h, "6").heats] == [date(2026, 12, 1), date(2026, 12, 10)]
    found = texts(h.problems)
    assert ("Sheet {sheet}, cell {cell}: {value} is not a heat date; not saved.", "Missing Data Till 27Aug. 23") in found
    assert ("Sheet {sheet}, cell {cell}: {value} has no date that can be read; not saved.", "Delivery (March-21)") in found
    assert ("Sheet {sheet}, cell {cell}: {value} breaks the order of the row (a wrong year?); not saved.",
            "2022-12-22") in found
    assert ("Sheet {sheet}, cell {cell}: {value} is after today; not saved.", "2026-12-30 00:00:00") in found


def test_semens_a_repeated_block_and_the_method():
    h = read(semens=[
        [7, "Delivery (16-Aug-21)", None, D(2022, 1, 4), "AI-N", D(2022, 2, 5), "B-H", D(2022, 3, 1), "Natural Kartik",
         D(2022, 4, 2), "Kartik", D(2022, 5, 3), "AI Wonder", D(2022, 2, 5), "Bu-BH", D(2022, 3, 1), "Natural Kartik",
         "Abortion (3-Jun-22)", "Dead"],
        [8, D(2023, 1, 10), "AI-S", D(2023, 1, 11), "AI-S"]])     # days in a row inside one sheet are real
    e = one(h, "7")
    assert [(s.day, s.semen) for s in e.services] == [
        (date(2022, 1, 4), "AI-N"), (date(2022, 2, 5), "B-H / Bu-BH"), (date(2022, 3, 1), "Natural Kartik"),
        (date(2022, 4, 2), "Kartik"), (date(2022, 5, 3), "AI Wonder")]
    assert [h.method(s.semen) for s in e.services] == ["Artificial insemination", "Natural service", "Natural service",
                                                       "Natural service", "Artificial insemination"]
    assert [(c.day, c.kind) for c in e.calvings] == [(date(2021, 8, 16), "Delivery"), (date(2022, 6, 3), "Abortion")]
    assert e.dead and h.counts["semens_services"] == 9 and h.counts["semens_unique"] == 7
    assert [s.day for s in one(h, "8").services] == [date(2023, 1, 10), date(2023, 1, 11)]


def test_the_other_sheets():
    h = read(obs=[[1, 9, "AI-Ba", D(2024, 5, 7), D(2024, 5, 28)], [2, "Cw 10", "Bu-BH", "5-Oct–25"]],
             dd=[[1, D(2024, 3, 1), "Cw 9 (Gopi)", "Female", "Tufan", "Chitale", "Pushya Ahoratra"],
                 [2, D(2024, 4, 1), 10, "Male", None, None, "Chaitra"],
                 [3, D(2024, 5, 1), 11, None, None, None, "Ahoratra"],
                 [4, D(2024, 6, 1), 12, "Female", None, None, "U. Bhadrapada"]],
             after=[[1, 9, D(2024, 3, 1), D(2024, 3, 22), "***"], [2, 10, None, "SOLD"]],
             problems=[[1, 9, D(2024, 3, 1), "Not accepting semen"], [2, 10, None, "Weak"], [3, 11, None, None]],
             calfs=[[1, 49, "9 (2nd)", D(2024, 3, 1)]])
    assert [(s.day, s.semen) for s in one(h, "9").observed] == [(date(2024, 5, 7), "AI-Ba")]
    assert [s.day for s in one(h, "Cw 10").observed] == [date(2025, 10, 5)]
    gopi = one(h, "Cw 9 (Gopi)")
    assert gopi.ask == "main:9" and (gopi.calvings[0].sex, gopi.calvings[0].semen, gopi.calvings[0].source,
                                     gopi.calvings[0].nakshatra) == ("Female", "Tufan", "Chitale", "pushya")
    ten = one(h, "10")
    assert (ten.calvings[0].nakshatra, ten.calvings[0].nak_text) == (None, "Chaitra") and ten.sold
    assert (one(h, "11").calvings[0].nakshatra, one(h, "11").calvings[0].nak_text) == (None, None)  # Ahoratra: blank
    assert one(h, "12").calvings[0].nakshatra == "uttara_bhadrapada"
    nine = one(h, "9")
    assert [d for d, *_ in nine.heats] == [date(2024, 3, 22)] and [c.extra for c in nine.calvings] == [True, True]
    assert nine.illness == [(date(2024, 3, 1), "Not accepting semen", "Problems", "D2")]
    assert one(h, "49").mothers == [("9", date(2024, 3, 1), "Calfs", "C2")]
    assert [v for t, v in texts(h.problems) if "nakshatra" in t] == ["Chaitra"]


def test_one_question_per_animal_not_per_spelling():
    assert len({ci.ask_key(t) for t in ["Cw k 98", "Cwk 98", "CW K98 - Gauri", "Cw K98(274746) - Gauri", "K 98"]}) == 1
    assert ci.ask_key("98") == ci.ask_key("Cw 98 (Gauri)") == "main:98" != ci.ask_key("K 98")
    assert ci.ask_key("Cw K Surabhi") == ci.ask_key("Khillar Surabhi") == ci.ask_key("Surabhi") == "name:surabhi"


# ---------------------------------------------------------------- what would be saved

def test_each_result_of_a_service():
    h = read(semens=[
        [1, D(2024, 1, 10), "AI-N", "Delivery (20-Oct-24)"],          # 284 days: Confirmed
        [2, D(2024, 1, 10), "AI-N", D(2024, 2, 10), "AI-N"],          # a later service: Not pregnant, then Pending old
        [3, D(2026, 11, 1), "AI-N"],                                  # recent, nothing after: Pending
        [4, D(2025, 1, 10), "AI-N", "Abortion (10-May-25)"],          # an abortion: Not pregnant
    ], cycle=[[5, D(2025, 3, 1)]], obs=[[1, 5, "AI-R", D(2025, 2, 27)]])  # a heat 2 days later: Not pregnant
    p, _, ids = plan_of(h)
    res = {s.cid: [] for s in p.services}
    for s in p.services:
        res[s.cid].append((s.day, s.pregnancy, s.actual, s.note))
    assert res[ids["main:1"]] == [(date(2024, 1, 10), "Confirmed", date(2024, 10, 20), None)]
    assert res[ids["main:2"]] == [(date(2024, 1, 10), "Not pregnant", None, None),
                                  (date(2024, 2, 10), "Not pregnant", None, "Result not in the client's file")]
    assert res[ids["main:3"]] == [(date(2026, 11, 1), "Pending", None, None)]
    assert res[ids["main:4"]] == [(date(2025, 1, 10), "Not pregnant", None, None)]
    assert res[ids["main:5"]] == [(date(2025, 2, 27), "Not pregnant", None, None)]
    assert p.old_pending == [(ids["main:2"], date(2024, 2, 10))]
    confirmed = next(s for s in p.services if s.pregnancy == "Confirmed")
    calving = next(c for c in p.calvings if c.cid == ids["main:1"])
    assert calving.service == confirmed.key and confirmed.expected == date(2024, 1, 10) + timedelta(days=283)
    assert [c.kind for c in p.calvings if c.cid == ids["main:4"]] == ["Abortion"]


def test_one_service_in_two_sheets():
    h = read(semens=[[1, D(2024, 5, 7), "AI-Ba", D(2024, 7, 1), "AI-N"]],
             obs=[[1, 1, "AI-Ba", D(2024, 5, 7)], [2, 1, "AI-N", D(2024, 7, 2)], [3, 1, "AI-S", D(2024, 9, 1)]])
    p, _, ids = plan_of(h)
    assert [s.day for s in p.services] == [date(2024, 5, 7), date(2024, 7, 1), date(2024, 9, 1)]  # one day apart: one


def test_two_dates_for_one_calving_are_listed_and_none_saved():
    h = read(cycle=[[3, "Delivery (16-Apr-23)"]], dd=[[1, D(2023, 4, 27), 3, "Female"]],
             semens=[[3, D(2022, 7, 10), "AI-N"]])
    p, _, ids = plan_of(h)
    three = ids["main:3"]
    assert [c for c in p.calvings if c.cid == three] == []
    assert p.two_dates == [(three, [(date(2023, 4, 16), "Astrogen Cycle - Table 1 B2"),
                                    (date(2023, 4, 27), "Delivery Details B3")])]
    s = next(s for s in p.services if s.cid == three)  # its calving is listed: Confirmed, no calving date
    assert (s.pregnancy, s.actual) == ("Confirmed", None) and p.no_date == [(three, date(2022, 7, 10), date(2023, 4, 16))]


def test_a_date_in_the_app_or_a_calf_of_hers_also_counts():
    h = read(cycle=[[3, "Delivery (30-Aug-23)"], [4, "Delivery (30-Aug-23)"]])
    p, _, ids = plan_of(h, app={901: {"id": 901, "species": "Cow", "sex": "Female", "notes": None, "status": "Active"},
                                902: {"id": 902, "species": "Cow", "sex": "Female", "notes": None, "status": "Active"}},
                        have={"calvings": {(901, date(2023, 9, 30)): 1}, "calves": {902: [(950, date(2023, 10, 5))]}},
                        main_3=901, main_4=902)
    assert p.calvings == [] and [cid for cid, _ in p.two_dates] == [901, 902]
    assert dict(p.two_dates)[901][1] == (date(2023, 9, 30), "in the app")
    assert dict(p.two_dates)[902][1] == (date(2023, 10, 5), "a calf's birth date")
    # 4D: with the app's calving row, one date in the app and one in the file is a difference with a tick (no notes
    # line); a calf's birth date is still listed and none saved
    rows = {(901, date(2023, 9, 30)): [{"id": 77, "cattle_id": 901, "date": date(2023, 9, 30), "kind": "Delivery"}]}
    p, _, _ = plan_of(h, app={901: {"id": 901, "species": "Cow", "sex": "Female", "notes": None, "status": "Active"},
                              902: {"id": 902, "species": "Cow", "sex": "Female", "notes": None, "status": "Active"}},
                      have={"calvings": {(901, date(2023, 9, 30)): 1}, "calving_rows": rows,
                            "calves": {902: [(950, date(2023, 10, 5))]}}, main_3=901, main_4=902)
    assert p.calvings == [] and [cid for cid, _ in p.two_dates] == [902] and 901 not in p.notes
    assert [(d.row, d.field, d.app, d.file) for d in p.diffs] == [(77, "date", date(2023, 9, 30), date(2023, 8, 30))]


def test_twins_are_two_calvings_and_importing_again_adds_none():
    rows = dict(dd=[[1, D(2024, 3, 1), 5, "Female"], [2, D(2024, 3, 1), 5, "Male"]], cycle=[[5, "Delivery (1-Mar-24)"]])
    p, _, ids = plan_of(read(**rows))
    assert [(c.day, c.calf_sex) for c in p.calvings] == [(date(2024, 3, 1), "Female"), (date(2024, 3, 1), "Male")]
    assert p.two_dates == [] and p.two_mothers == []
    app = {901: {"id": 901, "species": "Cow", "sex": "Female", "notes": None, "status": "Active"}}
    again, _, _ = plan_of(read(**rows), app=app, have={"calvings": {(901, date(2024, 3, 1)): 2}}, main_5=901)
    assert again.calvings == [] and again.same["calvings"] == 2
    one_saved, _, _ = plan_of(read(**rows), app=app, have={"calvings": {(901, date(2024, 3, 1)): 1}}, main_5=901)
    assert [c.calf_sex for c in one_saved.calvings] == ["Male"]  # never a third


def test_one_birth_under_two_mothers_saves_neither():
    h = read(dd=[[1, D(2026, 3, 18), 61, "Female"], [2, D(2026, 3, 18), 70, "Male"]],
             cycle=[[62, "Delivery (18-Mar-26)"], [70, "Delivery (18-Mar-26)"]],
             after=[[1, 61, D(2026, 3, 18)]])  # After Delivery only repeats a date: 61 is still only in Delivery Details
    p, _, ids = plan_of(h)
    assert [d for d, _ in p.two_mothers] == [date(2026, 3, 18)]
    assert dict(p.two_mothers[0][1]) == {ids["main:61"]: "Delivery Details B3, After Delivery waiting Heat C2",
                                         ids["main:62"]: "Astrogen Cycle - Table 1 B2"}
    assert [c.cid for c in p.calvings] == [ids["main:70"]]  # in both places: normal


def test_sell_never_sold_and_dead_only_for_a_new_animal():
    h = read(cycle=[[1, "Sell"], [2, "Sell", "Dead"], [3, "DEAD - 9 Oct 26"]], semens=[[1, "Sell"]])
    app = {901: {"id": 901, "species": "Cow", "sex": "Female", "status": "Active",
                 "notes": ci.sold_note("Cow Sold On 1 Feb. 2023")},
           902: {"id": 902, "species": "Cow", "sex": "Female", "status": "Active", "notes": None}}
    p, _, ids = plan_of(h, app=app, main_1=901, main_2=902)
    assert p.sold == [(901, "Sell", False), (902, "Sell", True)]  # a sold mark already there: not again
    assert p.notes == {902: [ci.sold_note("Sell")]}
    assert p.dead == [(902, None, "kept"), (ids["main:3"], date(2026, 10, 9), "dead")]
    assert p.new[ids["main:3"]]["status"] == "Dead" and p.new[ids["main:3"]]["left_on"] == date(2026, 10, 9)
    assert all(v["status"] != "Sold" for v in p.new.values())


def test_an_unclear_nakshatra_a_problem_without_date_and_a_calf():
    h = read(dd=[[1, D(2024, 4, 1), 10, "Male", None, None, "Bhadrapada"]],
             problems=[[1, 10, D(2024, 4, 1), "Retained placenta"], [2, 10, None, "Weak"]],
             calfs=[[1, 49, "10 (1st)", D(2024, 4, 1)]])
    p, _, ids = plan_of(h)
    c = next(c for c in p.calvings if c.cid == ids["main:10"])
    assert (c.nakshatra, c.notes) == (None, "Client's file: Nakshatra Bhadrapada")
    assert p.illness == [(ids["main:10"], date(2024, 4, 1), "Retained placenta")]
    assert [m.values["value"] for m in p.problems] == ["Weak"]
    assert p.dams == [(ids["main:49"], ids["main:10"])] and p.dobs == [(ids["main:49"], date(2024, 4, 1))]


# ---------------------------------------------------------------- the pages

@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
             ("staff", generate_password_hash("staff123"), "Staff", "staff"))
        ids["cw5"] = a.ex("INSERT INTO cattle (tag_no, name, sex) VALUES ('Cw 5', 'Bakula', 'Female')")
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def upload(b, data, name="Heat file.xlsx"):
    return b.post("/import/farm", {"format": "heats", "client_file": (io.BytesIO(data), name)},
                  content_type="multipart/form-data")


def nonce_of(r):
    return re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def page_file():
    return heat_book(
        cycle=[[5, D(2024, 3, 20), "Delivery (20-Oct-24)", "Sell"], ["Gauri", D(2024, 4, 1)]],
        semens=[["Cw 5 (Bakula)", D(2024, 1, 10), "AI-N"], ["Gowri", D(2024, 2, 1), "Natural Kartik"],
                ["CW 77", D(2024, 2, 2), "AI-S"], ["Cwk 77", D(2024, 2, 3), "AI-S"]],
        dd=[[1, D(2024, 10, 20), 5, "Female", "AI-N", "Chitale", "Rohini"]],
        problems=[[1, 5, D(2024, 10, 20), "Retained placenta"]])


def test_staff_are_refused(farm):
    assert upload(login(farm["a"], "staff", "staff123"), page_file()).status_code == 403


def test_the_heat_file_summary_confirm_once_and_again(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    nonce = nonce_of(upload(b, page_file()))
    page = text(b.get(f"/import/farm/{nonce}"))  # 5 is Cw 5 in the app; Gauri, Gowri, 77 and K 77 are not: left out
    assert "Check the import: Heat and semen" in page and "Which animal is this?" not in page
    assert "4 new records" in page and "4 names left out (4 records)" in page
    assert q(a, "SELECT count(*) AS n FROM breedings", one=True)["n"] == 0  # nothing saved yet

    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "Import finished: Heat and semen" in done and "4 records saved" in done
    left = done.split('id="left-out"')[1].split("</details>")[0]
    assert re.findall(r"<legend><b>(.*?)</b></legend>", left) == ["Gauri", "Gowri", "CW 77", "Cwk 77"]
    assert left.count('<p class="small">Not in the app: import Cow Details first, or choose the animal below.') == 4
    cw5 = farm["cw5"]
    s = q(a, "SELECT date, method, bull_or_semen, pregnancy, actual_calving FROM breedings WHERE cattle_id=%s", (cw5,))
    assert [(r["date"], r["pregnancy"], r["actual_calving"]) for r in s] == [(date(2024, 1, 10), "Confirmed",
                                                                            date(2024, 10, 20))]
    cv = q(a, "SELECT * FROM calvings WHERE cattle_id=%s", (cw5,), one=True)
    assert (cv["date"], cv["kind"], cv["calf_sex"], cv["nakshatra"], cv["semen_from"]) == \
        (date(2024, 10, 20), "Delivery", "Female", "rohini", "Chitale") and cv["breeding_id"]
    assert [r["date"] for r in q(a, "SELECT date FROM heats WHERE cattle_id=%s", (cw5,))] == [date(2024, 3, 20)]
    assert q(a, "SELECT diagnosis FROM health_records WHERE cattle_id=%s AND kind='Illness'", (cw5,), one=True)[
        "diagnosis"] == "Retained placenta"
    cow = q(a, "SELECT status, notes FROM cattle WHERE id=%s", (cw5,), one=True)
    assert cow["status"] == "Active" and cow["notes"] == ci.sold_note("Sell")  # never Sold
    again = b.post(f"/import/farm/{nonce}/confirm", follow_redirects=True)  # Confirm twice: saved once
    assert "This file has already been imported." in text(again)

    # Gauri and Gowri are one animal the admin adds under Cattle, then chooses on the result page
    with a.app.app_context():
        cw80 = a.ex("INSERT INTO cattle (tag_no, sex) VALUES ('Cw 80', 'Female')")
    i = {label: n for n, label in enumerate(re.findall(r"<legend><b>(.*?)</b></legend>", left))}
    form = {"count": "4", f"tag_{i['Gauri']}": "Cw 80", f"names_{i['Gauri']}": "Gauri",
            f"tag_{i['Gowri']}": "Cw 80", f"names_{i['Gowri']}": "Gowri"}
    assert b.post("/import/farm/names", form).status_code == 302
    counts = {t: q(a, f"SELECT count(*) AS n FROM {t}", one=True)["n"] for t in ("breedings", "calvings", "heats",
                                                                                 "health_records", "cattle")}
    nonce = nonce_of(upload(b, page_file()))  # the same file again: only Cw 80's rows are new
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "2 new records" in page and "2 names left out (2 records)" in page
    b.post(f"/import/farm/{nonce}/confirm")
    assert [(r["date"], r["method"]) for r in q(a, "SELECT date, method FROM breedings WHERE cattle_id=%s", (cw80,))] \
        == [(date(2024, 2, 1), "Natural service")]
    assert [r["date"] for r in q(a, "SELECT date FROM heats WHERE cattle_id=%s", (cw80,))] == [date(2024, 4, 1)]
    assert {t: q(a, f"SELECT count(*) AS n FROM {t}", one=True)["n"] for t in counts} == {
        **counts, "breedings": counts["breedings"] + 1, "heats": counts["heats"] + 1}
    nonce = nonce_of(upload(b, page_file()))
    assert "0 new records" in text(b.get(f"/import/farm/{nonce}"))
    b.post(f"/import/farm/{nonce}/confirm")
    assert q(a, "SELECT notes FROM cattle WHERE id=%s", (cw5,), one=True)["notes"] == ci.sold_note("Sell")  # once


def test_the_preview_in_marathi(farm):
    b = login(farm["a"], "admin", "admin123")
    b.get("/lang/mr")
    nonce = nonce_of(upload(b, heat_book(cycle=[["Cw 5 (Bakula)", D(2024, 5, 1)]], semens=[["Cw 5", D(2024, 5, 2)]])))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "वेत" in page and "आयात तपासा" in page


def test_a_bare_number_between_two_above_100_is_only_suggested():
    h = read(cycle=[[107, D(2025, 1, 1)], [8, D(2025, 1, 2)], [109, D(2025, 1, 3)], [9, D(2025, 1, 4)]])
    herd = ci.Herd([{"id": 1, "tag_no": "Cw 108", "name": None, "dam_id": None},
                    {"id": 2, "tag_no": "Cw 8", "name": None, "dam_id": None}], {})
    eight = one(h, "8")
    found = ci.Found("8", suggestions=[])
    ci.neighbour_suggestions([eight], herd, found)
    assert (found.cattle_id, found.suggestions[0], found.why) == (None, 1, "neighbours")  # suggested, not decided
    nine = ci.Found("9", suggestions=[])
    ci.neighbour_suggestions([one(h, "9")], herd, nine)  # 109 above, nothing below: no guess
    assert nine.suggestions == []
