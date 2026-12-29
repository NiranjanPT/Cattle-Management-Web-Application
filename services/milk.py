"""Milk subscriptions: the rules, without the database.

A subscription delivers a regular quantity of one kind of milk (Cow A2, Buffalo: products in the Milk category)
on its delivery days. Its terms (litres and frequency) can change from a chosen date, so each subscription has a
list of terms, one per change; the terms in force on a day are the latest that started on or before it.

A customer can change any coming day's milk (up to AHEAD_DAYS ahead), tomorrow's only until CUTOFF (8:30 PM, farm
time); today and the days before are fixed. Less or Skip is accepted at once; more
milk, or milk on a day that is not a delivery day, waits for the owner. Until the owner accepts it, the regular
quantity applies, so a request nobody answered counts as declined.

Every planned delivery is billed at its planned quantity unless staff mark it otherwise (app.py settles past days
into milk_deliveries). A customer can report a day from the last COMPLAINT_DAYS days as not received.

Litres go in steps of 0.5 and money is Decimal, never float. Labels here are English; the pages translate them.
"""
import re
from bisect import bisect_right
from datetime import date, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CUTOFF = time(20, 30)       # the default: requests for tomorrow until 8:30 PM, India time (Milk Settings changes it)
CUTOFF_TEXT = "8:30 PM"
CUTOFF_EARLIEST, CUTOFF_LATEST, CUTOFF_STEP = time(12, 0), time(23, 30), 5  # what Milk Settings accepts (minutes)
COMPLAINT_DAYS = 3          # a customer can report today and the 3 days before it
AHEAD_DAYS = 90             # how far ahead a customer can change a day on the calendar
MAX_LITRES = Decimal(50)    # per day and subscription: a typing mistake guard
HALF = Decimal("0.5")
CENT = Decimal("0.01")

FREQUENCIES = {"daily": "Daily", "every_2": "Every 2 days", "every_3": "Every 3 days", "weekdays": "Chosen weekdays"}
EVERY = {"daily": 1, "every_2": 2, "every_3": 3}
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun|day"]  # date.weekday() order; "Sun" alone is the sun
SLOTS = ["Morning", "Evening"]
SUB_STATUSES = ["Active", "Paused", "Stopped"]
# "One-time" (saved value): extra milk on a day with no delivery in the plan; it is on the monthly bill, so the page
# calls it "Extra day", apart from a shop order of one-time milk ("One time"), which is paid on delivery
KINDS = {"Less": "Less milk", "Skip": "Skip", "Extra": "Extra milk", "One-time": "Extra day"}
REQUEST_STATUSES = ["Accepted", "Pending", "Declined"]
DELIVERY_STATUSES = ["Delivered", "Not delivered"]
SOURCES = {"Auto": "Planned (not marked)", "Staff": "Marked by staff", "Complaint": "Set by complaint"}
COMPLAINT_STATUSES = ["Open", "Accepted", "Rejected"]
SHOWN = {"Accepted": "Approved", "Declined": "Rejected"}  # the words on the page; the saved values stay
PAY_MODES = ["Cash", "UPI", "Bank"]
NOT_ANSWERED = "Not answered before delivery"  # the remark on a request that was still pending at delivery time

# why a day has the quantity it has (plan_day's "reason"), as the delivery list and the customer show it
REASONS = {"regular": "Regular", "no_delivery": "Not a delivery day", "not_started": "Not started yet",
           "stopped": "Stopped", "paused": "Paused", "Less": "Less milk", "Skip": "Skip", "Extra": "Extra milk",
           "One-time": "Extra day", "pending": "Request pending: regular for now",
           "declined": "Request rejected: regular"}

# what a calendar day looks like (day_state): the word and the icon beside its colour, so colour is never alone
STATES = {"delivered": ("Delivered", "✓"), "changed": ("Changed", "✎"), "paused": ("Paused", "⏸"),
          "waiting": ("Waiting", "⏳"), "declined": ("Rejected", "✕"), "review": ("Under review", "⚠"),
          "not_delivered": ("Not delivered", "✕"), "normal": ("Regular", ""), "none": ("No milk", "")}
LEGEND = ("delivered", "changed", "paused", "waiting", "declined", "review")  # the calendar's key, in this order
# deliveries in a month, for the estimate on the subscribe form (chosen weekdays: 30/7 per weekday)
PER_MONTH = {"daily": 30, "every_2": 15, "every_3": 10}


def parse_qty(text, allow_zero=True):
    """Litres typed in a form: a number in steps of 0.5 up to MAX_LITRES, as a Decimal; None if it isn't one."""
    try:
        qty = Decimal(str(text).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    if not qty.is_finite() or qty < 0 or qty > MAX_LITRES or (qty == 0 and not allow_zero) or (qty * 2) % 1:
        return None
    return qty.quantize(Decimal("0.1"))


def parse_money(text):
    """A rupee amount typed in a form (more than 0, at most 2 decimals), as a Decimal; None if it isn't one."""
    try:
        amount = Decimal(str(text).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0 or amount >= Decimal("10000000000") or amount != amount.quantize(CENT):
        return None
    return amount.quantize(CENT)


def amount(qty, rate):
    """Litres times the rate, to the paisa (half up); None while there is no rate."""
    if rate is None:
        return None
    return (Decimal(qty) * Decimal(rate)).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- the clock: 8:30 PM cutoff, in farm time

def parse_cutoff(text):
    """A cutoff typed on Milk Settings ("18:00"): a time from 12:00 to 23:30 in steps of 5 minutes, else None."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::00)?\s*", text or "")
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    if hour > 23 or minute > 59 or minute % CUTOFF_STEP:
        return None
    t = time(hour, minute)
    return t if CUTOFF_EARLIEST <= t <= CUTOFF_LATEST else None


def requests_open(now, cutoff=CUTOFF):
    """Whether tomorrow's milk can still be changed. `now` is the farm's time (India), never the server's; `cutoff`
    the time set on Milk Settings (app.milk_cutoff)."""
    return now.time() < cutoff


def request_date(now):
    """The day a request made now is for: tomorrow."""
    return now.date() + timedelta(days=1)


def earliest_start(now, cutoff=CUTOFF):
    """The first day a customer's own change (start, new terms, pause, stop) can take effect: tomorrow before the
    cutoff, the day after tomorrow once it has passed."""
    return now.date() + timedelta(days=1 if requests_open(now, cutoff) else 2)


def complaint_window(today):
    """The days a customer can report as not received: (first, last)."""
    return today - timedelta(days=COMPLAINT_DAYS), today


LOCKED = {"past": "This day has passed.", "today": "Today's milk is already on its way.",
          "cutoff": "Changes for tomorrow closed at {time}.",  # the page fills in the cutoff
          "far": "Days more than 90 days ahead cannot be changed yet."}


def locked_reason(now, d, cutoff=CUTOFF):
    """Why the customer can no longer change day d (a LOCKED text, English: the page translates it), or None if
    they can. Any day from earliest_start(now) is open: tomorrow until the cutoff, later days at any time."""
    today = now.date()
    if d < today:
        return LOCKED["past"]
    if d == today:
        return LOCKED["today"]
    if d < earliest_start(now, cutoff):
        return LOCKED["cutoff"]
    if d > today + timedelta(days=AHEAD_DAYS):
        return LOCKED["far"]
    return None


def can_change(now, d, cutoff=CUTOFF):
    return locked_reason(now, d, cutoff) is None


# ---------------------------------------------------------------- delivery days and the planned quantity

def terms_on(terms, d):
    """The terms in force on day d from a subscription's terms sorted by effective_from; None before the first."""
    found = None
    for t in terms:
        if t["effective_from"] <= d:
            found = t
        else:
            break
    return found


def anchor_for(previous, frequency, start):
    """The day a new set of terms counts its frequency from: the previous terms' anchor when the frequency stays the
    same (only the litres change, so an every-2-days rhythm doesn't shift), otherwise the day the change starts."""
    if previous and previous["frequency"] == frequency:
        return previous["anchor"]
    return start


def is_delivery_day(terms, d):
    """Daily; every 2 or 3 days counted from the anchor; or on the chosen weekdays (0 = Monday)."""
    if terms is None or d < terms["anchor"]:
        return False
    if terms["frequency"] == "weekdays":
        return d.weekday() in (terms["weekdays"] or [])
    return (d - terms["anchor"]).days % EVERY[terms["frequency"]] == 0


def paused_on(pauses, d):
    """Whether one of the pauses (from_date to to_date; no to_date: until resumed) covers day d."""
    return any(p["from_date"] <= d and (p["to_date"] is None or d <= p["to_date"]) for p in pauses)


def regular_qty(sub, terms, pauses, d):
    """The day's quantity before any request: (litres, reason, terms in force)."""
    t = terms_on(terms, d)
    if t is None or d < sub["start_date"]:
        return Decimal(0), "not_started", t
    if sub["end_date"] is not None and d > sub["end_date"]:
        return Decimal(0), "stopped", t
    if paused_on(pauses, d):
        return Decimal(0), "paused", t
    if not is_delivery_day(t, d):
        return Decimal(0), "no_delivery", t
    return Decimal(t["qty"]), "regular", t


def plan_day(sub, terms, pauses, request, d):
    """What is delivered on day d: {"qty", "regular", "reason", "terms", "open"}.

    "open": the subscription runs that day (started, not stopped, not paused), so a request can change it.
    An accepted request sets the quantity; a pending or declined one leaves the regular quantity.
    """
    regular, reason, t = regular_qty(sub, terms, pauses, d)
    is_open = reason in ("regular", "no_delivery")
    qty = regular
    if is_open and request is not None:
        if request["status"] == "Accepted":
            qty, reason = Decimal(request["qty"]), request["kind"]
        elif request["status"] == "Pending":
            reason = "pending"
        else:
            reason = "declined"
    return {"qty": qty, "regular": regular, "reason": reason, "terms": t, "open": is_open}


def classify(regular, wanted):
    """A request for `wanted` litres on a day whose regular quantity is `regular` (0 on a non-delivery day):
    (kind, status), or None when it is just the regular quantity."""
    regular, wanted = Decimal(regular), Decimal(wanted)
    if wanted == regular:
        return None
    if regular == 0:
        return "One-time", "Pending"
    if wanted == 0:
        return "Skip", "Accepted"
    if wanted < regular:
        return "Less", "Accepted"
    return "Extra", "Pending"


def day_state(plan, delivery, complaint, d, today):
    """How the calendar shows day d (a key of STATES), first match wins: a report under review; a recorded
    delivery (delivered, or not delivered); paused or skipped; then, for today and later, a request waiting for
    the farm, declined, or accepted (changed); the regular milk; no milk. `plan` is plan_day's answer, `delivery`
    the day's milk_deliveries row (the one the bill shows) and `complaint` its milk_complaints row, or None."""
    if complaint is not None and complaint["status"] == "Open":
        return "review"
    if delivery is not None:
        return "delivered" if delivery["qty"] > 0 else "not_delivered"
    reason = plan["reason"]
    if reason in ("paused", "Skip"):
        return "paused"
    if d < today:
        return "none"  # a past day with no delivery recorded: nothing was billed
    if reason == "pending":
        return "waiting"
    if reason == "declined":
        return "declined"
    if reason in ("Less", "Extra", "One-time"):
        return "changed"
    return "normal" if plan["qty"] > 0 else "none"


def deliveries_per_month(frequency, weekdays=None):
    """About how many deliveries a month a frequency gives, for the subscribe form's estimate."""
    if frequency == "weekdays":
        return Decimal(len(weekdays or [])) * 30 / 7
    return Decimal(PER_MONTH.get(frequency, 0))


def is_more(old, qty, frequency, weekdays):
    """Whether new terms give more milk than the terms `old`: more litres a delivery, or more litres a month. More
    milk waits for the owner's approval; the same or less is done at once. No old terms: more."""
    if old is None:
        return True
    month = lambda q, f, w: Decimal(q) * deliveries_per_month(f, w)  # noqa: E731
    return Decimal(qty) > Decimal(old["qty"]) or \
        month(qty, frequency, weekdays) > month(old["qty"], old["frequency"], old["weekdays"])


def plan_text(last_terms, slot, status):
    """A subscription's plan as one fixed text, litres|frequency|weekdays|slot|status, like 2.0|daily||Morning|Active
    or 1.5|weekdays|0,3|Evening|Paused (milk_plan_requests.plan_before). `last_terms`: the subscription's LAST terms
    row (a change planned for later counts as the plan); status: the saved one, never "paused today". Written when
    the customer asks and again when the owner answers: a different text means the plan was changed since."""
    days = ",".join(str(w) for w in sorted(last_terms["weekdays"] or [])) if last_terms["frequency"] == "weekdays" else ""
    return f"{Decimal(last_terms['qty']):.1f}|{last_terms['frequency']}|{days}|{slot}|{status}"


# ---------------------------------------------------------------- prices and bills

def price_on(history, d):
    """The price valid on day d from [(effective_from, price), ...] sorted by date; None before the first."""
    i = bisect_right([h[0] for h in history], d)
    return history[i - 1][1] if i else None


def month_of(text, today):
    """'2026-12' from a month picker as (first day, last day); this month for anything else."""
    try:
        year, month = (int(x) for x in (text or "").split("-"))
        first = date(year, month, 1)
    except ValueError:
        first = today.replace(day=1)
    if not 2000 <= first.year <= 2100:
        first = today.replace(day=1)
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def bill_totals(opening, milk_total, products_total, paid):
    """The bill's last lines: this month's charges and what is still to pay (unpaid months carry forward)."""
    month_total = Decimal(milk_total) + Decimal(products_total)
    return {"opening": Decimal(opening), "milk": Decimal(milk_total), "products": Decimal(products_total),
            "month": month_total, "paid": Decimal(paid), "due": Decimal(opening) + month_total - Decimal(paid)}


def days(first, last):
    """Every day from first to last."""
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]
