"""Step 4C: the births under DELIVERY DETAILS in the Cow Details file (services/client_io.py), the same birth in the
heat file, two dates for one birth, twins, the heat file written back, Rathi and Hariana. Made-up animals only."""
import html
import io
import re
from datetime import date, datetime

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from conftest import login
from i18n import MR
from services import client_io as ci
from test_client_cows import app_animal, cow_book
from test_client_heats import heat_book, plan_of
from test_client_heats import read as read_heats

TODAY = date(2026, 12, 20)
D = datetime
BREEDS = ["Gir", "Sahiwal", "Rathi", "Hariana", "Other"]


def read(*sheets):
    return ci.read_cows(cow_book(*sheets), TODAY, "cows.xlsx", BREEDS)


def plan(cows, chosen, animals, calvings=None, new_info=None):
    app = {a["id"]: a for a in animals}
    return ci.plan_cows(cows, chosen, ci.Herd(animals, {}), app, {}, set(), new_info or {}, calvings or {})


def calving(cid, day, id=1, kind="Delivery", **kw):
    return {"id": id, "cattle_id": cid, "date": day, "kind": kind, "calf_sex": None, "calf_id": None, "nakshatra": None,
            "bull_or_semen": None, "semen_from": None, **kw}


# ---------------------------------------------------------------- reading the lines

def test_which_delivery_lines_are_births():
    cows = read(("5 (Bakula)", [
        ["NAME", "Bakula"], ["AGE", D(2018, 1, 1)],
        ["DELIVERY DETAILS", D(2021, 3, 4), None, None, "1- male (9pm)"],
        [None, D(2022, 5, 6), None, None, "2)female(10:30am), Nak: Rohini"],
        [None, D(2023, 6, 1), None, None, "3male"],
        [None, "Jan-23 .", None, None, "4- female"],                # no day
        [None, D(2024, 1, 2), None, None, "Calf deworming 5 ml"],    # a calf and a medicine: unclear
        [None, D(2024, 1, 3), None, None, "Calcium bottle"],         # care: not a birth, as before
        [None, None, None, None, "delivered on 5 Jan 2025"],
        [None, D(2025, 8, 1), None, None, "Abortion"],
        ["MEDICINE"]]))
    e = cows.entries[0]
    assert [(b.day, b.kind, b.sex, b.nakshatra) for b in e.births] == [
        (date(2021, 3, 4), "Delivery", "Male", None), (date(2022, 5, 6), "Delivery", "Female", "rohini"),
        (date(2023, 6, 1), "Delivery", "Male", None), (date(2025, 1, 5), "Delivery", None, None),
        (date(2025, 8, 1), "Abortion", None, None)]
    assert (e.births[0].words, e.births[0].where) == ("1- male (9pm)", "5 (Bakula) B3")
    assert [m.values["value"] for m in cows.problems] == ["Jan-23 . 4- female", "2 Jan 2024 Calf deworming 5 ml"]
    assert "medicine or care" in cows.problems[1].text
    assert "Client's file: DELIVERY DETAILS Jan-23 . 4- female" in e.notes
    assert "Client's file: DELIVERY DETAILS 2 Jan 2024 Calf deworming 5 ml" in e.notes
    assert not any("Calcium" in x for x in e.notes) and e.sex == "Female"


def test_twins_in_one_section_and_one_birth_written_in_two_sections():
    cows = read(("5 (Bakula)", [
        ["NAME", "Bakula"],
        ["DELIVERY DETAILS", D(2024, 3, 1), None, None, "1- female"], [None, D(2024, 3, 1), None, None, "2- male"],
        ["MEDICINE"],
        ["DELIVERY DETAILS", D(2024, 3, 1), None, None, "female calf"],  # the same birth again, further down
        [None, D(2025, 6, 1), None, None, "male calf"]]))
    twins = [(date(2024, 3, 1), "Female"), (date(2024, 3, 1), "Male"), (date(2025, 6, 1), "Male")]
    assert [(b.day, b.sex) for b in cows.entries[0].births] == twins
    p = plan(cows, {0: 1}, [app_animal(1, "Cw 5")])
    assert [(c.day, c.calf_sex) for c in p.calvings] == twins
    # the heat file saved one calving that day already: it is the first twin (its sex filled); never a third
    p = plan(cows, {0: 1}, [app_animal(1, "Cw 5")], {1: [calving(1, date(2024, 3, 1), id=44)]})
    assert [(c.day, c.calf_sex) for c in p.calvings] == twins[1:]
    assert p.fill == [(44, {"calf_sex": "Female"})] and p.animals[0].same == 1 and p.counts["filled"] == 1


def test_a_birth_only_in_cow_details_links_its_calf():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["DELIVERY DETAILS", D(2024, 3, 1), None, None, "1- female (9pm)"],
                                ["MEDICINE"]]),
                ("Female Calf of Cw 5 - Champa", [["NAME", "Champa"], ["AGE", D(2024, 3, 1)], ["MEDICINE"]]))
    info = {-1: {"tag": "Cw 5", "sex": "Female"}, -2: {"tag": "Champa", "sex": "Female"}}
    p = plan(cows, {0: -1, 1: -2}, [], new_info=info)
    assert [(c.cid, c.day, c.kind, c.calf_sex, c.calf_id, c.notes) for c in p.calvings] == [
        (-1, date(2024, 3, 1), "Delivery", "Female", -2, "Client's file: DELIVERY DETAILS 1- female (9pm)")]
    assert p.two_dates == [] and (p.counts["calvings"], p.counts["abortions"]) == (1, 0)


def test_a_birth_line_and_the_calfs_birth_date_differ():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["DELIVERY DETAILS", D(2023, 1, 5), None, None, "2- male"],
                                [None, D(2024, 2, 10), None, None, "3- female"], ["MEDICINE"]]),
                ("Male Calf of Cw 5 - Champa", [["NAME", "Champa"], ["AGE", D(2023, 1, 7)], ["MEDICINE"]]))
    herd = [app_animal(1, "Cw 5"), app_animal(2, "Champa", sex="Male", dam_id=1)]
    p = plan(cows, {0: 1, 1: 2}, herd)
    assert [(c.day, c.calf_sex) for c in p.calvings] == [(date(2024, 2, 10), "Female")]  # 399 days later: fine
    assert p.two_dates == [(1, [(date(2023, 1, 5), "5 (Bakula) B2"), (date(2023, 1, 7), "a calf's birth date")])]
    note = "Calving dates differ in the client's files: 5 Jan 2023, 7 Jan 2023"
    assert ci.differ_note([date(2023, 1, 7), date(2023, 1, 5)]) == note
    assert p.animals[0].notes == [note, "Client's file: DELIVERY DETAILS 5 Jan 2023 2- male"]
    # imported again after the admin added the calving of 7 Jan: 5 Jan is still listed, the note is not written twice
    herd[0]["notes"] = note
    again = plan(cows, {0: 1, 1: 2}, herd, {1: [calving(1, date(2023, 1, 7), id=9, calf_id=2)]})
    assert [c.day for c in again.calvings] == [date(2024, 2, 10)] and len(again.two_dates) == 1
    assert dict(again.two_dates[0][1])[date(2023, 1, 7)] == "in the app, a calf's birth date"
    assert not any(x.startswith(ci.DIFFER_NOTE) for x in again.animals[0].notes)


def test_a_birth_on_a_male_or_a_too_young_animal_is_not_saved():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["DELIVERY DETAILS", D(2024, 3, 1), None, None, "male calf"],
                                ["MEDICINE"]]),
                ("9 (Kali)", [["NAME", "Kali"], ["AGE", D(2024, 1, 1)],
                              ["DELIVERY DETAILS", D(2024, 1, 1), None, None, "female calf"], ["MEDICINE"]]))
    p = plan(cows, {0: 1, 1: 2}, [app_animal(1, "Cw 5", sex="Male"), app_animal(2, "Cw 9")])
    assert p.calvings == [] and [m.text.split(":")[1].split(";")[0].strip() for m in p.problems] == [
        "the calving of {date} is written on a male animal",
        "the calving of {date} is less than a year after the animal's own birth"]
    assert "Client's file: DELIVERY DETAILS 1 Mar 2024 male calf" in p.animals[0].notes


def test_care_lines_under_delivery_details_are_read_as_medicine():
    cows = read(("5 (Bakula)", [
        ["NAME", "Bakula"],
        ["DELIVERY DETAILS", "Tazo bolus at night"],                     # no date, none above: kept in the notes
        [None, D(2024, 2, 20), None, None, "Mahavit 50 ml"],              # a date: a treatment
        [None, None, None, None, "Arbocel"],                               # the date of the line above: the same record
        [None, D(2024, 3, 1), None, None, "1- female (9pm)"],             # a birth
        [None, None, None, None, "Nakashatra: Rohini"],                   # directly under it: the calving's
        [None, None, None, None, "time - 9:30 pm"],
        [None, None, None, None, "Calcium bottle"],                        # the birth's date: a treatment
        [None, D(2024, 3, 5), None, None, "FMD vaccine dose 2ml"],         # a vaccination
        [None, None, None, None, "Nakashatra: Rohini"],                   # not under a birth: the notes
        [None, D(2025, 4, 1), None, None, "2- male, Nak: Hasta"],
        [None, None, None, None, "Nakashatra: Revati"],                   # the birth has another one: the notes
        [None, D(2026, 5, 1), None, None, "3- male"],
        [None, None, None, None, "Nakashatra: Bhadrapada"],               # unclear: the notes
        ["MEDICINE", D(2024, 2, 20), None, None, "Mahavit 50 ml"]]))     # also under MEDICINE: one line
    e = cows.entries[0]
    assert [(b.day, b.nakshatra, b.words) for b in e.births] == [
        (date(2024, 3, 1), "rohini", "1- female (9pm), Nakashatra: Rohini, time - 9:30 pm"),
        (date(2025, 4, 1), "hasta", "2- male, Nak: Hasta"), (date(2026, 5, 1), None, "3- male")]
    assert [(g.day, g.kind, g.lines) for g in e.health] == [(date(2024, 2, 20), "Treatment", ["Mahavit 50 ml", "Arbocel"]),
                                                             (date(2024, 3, 1), "Treatment", ["Calcium bottle"])]
    assert [(line.day, v) for line, v in e.vaccinations] == [(date(2024, 3, 5), "FMD (Foot and Mouth)")]
    assert [x for x in e.notes if "DELIVERY" in x] == [
        "Client's file: DELIVERY DETAILS Tazo bolus at night",
        "Client's file: DELIVERY DETAILS Nakashatra: Rohini", "Client's file: DELIVERY DETAILS Nakashatra: Revati",
        "Client's file: DELIVERY DETAILS Nakashatra: Bhadrapada"]
    assert cows.problems == [] and cows.medicine_rows == 1
    assert (cows.delivery_care, cows.delivery_notes, cows.delivery_naks) == (4, 4, 1)
    # the plan: a line the app has already is the same, a new one is saved
    p = ci.plan_cows(cows, {0: 1}, ci.Herd([app_animal(1, "Cw 5")], {}), {1: app_animal(1, "Cw 5")},
                     {(1, date(2024, 2, 20)): {"mahavit 50 ml", "arbocel"}}, set(), {}, {})
    assert [(h[0], h[4]) for h in p.animals[0].health] == [(date(2024, 3, 1), "Calcium bottle")]
    assert p.animals[0].same == 1 and [c.nakshatra for c in p.calvings] == ["rohini", "hasta", None]


# ---------------------------------------------------------------- the heat file after Cow Details

APP = {901: {"id": 901, "species": "Cow", "sex": "Female", "status": "Active", "notes": None}}


def test_the_heat_file_keeps_to_the_dates_the_cow_details_import_held():
    note = ci.differ_note([date(2023, 1, 5), date(2023, 1, 7)])
    h = read_heats(dd=[[1, D(2023, 1, 6), 5, "Male"]], cycle=[[5, "Delivery (6-Jan-23)"]])
    p, _, _ = plan_of(h, app={901: {**APP[901], "notes": note}}, main_5=901)
    assert p.calvings == [] and [cid for cid, _ in p.two_dates] == [901]
    assert dict(p.two_dates[0][1])[date(2023, 1, 5)] == "in the cow's notes"
    # the admin has added the calving of 7 Jan: the note holds nothing now, the same day is that calving
    h = read_heats(dd=[[1, D(2023, 1, 7), 5, "Male"]])
    p, _, _ = plan_of(h, app={901: {**APP[901], "notes": note}}, main_5=901,
                      have={"calvings": {(901, date(2023, 1, 7)): 1}})
    assert (p.calvings, p.two_dates, p.same["calvings"]) == ([], [], 1)


def test_the_heat_file_fills_the_empty_fields_of_the_same_calving():
    h = read_heats(dd=[[1, D(2024, 3, 1), 5, "Female", "AI-N", "Chitale", "Rohini"]])
    rows = {(901, date(2024, 3, 1)): [calving(901, date(2024, 3, 1), id=7, calf_sex="Male")]}
    p, _, _ = plan_of(h, app=APP, main_5=901, have={"calvings": {(901, date(2024, 3, 1)): 1}, "calving_rows": rows})
    assert p.calvings == [] and p.fill == [(7, {"nakshatra": "rohini", "bull_or_semen": "AI-N", "semen_from": "Chitale"})]
    assert p.differences == [(901, "Calf's sex", "Male", "Female")]  # the app keeps its own


def test_two_dates_in_the_heat_file_go_into_the_notes_once():
    h = read_heats(cycle=[[5, "Delivery (16-Apr-23)", "Delivery (27-Apr-23)"]])
    note = ci.differ_note([date(2023, 4, 16), date(2023, 4, 27)])
    p, _, _ = plan_of(h, app=APP, main_5=901)
    assert p.calvings == [] and p.notes == {901: [note]}
    p, _, _ = plan_of(h, app={901: {**APP[901], "notes": note}}, main_5=901)
    assert p.notes == {} and len(p.two_dates) == 1


# ---------------------------------------------------------------- written back

def test_the_heat_file_export_has_the_farms_sheets_and_formulas():
    animals = [{"id": 1, "tag_no": "Cw 5", "name": "Bakula", "status": "Active", "left_on": None, "notes": None,
                "dam_id": None, "dob": date(2019, 1, 1)},
               {"id": 2, "tag_no": "Cw 50", "name": None, "status": "Active", "left_on": None, "notes": None,
                "dam_id": 1, "dob": date(2024, 3, 1)}]
    services = {1: [{"date": date(2023, 6, 1), "method": "Natural service", "bull_or_semen": "Kartik",
                     "pregnancy": "Confirmed", "actual_calving": date(2024, 3, 1)},
                    {"date": date(2026, 10, 1), "method": "Artificial insemination", "bull_or_semen": "AI-S",
                     "pregnancy": "Pending", "actual_calving": None}]}
    calvings = {1: [{"date": date(2024, 3, 1), "kind": "Delivery", "calf_sex": "Female", "bull_or_semen": "Kartik",
                     "semen_from": "Farm", "nakshatra": "rohini", "notes": None}]}
    data = ci.heats_workbook(animals, {1: [date(2024, 5, 1)]}, services, calvings,
                             {1: [{"date": date(2024, 3, 1), "diagnosis": "Retained placenta"}]})
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Astrogen Cycle", "Semens", "Under Obervationafter AI", "Delivery Details",
                             "After Delivery waiting Heat", "Problems", "Calfs"]
    rows = lambda t: [[c.value for c in r] for r in wb[t].iter_rows()]  # noqa: E731
    assert rows("Astrogen Cycle")[1][:3] == ["Cw 5 (Bakula)", "Delivery 1 Mar 2024", datetime(2024, 5, 1)]
    assert rows("Semens")[1][:5] == ["Cw 5 (Bakula)", datetime(2023, 6, 1), "Natural Kartik", datetime(2026, 10, 1),
                                     "AI-S"]
    obs = rows("Under Obervationafter AI")[1]
    assert obs[:5] == [1, "Cw 5 (Bakula)", "AI-S", datetime(2026, 10, 1), "=D2+21"]
    assert (obs[6], obs[8], obs[12], obs[13], obs[14], obs[15]) == (
        "=E2+21", "=G2+21", "=N2+9", "=EDATE(D2,9)", "=EDATE(D2,8)", "=EDATE(D2,7)")
    dd = rows("Delivery Details")
    assert dd[0][0] == "Delivery Details" and dd[1][:7] == ["Sr. No.", "Date", "Cow No.", "Product", "Semens", "From",
                                                             "Nakshyatra"]
    assert dd[2][:7] == [1, datetime(2024, 3, 1), "Cw 5 (Bakula)", "Female", "Kartik", "Farm", "Rohini"]
    assert dd[2][11:16] == ["='Under Obervationafter AI'!M2", "='Under Obervationafter AI'!D2+270",
                            "='Under Obervationafter AI'!D2+240", "='Under Obervationafter AI'!D2+210",
                            "=EDATE('Under Obervationafter AI'!D2,6)"]
    assert rows("After Delivery waiting Heat")[1] == [1, "Cw 5 (Bakula)", datetime(2024, 3, 1), "=C2+21", "=D2+21",
                                                       "=E2+21", datetime(2024, 5, 1)]
    assert rows("Problems")[1] == [1, "Cw 5 (Bakula)", datetime(2024, 3, 1), "Retained placenta"]
    assert rows("Calfs")[1] == [1, "Cw 50", "Cw 5 (Bakula)", datetime(2024, 3, 1), '=DATEDIF(D2,TODAY(),"m")']
    # read back: the formulas are never a heat or a date, the services and calvings come back as they are
    h = ci.read_file(data, TODAY, "heats.xlsx")
    e = next(x for x in h.entries if x.label == "Cw 5 (Bakula)")
    assert h.problems == [] and [d for d, *_ in e.heats] == [date(2024, 5, 1)] * 2  # cycle sheet, After Delivery
    assert sorted(s.day for s in e.services + e.observed) == [date(2023, 6, 1), date(2026, 10, 1), date(2026, 10, 1)]
    assert h.method("Natural Kartik") == "Natural service"
    assert {(c.day, c.kind) for c in e.calvings} == {(date(2024, 3, 1), "Delivery")}


def test_the_cow_details_export_writes_the_calvings():
    animals = [app_animal(1, "Cw 5", name="Bakula", left_on=None), app_animal(2, "Cw 50", dam_id=1, left_on=None)]
    names = {1: ("Cw 5", "Bakula"), 2: ("Cw 50", None)}
    calvings = {1: [{"date": date(2024, 3, 1), "kind": "Delivery", "calf_sex": "Female", "calf_id": 2,
                     "notes": None},
                    {"date": date(2025, 4, 2), "kind": "Delivery", "calf_sex": None, "calf_id": None,
                     "notes": "Client's file: DELIVERY DETAILS 2- male (9pm)"},
                    {"date": date(2026, 8, 1), "kind": "Abortion", "calf_sex": None, "calf_id": None, "notes": None}]}
    data = ci.cows_workbook(animals, {}, {}, names, calvings)
    ws = load_workbook(io.BytesIO(data))["Cw 5 (Bakula)"]
    got = [[c.value for c in r][:5] for r in ws.iter_rows() if r[1].value in (datetime(2024, 3, 1),
                                                                              datetime(2025, 4, 2),
                                                                              datetime(2026, 8, 1))]
    assert got == [["DELIVERY DETAILS", datetime(2024, 3, 1), None, None, "Female calf - Cw 50"],
                   [None, datetime(2025, 4, 2), None, None, "2- male (9pm)"],
                   [None, datetime(2026, 8, 1), None, None, "Abortion"]]
    e = ci.read_cows(data, TODAY, "x.xlsx", BREEDS).entries[0]
    assert [(b.day, b.kind, b.sex) for b in e.births] == [(date(2024, 3, 1), "Delivery", "Female"),
                                                          (date(2025, 4, 2), "Delivery", "Male"),
                                                          (date(2026, 8, 1), "Abortion", None)]


def test_rathi_and_hariana_in_the_cow_details_file():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["TYPE", "Rathi"], ["MEDICINE"]]),
                ("6 (Kali)", [["NAME", "Kali"], ["TYPE", "Hariyani"], ["MEDICINE"]]),
                ("7 (Sita)", [["NAME", "Sita"], ["TYPE", "Kankrej - Gir mix"], ["MEDICINE"]]))
    assert [(e.breed, e.notes) for e in cows.entries] == [
        ("Rathi", []), ("Hariana", []), ("Other", ["Client's file: TYPE Kankrej - Gir mix"])]


# ---------------------------------------------------------------- the pages, one file after the other

@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
             ("staff", generate_password_hash("staff123"), "Staff", "staff"))
        for n, name in ((5, "Bakula"), (6, "Kali"), (7, "Sita"), (8, "Tara")):
            ids[n] = a.ex("INSERT INTO cattle (tag_no, name, sex, dob) VALUES (%s, %s, 'Female', '2019-01-01')",
                          (f"Cw {n}", name))
        ids[50] = a.ex("INSERT INTO cattle (tag_no, name, sex, species, dob, dam_id) VALUES ('Cw 50', 'Moti', 'Male',"
                       " 'Calf', '2023-01-07', %s)", (ids[7],))
        ids["service"] = a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy)"
                              " VALUES (%s, '2023-06-01', 'Artificial insemination', 'AI-N', 'Pending')", (ids[5],))
        a.ex("INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
             " (%s, '2026-10-01', 'Artificial insemination', 'AI-S', 'Pending')", (ids[6],))
        a.ex("INSERT INTO heats (cattle_id, date) VALUES (%s, '2024-05-01')", (ids[5],))
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def upload(b, data, name):
    fmt = "cows" if "cow" in name.lower() else "heats"
    r = b.post("/import/farm", {"format": fmt, "client_file": (io.BytesIO(data), name)},
               content_type="multipart/form-data")
    assert r.status_code == 302, text(r)
    return re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def calvings_of(a, cid):
    return q(a, "SELECT date, kind, calf_sex, calf_id, bull_or_semen, semen_from, nakshatra, notes, breeding_id"
                " FROM calvings WHERE cattle_id=%s ORDER BY date, id", (cid,))


def test_cow_details_first_then_the_heat_file_one_calving(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    nonce = upload(b, cow_book(("5 (Bakula)", [["NAME", "Bakula"], ["TYPE", "Rathi"],
                                               ["DELIVERY DETAILS", D(2024, 3, 1), None, None, "1- female (9pm)"],
                                               ["MEDICINE"]])), "Cow Details.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import: Cow Details" in page and "1 new record" in page
    assert calvings_of(a, farm[5]) == []  # nothing saved yet
    assert "1 record saved" in text(b.post(f"/import/farm/{nonce}/confirm"))
    [c] = calvings_of(a, farm[5])
    assert (c["date"], c["kind"], c["calf_sex"], c["notes"]) == (date(2024, 3, 1), "Delivery", "Female",
                                                                  "Client's file: DELIVERY DETAILS 1- female (9pm)")
    assert c["breeding_id"] == farm["service"]  # 274 days after the service: it is confirmed, as by the form
    s = q(a, "SELECT pregnancy, actual_calving FROM breedings WHERE id=%s", (farm["service"],), one=True)
    assert (s["pregnancy"], s["actual_calving"]) == ("Confirmed", date(2024, 3, 1))
    assert q(a, "SELECT breed FROM cattle WHERE id=%s", (farm[5],), one=True)["breed"] == "Rathi"

    nonce = upload(b, heat_book(cycle=[["Cw 5 (Bakula)", "Delivery (1-Mar-24)"]],
                                dd=[[1, D(2024, 3, 1), "Cw 5 (Bakula)", "Female", "AI-N", "Chitale", "Rohini"]]),
                   "Heat file.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "0 new records" in page and "1 already in the app, skipped" in page  # the same calving: its fields filled
    b.post(f"/import/farm/{nonce}/confirm")
    [c] = calvings_of(a, farm[5])
    assert (c["calf_sex"], c["bull_or_semen"], c["semen_from"], c["nakshatra"]) == ("Female", "AI-N", "Chitale",
                                                                                    "rohini")


def test_the_heat_file_first_then_cow_details_with_another_date(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    b.post(f"/import/farm/{upload(b, heat_book(dd=[[1, D(2023, 5, 10), 'Cw 6', 'Male']]), 'h.xlsx')}/confirm")
    assert [c["date"] for c in calvings_of(a, farm[6])] == [date(2023, 5, 10)]
    nonce = upload(b, cow_book(("6 (Kali)", [["NAME", "Kali"], ["DELIVERY DETAILS", D(2023, 5, 14), None, None,
                                                                  "1- male"], ["MEDICINE"]])), "Cow Details.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    # 4D: one calving in the app and another date in the file is a difference with a tick, not "none saved"
    assert "0 new records" in page and "row not saved" not in page and "Different from the app (1)" in page
    row = page.split('id="different"')[1].split("</tr>", 2)[1]
    assert "Calving date" in row and "10 May 2023" in row and "14 May 2023" in row
    done = text(b.post(f"/import/farm/{nonce}/confirm"))  # no tick: the app keeps its date
    assert ("Cw 6, 2023-05-14: Calving date is 10 May 2023 in the app and 14 May 2023 in the file; the app keeps its "
            "value.") in done.split('id="left-out"')[1]
    assert [c["date"] for c in calvings_of(a, farm[6])] == [date(2023, 5, 10)]
    assert q(a, "SELECT notes FROM cattle WHERE id=%s", (farm[6],), one=True)["notes"] is None
    nonce = upload(b, cow_book(("6 (Kali)", [["NAME", "Kali"], ["DELIVERY DETAILS", D(2023, 5, 14), None, None,
                                                                  "1- male"], ["MEDICINE"]])), "Cow Details.xlsx")
    tick = re.search(r'name="use" value="([\w.]+)"', text(b.get(f"/import/farm/{nonce}"))).group(1)
    done = text(b.post(f"/import/farm/{nonce}/confirm", data={"use": tick}))
    assert "Cw 6, 14 May 2023: Calving date: 10 May 2023 → 14 May 2023" in done.split('id="changed"')[1]
    assert [c["date"] for c in calvings_of(a, farm[6])] == [date(2023, 5, 14)]


def test_cow_details_holds_a_birth_then_the_heat_file_keeps_to_it(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    nonce = upload(b, cow_book(("7 (Sita)", [["NAME", "Sita"], ["DELIVERY DETAILS", D(2023, 1, 5), None, None,
                                                                  "2- male"], ["MEDICINE"]])), "Cow Details.xlsx")
    b.post(f"/import/farm/{nonce}/confirm")  # Cw 50 of hers was born on 7 Jan
    assert calvings_of(a, farm[7]) == []
    assert ci.differ_note([date(2023, 1, 5), date(2023, 1, 7)]) in q(
        a, "SELECT notes FROM cattle WHERE id=%s", (farm[7],), one=True)["notes"]
    nonce = upload(b, heat_book(dd=[[1, D(2023, 1, 6), "Cw 7", "Male"]]), "Heat file.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "0 new records" in page and "1 row not saved" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "Cw 7: one calving written with different dates (2023-01-05, 2023-01-06, 2023-01-07)" in done
    assert calvings_of(a, farm[7]) == []


def test_twins_in_cow_details_and_the_heat_file_adds_no_third(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    b.post(f"/import/farm/" + upload(b, cow_book(("8 (Tara)", [
        ["NAME", "Tara"], ["DELIVERY DETAILS", D(2024, 6, 1), None, None, "1- female"],
        [None, D(2024, 6, 1), None, None, "2- male"], ["MEDICINE"]])), "Cow Details.xlsx") + "/confirm")
    assert [c["calf_sex"] for c in calvings_of(a, farm[8])] == ["Female", "Male"]
    b.post(f"/import/farm/" + upload(b, heat_book(cycle=[["Cw 8", "Delivery (1-Jun-24)"]],
                                                  dd=[[1, D(2024, 6, 1), "Cw 8", "Female", "AI-S"]]), "h.xlsx")
           + "/confirm")
    assert [(c["calf_sex"], c["bull_or_semen"]) for c in calvings_of(a, farm[8])] == [("Female", "AI-S"),
                                                                                      ("Male", None)]


def counts(a):
    return {t: q(a, f"SELECT count(*) AS n FROM {t}", one=True)["n"] for t in
            ("cattle", "calvings", "breedings", "heats", "health_records", "vaccinations")}, \
        [r["notes"] for r in q(a, "SELECT notes FROM cattle ORDER BY id")]


def test_both_files_exported_and_imported_again_add_nothing(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    assert login(a, "staff", "staff123").get("/import/farm/heats.xlsx").status_code == 403
    with a.app.app_context():  # a calving problem, so the Problems sheet has a row
        a.ex("INSERT INTO health_records (cattle_id, date, kind, diagnosis) VALUES (%s, '2024-03-01', 'Illness',"
             " 'Retained placenta')", (farm[5],))
    before = counts(a)
    r = b.get("/import/farm/heats.xlsx")
    assert r.status_code == 200 and "heats-and-calvings-" in r.headers["Content-Disposition"]
    wb = load_workbook(io.BytesIO(r.get_data()))
    assert wb["Under Obervationafter AI"]["E2"].value == "=D2+21"
    nonce = upload(b, r.get_data(), "heats-and-calvings.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import: Heat and semen" in page and "0 new records" in page
    assert "names left out" not in page and "name left out" not in page  # every animal found by its tag
    b.post(f"/import/farm/{nonce}/confirm")
    assert counts(a) == before

    r = b.get("/import/farm/cows.xlsx")
    ws = load_workbook(io.BytesIO(r.get_data()))["Cw 8 (Tara)"]
    assert [row[0].value for row in ws.iter_rows()].count("DELIVERY DETAILS") == 1
    nonce = upload(b, r.get_data(), "cow-details.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import: Cow Details" in page and "0 new records" in page and "name left out" not in page and "names left out" not in page
    b.post(f"/import/farm/{nonce}/confirm")
    assert counts(a) == before


def test_care_lines_imported_once_and_the_export_adds_nothing(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    book = cow_book(("8 (Tara)", [["NAME", "Tara"], ["DELIVERY DETAILS", "Some words only"],  # no date: the notes
                                  [None, D(2025, 9, 1), None, None, "Mahavit 50 ml"],
                                  [None, None, None, None, "FMD vaccine dose 2ml"], ["MEDICINE"]]))
    nonce = upload(b, book, "Cow Details.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "2 new records" in page  # a health record and a vaccination
    assert "1 line under DELIVERY DETAILS kept in the notes" in page
    assert "1 line under DELIVERY DETAILS kept in the notes" in text(b.post(f"/import/farm/{nonce}/confirm"))
    h = q(a, "SELECT date, kind, treatment FROM health_records WHERE cattle_id=%s", (farm[8],))
    assert [(r["date"], r["kind"], r["treatment"]) for r in h] == [(date(2025, 9, 1), "Treatment", "Mahavit 50 ml")]
    assert "Client's file: DELIVERY DETAILS Some words only" in q(
        a, "SELECT notes FROM cattle WHERE id=%s", (farm[8],), one=True)["notes"]
    before = counts(a)
    nonce = upload(b, book, "Cow Details.xlsx")  # the same file again
    assert "0 new records" in text(b.get(f"/import/farm/{nonce}"))
    b.post(f"/import/farm/{nonce}/confirm")
    assert counts(a) == before
    nonce = upload(b, b.get("/import/farm/cows.xlsx").get_data(), "cow-details.xlsx")  # the export, imported again
    assert "0 new records" in text(b.get(f"/import/farm/{nonce}"))
    b.post(f"/import/farm/{nonce}/confirm")
    assert counts(a) == before


def test_the_new_breeds_and_the_pages_in_marathi(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    assert a.BREEDS[-3:] == ["Jaffarabadi", "Pandharpuri", "Other"] and {"Rathi", "Hariana"} <= set(a.BREEDS)
    assert '<option value="Rathi">' in text(b.get("/cattle/new"))
    b.get("/lang/mr")
    form = text(b.get("/cattle/new"))
    assert '<option value="Rathi">राठी</option>' in form and '<option value="Hariana">हरियाणा</option>' in form
    page = text(b.get("/import"))
    assert "निर्यात" in page and "माज आणि रेतन" in page
    nonce = upload(b, cow_book(("6 (Kali)", [["NAME", "Kali"], ["DELIVERY DETAILS", D(2023, 5, 20), None, None,
                                                                  "2- male"], ["MEDICINE"]])), "Cow Details.xlsx")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert MR["Different from the app"] in page and "Different from the app" not in page
    b.post(f"/import/farm/{nonce}/cancel")
