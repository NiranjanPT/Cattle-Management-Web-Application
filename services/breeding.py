"""Breeding reminders after a service (insemination): when to watch for heat, check for pregnancy and dry off.

Every day and month count is in the settings block below; change them here and nowhere else.
Reminders are not stored: they are worked out from an animal's latest breeding record each time a page
is drawn, so editing the service date or the Pregnancy field in the breeding form moves them too.
The answers given on a reminder (heat seen or not, pregnant or not, drying off done) are saved on the
breeding record itself: heat_result, heat_checked_on, heat_watch_from, pregnancy_checked_on,
dry_off_started_on, dried_off_on.

No database access and no clock here: the caller passes the record and "today" (farm time, Asia/Kolkata).
"""
from calendar import monthrange
from datetime import timedelta

# ---------------------------------------------------------------- settings: days after the service date
HEAT_WATCH_FROM = 18        # watch for heat every day from day 18 ...
HEAT_WATCH_TO = 23          # ... to day 23
HEAT_MAIN_DAY = 21          # the day she is most likely to come back into heat if not pregnant
CYCLE_DAYS = 21             # length of a heat cycle: an open animal is watched again 21 days later
PREG_CHECK_DAY = 28         # pregnancy check
DRY_OFF_START_MONTHS = 6    # months after the service: start drying off (month 6 to 7)
DRY_COMPLETE_MONTHS = 7     # completely dry, stop milking (month 7 until calving, about month 9)
GESTATION_DAYS = {"Buffalo": 310}  # days from service to calving, by animal type ...
DEFAULT_GESTATION_DAYS = 283       # ... and for every other type (about 9 months)
MILKING_RECENT_DAYS = 7     # a cow is "milking" when she has milk recorded in the last 7 days (today included)
CALF_MONTHS = 12            # a calf: born less than 12 months ago (or, without a birth date, of type Calf)

# the quick filters of the cattle register, in the order shown (labels translated in i18n.MR).
# The rules themselves are SQL, in app.py (_cattle_query); only active females who have calved can be
# Milking or Dry, and a cow marked completely dry (dried_off_on) is not Milking until she calves again.
# A heifer is an active female who is not a calf and has never calved; a calf is any active animal under CALF_MONTHS.
# The stages overlap (a milking cow can be pregnant, so can a heifer) and males past calfhood are in none.
STAGES = {"pregnant": "Pregnant", "milking": "Milking|cow", "pregnant_milking": "Pregnant + Milking", "dry": "Dry",
          "heifer": "Heifers", "calf": "Calves"}

# reminder kinds, and the text shown for each (translated in i18n.MR)
HEAT, PREG_CHECK, DRY_START, DRY_FULL = "heat", "pregnancy", "dry_start", "dry_full"
TITLES = {HEAT: "Watch for heat", PREG_CHECK: "Pregnancy check due", DRY_START: "Start drying off",
          DRY_FULL: "Completely dry, stop milking"}
# an animal's breeding status, and how it is shown ("Open" alone already means "not done yet" for tasks)
STATUS_LABELS = {"Inseminated": "Inseminated", "Pregnant": "Pregnant", "Open": "Open (not pregnant)",
                 "Calved": "Calved"}
DRY_LABELS = ("Drying off", "Dry")
REINSEMINATE = "Re-inseminate"  # title of the task added when heat is seen after a service


def gestation_days(species):
    return GESTATION_DAYS.get(species or "", DEFAULT_GESTATION_DAYS)


def milking_since(today):
    """The first day that counts as recent milk: MILKING_RECENT_DAYS days ending today."""
    return today - timedelta(days=MILKING_RECENT_DAYS - 1)


def calf_since(today):
    """Animals born on or after this day are calves."""
    return add_months(today, -CALF_MONTHS)


def add_months(d, n):
    """d plus n calendar months; the day is clamped to the month's end (31 Jan + 1 month = 28/29 Feb)."""
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(d.day, monthrange(y, m)[1]))


def _open_anchor(b, today):
    """The start of the heat cycle an open (not pregnant) animal is being watched in.

    Counted from heat_watch_from (set when a pregnancy check said Not pregnant), or one cycle after the
    service when the record was set to Not pregnant by hand. A window that has passed rolls on a whole
    cycle at a time, so an open animal never shows a pile of missed windows.
    """
    anchor = b.get("heat_watch_from") or b["date"] + timedelta(days=CYCLE_DAYS)
    while anchor + timedelta(days=HEAT_WATCH_TO) < today:
        anchor += timedelta(days=CYCLE_DAYS)
    return anchor


def heat_anchor(b, today):
    """The start of the heat cycle being watched now: the service date, or for an open animal its cycle."""
    return b["date"] if b["pregnancy"] == "Pending" else _open_anchor(b, today)


def _reminder(kind, due, today, overdue_after=None, **extra):
    late_from = overdue_after or due
    return {"kind": kind, "title": TITLES[kind], "due": due, "overdue": today > late_from,
            "today": today == due, **extra}


def reminders_for(b, today):
    """The reminders due on or before `today` for one breeding record (a dict with the breedings columns).

    Only call it for an animal's latest record, and only for an active female: the caller filters those.
    """
    if b.get("actual_calving"):
        return []
    served, status, out = b["date"], b["pregnancy"], []
    day = lambda n: served + timedelta(days=n)  # noqa: E731
    if status == "Pending":
        check = day(PREG_CHECK_DAY)
        # heat watch, days 18-23; still shown (overdue) when nobody answered, until the pregnancy check is due
        if b.get("heat_result") is None and day(HEAT_WATCH_FROM) <= today < check:
            out.append(_reminder(HEAT, day(HEAT_MAIN_DAY), today, overdue_after=day(HEAT_WATCH_TO),
                                 day_no=(today - served).days, main=today == day(HEAT_MAIN_DAY),
                                 window=(day(HEAT_WATCH_FROM), day(HEAT_WATCH_TO))))
        if today >= check:
            out.append(_reminder(PREG_CHECK, check, today, day_no=(today - served).days))
    elif status == "Confirmed":
        start, full = add_months(served, DRY_OFF_START_MONTHS), add_months(served, DRY_COMPLETE_MONTHS)
        if not b.get("dry_off_started_on") and not b.get("dried_off_on") and today >= start:
            out.append(_reminder(DRY_START, start, today))
        if not b.get("dried_off_on") and today >= full:
            out.append(_reminder(DRY_FULL, full, today))
    elif status == "Not pregnant" and b.get("heat_result") != "Heat":
        anchor = _open_anchor(b, today)
        first, main, last = (anchor + timedelta(days=n) for n in (HEAT_WATCH_FROM, HEAT_MAIN_DAY, HEAT_WATCH_TO))
        if first <= today:
            out.append(_reminder(HEAT, main, today, overdue_after=last, day_no=(today - served).days,
                                 main=today == main, window=(first, last), open=True))
    return out


def status_of(b, today):
    """The animal's breeding status from its latest record: (status, detail) or None if it has no record.

    status is Inseminated, Pregnant, Open or Calved (translated in i18n.MR)."""
    if b is None:
        return None
    if b.get("actual_calving"):
        out = {"status": "Calved", "since": b["actual_calving"]}
    elif b["pregnancy"] == "Confirmed":
        dry = ("Dry" if b.get("dried_off_on") else "Drying off" if b.get("dry_off_started_on") else None)
        calving = b.get("expected_calving")
        out = {"status": "Pregnant", "calving": calving, "dry": dry,
               "days_to_go": (calving - today).days if calving else None}
    elif b["pregnancy"] == "Not pregnant":
        out = {"status": "Open"}
    else:
        out = {"status": "Inseminated", "since": b["date"], "day_no": (today - b["date"]).days}
    return {**out, "label": STATUS_LABELS[out["status"]]}
