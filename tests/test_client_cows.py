"""The farm's Cow Details file (services/client_io.py): one sheet per animal, read into details, health records and
vaccinations; only empty fields filled; the same layout written back. Small workbooks with made-up animals."""
import html
import io
import re
from datetime import date, datetime
from decimal import Decimal  # noqa: F401

import pytest
from openpyxl import Workbook, load_workbook
from werkzeug.security import generate_password_hash

from conftest import login
from services import bulk_io
from services import client_io as ci

TODAY = date(2026, 12, 10)
BREEDS = ["Gir", "Sahiwal", "Khillar", "Other"]
D = datetime


def cow_book(*sheets, summary=True):
    """An .xlsx like the farm's: Export Summary, then one sheet per animal; rows start at column A."""
    wb = Workbook()
    ws = wb.active
    if summary:
        ws.title = "Export Summary"
        ws.append(["This document was exported from Numbers."])
    for n, (title, rows) in enumerate(sheets):
        ws = wb.create_sheet(title) if summary or n else ws
        ws.title = title
        for r in rows:
            ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def read(*sheets):
    return ci.read_cows(cow_book(*sheets), TODAY, "cows.xlsx", BREEDS)


def one(*rows, title="5 (Bakula)"):
    cows = read((title, rows))
    assert len(cows.entries) == 1, cows.entries
    return cows.entries[0], cows


def lines(e):
    return [(g.day, g.date_to, g.kind, g.lines, g.reasons, g.doctors, g.continued) for g in e.health]


# ---------------------------------------------------------------- reading a sheet

def test_labels_in_other_rows_and_spellings():
    e, cows = one(
        [None, "Animal card"],                      # above the first label: not read
        [],
        ["name ", "Bakula", None, None, None, "Old Gir"],
        ["TYPE", " gir "],
        ["Mothers", "Tarini (Cow No. 3)"],
        ["Father", "Bijli"],
        ["AGE (B.O.D", "B.O.D-7 Jan. 2023, Time: 2:30am, Nakashatra: Punarvasu."],
        ["HISORY"],
        [None, D(2025, 3, 4), "Limping (back right)"],
        ["ISSUES CURRET", "Sometimes lame"],
        ["DELIVERY DETSILS", D(2024, 8, 16), None, None, "1- Female"],
        ["TABLE 1"],
        ["MEDICINE ", D(2025, 5, 1), None, None, "Digestol 300ml"],
        ["`"],
        [None, None, None, None, "Rumenol 3 bolus - M"],
    )
    assert (e.name, e.other_name, e.breed, e.sire, e.mother_text) == ("Bakula", "Old Gir", "Gir", "Bijli",
                                                                      "Tarini (Cow No. 3)")
    assert (e.dob, e.birth_time, e.nakshatra, e.sex) == (date(2023, 1, 7), "2:30am", "punarvasu", "Female")
    assert "Client's file: Nakshatra Punarvasu" in e.notes  # the client's words: the next job must know
    assert "Client's file: ISSUES CURRENT Sometimes lame" in e.notes  # no date: a note
    assert lines(e) == [(date(2025, 3, 4), None, "Check-up", ["Limping (back right)"], [], [], False),
                        (date(2025, 5, 1), None, "Treatment", ["Digestol 300ml", "Rumenol 3 bolus - M"], [], [], False)]
    assert cows.problems == [] and cows.sheets == 1 and cows.empty == []


def test_birth_date_as_text_or_a_cell_and_an_age_is_a_note():
    e, _ = one(["NAME", "Bakula"], ["AGE", "6 YEARS"], ["PREGNANCY", "1 TIME"], ["CALF"], ["MEDICINE"])
    assert (e.dob, e.sex) == (None, "Female")  # PREGNANCY with something written under it
    assert e.notes == ["Client's file: AGE 6 YEARS", "Client's file: PREGNANCY 1 TIME"]
    e, _ = one(["NAME", "Bakula"], ["DOB", "7/9/2026.   "], ["PREGNANCY", "NO"], ["CALF", "-"], ["MEDICINE"])
    assert (e.dob, e.sex, e.notes) == (date(2026, 9, 7), None, [])  # NO and - prove nothing: the sex is asked
    e, _ = one(["NAME", "Bakula"], ["AGE (B.O.D)", D(2025, 6, 24), "Nakashatra: Rohini"], ["MEDICINE"])
    assert (e.dob, e.nakshatra, e.birth_time) == (date(2025, 6, 24), "rohini", None)
    e, _ = one(["NAME", "Bakula"], ["AGE", "B.O.D: 27 Apr 2023, Time: 10 To 11pm, Nakashatra: Pushy"], ["MEDICINE"])
    assert (e.dob, e.birth_time, e.nakshatra) == (date(2023, 4, 27), "10 To 11pm", "pushya")  # time as written
    assert "Client's file: Nakshatra Pushy" in e.notes


def test_medicine_in_the_older_and_newer_layouts():
    e, cows = one(
        ["NAME", "Bakula"],
        ["MEDICINE", D(2022, 1, 3), "to", D(2022, 1, 20), "Calcimix powder (5gm)", "Weak", "Dr. Kale"],
        [None, None, None, None, "Vitapro 10ml"],                           # no date: the row above's
        [None, D(2022, 2, 16), None, None, "Deworming Wormex bolus 1"],
        [None, None, None, None, "2 DEC. 2021- Febrin half (due to fever)"],  # a date in the text
        [None, None, None, None, "- Allerin inj. (5ml)"],
        [None, "23 Feb 26 To 4 Mar 26", "Growmix 100ml"],            # newer: date text in B
        [None, "28 Feb 26 To", "Gelpro 100 grm (E)"],                      # To with no end: continued
        [None, "27-6-26     Digestol 300 Ml"],                              # date and medicine in one cell
        [None, "1 Sept 2026"],                                             # a date alone, for the rows under it
        [None, None, "Antibio 5ml - IM - E", "For Lumpy"],
    )
    assert lines(e) == [
        (date(2021, 12, 2), None, "Treatment", ["Febrin half (due to fever)", "- Allerin inj. (5ml)"], [], [], False),
        (date(2022, 1, 3), date(2022, 1, 20), "Treatment", ["Calcimix powder (5gm)", "Vitapro 10ml"], ["Weak"],
         ["Dr. Kale"], False),
        (date(2022, 2, 16), None, "Deworming", ["Deworming Wormex bolus 1"], [], [], False),
        (date(2026, 2, 23), date(2026, 3, 4), "Treatment", ["Growmix 100ml"], [], [], False),
        (date(2026, 2, 28), None, "Treatment", ["Gelpro 100 grm (E)"], [], [], True),
        (date(2026, 6, 27), None, "Treatment", ["Digestol 300 Ml"], [], [], False),
        (date(2026, 9, 1), None, "Treatment", ["Antibio 5ml - IM - E"], ["For Lumpy"], [], False)]
    assert cows.problems == [] and e.vaccinations == []  # "For Lumpy" is why it was given: a treatment


def test_missing_and_wrong_dates_are_listed_not_read():
    e, cows = one(
        ["NAME", "Bakula"],
        ["MEDICINE", None, None, None, "Painex 15ml"],                 # no date, none above
        [None, D(2027, 2, 1), None, None, "Tomorrow's dose"],              # after today
        [None, D(2023, 1, 31), "to", D(2023, 1, 6), "Minerol 25gm"],      # ends before it starts
        [None, "20days ", None, None, "Herbal medicine", "before delivery"],
        [None, D(2023, 2, 1), None, None, "Good row"],
    )
    kinds = ("has no date", "has a wrong date", "the end date", "is not a date")
    found = [(p.values["row"], next(k for k in kinds if k in p.text)) for p in cows.problems]
    assert found == [(2, "has no date"), (3, "has a wrong date"), (4, "the end date"), (5, "is not a date")]
    assert [g.lines for g in e.health] == [["Good row"]]


@pytest.mark.parametrize("text, vaccine", [
    ("Lumpy skin dose 1ml", "Lumpy Skin Disease"), ("FMD dose 2ml", "FMD (Foot and Mouth)"),
    ("HS vaccine 2ml", "HS (Haemorrhagic Septicaemia)"), ("BQ dose", "BQ (Black Quarter)"),
    ("Brucella vaccination", "Brucellosis"), ("Theileria shot", "Theileriosis"), ("Rabies vaccine", "Rabies"),
    ("Vaccine given by camp", "Other"),
    ("Lumpy IV", None), ("Due to lumpy (weak)", None), ("For FMD wounds", None), ("FMD treatment spray", None),
    ("Thsx tablet", None), ("Bbqueen powder", None), ("Anthrax", None),
])
def test_which_lines_are_vaccinations(text, vaccine):
    assert ci.vaccine_of(text) == vaccine


def test_a_vaccine_name_only_in_the_reason_is_a_treatment():
    e, _ = one(["NAME", "Bakula"], ["MEDICINE", D(2024, 1, 5), None, None, "Febrin 5ml", "FMD"],
               [None, D(2024, 2, 5), None, None, "Lumpy skin dose 1ml"])
    assert [g.lines for g in e.health] == [["Febrin 5ml"]]
    assert [(line.day, v, line.text) for line, v in e.vaccinations] == [
        (date(2024, 2, 5), "Lumpy Skin Disease", "Lumpy skin dose 1ml")]


def test_sold_words_and_dead():
    e, _ = one(["NAME", "Bakula"], ["CALF", "1- MALE (Sold)"], ["MEDICINE", D(2022, 5, 1), None, None, "Digestol"],
               [None, "Cow Sold On  3 Mar. 2024"], [None, "Sale to a trader"], ["SOLD"])
    assert e.sold == ["Cow Sold On 3 Mar. 2024", "Sale to a trader", "SOLD"]  # the calf's Sold is not hers
    assert [g.lines for g in e.health] == [["Digestol"]] and not e.dead
    e, _ = one(["NAME", "Bakula"], ["MEDICINE", D(2026, 9, 1), None, None, "Expired due to lumpy"], ["DEAD - 15 Oct 2026"])
    assert (e.dead, e.dead_on, e.death_words, e.health) == (True, date(2026, 10, 15), ["Expired due to lumpy"], [])
    assert "Client's file: MEDICINE 2026-09-01 Expired due to lumpy" in e.notes
    e, _ = one(["NAME", "Bakula"], ["MEDICINE"], ["SOLD / DEAD"])
    assert (e.sold, e.dead) == (["SOLD / DEAD"], False)
    e, _ = one(["NAME", "Bakula"], ["DEAD"])
    assert (e.dead, e.dead_on) == (True, None)


def test_two_sheets_of_one_number_are_joined_but_one_name_is_not():
    cows = read(("Cwk 7", [["NAME", "Surabhi"], ["MEDICINE", D(2024, 1, 1), None, None, "Digestol"]]),
                ("Cwk 7 Surabhi", [["NAME", "Surabhi"], ["TYPE", "Khillar"],
                                   ["MEDICINE", D(2024, 2, 1), None, None, "Antibio"]]),
                ("Lotika", [["NAME", "Lotika"], ["MEDICINE"], [None, D(2024, 3, 1), None, None, "Tonic"]]),
                ("Calf of Cw 9 (Lotika)", [["NAME", "Lotika"], ["MEDICINE"], [None, D(2024, 4, 1), None, None, "Tonic"]]))
    assert [(e.label, e.sheets) for e in cows.entries] == [("Cwk 7", ["Cwk 7", "Cwk 7 Surabhi"]),
                                                           ("Lotika", ["Lotika"]),
                                                           ("Calf of Cw 9 (Lotika)", ["Calf of Cw 9 (Lotika)"])]
    first = cows.entries[0]
    assert (first.breed, [g.day.month for g in first.health]) == ("Khillar", [1, 2])


def test_the_title_number_wins_over_the_name_cell():
    e, _ = one(["NAME", "Cw 9 Bakula"], ["MEDICINE"], title="5 (Bakula)")
    assert e.match_text == "5 (Bakula)" and e.conflicts[0].values == {"sheet": "5 (Bakula)", "title": "Cw 5",
                                                                      "cell": "Cw 9"}
    e, _ = one(["COW NAME", "Cw k 40 Rupali"], ["MEDICINE"], title="Rupali")
    assert (e.match_text, e.conflicts) == ("Cw k 40 Rupali", [])  # no number in the title: the NAME cell's


def test_calf_sheets_and_empty_sheets():
    cows = read(("Male Calf of Cw 5 - Champa", [["NAME", "Champa"], ["MEDICINE"]]),
                ("Calf of Bakula", [["NAME", "Nandu"], ["MEDICINE", D(2025, 1, 1), None, None, "Tonic"]]),
                ("70", [["NAME"], ["TYPE"], ["MEDICINE"]]),
                ("73 - Table 1", [[None, "nothing"]]))
    calf, second = cows.entries
    assert (calf.name, calf.sex, calf.calf, calf.title_mother) == ("Champa", "Male", True, "Cw 5")
    assert (second.name, second.sex, second.title_mother) == ("Nandu", None, "Bakula")
    assert (cows.sheets, cows.empty) == (4, ["70", "73 - Table 1"])


def test_the_two_kinds_of_file_are_told_apart():
    assert ci.read_file(cow_book(("1 (Bakula)", [["NAME", "Bakula"], ["MEDICINE"]])), TODAY).kind == "cows"
    with pytest.raises(bulk_io.FileProblem) as e:
        ci.read_file(cow_book(("Sheet", [["Tag", "Date"], ["A", D(2024, 1, 1)]]), summary=False), TODAY)
    assert e.value.msgs[0].text.startswith("This is not one of the farm's files")


# ---------------------------------------------------------------- what an import would add

def app_animal(cid, tag, **kw):
    return {"id": cid, "tag_no": tag, "name": None, "other_name": None, "breed": None, "dob": None, "birth_time": None,
            "nakshatra": None, "sire": None, "dam_id": None, "sex": "Female", "status": "Active", "notes": None, **kw}


def plan(cows, chosen, animals, health=None, vacc=None, new_info=None):
    app = {a["id"]: a for a in animals}
    return ci.plan_cows(cows, chosen, ci.Herd(animals, {}), app, health or {}, vacc or set(), new_info or {})


def test_only_empty_fields_are_filled_and_differences_listed():
    cows = read(("5 (Bakula)", [["NAME", "Bakula", None, None, None, "Old Gir"], ["TYPE", "Sahiwal"],
                                ["FATHERS NAME", "Vayu"], ["AGE", D(2021, 3, 1)], ["NOTES", "Calm cow"],
                                ["MEDICINE", D(2024, 1, 5), None, None, "Digestol"], [None, None, None, None, "Antibio"],
                                [None, D(2024, 2, 5), None, None, "FMD dose 2ml"], ["SOLD"]]))
    mine = app_animal(1, "Cw 5", name="Bakula", sire="Bijli", notes="Calm cow\nGives milk well")
    p = plan(cows, {0: 1}, [mine], health={(1, date(2024, 1, 5)): {"digestol"}},
             vacc={(1, date(2024, 2, 5), "FMD (Foot and Mouth)")})
    a = p.animals[0]
    assert a.values == {"other_name": "Old Gir", "breed": "Sahiwal", "dob": date(2021, 3, 1),
                        "nakshatra": ci.nak.from_birth_date(date(2021, 3, 1))}
    assert a.differences == [("Father (sire / semen)", "Bijli", "Vayu")]
    assert a.notes == ["Sold mark in the client's file: SOLD"]  # Calm cow is there already; the sold mark only in the notes
    assert [(h[0], h[4]) for h in a.health] == [(date(2024, 1, 5), "Antibio")]  # only the line the app lacks
    assert (a.vaccinations, a.same) == ([], 1)
    assert [w for _, _, w in p.sold] == ["SOLD"] and "status" not in a.values


def test_new_animals_mothers_calves_and_dead():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["CALF", "1- FEMALE (COW NO. 31)"], ["MEDICINE"]]),
                ("Male Calf of Cw 5 - Champa", [["NAME", "Champa"], ["MEDICINE"]]),
                ("31 (Ketaki)", [["NAME", "Ketaki"], ["MEDICINE"]]),
                ("Mogra", [["NAME", "Mogra"], ["MOTHER'S DETAILS", "Someone (Cow No. 99)"], ["MEDICINE"], ["DEAD"]]),
                ("Tilotama", [["NAME", "Tilotama"], ["MEDICINE", D(2026, 11, 1), None, None, "Tonic"],
                              ["DEAD - 15 Oct 2026"]]))
    new_info = {-1: {"tag": "Cw 5", "sex": "Female"}, -2: {"tag": "Champa", "sex": "Male"},
                -3: {"tag": "Cw 31", "sex": "Female"}, -4: {"tag": "Mogra", "sex": "Female"},
                -5: {"tag": "Tilotama", "sex": "Female"}}
    p = plan(cows, {0: -1, 1: -2, 2: -3, 3: -4, 4: -5}, [], new_info=new_info)
    by = {a.entry.name: a for a in p.animals if a.n >= 0}
    assert by["Champa"].dam == -1 and by["Champa"].values["species"] == "Calf"
    assert by["Champa"].values["source"] == "Born on farm"
    assert by["Ketaki"].dam == -1  # the CALF line of her mother: (COW NO. 31)
    assert by["Mogra"].dam is None and by["Mogra"].values["source"] is None
    assert "Client's file: MOTHER Someone (Cow No. 99)" in by["Mogra"].notes
    assert [text for _, _, text in p.mothers] == ["Someone (Cow No. 99)"]
    assert (by["Mogra"].values["status"], by["Mogra"].values["left_on"]) == ("Dead", None)
    assert by["Tilotama"].values["status"] == "Active"  # a record after the date of death: listed instead
    assert [(e.name, day, what) for e, _, day, what in p.dead] == [("Mogra", None, "dead"),
                                                                   ("Tilotama", date(2026, 10, 15), "records")]


def test_an_animal_in_the_app_keeps_its_status():
    cows = read(("5 (Bakula)", [["NAME", "Bakula"], ["MEDICINE"], ["DEAD - 1 Dec 2026"]]),
                ("7 (Ketaki)", [["NAME", "Ketaki"], ["MEDICINE"], ["SOLD"]]))
    p = plan(cows, {0: 1, 1: 2}, [app_animal(1, "Cw 5", status="Active"), app_animal(2, "Cw 7", status="Sold")])
    assert [what for _, _, _, what in p.dead] == ["kept"]
    assert p.animals[0].notes == ["Client's file: DEAD - 1 Dec 2026"] and p.animals[1].notes == []  # already Sold
    assert all("status" not in a.values for a in p.animals)


def test_the_export_reads_back_as_nothing_new():
    animals = [app_animal(1, "Cw 5", name="Bakula", other_name="Old Gir", breed="Sahiwal", dob=date(2021, 3, 1),
                          birth_time="2:30am", nakshatra="rohini", sire="Vayu",
                          notes="Calm cow\nClient's file: Nakshatra Rohini\nSold mark in the client's file: Cow Sold On 3 Mar. 2024"),
               app_animal(2, "GIR-2", name="Champa", dam_id=1, breed="Other", status="Dead", left_on=date(2026, 10, 15)),
               app_animal(3, "CwK 7", status="Sold")]
    health = {1: [{"date": date(2024, 1, 5), "date_to": date(2024, 1, 9), "kind": "Treatment", "diagnosis": "Fever",
                   "treatment": "Digestol\nAntibio", "vet_name": "Dr. Kale"},
                  {"date": date(2024, 1, 5), "date_to": None, "kind": "Injury", "diagnosis": "Cut", "treatment": None,
                   "vet_name": None},
                  {"date": date(2024, 3, 1), "date_to": None, "kind": "Check-up", "diagnosis": "Leg checked",
                   "treatment": None, "vet_name": None}]}
    vacc = {1: [{"date_given": date(2024, 2, 5), "vaccine": "FMD (Foot and Mouth)", "dose": "FMD dose 2ml",
                 "given_by": None}],
            2: [{"date_given": date(2024, 2, 5), "vaccine": "Anthrax", "dose": "for calves", "given_by": "Camp"}]}
    names = {a["id"]: (a["tag_no"], a["name"]) for a in animals}
    data = ci.cows_workbook(animals, health, vacc, names)
    ws = load_workbook(io.BytesIO(data))["Cw 5 (Bakula)"]
    assert [r[0].value for r in ws.iter_rows() if r[0].value][:5] == ["NAME", "TYPE", "MOTHER'S DETAILS", "FATHERS NAME",
                                                                      "AGE (B.O.D)"]
    cows = ci.read_cows(data, TODAY, "x.xlsx", BREEDS)
    assert cows.problems == []
    have = {}
    for cid, recs in health.items():
        for h in recs:
            for text in (h["treatment"] or "").splitlines() + (h["diagnosis"] or "").splitlines():
                have.setdefault((cid, h["date"]), set()).add(ci.line_key(text))
    done = {(cid, v["date_given"], v["vaccine"]) for cid, vs in vacc.items() for v in vs}
    herd = ci.Herd(animals, {})
    chosen = {n: herd.match(e.match_text).cattle_id for n, e in enumerate(cows.entries)}
    assert sorted(chosen.values()) == [1, 2]  # CwK 7 has nothing but labels: an empty sheet, as in the farm's file
    # the empty "New animal" form at the end (4E) is left out as empty, like CwK 7
    assert [c.title for c in load_workbook(io.BytesIO(data)).worksheets] == ["Cw 5 (Bakula)", "GIR-2 (Champa)", "CwK 7",
                                                                           "New animal"]
    assert cows.empty == ["CwK 7", "New animal"]
    p = ci.plan_cows(cows, chosen, herd, {a["id"]: a for a in animals}, have, done, {})
    assert [(a.entry.label, a.values, a.notes, a.health, a.vaccinations, a.differences, a.dam) for a in p.animals
            if a.values or a.notes or a.health or a.vaccinations or a.differences or a.dam] == []


# ---------------------------------------------------------------- the pages

@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        ids["staff"] = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
                            ("staff", generate_password_hash("staff123"), "Staff", "staff"))
        ids["cw5"] = a.ex("INSERT INTO cattle (tag_no, name, sex, sire, notes) VALUES ('Cw 5', 'Bakula', 'Female', "
                          "'Bijli', 'Calm cow')")
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def upload(b, data, name="Cow Details.xlsx"):
    return b.post("/import/farm", {"format": "cows", "client_file": (io.BytesIO(data), name)},
                  content_type="multipart/form-data")


def nonce_of(r):
    return re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def details_file():
    return cow_book(
        ("5 (Bakula)", [["NAME", "Bakula"], ["FATHERS NAME", "Vayu"], ["AGE", "B.O.D-7 Jan. 2021"],
                        ["MEDICINE", D(2024, 1, 5), None, None, "Digestol 300ml", "Weak"],
                        [None, None, None, None, "Antibio 5ml"], [None, D(2024, 2, 5), None, None, "FMD dose 2ml"],
                        [None, "Cow Sold On 1 Feb. 2025"]]),
        ("Cwk 7 Surabhi", [["NAME", "Surabhi"], ["TYPE", "Khillar"], ["PREGNANCY", "2 times"], ["MEDICINE"]]),
        ("Male Calf of Cw 5 - Champa", [["NAME", "Champa"], ["MEDICINE", D(2025, 3, 1), None, None, "Tonic"]]),
        ("Lotika", [["NAME", "Lotika"], ["AGE", "6 YEARS"], ["MEDICINE"]]),
        ("Calf of Cw 9 (Lotika)", [["NAME", "Lotika"], ["MEDICINE"]]),
        ("Tilotama", [["NAME", "Tilotama"], ["MEDICINE"], ["DEAD - 1 Dec 2026"]]))


def test_staff_are_refused(farm):
    b = login(farm["a"], "staff", "staff123")
    assert b.get("/import/farm/cows.xlsx").status_code == 403
    assert upload(b, details_file()).status_code == 403


def test_the_cow_details_file_summary_confirm_once_and_again(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    nonce = nonce_of(upload(b, details_file()))
    page = text(b.get(f"/import/farm/{nonce}"))  # no questions: 5 is Cw 5, three clearly new, Lotika twice unsure
    assert "Check the import: Cow Details" in page and "Which animal is this?" not in page
    diffs = page.split('<details class="diffs" id="different">')[1].split("</details>")[0]  # closed, no ticks
    assert "Different from the app (1)" in diffs and "checked" not in diffs and "Father (sire / semen)" in diffs
    assert "3 new animals" in page and "3 new records" in page and "2 names left out (0 records)" in page
    assert "1 new animal has no sex in the file" in page
    assert q(a, "SELECT count(*) AS n FROM health_records", one=True)["n"] == 0  # nothing saved yet

    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "3 records saved" in done and "3 new animals added" in done
    cow = q(a, "SELECT * FROM cattle WHERE id=%s", (farm["cw5"],), one=True)
    assert (cow["sire"], cow["dob"], cow["status"]) == ("Bijli", date(2021, 1, 7), "Active")  # filled, kept, not Sold
    assert cow["notes"] == "Calm cow\nSold mark in the client's file: Cow Sold On 1 Feb. 2025"
    rows = {r["tag_no"]: r for r in q(a, "SELECT * FROM cattle")}
    assert (rows["Champa"]["dam_id"], rows["Champa"]["sex"], rows["Champa"]["species"]) == (farm["cw5"], "Male", "Calf")
    assert (rows["CwK 7"]["breed"], rows["CwK 7"]["sex"]) == ("Khillar", "Female")
    assert (rows["Tilotama"]["status"], rows["Tilotama"]["left_on"], rows["Tilotama"]["sex"]) == (
        "Dead", date(2026, 12, 1), "Female")
    assert "Lotika" not in rows  # two sheets with one name: left out, never guessed
    assert f'/cattle/{rows["Tilotama"]["id"]}' in done.split('id="please-check"')[1].split("</div>")[0]
    left = done.split('id="left-out"')[1].split("</details>")[0]
    assert left.count('<p class="small">Two sheets have this name, so it is not guessed.') == 2
    assert "Cw 5: Father (sire / semen) is Bijli in the app and Vayu in the file; the app keeps its value." in left
    health = q(a, "SELECT cattle_id, date, kind, treatment, diagnosis FROM health_records ORDER BY date")
    assert [(h["cattle_id"], h["date"], h["treatment"], h["diagnosis"]) for h in health] == [
        (farm["cw5"], date(2024, 1, 5), "Digestol 300ml\nAntibio 5ml", "Weak"),
        (rows["Champa"]["id"], date(2025, 3, 1), "Tonic", None)]
    assert [(v["vaccine"], v["dose"]) for v in q(a, "SELECT * FROM vaccinations")] == [("FMD (Foot and Mouth)",
                                                                                          "FMD dose 2ml")]
    again = text(b.post(f"/import/farm/{nonce}/confirm", follow_redirects=True))
    assert "This file has already been imported." in again

    before = (q(a, "SELECT count(*) AS n FROM health_records", one=True)["n"], cow["notes"])
    nonce = nonce_of(upload(b, details_file()))  # the same file again: the new animals are found by their tags
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "0 new records" in page and "0 new animals" in page
    b.post(f"/import/farm/{nonce}/confirm")
    after = q(a, "SELECT * FROM cattle WHERE id=%s", (farm["cw5"],), one=True)
    assert (q(a, "SELECT count(*) AS n FROM health_records", one=True)["n"], after["notes"]) == before


def test_the_exported_file_imports_as_nothing_new(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    r = b.get("/import/farm/cows.xlsx")
    assert r.status_code == 200 and r.mimetype == bulk_io.XLSX
    sheets = load_workbook(io.BytesIO(r.get_data())).sheetnames
    assert "Cw 5 (Bakula)" in sheets and "Champa (Champa)" in sheets and "Tilotama (Tilotama)" in sheets
    count = lambda: [q(a, f"SELECT count(*) AS n FROM {t}", one=True)["n"] for t in  # noqa: E731
                     ("cattle", "health_records", "vaccinations")]
    before, notes = count(), [r["notes"] for r in q(a, "SELECT notes FROM cattle ORDER BY id")]
    nonce = nonce_of(upload(b, r.get_data(), "cow-details.xlsx"))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "Check the import: Cow Details" in page and "0 new records" in page and "0 new animals" in page
    assert "left out" not in page.split("Only what the app")[0]  # every sheet found by its tag
    b.post(f"/import/farm/{nonce}/confirm")
    assert count() == before and [r["notes"] for r in q(a, "SELECT notes FROM cattle ORDER BY id")] == notes


def test_a_tag_that_reads_like_a_calf_title_is_found_by_the_tag():
    herd = ci.Herd([{"id": 4, "tag_no": "Calf of Cw Tarini", "name": "Female Calf", "dam_id": None},
                    {"id": 5, "tag_no": "7", "name": None, "dam_id": None}], {})
    assert herd.match(ci.milk_heading("Calf of Cw Tarini", "Female Calf")).cattle_id == 4  # the export's title
    assert herd.match("7").cattle_id is None  # a tag that is only a number is still not the farm's Cw 7


# ---------------------------------------------------------------- step 3B: nakshatra spellings, sex buttons, sold marks

@pytest.mark.parametrize("written, key", [("Hast", "hasta"), ("Mul", "mula"), ("Shattaraka", "shatabhisha"),
                                          ("Mrugshirsh", "mrigashira"), ("Pushy", "pushya"),
                                          ("Uttar Bhadrapada", "uttara_bhadrapada"), ("Purva Falguni", "purva_phalguni"),
                                          ("Jeshtha", "jyeshtha"), ("Dhanishtha", "dhanishta")])
def test_the_clients_nakshatra_spellings_are_read(written, key):
    e, cows = one(["NAME", "Bakula"], ["AGE", f"B.O.D-7 Jan. 2023, Time: 2:30am, Nakashatra: {written}."], ["MEDICINE"])
    assert (e.nakshatra, e.nakshatra_unclear, cows.problems) == (key, False, [])
    e, cows = one(["NAME", "Bakula"], ["NAKSHATRA", written], ["MEDICINE"])  # under its own label
    assert (e.nakshatra, cows.problems) == (key, [])


@pytest.mark.parametrize("written", ["Chaitra", "Bhadrapada", "Ashvat", "Uttara", "Magh"])
def test_an_unclear_nakshatra_is_listed_and_not_guessed(written):
    """Chaitra is a month (Chitra?), Bhadrapada lacks Purva or Uttara: never read as one, and no nakshatra is worked
    out from the birth date either, as that could contradict the client's word."""
    e, cows = one(["NAME", "Bakula"], ["AGE", f"B.O.D-7 Jan. 2023, Nakashatra: {written}."], ["MEDICINE"])
    assert (e.nakshatra, e.nakshatra_unclear, e.dob) == (None, True, date(2023, 1, 7))
    assert [m.text for m in cows.problems] == ["Sheet {sheet}: the nakshatra {value} is not clear; it is kept in the "
                                                "notes and not saved."]
    assert cows.problems[0].values["value"] == written and f"Client's file: Nakshatra {written}" in e.notes
    p = plan(cows, {0: -1}, [], new_info={-1: {"tag": "Cw 5", "sex": "Female"}})
    assert p.animals[0].values["nakshatra"] is None
    mine = app_animal(1, "Cw 5", name="Bakula")  # an animal in the app without a birth date: nothing filled either
    assert "nakshatra" not in plan(cows, {0: 1}, [mine]).animals[0].values


def test_the_sold_mark_rule_reads_back_what_it_writes():
    notes = "Calm cow\n" + ci.sold_note("Sale to Patil") + "\nClient's file: HISTORY Her calf sold to Patil"
    assert ci.sold_marks(notes) == ["Sale to Patil"] and ci.sold_marks(None) == []
    cond, arg = ci.sold_note_sql()
    assert "LIKE %s" in cond and arg == "%\nSold mark in the client's file: %"


def sex_file():
    return cow_book(("Gomati", [["NAME", "Gomati"], ["MEDICINE"]]),
                    ("Male Calf of Cw 5 - Nandu", [["NAME", "Nandu"], ["MEDICINE"]]),
                    ("Kapila", [["NAME", "Kapila"], ["MEDICINE"]]),
                    ("Savitri", [["NAME", "Savitri"], ["PREGNANCY", "1 time"], ["MEDICINE"]]))


def test_a_new_animal_without_a_sex_in_the_file_is_female_and_listed_to_check(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    nonce = nonce_of(upload(b, sex_file()))
    page = text(b.get(f"/import/farm/{nonce}"))
    assert "4 new animals" in page and "2 new animals have no sex in the file: they are saved as Female." in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    rows = {r["tag_no"]: r for r in q(a, "SELECT id, tag_no, sex FROM cattle")}
    assert [rows[t]["sex"] for t in ("Gomati", "Nandu", "Kapila", "Savitri")] == ["Female", "Male", "Female", "Female"]
    check = done.split('id="please-check"')[1].split("</div>")[0]
    assert re.findall(r">(\w+)</a>", check) == ["Gomati", "Kapila"]  # Nandu: a male calf; Savitri: PREGNANCY


def test_the_sold_filter_shows_exactly_the_animals_the_import_listed_as_sold(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    data = cow_book(("Cw 21 (Sita)", [["NAME", "Sita"], ["MEDICINE"], ["SOLD"]]),
                    ("Cw 22 (Rama)", [["NAME", "Rama"], ["MEDICINE", None, "Cow Sold On 3 Mar. 2024"]]),
                    ("Cw 23 (Gita)", [["NAME", "Gita"], ["MEDICINE"], ["SOLD", "Sale to Patil"]]),
                    ("Cw 24 (Mira)", [["NAME", "Mira"], ["HISTORY", "Her calf sold to Patil"],
                                      ["NOTES", "Calf sold in 2024"], ["MEDICINE"]]))
    nonce = nonce_of(upload(b, data))
    listed = {"21", "22", "23"}  # the import's sold marks: SOLD, "Cow Sold On", SOLD Sale to; not a calf sold
    b.post(f"/import/farm/{nonce}/confirm")
    page = text(b.get("/cattle/status?sold=1"))
    shown = set(re.findall(r"<b>Cw (\d+)</b>", page))
    # the same rule: also "Sale to" without the word sold, never a calf sold (Cw 5: its mark came in an earlier file)
    assert shown == listed | {"5"}
    assert "In the client's file: SOLD Sale to Patil" in page and "Calf sold" not in page
    with a.app.app_context():
        a.ex("UPDATE cattle SET status='Sold' WHERE tag_no='Cw 21'")
    assert set(re.findall(r"<b>Cw (\d+)</b>", text(b.get("/cattle/status?sold=1")))) == {"5", "22", "23"}  # Active only
