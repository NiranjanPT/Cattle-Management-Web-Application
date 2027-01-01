"""Analytics: sales and cattle for a chosen period, on one admin screen (templates/analytics.html).

No Flask and no clock here: the caller passes `q` (run a query, get a list of dict rows), "today" (farm time, India)
and what it already has from app.py (the cattle register's SQL, the bills' totals, the breeding reminders).
Each aggregate is one query; days are grouped into buckets (day, week, month) here in Python.

Money comes from the rows the Bills tab adds up: milk_deliveries.amount for milk, orders.total for shop orders that
were Delivered, dated COALESCE(expected_delivery, created_at::date) like the bill dates them.
Labels here are English keys; the page translates them.
"""
import time
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from services.breeding import add_months

# the period chips, in the order shown (labels translated in i18n.MR)
PERIODS = {"today": "Today", "7d": "7 days", "30d": "30 days", "month": "This month", "fy": "FY", "year": "Year"}
DEFAULT_PERIOD = "30d"
MAX_DAYS = 3 * 366        # a custom range: at most about 3 years
DAY_BUCKETS_UP_TO = 62    # days per bar up to 62 days, then weeks up to 183 days, then months
WEEK_BUCKETS_UP_TO = 183
TODAY_TREND_DAYS = 7      # "Today": the charts and sparklines show the 7 days ending today
CACHE_SECONDS = 60

# Needs attention: every kind with something to do, in this order, none hidden
CALVING_DAYS = 7          # calvings due within 7 days (or overdue)
SICK_DAYS = 14            # an animal with an illness or injury recorded in the last 14 days
SICK_KINDS = ["Illness", "Injury"]
UNPAID_DAYS = 30          # a balance older than 30 days that payments since have not covered
ATTENTION = ["calvings", "heats", "complaints", "preg_checks", "vaccines", "sick", "unpaid"]

STAGE_KEYS = ["milking", "pregnant", "dry", "heifer", "calf"]
MAX_SLICES = 6            # the donut's colours; past six, the smallest slices are shown together as Other
OTHER = "other"
TOP_N = 5
TOP_BREEDS = 5
CENT = Decimal("0.01")


# ---------------------------------------------------------------- the period

FIRST_DAY = date(2000, 1, 1)  # the earliest day a custom range can start: no farm data is older


def period(key, today, frm=None, to=None):
    """The days a chip (or a custom from-to range) covers and the days it is compared with.

    {"key", "start", "end", "prev_start", "prev_end", "trend_start", "bucket", "partial"}. trend_start is where the
    charts begin (the start, except for Today: the 7 days ending today). partial: the period is still running in a
    way the comparison isn't (today against all of yesterday), so the page shows the change without a colour.
    """
    if key == "custom" and frm and to:
        # from 1 Jan 2000: a date typed in year 1 would put the comparison period before the calendar begins
        frm, to = max(min(frm, to), FIRST_DAY), max(min(max(frm, to), today), FIRST_DAY)
        frm = min(max(frm, to - timedelta(days=MAX_DAYS - 1)), to)
        start, end = frm, to
        length = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=length - 1)
    else:
        key = key if key in PERIODS else DEFAULT_PERIOD
        end = today
        if key == "today":
            start, prev_start = today, today - timedelta(days=1)
            prev_end = prev_start
        elif key in ("7d", "30d"):
            n = 7 if key == "7d" else 30
            start = today - timedelta(days=n - 1)
            prev_end = start - timedelta(days=1)
            prev_start = prev_end - timedelta(days=n - 1)
        elif key == "month":  # the same days of last month: 1-31 Mar is compared with 1-28 Feb
            start = today.replace(day=1)
            prev_start, prev_end = add_months(start, -1), add_months(today, -1)
        else:  # fy (from 1 April) or year (from 1 January): the same days one year earlier
            start = date(today.year if today.month >= 4 else today.year - 1, 4, 1) if key == "fy" \
                else date(today.year, 1, 1)
            prev_start, prev_end = add_months(start, -12), add_months(today, -12)
    days = (end - start).days + 1
    bucket = "day" if days <= DAY_BUCKETS_UP_TO else "week" if days <= WEEK_BUCKETS_UP_TO else "month"
    trend_start = end - timedelta(days=TODAY_TREND_DAYS - 1) if key == "today" else start
    return {"key": key, "start": start, "end": end, "prev_start": prev_start, "prev_end": prev_end,
            "trend_start": trend_start, "bucket": bucket, "partial": key == "today"}


def buckets(start, end, bucket):
    """[(first day, last day)] covering start..end: single days, 7-day weeks counted from start, or calendar months
    (the first and last cut to the range)."""
    out, d = [], start
    while d <= end:
        if bucket == "day":
            last = d
        elif bucket == "week":
            last = d + timedelta(days=6)
        else:
            last = add_months(d.replace(day=1), 1) - timedelta(days=1)
        out.append((d, min(last, end)))
        d = min(last, end) + timedelta(days=1)
    return out


def _index(bks):
    """{day: position of its bucket}."""
    return {b[0] + timedelta(days=i): n for n, b in enumerate(bks) for i in range((b[1] - b[0]).days + 1)}


# ---------------------------------------------------------------- numbers

def change(cur, prev, partial=False, lower_better=False):
    """The change from the previous period: {"pct", "dir", "good", "prev"}.

    dir is up, down, flat, new (nothing before) or partial (Today: the day isn't over, so no arrow colour).
    good: whether the direction is the good one (a fall is good for money still owed), None when it has no colour.
    """
    cur, prev = Decimal(str(cur or 0)), Decimal(str(prev or 0))
    out = {"pct": None, "prev": float(prev), "good": None}
    if partial:
        return {**out, "dir": "partial"}
    if prev == 0:
        return {**out, "dir": "flat" if cur == 0 else "new"}
    pct = ((cur - prev) / abs(prev) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    direction = "flat" if pct == 0 else "up" if pct > 0 else "down"
    good = None if direction == "flat" else (direction == "up") != lower_better
    return {**out, "pct": float(pct), "dir": direction, "good": good}


def _group(digits):
    """'1234567' -> '12,34,567': the last three digits, then groups of two (Indian style)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + pairs + [tail])


def inr(v, paise=False):
    """Rupees in the Indian style: ₹1,23,456 (₹1,23,456.50 with paise). Rounded half up to the rupee otherwise."""
    amount = Decimal(str(v or 0)).quantize(CENT if paise else Decimal(1), rounding=ROUND_HALF_UP)
    sign = "-" if amount < 0 else ""
    whole, _, frac = f"{abs(amount):f}".partition(".")
    return f"{sign}₹{_group(whole)}" + (f".{frac}" if paise else "")


def number(v, decimals=1):
    """A count or litres in the Indian style, with up to `decimals` decimals: 1,240.5 / 12,340."""
    x = Decimal(str(v or 0)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "-" if x < 0 else ""
    whole, _, frac = f"{abs(x):f}".partition(".")
    frac = frac.rstrip("0")
    return sign + _group(whole) + (f".{frac}" if frac else "")


def _f(v):
    return float(v or 0)


# ---------------------------------------------------------------- the queries (one round trip each)

# every sale, one row per day, customer and slice: milk by kind of milk, shop orders by product category. A shop
# order's items are split by category; what the items don't add up to (rounding, an order without items) is put
# under Other, so the slices always add up to orders.total, the figure the bill uses. One-time milk from the shop
# (an order with milk_slot) counts under its kind of milk, with its litres, and not again under the shop; only once
# Delivered, like every order. Older orders with milk (no milk_slot) stay under the shop's Milk, as before.
_SALES = """
WITH sales AS (
  SELECT d.date AS day, s.customer_id AS uid, 'milk:' || p.id AS slice, p.name AS label, 'milk' AS kind,
         COALESCE(d.amount, 0) AS amount, d.qty AS litres, (d.amount IS NULL AND d.qty > 0)::int AS unpriced
    FROM milk_deliveries d JOIN milk_subscriptions s ON s.id=d.subscription_id JOIN products p ON p.id=s.product_id
   WHERE d.date BETWEEN %(lo)s AND %(hi)s
  UNION ALL
  SELECT o.expected_delivery, o.user_id, 'milk:' || pr.id, pr.name, 'milk', i.price * i.qty, i.qty, 0
    FROM orders o JOIN order_items i ON i.order_id=o.id JOIN products pr ON pr.id=i.product_id
   WHERE o.status='Delivered' AND o.milk_slot IS NOT NULL AND pr.category='Milk'
     AND o.expected_delivery BETWEEN %(lo)s AND %(hi)s
  UNION ALL
  SELECT x.day, x.uid, 'shop:' || x.cat, x.cat, 'shop', x.amount, 0, 0 FROM (
    SELECT COALESCE(o.expected_delivery, o.created_at::date) AS day, o.user_id AS uid,
           COALESCE(pr.category, 'Other') AS cat, i.price * i.qty AS amount
      FROM orders o JOIN order_items i ON i.order_id=o.id LEFT JOIN products pr ON pr.id=i.product_id
     WHERE o.status='Delivered' AND COALESCE(o.expected_delivery, o.created_at::date) BETWEEN %(lo)s AND %(hi)s
       AND NOT (o.milk_slot IS NOT NULL AND pr.category IS NOT DISTINCT FROM 'Milk')
    UNION ALL
    SELECT COALESCE(o.expected_delivery, o.created_at::date), o.user_id, 'Other',
           o.total - COALESCE((SELECT SUM(i.price * i.qty) FROM order_items i WHERE i.order_id=o.id), 0)
      FROM orders o
     WHERE o.status='Delivered' AND COALESCE(o.expected_delivery, o.created_at::date) BETWEEN %(lo)s AND %(hi)s
  ) x WHERE x.amount <> 0
)
SELECT GROUPING(s.day) AS by_customer, s.day, s.uid, u.full_name AS name, s.slice, s.label, s.kind,
       SUM(s.amount) AS amount, SUM(s.litres) AS litres, SUM(s.unpriced) AS unpriced,
       SUM(s.amount) FILTER (WHERE s.day BETWEEN %(start)s AND %(end)s) AS amount_in
  FROM sales s JOIN users u ON u.id=s.uid
 WHERE s.day BETWEEN %(lo)s AND %(hi)s
 GROUP BY GROUPING SETS ((s.day, s.slice, s.label, s.kind), (s.uid, u.full_name, s.slice, s.label, s.kind))
"""


def sales(q, p, bks):
    """Totals now and before, the donut's slices, each slice's amount per bucket, litres sold per bucket, and the
    top customers overall and in each slice."""
    lo = min(p["prev_start"], p["trend_start"])
    rows = q(_SALES, {"lo": lo, "hi": p["end"], "start": p["start"], "end": p["end"]})
    idx = _index(bks)
    cur = {"milk": Decimal(0), "shop": Decimal(0), "litres": Decimal(0), "unpriced": 0}
    prev = {"milk": Decimal(0), "shop": Decimal(0), "litres": Decimal(0)}
    slices, trend, litres, customers = {}, {}, [0.0] * len(bks), {}
    for r in rows:
        key = r["slice"]
        if r["by_customer"]:
            if r["amount_in"]:
                c = customers.setdefault(r["uid"], {"uid": r["uid"], "name": r["name"], "amount": Decimal(0),
                                                    "milk": False, "slices": {}})
                c["amount"] += r["amount_in"]
                c["slices"][key] = c["slices"].get(key, Decimal(0)) + r["amount_in"]
                c["milk"] = c["milk"] or r["kind"] == "milk"
            continue
        d, kind = r["day"], r["kind"]
        if p["start"] <= d <= p["end"]:
            cur[kind] += r["amount"]
            cur["litres"] += r["litres"]
            cur["unpriced"] += r["unpriced"]
            s = slices.setdefault(key, {"key": key, "label": r["label"], "kind": kind, "amount": Decimal(0)})
            s["amount"] += r["amount"]
        if p["prev_start"] <= d <= p["prev_end"]:
            prev[kind] += r["amount"]
            prev["litres"] += r["litres"]
        if d in idx:
            trend.setdefault(key, [0.0] * len(bks))[idx[d]] += _f(r["amount"])
            litres[idx[d]] += _f(r["litres"])
            if key not in slices:  # a slice seen only in the trend days (Today: the week before)
                slices[key] = {"key": key, "label": r["label"], "kind": kind, "amount": Decimal(0)}

    def top(amount_of):
        ranked = sorted((c for c in customers.values() if amount_of(c) > 0),
                        key=lambda c: (-amount_of(c), (c["name"] or "").lower()))[:TOP_N]
        return [{"uid": c["uid"], "name": c["name"], "milk": c["milk"], "amount": _f(amount_of(c))} for c in ranked]

    ordered = sorted(slices.values(), key=lambda s: (-s["amount"], s["kind"] != "milk", s["label"]))
    if len(ordered) > MAX_SLICES:  # the smallest go together under Other: a chart never repeats a colour
        rest = ordered[MAX_SLICES - 1:]
        merged = {s["key"] for s in rest}
        ordered = ordered[:MAX_SLICES - 1] + [{"key": OTHER, "label": "Other",
                                               "kind": "milk" if all(s["kind"] == "milk" for s in rest) else "shop",
                                               "amount": sum((s["amount"] for s in rest), Decimal(0))}]
        other = [0.0] * len(bks)
        for k in merged & set(trend):
            other = [a + b for a, b in zip(other, trend.pop(k))]
        trend[OTHER] = other
        for c in customers.values():
            moved = sum((c["slices"].pop(k) for k in merged & set(c["slices"])), Decimal(0))
            if moved:
                c["slices"][OTHER] = moved
    return {"cur": cur, "prev": prev,
            "slices": [{**s, "amount": _f(s["amount"])} for s in ordered],
            "trend": {k: [round(v, 2) for v in vals] for k, vals in trend.items()},
            "litres": [round(v, 1) for v in litres],
            "top": top(lambda c: c["amount"]),
            "top_by_slice": {s["key"]: top(lambda c, k=s["key"]: c["slices"].get(k, 0)) for s in ordered}}


_PRODUCTION = """
SELECT GROUPING(m.date) AS by_cow, m.date AS day, c.id, c.tag_no, c.name,
       SUM(m.litres) AS litres, COUNT(DISTINCT m.cattle_id) AS cows,
       SUM(m.litres) FILTER (WHERE m.date BETWEEN %(start)s AND %(end)s) AS litres_in
  FROM milk_records m JOIN cattle c ON c.id=m.cattle_id
 WHERE m.date BETWEEN %(lo)s AND %(end)s OR m.date BETWEEN %(prev_start)s AND %(prev_end)s
 GROUP BY GROUPING SETS ((m.date), (c.id, c.tag_no, c.name))
"""


def production(q, p, bks):
    """Milk recorded from the herd: litres now and before, litres per cow per milking day, litres per bucket and the
    top cows."""
    rows = q(_PRODUCTION, {"lo": min(p["start"], p["trend_start"]), "start": p["start"], "end": p["end"],
                           "prev_start": p["prev_start"], "prev_end": p["prev_end"]})
    idx = _index(bks)
    cur = {"litres": Decimal(0), "cow_days": 0}
    prev = {"litres": Decimal(0), "cow_days": 0}
    per_bucket, cows = [0.0] * len(bks), []
    for r in rows:
        if r["by_cow"]:
            if r["litres_in"]:
                cows.append({"id": r["id"], "tag": r["tag_no"], "name": r["name"], "litres": _f(r["litres_in"])})
            continue
        d = r["day"]
        for box, lo, hi in ((cur, p["start"], p["end"]), (prev, p["prev_start"], p["prev_end"])):
            if lo <= d <= hi:
                box["litres"] += r["litres"]
                box["cow_days"] += r["cows"]
        if d in idx:
            per_bucket[idx[d]] += _f(r["litres"])
    per_cow = lambda box: box["litres"] / box["cow_days"] if box["cow_days"] else Decimal(0)  # noqa: E731
    cows.sort(key=lambda c: (-c["litres"], c["tag"]))
    return {"cur": cur["litres"], "prev": prev["litres"], "per_cow": per_cow(cur), "per_cow_prev": per_cow(prev),
            "series": [round(v, 1) for v in per_bucket], "top": cows[:TOP_N]}


# Three small answers in one round trip (Neon is about 90 ms away from a PC, so each query saved counts):
#   milk customers: with a subscription running on a day (paused ones included); a subscription stopped before it
#     started never ran. Started: their first subscription began in the period; stopped: their last one ended in it.
#   outstanding: what all customers owed at the end of each bucket, from the bills' own charges (app.py
#     _bill_summary): every delivery's amount and the Delivered shop orders on the milk bill, minus every payment.
#   Needs attention: calvings due (or overdue), open complaints, vaccines due, sick animals (`vacc_given_later` is
#     app.py's condition on `v`: a later dose of the same vaccine was recorded).
_SNAPSHOT = """
WITH running AS (SELECT customer_id, start_date, end_date FROM milk_subscriptions
                  WHERE approval = 'Approved' AND (end_date IS NULL OR end_date >= start_date)),
     charges AS (SELECT d.date AS day, COALESCE(d.amount, 0) AS amount FROM milk_deliveries d
                 UNION ALL SELECT COALESCE(o.expected_delivery, o.created_at::date), o.total FROM orders o
                  WHERE o.bill_with_milk=1 AND o.status='Delivered')
SELECT (SELECT COUNT(DISTINCT customer_id) FROM running
         WHERE start_date <= %(end)s AND (end_date IS NULL OR end_date >= %(end)s)) AS active,
       (SELECT COUNT(DISTINCT customer_id) FROM running
         WHERE start_date <= %(prev_end)s AND (end_date IS NULL OR end_date >= %(prev_end)s)) AS prev_active,
       (SELECT COUNT(*) FROM (SELECT customer_id FROM running GROUP BY customer_id
                               HAVING MIN(start_date) BETWEEN %(start)s AND %(end)s) n) AS started,
       (SELECT COUNT(DISTINCT r.customer_id) FROM running r WHERE r.end_date BETWEEN %(start)s AND %(end)s
           AND NOT EXISTS (SELECT 1 FROM running o WHERE o.customer_id=r.customer_id AND o.start_date <= %(end)s
                           AND (o.end_date IS NULL OR o.end_date > %(end)s))) AS stopped,
       ARRAY(SELECT (SELECT COUNT(DISTINCT customer_id) FROM running
                      WHERE start_date <= t.e AND (end_date IS NULL OR end_date >= t.e))
               FROM unnest(%(ends)s::date[]) WITH ORDINALITY AS t(e, n) ORDER BY t.n) AS customer_series,
       ARRAY(SELECT COALESCE((SELECT SUM(c.amount) FROM charges c WHERE c.day <= t.e), 0)
                    - COALESCE((SELECT SUM(m.amount) FROM milk_payments m WHERE m.date <= t.e), 0)
               FROM unnest(%(ends)s::date[]) WITH ORDINALITY AS t(e, n) ORDER BY t.n) AS outstanding_series,
       COALESCE((SELECT SUM(c.amount) FROM charges c WHERE c.day <= %(prev_end)s), 0)
         - COALESCE((SELECT SUM(m.amount) FROM milk_payments m WHERE m.date <= %(prev_end)s), 0) AS outstanding_prev,
       (SELECT COUNT(DISTINCT b.cattle_id) FROM breedings b JOIN cattle c ON c.id=b.cattle_id
         WHERE c.status='Active' AND b.pregnancy='Confirmed' AND b.actual_calving IS NULL
           AND NOT EXISTS (SELECT 1 FROM calvings v WHERE v.cattle_id=b.cattle_id AND v.date > b.date)
           AND b.expected_calving <= %(calving_by)s) AS calvings,
       (SELECT COUNT(*) FROM milk_complaints WHERE status='Open') AS complaints,
       (SELECT COUNT(*) FROM vaccinations v JOIN cattle c ON c.id=v.cattle_id
         WHERE c.status='Active' AND v.next_due <= %(vacc_by)s AND NOT {vacc_given_later}) AS vaccines,
       (SELECT COUNT(DISTINCT h.cattle_id) FROM health_records h JOIN cattle c ON c.id=h.cattle_id
         WHERE c.status='Active' AND h.kind = ANY(%(sick)s) AND h.date BETWEEN %(sick_from)s AND %(today)s) AS sick
"""


def snapshot(q, p, bks, today, vacc_due_by, vacc_given_later):
    """Milk customers (now, before, started, stopped, at each bucket's end), what was owed at each bucket's end, and
    the Needs attention counts the database answers directly."""
    r = q(_SNAPSHOT.replace("{vacc_given_later}", vacc_given_later),
          {"start": p["start"], "end": p["end"], "prev_end": p["prev_end"], "ends": [b[1] for b in bks],
           "calving_by": today + timedelta(days=CALVING_DAYS), "vacc_by": vacc_due_by, "sick": SICK_KINDS,
           "sick_from": today - timedelta(days=SICK_DAYS - 1), "today": today})[0]
    return {"customers": {"cur": r["active"], "prev": r["prev_active"], "started": r["started"],
                          "stopped": r["stopped"], "series": list(r["customer_series"])},
            "outstanding": [_f(v) for v in r["outstanding_series"]], "outstanding_prev": r["outstanding_prev"],
            "counts": {k: r[k] for k in ("calvings", "complaints", "vaccines", "sick")}}


def herd(q, cattle_sql, args, start, end):
    """Active animals by stage and breed, from the cattle register's own query (app.py _cattle_query("Active", "")).

    The stages overlap and males past calfhood are in none, so `total` is counted on its own, never added up."""
    stage_sql = {"milking": "is_milking", "pregnant": "is_pregnant", "dry": "is_dry", "heifer": "is_heifer",
                 "calf": "is_calf"}
    counts = ", ".join(f"COUNT(*) FILTER (WHERE x.{col}) AS {k}" for k, col in stage_sql.items())
    rows = q(f"SELECT COALESCE(NULLIF(x.breed, ''), 'Other') AS breed, COUNT(*) AS total, {counts},"
             " COUNT(*) FILTER (WHERE x.created_at::date BETWEEN %s AND %s) AS added"
             f" FROM ({cattle_sql}) AS x GROUP BY 1", [start, end, *args])  # the FILTER's %s come first
    total = {k: sum(r[k] for r in rows) for k in ["total", "added", *STAGE_KEYS]}
    rows.sort(key=lambda r: (r["breed"] == "Other", -r["total"], r["breed"]))
    keys = ["total", *STAGE_KEYS]
    breeds = [{"breed": r["breed"], **{k: r[k] for k in keys}} for r in rows if r["breed"] != "Other"][:TOP_BREEDS]
    shown = {b["breed"] for b in breeds}
    rest = [r for r in rows if r["breed"] not in shown]  # the smaller breeds and the breed "Other" itself
    if rest:
        breeds.append({"breed": "Other", **{k: sum(r[k] for r in rest) for k in keys}})
    return {**total, "breeds": breeds}


def attention(counts):
    """Needs attention: every kind with a count above 0, in the ATTENTION order. Nothing is cut off."""
    return [{"key": k, "n": counts[k]["n"] if isinstance(counts[k], dict) else counts[k],
             **({"amount": _f(counts[k]["amount"])} if isinstance(counts[k], dict) else {})}
            for k in ATTENTION if (counts[k]["n"] if isinstance(counts[k], dict) else counts[k])]


def unpaid_from_bills(rows):
    """From app.py _bill_summary(today - UNPAID_DAYS, today): customers whose balance from before the window is still
    not covered by what they paid since. {"n", "amount"}."""
    late = [r["opening"] - r["paid"] for r in rows if r["opening"] - r["paid"] > 0]
    return {"n": len(late), "amount": sum(late, Decimal(0))}


# ---------------------------------------------------------------- the whole report

def report(q, p, *, cattle_sql, cattle_args, outstanding_now, reminder_kinds, unpaid,
           vacc_due_by, vacc_given_later, today):
    """Everything the page shows for period `p`, as plain numbers ready for JSON.

    outstanding_now: Σ due of app.py _bill_summary for the period (the Bills tab's total); the one before comes from
    the snapshot query, with the same charges (tests/test_analytics.py checks both against _bill_summary).
    reminder_kinds: the kind of each breeding reminder due now (app.py breeding_reminders). unpaid: unpaid_from_bills.
    """
    bks = buckets(p["trend_start"], p["end"], p["bucket"])
    s = sales(q, p, bks)
    m = production(q, p, bks)
    snap = snapshot(q, p, bks, today, vacc_due_by, vacc_given_later)
    c, out_series, counts = snap["customers"], snap["outstanding"], snap["counts"]
    outstanding_prev = snap["outstanding_prev"]
    h = herd(q, cattle_sql, cattle_args, p["start"], p["end"])
    counts.update(heats=sum(1 for k in reminder_kinds if k == "heat"),
                  preg_checks=sum(1 for k in reminder_kinds if k == "pregnancy"), unpaid=unpaid)
    part = p["partial"]
    total = s["cur"]["milk"] + s["cur"]["shop"]
    total_prev = s["prev"]["milk"] + s["prev"]["shop"]
    sales_series = [round(sum(v[i] for v in s["trend"].values()), 2) for i in range(len(bks))]
    kpis = {
        "sales": {"value": _f(total), "fmt": inr(total), "milk": _f(s["cur"]["milk"]), "shop": _f(s["cur"]["shop"]),
                  "milk_fmt": inr(s["cur"]["milk"]), "shop_fmt": inr(s["cur"]["shop"]),
                  "change": change(total, total_prev, part), "prev_fmt": inr(total_prev), "spark": sales_series},
        "milk_sold": {"value": _f(s["cur"]["litres"]), "fmt": number(s["cur"]["litres"]),
                      "amount": _f(s["cur"]["milk"]), "amount_fmt": inr(s["cur"]["milk"]),
                      "change": change(s["cur"]["litres"], s["prev"]["litres"], part),
                      "prev_fmt": number(s["prev"]["litres"]), "spark": s["litres"]},
        "outstanding": {"value": _f(outstanding_now), "fmt": inr(outstanding_now),
                        "change": change(outstanding_now, outstanding_prev, part, lower_better=True),
                        "prev_fmt": inr(outstanding_prev), "spark": out_series},
        "customers": {"value": c["cur"], "fmt": number(c["cur"], 0), "started": c["started"], "stopped": c["stopped"],
                      "change": change(c["cur"], c["prev"], part), "prev_fmt": number(c["prev"], 0),
                      "spark": c["series"]},
        "produced": {"value": _f(m["cur"]), "fmt": number(m["cur"]), "per_cow": _f(m["per_cow"]),
                     "per_cow_fmt": number(m["per_cow"]), "change": change(m["cur"], m["prev"], part),
                     "prev_fmt": number(m["prev"]), "spark": m["series"]},
        "herd": {"value": h["total"], "fmt": number(h["total"], 0), "added": h["added"],
                 **{k: h[k] for k in STAGE_KEYS}},
    }
    return {
        "period": {k: (v.isoformat() if isinstance(v, date) else v) for k, v in p.items()},
        "buckets": [[b[0].isoformat(), b[1].isoformat()] for b in bks],
        "kpis": kpis,
        "charts": {"slices": s["slices"], "trend": s["trend"], "produced": m["series"],
                   "sold": s["litres"], "herd": {"stages": {k: h[k] for k in STAGE_KEYS}, "breeds": h["breeds"]}},
        "top": {"customers": s["top"], "by_slice": s["top_by_slice"], "cows": m["top"]},
        "attention": attention(counts),
        "unpriced": s["cur"]["unpriced"],
    }


# ---------------------------------------------------------------- a 60-second cache per period

_cache = {}


def cached(key, compute, now=time.monotonic, seconds=CACHE_SECONDS):
    """compute() once per `seconds` for each key: (value, from_cache)."""
    t = now()
    hit = _cache.get(key)
    if hit and t - hit[0] < seconds:
        return hit[1], True
    value = compute()
    if len(_cache) > 64:  # a handful of periods in use: drop the oldest rather than grow
        _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
    _cache[key] = (t, value)
    return value, False


def cache_clear():
    _cache.clear()
