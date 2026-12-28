"""The rules before saving (services/checks.py), without the database: the forms and the imports use the same."""
from datetime import date
from decimal import Decimal as D

import pytest

from services import checks

TODAY = date(2026, 12, 27)
LABELS = {"weight_kg": "Weight (kg)", "dob": "Date of birth", "purchase_date": "Purchase date",
          "a2_test_date": "A2 test date", "dam_id": "Mother (dam)", "sire": "Father (sire / semen)"}
MILK = [("date", "Date", "date", None), ("session", "Session", "select", ["Morning", "Evening"]),
        ("litres", "Litres", "number", None), ("notes", "Notes", "textarea", None)]
VACC = [("date_given", "Date given", "date", None), ("vaccine", "Vaccine", "select", ["FMD (Foot and Mouth)"]),
        ("next_due", "Next due", "date", None), ("cost", "Cost (₹)", "number", None)]
FEED = [("date", "Date", "date", None), ("feed_type", "Feed", "select", ["Green fodder"]),
        ("quantity_kg", "Quantity (kg)", "number", None)]
BREED = [("date", "Service date", "date", None), ("method", "Method", "select", ["Artificial insemination"]),
         ("pregnancy", "Pregnancy", "select", ["Pending", "Confirmed", "Not pregnant"]),
         ("actual_calving", "Actual calving", "date", None)]


def fields(problems):
    return {f for f, _ in problems}


def texts(problems):
    return [m.text.format(**m.values) for _, m in problems]


@pytest.mark.parametrize("a, b", [("GIR-001", "gir-001 "), ("GIR 001", "gir001"), ("Gir-1", "GIR-1")])
def test_tags_are_the_same_ignoring_case_and_spaces(a, b):
    assert checks.norm_tag(a) == checks.norm_tag(b)


def test_different_tags_stay_different():
    assert checks.norm_tag("GIR-001") != checks.norm_tag("GIR-010")


def test_cattle_blank_values_are_fine():
    assert checks.cattle_problems({}, TODAY, LABELS, self_tag="NEW-1") == []


@pytest.mark.parametrize("vals, field", [
    ({"weight_kg": D(0)}, "weight_kg"), ({"weight_kg": D("-5")}, "weight_kg"),
    ({"dob": date(2026, 12, 28)}, "dob"), ({"purchase_date": date(2030, 1, 1)}, "purchase_date"),
    ({"a2_test_date": date(2027, 1, 1)}, "a2_test_date")])
def test_cattle_wrong_values(vals, field):
    assert fields(checks.cattle_problems(vals, TODAY, LABELS, self_tag="NEW-1")) == {field}


def test_cattle_today_and_positive_weight_are_fine():
    assert checks.cattle_problems({"weight_kg": D("0.5"), "dob": TODAY}, TODAY, LABELS) == []


def test_mother_must_be_a_female_and_not_itself():
    bull = {"id": 4, "sex": "Male", "tag_no": "KHL-4"}
    assert texts(checks.cattle_problems({}, TODAY, LABELS, dam=bull)) == ["Mother (dam): KHL-4 is not a female."]
    me = {"id": 9, "sex": "Female", "tag_no": "GIR-9"}
    assert "can't be its own mother" in texts(checks.cattle_problems({}, TODAY, LABELS, self_id=9, dam=me))[0]
    cow = {"id": 2, "sex": "Female", "tag_no": "GIR-2"}
    assert checks.cattle_problems({}, TODAY, LABELS, self_id=9, dam=cow) == []


def test_father_must_be_a_male_when_he_is_an_animal():
    cow = {"id": 2, "sex": "Female", "tag_no": "GIR-2"}
    assert texts(checks.cattle_problems({"sire": "GIR-2"}, TODAY, LABELS, sire_animal=cow)) == [
        "Father (sire / semen): GIR-2 is not a male."]
    bull = {"id": 4, "sex": "Male", "tag_no": "KHL-4"}
    assert checks.cattle_problems({"sire": "KHL-4"}, TODAY, LABELS, sire_animal=bull) == []
    # a semen straw's number is not an animal: kept as written
    assert checks.cattle_problems({"sire": "Gir semen GS-118"}, TODAY, LABELS) == []


def test_an_animal_cant_be_its_own_father():
    assert "can't be its own father" in texts(checks.cattle_problems({"sire": "gir 9"}, TODAY, LABELS,
                                                                     self_tag="GIR9"))[0]


def test_milk_litres_limits():
    good = {"date": TODAY, "session": "Morning", "litres": D("4.5")}
    assert checks.record_problems("milk", MILK, good, TODAY) == []
    assert checks.record_problems("milk", MILK, {**good, "litres": checks.MAX_MILK_LITRES_PER_SESSION}, TODAY) == []
    for bad in (D(0), D("-2"), checks.MAX_MILK_LITRES_PER_SESSION + D("0.5"), D(999)):
        assert fields(checks.record_problems("milk", MILK, {**good, "litres": bad}, TODAY)) == {"litres"}, bad


def test_the_milk_limit_is_one_constant():
    assert checks.MAX_MILK_LITRES_PER_SESSION == 50


def test_no_future_dates_for_things_done():
    assert fields(checks.record_problems("milk", MILK, {"date": date(2030, 1, 1), "session": "Morning",
                                                        "litres": D(2)}, TODAY)) == {"date"}
    assert fields(checks.record_problems("breeding", BREED, {"date": TODAY, "method": "Artificial insemination",
                                                             "pregnancy": "Pending",
                                                             "actual_calving": date(2027, 2, 1)}, TODAY)) == {
        "actual_calving"}


def test_next_due_may_be_in_the_future_but_not_before_the_date_given():
    ok = {"date_given": TODAY, "vaccine": "FMD (Foot and Mouth)", "next_due": date(2027, 6, 1)}
    assert checks.record_problems("vaccinations", VACC, ok, TODAY) == []
    assert checks.record_problems("vaccinations", VACC, {**ok, "next_due": TODAY}, TODAY) == []
    assert fields(checks.record_problems("vaccinations", VACC, {**ok, "next_due": date(2026, 1, 1)}, TODAY)) == {
        "next_due"}


def test_feed_quantity_more_than_0():
    base = {"date": TODAY, "feed_type": "Green fodder"}
    assert fields(checks.record_problems("feeding", FEED, {**base, "quantity_kg": D(0)}, TODAY)) == {"quantity_kg"}
    assert checks.record_problems("feeding", FEED, {**base, "quantity_kg": D("0.5")}, TODAY) == []


def test_choices_and_missing_pregnancy():
    base = {"date": TODAY, "method": "Artificial insemination"}
    assert texts(checks.record_problems("breeding", BREED, base, TODAY)) == ["Choose the pregnancy status."]
    assert fields(checks.record_problems("breeding", BREED, {**base, "pregnancy": "=1+1"}, TODAY)) == {"pregnancy"}
    # a task's free-text vaccine is kept
    assert checks.record_problems("vaccinations", VACC, {"date_given": TODAY, "vaccine": "Booster X"}, TODAY) == []


def test_costs_cant_be_negative():
    assert fields(checks.record_problems("vaccinations", VACC, {"date_given": TODAY, "vaccine": "FMD (Foot and Mouth)",
                                                                "cost": D(-1)}, TODAY)) == {"cost"}


@pytest.mark.parametrize("vals, field", [
    ({"name": "", "price": D(10), "stock": D(1), "category": "Milk"}, "name"),
    ({"name": "Ghee", "price": D(0), "stock": D(1), "category": "Milk"}, "price"),
    ({"name": "Ghee", "price": D(-10), "stock": D(1), "category": "Milk"}, "price"),
    ({"name": "Ghee", "price": D(10), "stock": D(-5), "category": "Milk"}, "stock"),
    ({"name": "Ghee", "price": D(10), "stock": D(1), "category": "Not a category"}, "category")])
def test_product_rules(vals, field):
    assert fields(checks.product_problems(vals, ["Milk", "Ghee"])) == {field}


def test_a_good_product_and_stock_0():
    assert checks.product_problems({"name": "Ghee", "price": D("0.01"), "stock": D(0), "category": "Ghee"},
                                   ["Ghee"]) == []


def test_reading_numbers_and_dates():
    assert checks.parse_number("1,200.50") == (D("1200.50"), None)
    assert checks.parse_number("") == (None, None)
    assert checks.parse_number("abc") == (None, "bad")
    assert checks.parse_day("2026-12-27") == (TODAY, None)
    assert checks.parse_day("2024-13-45") == (None, "bad")
    assert checks.parse_day(None) == (None, None)
