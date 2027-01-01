"""The farm's own milk file (services/client_io.py): reading its layout, matching its names to animals, what an import
would add, and the same layout written back. Small workbooks with made-up animals, no database."""
import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook

from services import bulk_io
from services import client_io as ci

TODAY = date(2026, 12, 10)
D1, D2, D3 = datetime(2026, 12, 1), datetime(2026, 12, 2), datetime(2026, 12, 3)


def book(rows, sheet="Each Cow Vertical", before=("Milk Print",)):
    """An .xlsx from rows of cell values (row 1 first), on a sheet after other sheets of the farm's file."""
    wb = Workbook()
    wb.active.title = before[0]
    wb.active.append(["Milk", "print", "page"])
    ws = wb.create_sheet(sheet)
    for r in rows:
        ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def read(rows, today=TODAY):
    return ci.read_milk(book(rows), today)


def values(block):
    return [(r.day.day, r.session[0], r.litres) for r in block.records]


# Columns: A empty, B Date, then the blocks, then the day totals. As in the farm's file, some headings are missing.
LAYOUT = [
    [None, "Date", "Cow 1", None, None, None, "Cw 2", None, "K 3", None, None, "Bakula", None, None, "MT", "ET", "T Collection"],
    #           C    D    E    F (no heading: Cw 2's morning)  G    H    I, J, K (no M/E/T)   L    M    N (no T: total)
    [None, None, "M", "E", "T", None, "E", "T", None, None, None, "M", "E", None],
    [None, D1, 2.5, 3, 5.5, 1.2, 1.3, 2.5, 4, 5, 9, 2, 2.25, 4.25, 9.7, 11.55, 21.25],
    [None, D2, 2.6, 0, 2.6, 1.1, 1.4, 2.5, 4.1, 5.1, 9.2, 2.1, 2.3, 4.4, 9.9, 8.8, 18.7],
]


def test_blocks_are_found_by_their_shape_also_with_missing_headings():
    milk = read(LAYOUT)
    assert milk.sheet == "Each Cow Vertical"
    assert [(b.label, b.cols) for b in milk.blocks] == [
        ("Cow 1", {"Morning": 2, "Evening": 3}),
        ("Cw 2", {"Morning": 5, "Evening": 6}),   # the name over E: its morning is the column before
        ("K 3", {"Morning": 8, "Evening": 9}),    # no M / E / T at all: M, E, T in order
        ("Bakula", {"Morning": 11, "Evening": 12}),
    ]
    assert values(milk.blocks[0]) == [(1, "M", Decimal("2.500")), (1, "E", Decimal("3.000")), (2, "M", Decimal("2.600"))]
    assert values(milk.blocks[1])[:2] == [(1, "M", Decimal("1.2")), (1, "E", Decimal("1.3"))]
    assert milk.zeros == 1 and milk.problems == []  # Bakula's column N is her total without a heading: not read, no problem
    assert len(milk.records) == 15  # the T columns and the day totals are never read


def test_a_column_of_numbers_under_no_name_is_a_problem():
    rows = [r[:] for r in LAYOUT]
    rows[3][13] = 7  # Bakula's unheaded column is no longer M + E on 2 December
    problems = read(rows).problems
    assert [(p.text, p.values["col"]) for p in problems] == [
        ("Sheet {sheet}, column {col}: numbers under no animal's name; they are not read.", "N")]


def test_zero_blank_and_words_are_no_record_and_a_mistyped_number_is_a_problem():
    rows = [LAYOUT[0], LAYOUT[1],
            [None, D1, 0, "0", None, "closed", " ", None, "Start", "2.5", None, 2.4260000000000002, "1..45"],
            [None, D2, 60, 50, None, None, -1, None, None, None, None, None, None]]
    milk = read(rows)
    assert (milk.zeros, milk.words, milk.unreadable, milk.over) == (2, 2, 2, 1)
    assert [(b.label, values(b)) for b in milk.blocks if b.records] == [
        ("Cow 1", [(2, "E", Decimal("50"))]),   # 50 L is allowed, more is not
        ("K 3", [(1, "E", Decimal("2.5"))]),    # a number typed as text
        ("Bakula", [(1, "M", Decimal("2.426"))])]
    shown = [(p.values["cell"], p.values.get("value")) for p in milk.problems]
    assert shown == [("M3", "1..45"), ("C4", "60"), ("G4", "-1")]
    assert milk.problems[1].values["session"] == "Morning" and milk.problems[0].values["date"] == "2026-12-01"


def test_days_after_today_and_rows_without_a_date_are_not_read():
    rows = [LAYOUT[0], LAYOUT[1], LAYOUT[2], [None, datetime(2026, 12, 11), 9, 9],  # tomorrow: prefilled, not read
            [None, None, None, None], [None, None, 4, None]]  # an empty prefilled row, then milk without a date
    milk = read(rows)
    assert {r.day for r in milk.records} == {date(2026, 12, 1)} and milk.later == 2
    assert [p.values["cell"] for p in milk.problems] == ["B6"]


def test_a_value_far_above_both_neighbours_is_suspicious():
    days = [[None, datetime(2026, 11, d), v] for d, v in zip(range(1, 7), [2, 2.2, 9, 2.1, 2, 20])]
    milk = read([["", "Date", "Cow 1", None, None, "MT"], [None, None, "M", "E", "T"]] + days)
    assert milk.blocks[0].suspicious == {"2026-11-03|Morning"}  # 20 on the last day has no day after it


def test_a_workbook_without_the_milk_layout_is_refused():
    with pytest.raises(bulk_io.FileProblem) as e:
        ci.read_milk(book([["Tag number", "Date", "Litres"], ["GIR-1", D1, 5]]), TODAY)
    assert e.value.msgs[0].text.startswith("This is not the farm's milk file")
    with pytest.raises(bulk_io.FileProblem):
        ci.read_milk(b"not a zip", TODAY, "milk.xlsx")
    with pytest.raises(bulk_io.FileProblem):
        ci.read_milk(book(LAYOUT), TODAY, "milk.csv")


@pytest.mark.parametrize("text, tag, name", [
    ("Cow 5", "Cw 5", None), ("Cow5", "Cw 5", None), ("Cw 5", "Cw 5", None), ("CW 05", "Cw 5", None),
    ("5", "Cw 5", None), ("5 (Bakula)", "Cw 5", "Bakula"), ("5 - Bakula", "Cw 5", "Bakula"), ("Cw-5 -Bakula", "Cw 5", "Bakula"),
    ("Cwk 5", "CwK 5", None), ("Cw K 5", "CwK 5", None), ("CW K5", "CwK 5", None), ("K 5", "CwK 5", None),
    ("Khillar 5", "CwK 5", None), ("Cow 5 (123456)", "Cw 5", None), ("Mogra", None, "Mogra"), ("Mohini-Gir", None, "Mohini-Gir"),
    ("Yamuna 41", None, "Yamuna 41"),
])
def test_names_in_the_files_are_read_into_two_number_series(text, tag, name):
    lab = ci.parse_label(text)
    assert (lab.tag, lab.name) == (tag, name)


def test_a_calf_is_read_with_its_mother():
    lab = ci.parse_label("Calf of Cw 5 (Champa)")
    assert (lab.name, lab.mother.tag) == ("Champa", "Cw 5")


def herd(remembered=None):
    animals = [{"id": 1, "tag_no": "cw 5", "name": "Bakula", "dam_id": None},
               {"id": 2, "tag_no": "5", "name": "Ketaki", "dam_id": None},          # only a number: not the farm's Cw 5
               {"id": 3, "tag_no": "CwK 7", "name": "Surabhi", "dam_id": None},
               {"id": 4, "tag_no": "GIR-1", "name": "Meera", "dam_id": None},
               {"id": 5, "tag_no": "GIR-2", "name": "Meera", "dam_id": None},       # names repeat
               {"id": 6, "tag_no": "GIR-3", "name": "Champa", "dam_id": 1},
               {"id": 7, "tag_no": "GIR-4", "name": "Champa", "dam_id": 4}]
    return ci.Herd(animals, remembered or {})


@pytest.mark.parametrize("text, cid, how", [
    ("Cow 5", 1, "number"), ("CW 05 (Bakula)", 1, "number"), ("K 7", 3, "number"), ("Khillar 7", 3, "number"),
    ("GIR-1", 4, "tag"), ("GIR-1 (Meera)", 4, "tag"), ("Ketaki", 2, "name"), ("Calf of Cw 5 (Champa)", 6, "calf"),
    ("Meera", None, ""), ("Cow 7", None, ""), ("Cow 9", None, ""), ("Calf of Cw 5", None, ""),
])
def test_which_animal_a_name_means(text, cid, how):
    found = herd().match(text)
    assert (found.cattle_id, found.how) == (cid, how)


def test_a_main_number_with_only_a_k_animal_is_suggested_not_decided():
    found = herd().match("Cow 7")
    assert found.cattle_id is None and found.why == "k" and found.suggestions[0] == 3


def test_a_remembered_name_wins_and_close_spellings_are_suggested():
    assert herd({"mogra": 2}).match("  MOGRA ").cattle_id == 2
    assert herd().match("Bakulaa").suggestions[0] == 1
    assert herd({"mogra": 99}).match("Mogra").cattle_id is None  # a remembered animal that was removed


def test_what_an_import_would_add():
    milk = read(LAYOUT)
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    saved = {(10, d1, "Morning"): Decimal("2.5"), (10, d1, "Evening"): Decimal("3.1")}
    plan = ci.plan_milk(milk, {0: 10, 1: 11, 2: 11, 3: None}, saved)
    assert plan.same == 1 and [(b.label, r.litres, app) for b, r, app in plan.different] == [
        ("Cow 1", Decimal("3"), Decimal("3.1"))]
    assert len(plan.twice) == 4  # Cw 2 and K 3 chosen as one animal: both have milk on both days, both sessions
    assert plan.left_out == 4 and {row[0] for row in plan.new} == {10}
    assert [(b.label, cid, n) for b, cid, n in plan.per_block] == [("Cow 1", 10, 1), ("Cw 2", 11, 0), ("K 3", 11, 0),
                                                                   ("Bakula", None, 0)]


def test_a_suspicious_value_is_saved_only_when_ticked():
    days = [[None, datetime(2026, 11, d), v] for d, v in zip(range(1, 6), [2, 2, 9, 2, 2])]
    milk = read([["", "Date", "Cow 1", None, None, "MT"], [None, None, "M", "E", "T"]] + days)
    assert [r.litres for n, b, r in ci.plan_milk(milk, {0: 1}, {}).held] == [Decimal(9)]
    assert len(ci.plan_milk(milk, {0: 1}, {}).new) == 4
    assert len(ci.plan_milk(milk, {0: 1}, {}, {"0|2026-11-03|Morning"}).new) == 5


def test_the_export_has_the_same_layout_and_reads_back():
    recs = {(1, date(2026, 12, 1), "Morning"): Decimal("2.426"), (1, date(2026, 12, 1), "Evening"): Decimal("3"),
            (4, date(2026, 12, 2), "Evening"): Decimal("1.5")}
    data = ci.milk_workbook([(1, ci.milk_heading("cw 5", "Bakula")), (4, ci.milk_heading("GIR-1", None))], recs,
                            date(2026, 12, 1), date(2026, 12, 3))
    milk = ci.read_milk(data, TODAY)
    assert [b.label for b in milk.blocks] == ["cw 5 (Bakula)", "GIR-1"]
    assert [herd().match(b.label).cattle_id for b in milk.blocks] == [1, 4]
    assert values(milk.blocks[0]) == [(1, "M", Decimal("2.426")), (1, "E", Decimal(3))]
    assert values(milk.blocks[1]) == [(2, "E", Decimal("1.5"))]
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert [c.value for c in ws[2]][2:5] == ["M", "E", "T"]
    # 4E: T and the day's totals are formulas; MT and ET reach to the column before them (a new cow's columns
    # inserted before MT count too)
    t, mt, et, total = (ws.cell(row=3, column=c).value for c in (5, 9, 10, 11))
    assert t == '=IF(COUNT(C3:D3),SUM(C3:D3),"")' and total == '=IF(COUNT(I3:J3),SUM(I3:J3),"")'
    assert mt == '=IF(COUNT($C3:INDEX($3:$3,COLUMN()-1)),SUMIF($C$2:INDEX($2:$2,COLUMN()-1),"M",$C3:INDEX($3:$3,COLUMN()-1)),"")'
    assert "COLUMN()-2" in et and '"E"' in et
