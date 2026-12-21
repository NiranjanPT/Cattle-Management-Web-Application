"""Milk subscriptions, the rules without the database (services/milk.py): delivery days, the 8:30 PM cutoff in
India time, what a request for tomorrow does, prices by date and the bill's totals."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from services import milk

IST = ZoneInfo("Asia/Kolkata")
D = Decimal
START = date(2026, 12, 1)  # a Tuesday


def terms(frequency="daily", qty="1", anchor=START, weekdays=None, effective_from=START):
    return {"frequency": frequency, "qty": D(qty), "anchor": anchor, "weekdays": weekdays,
            "effective_from": effective_from}


def sub(start=START, end=None):
    return {"start_date": start, "end_date": end}


def delivery_days(t, first=START, n=10):
    return [d.day for d in (first + timedelta(days=i) for i in range(n)) if milk.is_delivery_day(t, d)]


# ------------------------------------------------------------------ frequencies

def test_daily():
    assert delivery_days(terms("daily")) == list(range(1, 11))


def test_every_2_and_every_3_days_count_from_the_start():
    assert delivery_days(terms("every_2")) == [1, 3, 5, 7, 9]
    assert delivery_days(terms("every_3")) == [1, 4, 7, 10]
    assert delivery_days(terms("every_2", anchor=date(2026, 12, 2))) == [2, 4, 6, 8, 10]
    assert not milk.is_delivery_day(terms("daily"), START - timedelta(days=1))  # nothing before the anchor


def test_chosen_weekdays():
    t = terms("weekdays", weekdays=[0, 2, 4])  # Mon, Wed, Fri
    days = [date(2026, 12, d) for d in delivery_days(t, n=14)]
    assert {d.weekday() for d in days} == {0, 2, 4} and len(days) == 6
    assert delivery_days(t, n=7) == [2, 4, 7]  # Wed 2, Fri 4, Mon 7


def test_a_change_of_frequency_counts_again_from_its_date_a_change_of_litres_does_not():
    old = terms("every_2")  # 1, 3, 5, 7...
    assert milk.anchor_for(old, "every_2", date(2026, 12, 6)) == START  # only the litres change: same rhythm
    assert milk.anchor_for(old, "every_3", date(2026, 12, 6)) == date(2026, 12, 6)
    assert milk.anchor_for(None, "daily", date(2026, 12, 6)) == date(2026, 12, 6)


def test_terms_in_force_on_a_day():
    history = [terms("daily", "1"), terms("daily", "2", effective_from=date(2026, 12, 10))]
    assert milk.terms_on(history, date(2026, 12, 9))["qty"] == 1
    assert milk.terms_on(history, date(2026, 12, 10))["qty"] == 2
    assert milk.terms_on(history, date(2026, 11, 30)) is None


# ------------------------------------------------------------------ the cutoff, in India time

@pytest.mark.parametrize("hh, mm, is_open", [(20, 29, True), (20, 30, False), (20, 31, False), (0, 5, True),
                                             (23, 59, False)])
def test_requests_for_tomorrow_close_at_8_30_pm(hh, mm, is_open):
    now = datetime(2026, 12, 19, hh, mm, tzinfo=IST)
    assert milk.requests_open(now) is is_open
    assert milk.request_date(now) == date(2026, 12, 20)
    assert milk.earliest_start(now) == date(2026, 12, 20 if is_open else 21)


def test_the_cutoff_is_farm_time_not_the_servers():
    # 15:01 in London is 20:31 in Sangli: closed, even on a server running in UTC
    london = datetime(2026, 12, 19, 15, 1, tzinfo=ZoneInfo("UTC")).astimezone(IST)
    assert not milk.requests_open(london)


# ------------------------------------------------------------------ what a request does

@pytest.mark.parametrize("regular, wanted, expected", [
    ("2", "1", ("Less", "Accepted")), ("2", "0", ("Skip", "Accepted")), ("2", "3", ("Extra", "Pending")),
    ("0", "1", ("One-time", "Pending")), ("2", "2", None), ("0", "0", None),
])
def test_less_and_skip_are_accepted_more_waits_for_the_owner(regular, wanted, expected):
    assert milk.classify(D(regular), D(wanted)) == expected


def request(kind, qty, status):
    return {"kind": kind, "qty": D(qty), "status": status}


@pytest.mark.parametrize("req, qty, reason", [
    (None, "2", "regular"),
    (request("Less", "1", "Accepted"), "1", "Less"),
    (request("Skip", "0", "Accepted"), "0", "Skip"),
    (request("Extra", "3", "Accepted"), "3", "Extra"),
    (request("Extra", "3", "Declined"), "2", "declined"),
    (request("Extra", "3", "Pending"), "2", "pending"),  # unanswered: the regular milk, as if declined
])
def test_the_planned_quantity(req, qty, reason):
    p = milk.plan_day(sub(), [terms(qty="2")], [], req, START)
    assert (p["qty"], p["reason"]) == (D(qty), reason)


def test_one_time_milk_on_a_day_without_delivery():
    day = START + timedelta(days=1)  # every 2 days: not the 2nd
    t = [terms("every_2", "2")]
    assert milk.plan_day(sub(), t, [], None, day)["qty"] == 0
    assert milk.plan_day(sub(), t, [], request("One-time", "1", "Accepted"), day)["qty"] == 1
    assert milk.plan_day(sub(), t, [], request("One-time", "1", "Declined"), day)["qty"] == 0


def test_no_milk_before_the_start_after_the_end_or_while_paused():
    t = [terms(qty="1")]
    assert milk.plan_day(sub(), t, [], None, START - timedelta(days=1))["reason"] == "not_started"
    assert milk.plan_day(sub(end=date(2026, 12, 5)), t, [], None, date(2026, 12, 6))["reason"] == "stopped"
    away = [{"from_date": date(2026, 12, 3), "to_date": date(2026, 12, 4)}]
    assert [milk.plan_day(sub(), t, away, None, START + timedelta(days=i))["qty"] for i in range(5)] == [1, 1, 0, 0, 1]
    until_resumed = [{"from_date": date(2026, 12, 3), "to_date": None}]
    assert milk.plan_day(sub(), t, until_resumed, None, date(2027, 1, 1))["reason"] == "paused"
    # a request does not bring milk on a paused day
    assert milk.plan_day(sub(), t, away, request("Extra", "3", "Accepted"), date(2026, 12, 3))["qty"] == 0


# ------------------------------------------------------------------ amounts, prices, the bill

@pytest.mark.parametrize("text, qty", [("1", "1.0"), ("1.5", "1.5"), ("0", "0.0"), (" 2,5 ", "2.5"), ("1.25", None),
                                       ("-1", None), ("abc", None), ("51", None), ("nan", None)])
def test_litres_in_half_litre_steps(text, qty):
    assert milk.parse_qty(text) == (D(qty) if qty else None)


def test_money_is_decimal_to_the_paisa():
    assert milk.amount(D("1.5"), D("92.35")) == D("138.53")  # 138.525 rounds half up
    assert milk.amount(D("1"), None) is None
    assert milk.parse_money("1,499.50") == D("1499.50")
    assert milk.parse_money("10.005") is None and milk.parse_money("0") is None


def test_the_price_valid_on_each_day():
    history = [(date(2026, 12, 1), D("90")), (date(2026, 12, 16), D("95"))]
    assert milk.price_on(history, date(2026, 12, 15)) == 90
    assert milk.price_on(history, date(2026, 12, 16)) == 95
    assert milk.price_on(history, date(2026, 11, 30)) is None


def test_bill_totals_carry_the_unpaid_balance_forward():
    t = milk.bill_totals(D("100"), D("2700"), D("110"), D("2000"))
    assert (t["month"], t["due"]) == (D("2810"), D("910"))


def test_month_picker():
    today = date(2026, 12, 19)
    assert milk.month_of("2026-02", today) == (date(2026, 2, 1), date(2026, 2, 28))
    assert milk.month_of("2026-12", today) == (date(2026, 12, 1), date(2026, 12, 31))
    assert milk.month_of("nonsense", today) == (date(2026, 12, 1), date(2026, 12, 31))


def test_complaints_for_today_and_the_3_days_before():
    assert milk.complaint_window(date(2026, 12, 19)) == (date(2026, 12, 16), date(2026, 12, 19))


# ------------------------------------------------------------------ the My milk calendar

@pytest.mark.parametrize("hh, mm, day, reason", [
    (10, 0, 19, "past"), (10, 0, 20, "today"), (20, 29, 21, None), (20, 30, 21, "cutoff"), (23, 0, 22, None),
    (23, 0, 27, None), (0, 5, 21, None), (10, 0, None, "far"),
])
def test_which_days_a_customer_can_change(hh, mm, day, reason):
    """Tomorrow until 8:30 PM, any later day at any time (up to AHEAD_DAYS), never today or before."""
    now = datetime(2026, 12, 20, hh, mm, tzinfo=IST)
    d = date(2026, 12, day) if day else now.date() + timedelta(days=milk.AHEAD_DAYS + 1)
    assert milk.locked_reason(now, d) == (milk.LOCKED[reason] if reason else None)
    assert milk.can_change(now, d) is (reason is None)
    assert milk.can_change(now, now.date() + timedelta(days=milk.AHEAD_DAYS))


TODAY = date(2026, 12, 10)


@pytest.mark.parametrize("req, pauses, rec, comp, d, state", [
    (None, [], None, None, TODAY, "normal"),
    (None, [], None, None, date(2026, 12, 12), "normal"),
    (request("Less", "1", "Accepted"), [], None, None, date(2026, 12, 12), "changed"),
    (request("Extra", "3", "Accepted"), [], None, None, date(2026, 12, 12), "changed"),
    (request("Extra", "3", "Pending"), [], None, None, date(2026, 12, 12), "waiting"),
    (request("Extra", "3", "Declined"), [], None, None, date(2026, 12, 12), "declined"),
    (request("Skip", "0", "Accepted"), [], None, None, date(2026, 12, 12), "paused"),
    (None, [{"from_date": date(2026, 12, 11), "to_date": date(2026, 12, 13)}], None, None, date(2026, 12, 12), "paused"),
    (None, [], {"qty": D(2)}, None, date(2026, 12, 8), "delivered"),
    (None, [], {"qty": D(0)}, None, date(2026, 12, 8), "not_delivered"),
    (None, [], {"qty": D(2)}, {"status": "Open"}, date(2026, 12, 8), "review"),
    (None, [], {"qty": D(0)}, {"status": "Accepted"}, date(2026, 12, 8), "not_delivered"),
    (request("Skip", "0", "Accepted"), [], None, None, date(2026, 12, 8), "paused"),
    (None, [], None, None, date(2026, 12, 8), "none"),  # a past day with nothing recorded
])
def test_how_a_calendar_day_looks(req, pauses, rec, comp, d, state):
    p = milk.plan_day(sub(), [terms(qty="2")], pauses, req, d)
    assert milk.day_state(p, rec, comp, d, TODAY) == state
    assert state in milk.STATES


def test_a_day_without_delivery_shows_no_milk():
    t = [terms("every_2", "2")]
    d = START + timedelta(days=1)
    assert milk.day_state(milk.plan_day(sub(), t, [], None, d), None, None, d, START) == "none"
    assert milk.day_state(milk.plan_day(sub(), t, [], request("One-time", "1", "Pending"), d), None, None, d,
                          START) == "waiting"


def test_deliveries_in_a_month_for_the_estimate():
    assert [milk.deliveries_per_month(f) for f in ("daily", "every_2", "every_3")] == [30, 15, 10]
    assert milk.deliveries_per_month("weekdays", [0, 2, 4]) == D(90) / 7
