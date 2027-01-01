"""Tests for the schema files, the Alembic migrations and the demo seed."""
import importlib.util
import os
import re
import subprocess
import sys
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from psycopg.rows import dict_row

from conftest import ROOT, TEST_URL, alembic, reset_db

# every table the migrations create, besides alembic_version
TABLES = {"users", "cattle", "products", "orders", "order_items", "health_records", "vaccinations", "feedings",
          "breedings", "milk_records", "tasks", "task_animals", "text_translations", "settings", "task_events",
          "milk_subscriptions", "milk_subscription_terms", "milk_pauses", "milk_prices", "milk_day_requests",
          "milk_deliveries", "milk_complaints", "milk_payments", "milk_plan_requests", "heats", "calvings",
          "animal_names", "import_files"}


MIGRATIONS = ["0001_initial_schema.py", "0002_tasks.py", "0003_text_translations.py", "0004_user_city_pincode.py",
              "0005_order_expected_delivery.py", "0006_home_delivery.py", "0007_breeding_reminders_genetics.py",
              "0008_task_review.py", "0009_cattle_nakshatra.py", "0010_milk_subscriptions.py",
              "0011_milk_unique_translation_fixes.py", "0012_payment_request_id.py",
              "0013_milk_orders_approval.py", "0014_client_import.py"]  # in order


def _migration_module(name="0001_initial_schema.py"):
    path = os.path.join(ROOT, "migrations", "versions", name)
    spec = importlib.util.spec_from_file_location(name[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm(stmt):
    return re.sub(r"\s+", " ", stmt).strip()


def test_schema_sql_matches_migration():
    text = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
    text = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    from_file = [_norm(s) for s in text.split(";") if s.strip()]
    assert from_file == [_norm(s) for name in MIGRATIONS for s in _migration_module(name).statements()]


def test_every_migration_is_listed():
    found = sorted(f for f in os.listdir(os.path.join(ROOT, "migrations", "versions")) if f.endswith(".py"))
    assert found == MIGRATIONS


@pytest.fixture
def empty_db(fresh_db):
    reset_db()
    return TEST_URL


def _count(table):
    with psycopg.connect(TEST_URL, prepare_threshold=None) as c:
        return c.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_alembic_downgrade_and_upgrade(empty_db):
    def tables():
        with psycopg.connect(empty_db, prepare_threshold=None) as c:
            return {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")}
    alembic("downgrade", "base")
    assert tables() == {"alembic_version"}
    alembic("upgrade", "head")
    assert tables() == {"alembic_version", *TABLES}
    with psycopg.connect(empty_db.replace("-pooler", "", 1), prepare_threshold=None) as c:
        assert c.execute("SHOW timezone").fetchone()[0] == "Asia/Kolkata"  # database default, direct connection


def test_seed_demo(empty_db):
    env = {**os.environ, "DATABASE_URL": empty_db}
    run = [sys.executable, os.path.join(ROOT, "seed_demo.py")]
    r = subprocess.run(run, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    assert "Demo data added" in r.stdout
    assert (_count("cattle"), _count("milk_records"), _count("feedings"), _count("order_items")) == (8, 600, 144, 4)
    with psycopg.connect(empty_db, prepare_threshold=None) as c:
        names = c.execute("SELECT i.name, p.name FROM order_items i JOIN products p ON p.id=i.product_id").fetchall()
    assert all(a == b for a, b in names)  # items point at the right products
    assert _count("cattle WHERE nakshatra IS NULL") == 0  # every demo animal has a birth date, so a nakshatra
    again = subprocess.run(run, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert again.returncode != 0 and "already has cattle" in again.stderr
    assert _count("cattle") == 8


@pytest.mark.parametrize("url", ["postgresql://u:p@ep-main-example-pooler.example.neon.tech/neondb", None])
def test_seed_demo_refuses_anything_but_the_test_branch(url):
    """Demo data must never reach the main database or the live site (which has no DATABASE_URL_TEST)."""
    env = {**os.environ, "DATABASE_URL": url or TEST_URL}
    if url is None:  # the live site: no test branch configured at all
        env["DATABASE_URL_TEST"] = ""
    r = subprocess.run([sys.executable, os.path.join(ROOT, "seed_demo.py")], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode != 0
    assert "only for the test branch" in r.stderr and "Nothing was added" in r.stderr
    assert "@" not in r.stderr  # never prints a connection string


def test_migration_0004_takes_pincodes_from_old_addresses(empty_db):
    alembic("downgrade", "0003")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        for name, address in [("withpin", "Plot 4, Vishrambag, Sangli 416416"), ("nopin", "Kothrud, Pune"),
                              ("phone", "Call 9822012345 first")]:  # 10 digits: a phone number, not a pincode
            c.execute("INSERT INTO users (username, password_hash, full_name, role, address) VALUES (%s,'x',%s,'customer',%s)",
                      (name, name, address))
    alembic("upgrade", "head")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        got = dict(c.execute("SELECT username, pincode FROM users").fetchall())
        assert got == {"withpin": "416416", "nopin": None, "phone": None}
        assert c.execute("SELECT address FROM users WHERE username='withpin'").fetchone()[0].endswith("416416")  # kept
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE users SET pincode='12345' WHERE username='nopin'")


def test_migration_0008_moves_existing_tasks_and_back(empty_db):
    alembic("downgrade", "0007")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        def user(name, role, active=1):
            return c.execute("INSERT INTO users (username, password_hash, full_name, role, active)"
                             " VALUES (%s, 'x', %s, %s, %s) RETURNING id", (name, name, role, active)).fetchone()[0]
        staff, boss, gone = user("ravi", "staff"), user("boss", "admin"), user("old", "staff", 0)
        for title, status, who in [("nobody", "Open", None), ("staff's", "Open", staff), ("admin's", "Open", boss),
                                   ("disabled's", "Open", gone), ("done", "Done", staff)]:
            c.execute("INSERT INTO tasks (title, kind, due_date, status, assigned_to, done_at, done_by)"
                      " VALUES (%s, 'other', CURRENT_DATE, %s, %s, %s, %s)",
                      (title, status, who, "2026-12-01 10:00+05:30" if status == "Done" else None,
                       who if status == "Done" else None))
    alembic("upgrade", "head")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        got = {r[0]: r[1:] for r in c.execute("SELECT title, status, assigned_to, approved_by, approved_at IS NOT NULL"
                                               " FROM tasks")}
        assert got == {"nobody": ("Unassigned", None, None, False), "staff's": ("Assigned", staff, None, False),
                       "admin's": ("Unassigned", None, None, False), "disabled's": ("Unassigned", None, None, False),
                       "done": ("Done", staff, staff, True)}
        assert c.execute("SELECT submitted_by FROM tasks WHERE title='done'").fetchone()[0] == staff  # was done_by
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE tasks SET status='Open' WHERE title='nobody'")
        c.execute("INSERT INTO task_events (task_id, action) SELECT id, 'approve' FROM tasks WHERE title='done'")
    alembic("downgrade", "0007")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        got = dict(c.execute("SELECT title, status FROM tasks").fetchall())
        assert got == {"nobody": "Open", "staff's": "Open", "admin's": "Open", "disabled's": "Open", "done": "Done"}
        assert c.execute("SELECT done_by FROM tasks WHERE title='done'").fetchone()[0] == staff
    alembic("upgrade", "head")


def _columns(conn, table):
    return {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s",
                                       (table,))}


def test_migration_0009_fills_nakshatra_from_birth_dates_and_back(empty_db):
    alembic("downgrade", "0008")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        assert "nakshatra" not in _columns(c, "cattle")
        for tag, dob in [("BORN", "2022-06-15"), ("UNKNOWN", None)]:
            c.execute("INSERT INTO cattle (tag_no, sex, dob) VALUES (%s, 'Female', %s)", (tag, dob))
    alembic("upgrade", "head")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        # 2022-06-15, 6:00 AM IST: the moon is 7 deg into Mula
        assert dict(c.execute("SELECT tag_no, nakshatra FROM cattle").fetchall()) == {"BORN": "mula", "UNKNOWN": None}
        c.execute("UPDATE cattle SET nakshatra='uttara_bhadrapada' WHERE tag_no='UNKNOWN'")  # any of the 27 keys
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE cattle SET nakshatra='xyz' WHERE tag_no='BORN'")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE cattle SET nakshatra='Mula' WHERE tag_no='BORN'")  # the key, not the name
    alembic("downgrade", "0008")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        assert "nakshatra" not in _columns(c, "cattle")
        assert c.execute("SELECT count(*) FROM cattle").fetchone()[0] == 2  # the animals stay
    alembic("upgrade", "head")


# the live code's (7f5898d) payment insert, exactly as its ex() sends it (ex adds RETURNING id to an INSERT)
OLD_PAYMENT_INSERT = ("INSERT INTO milk_payments (customer_id, date, amount, mode, note, recorded_by)"
                      " VALUES (%s,%s,%s,%s,%s,%s) RETURNING id")


def test_migration_0012_keeps_payments_and_the_old_code_still_records_them(empty_db):
    """0012 adds milk_payments.request_id (nullable, unique). Payments saved before stay exactly as they were, and
    the live code's insert, which never names the column, still records payments, the same one twice too."""
    alembic("downgrade", "0011")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        uid = c.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES ('asha', 'x', 'Asha',"
                        " 'customer') RETURNING id").fetchone()[0]
        c.execute(OLD_PAYMENT_INSERT, (uid, "2026-12-20", 500, "Cash", "December", uid))
        before = c.execute("SELECT id, customer_id, date, amount, mode, note, recorded_by, created_at"
                           " FROM milk_payments").fetchall()
    alembic("upgrade", "head")
    with psycopg.connect(empty_db, prepare_threshold=None, autocommit=True) as c:
        after = c.execute("SELECT id, customer_id, date, amount, mode, note, recorded_by, created_at, request_id"
                          " FROM milk_payments").fetchall()
        assert [r[:-1] for r in after] == before and [r[-1] for r in after] == [None]  # unchanged, no token
        assert c.execute("SELECT is_nullable FROM information_schema.columns WHERE table_name='milk_payments'"
                         " AND column_name='request_id'").fetchone()[0] == "YES"
        for _ in range(2):  # the old code, after the migration: the same payment twice is two payments, as before
            c.execute(OLD_PAYMENT_INSERT, (uid, "2026-12-21", 300, "UPI", None, uid))
        assert c.execute("SELECT count(*), count(request_id) FROM milk_payments WHERE date='2026-12-21'"
                         ).fetchone() == (2, 0)
        c.execute("INSERT INTO milk_payments (customer_id, date, amount, mode, request_id) VALUES (%s,"
                  " '2026-12-22', 100, 'Cash', 'form-1')", (uid,))
        with pytest.raises(psycopg.errors.UniqueViolation):  # one form's token: one payment
            c.execute("INSERT INTO milk_payments (customer_id, date, amount, mode, request_id) VALUES (%s,"
                      " '2026-12-22', 100, 'Cash', 'form-1')", (uid,))


# ---- 0013: approval of milk subscriptions and orders

def _connect(url):
    return psycopg.connect(url, prepare_threshold=None, autocommit=True, row_factory=dict_row)


def _insert(c, table, **values):
    return c.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))})"
                     " RETURNING id", list(values.values())).fetchone()["id"]


def _everything(c, tables):
    return {t: c.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in tables}


def _shape(c):
    """Every column, constraint and index of the database, to see that an undo leaves nothing behind."""
    return (c.execute("SELECT table_name, column_name, data_type, is_nullable, column_default FROM"
                      " information_schema.columns WHERE table_schema='public' ORDER BY 1, 2").fetchall(),
            c.execute("SELECT conrelid::regclass::text AS t, conname, pg_get_constraintdef(oid) AS def FROM pg_constraint"
                      " WHERE connamespace='public'::regnamespace ORDER BY 1, 2").fetchall(),
            c.execute("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY 1").fetchall())


def _people_and_products(c):
    return {"uid": _insert(c, "users", username="asha", password_hash="x", full_name="Asha", role="customer"),
            "boss": _insert(c, "users", username="boss", password_hash="x", full_name="Boss", role="admin"),
            **{key: _insert(c, "products", name=name, category=cat, price=90, unit="litre", stock=20)
               for key, name, cat in [("cow", "Cow milk", "Milk"), ("buffalo", "Buffalo milk", "Milk"),
                                      ("goat", "Goat milk", "Milk"), ("ghee", "Ghee", "Ghee")]}}


def _sub(c, uid, pid, status="Active", start=date(2026, 12, 10), end=None, **more):
    """A subscription of 2 L a day. Without `approval` in more it is written as the live code (8c075b8) does it."""
    sid = _insert(c, "milk_subscriptions", customer_id=uid, product_id=pid, address="Sangli", status=status,
                  start_date=start, end_date=end, **more)
    _insert(c, "milk_subscription_terms", subscription_id=sid, effective_from=start, qty=2, frequency="daily",
            anchor=start)
    return sid


def _order(c, uid, pid, **values):
    oid = _insert(c, "orders", user_id=uid, total=180, phone="9822011111", address="Sangli", **values)
    _insert(c, "order_items", order_id=oid, product_id=pid, name="Cow milk", price=90, qty=2)
    return oid


OLD_TABLES = ("milk_subscriptions", "milk_subscription_terms", "milk_pauses", "milk_day_requests", "milk_deliveries",
              "milk_prices", "milk_payments", "orders", "order_items", "products", "users")
WAITING = {"status": "Stopped", "start": date(2026, 12, 10), "end": date(2026, 12, 7)}  # asked for on 8 December


def test_migration_0013_keeps_what_is_there_and_approves_old_subscriptions(empty_db):
    alembic("downgrade", "0012")
    with _connect(empty_db) as c:
        p = _people_and_products(c)
        uid = p["uid"]
        first = _sub(c, uid, p["cow"], settled_through=date(2026, 12, 20))
        away = _sub(c, uid, p["buffalo"], "Paused")
        _sub(c, uid, p["goat"], "Stopped", end=date(2026, 12, 20))
        _sub(c, uid, p["goat"], "Stopped", end=date(2026, 12, 9))  # stopped before it started
        _insert(c, "milk_pauses", subscription_id=away, from_date=date(2026, 12, 12))
        _insert(c, "milk_prices", product_id=p["cow"], price_per_litre=90, effective_from=date(2026, 12, 1))
        _insert(c, "milk_deliveries", subscription_id=first, date=date(2026, 12, 10), qty=2, rate=90, amount=180,
                status="Delivered", source="Auto")
        _insert(c, "milk_day_requests", subscription_id=first, date=date(2026, 12, 30), kind="Extra", qty=3,
                status="Pending")
        _insert(c, "milk_payments", customer_id=uid, date=date(2026, 12, 20), amount=100, mode="Cash")
        for status in ("Pending", "Confirmed", "Delivered", "Cancelled"):
            _order(c, uid, p["cow"], status=status, bill_with_milk=1, expected_delivery=date(2026, 12, 15))
        _order(c, uid, p["ghee"], status="Confirmed", delivery_unavailable=1)
        before = _everything(c, OLD_TABLES)
    alembic("upgrade", "head")
    with _connect(empty_db) as c:
        after = _everything(c, OLD_TABLES)
        for table, old in before.items():
            assert [{k: r[k] for k in o} for o, r in zip(old, after[table], strict=True)] == old, table
        assert len(before["milk_subscriptions"]) == 4 and len(before["orders"]) == 5
        for s in after["milk_subscriptions"]:
            assert (s["approval"], s["owner_remark"], s["decided_by"], s["decided_at"]) == ("Approved", None, None, None)
        for o in after["orders"]:
            assert (o["rejected"], o["farm_pickup"]) == (0, 0)
            assert {o[k] for k in ("milk_slot", "owner_remark", "decided_by", "decided_at", "collect_from", "collect_to",
                                   "pickup_message")} == {None}
        # the live code, which names none of the new columns, still saves a subscription and an order
        other = _insert(c, "users", username="bala", password_hash="x", full_name="Bala", role="customer")
        sid, oid = _sub(c, other, p["cow"]), _order(c, other, p["cow"])
        assert c.execute("SELECT approval FROM milk_subscriptions WHERE id=%s", (sid,)).fetchone()["approval"] == "Approved"
        assert c.execute("SELECT rejected, farm_pickup FROM orders WHERE id=%s", (oid,)).fetchone() == \
            {"rejected": 0, "farm_pickup": 0}


def test_migration_0013_refuses_wrong_rows(empty_db):
    def refused(error, rule, fn, *args, **kw):
        with pytest.raises(error) as e:
            fn(*args, **kw)
        assert e.value.diag.constraint_name == rule or rule is None

    check, unique = psycopg.errors.CheckViolation, psycopg.errors.UniqueViolation
    with _connect(empty_db) as c:
        p = _people_and_products(c)
        uid, cow = p["uid"], p["cow"]
        rule = "milk_subscriptions_not_approved"
        for approval in ("Waiting", "Rejected"):  # neither may look like running milk
            refused(check, rule, _sub, c, uid, cow, approval=approval)
            refused(check, rule, _sub, c, uid, cow, "Paused", end=WAITING["end"], approval=approval)
            refused(check, rule, _sub, c, uid, cow, "Stopped", approval=approval)  # no end date
            refused(check, rule, _sub, c, uid, cow, "Stopped", end=date(2026, 12, 10), approval=approval)  # one day of milk
        refused(check, None, _sub, c, uid, cow, approval="Maybe")

        waiting = _sub(c, uid, cow, approval="Waiting", **WAITING)
        refused(unique, "milk_subscriptions_one_waiting", _sub, c, uid, cow, approval="Waiting", **WAITING)
        _sub(c, uid, p["buffalo"], approval="Waiting", **WAITING)  # another milk may wait too
        _sub(c, uid, cow, approval="Rejected", **WAITING)  # and an earlier rejected one stays on record
        refused(check, rule, c.execute, "UPDATE milk_subscriptions SET status='Active', end_date=NULL WHERE id=%s", (waiting,))
        c.execute("UPDATE milk_subscriptions SET approval='Approved', status='Active', end_date=NULL,"
                  " start_date='2026-12-15' WHERE id=%s", (waiting,))
        again = _sub(c, uid, cow, approval="Waiting", **WAITING)
        refused(unique, "idx_milk_sub_live", c.execute, "UPDATE milk_subscriptions SET approval='Approved',"
                " status='Active', end_date=NULL WHERE id=%s", (again,))  # never two running for one milk

        def ask(frequency="daily", weekdays=None, plan_before="2.0|daily||Morning|Active", **more):
            return _insert(c, "milk_plan_requests", subscription_id=waiting, from_date=date(2026, 12, 20), qty=3,
                           frequency=frequency, weekdays=weekdays, plan_before=plan_before, **more)
        for none in (None, []):  # weekdays without days
            refused(check, None, ask, "weekdays", none)
        refused(check, None, ask, "weekdays", [7])
        with pytest.raises(psycopg.errors.NotNullViolation) as e:  # never a request without the plan it was made on
            ask(plan_before=None)
        assert e.value.diag.column_name == "plan_before"
        ask("weekdays", [0, 3])
        refused(unique, "milk_plan_requests_one_waiting", ask)
        c.execute("UPDATE milk_plan_requests SET status='Rejected'")
        ask()  # answered: the customer may ask again

        for start, end in [("08:00", "06:00"), ("08:00", "08:00"), ("06:00", None), (None, "08:00")]:
            refused(check, "orders_collection_time", _order, c, uid, cow, farm_pickup=1, collect_from=start, collect_to=end)
        _order(c, uid, cow, farm_pickup=1, collect_from="06:00", collect_to="08:00")
        _order(c, uid, cow, farm_pickup=1)  # still waiting: no time yet
        refused(check, None, _order, c, uid, cow, milk_slot="Noon")


def test_migration_0013_undo_with_new_rows_and_upgrade_again(empty_db):
    alembic("downgrade", "base")
    alembic("upgrade", "0012")
    with _connect(empty_db) as c:
        shape_0012 = _shape(c)
    alembic("upgrade", "head")
    with _connect(empty_db) as c:
        shape_0013 = _shape(c)
        p = _people_and_products(c)
        uid, boss = p["uid"], p["boss"]
        running = _sub(c, uid, p["cow"], approval="Approved", decided_by=boss)
        _sub(c, uid, p["buffalo"], approval="Waiting", **WAITING)
        _sub(c, uid, p["goat"], approval="Rejected", owner_remark="No goat milk now", decided_by=boss, **WAITING)
        for status in ("Rejected", "Approved", "Waiting"):
            _insert(c, "milk_plan_requests", subscription_id=running, from_date=date(2026, 12, 20), qty=3,
                    frequency="daily", plan_before="2.0|daily||Morning|Active", status=status)
        slot = {"milk_slot": "Morning", "expected_delivery": date(2026, 12, 15)}
        _order(c, uid, p["cow"], **slot)
        _order(c, uid, p["cow"], status="Cancelled", rejected=1, owner_remark="Too far", decided_by=boss, **slot)
        _order(c, uid, p["cow"], status="Confirmed", farm_pickup=1, collect_from="06:00", collect_to="08:00",
               pickup_message="Please collect the milk from the farm", decided_by=boss, **slot)
        before = _everything(c, OLD_TABLES)
    alembic("downgrade", "0012")
    with _connect(empty_db) as c:
        assert _shape(c) == shape_0012  # nothing of 0013 is left
        after = _everything(c, OLD_TABLES)
        for table in ("orders", "order_items", "products", "users"):  # no order changes: status, total, date...
            for old, now in zip(before[table], after[table], strict=True):
                assert now == {k: old[k] for k in now}, table
        assert [o["status"] for o in after["orders"]] == ["Pending", "Cancelled", "Confirmed"]
        assert [(s["id"], s["status"]) for s in after["milk_subscriptions"]] == [(running, "Active")]  # never approved: gone
        assert [t["subscription_id"] for t in after["milk_subscription_terms"]] == [running]
    alembic("upgrade", "head")
    with _connect(empty_db) as c:
        assert _shape(c) == shape_0013
        now = _everything(c, OLD_TABLES)
        assert [(s["id"], s["approval"]) for s in now["milk_subscriptions"]] == [(running, "Approved")]
        assert c.execute("SELECT count(*) AS n FROM milk_plan_requests").fetchone()["n"] == 0
        assert {(o["rejected"], o["farm_pickup"], o["collect_from"]) for o in now["orders"]} == {(0, 0, None)}


def test_0013_waiting_and_rejected_milk_is_never_delivered_or_billed(empty_db, fresh_db):
    """Rows as 0013 saves them, read by the app's own delivery and billing code. Written while that code was still the
    version before 0013 (8c075b8): this is what makes a return to it safe."""
    with _connect(empty_db) as c:
        p = _people_and_products(c)
        for pid in (p["cow"], p["buffalo"], p["goat"]):
            _insert(c, "milk_prices", product_id=pid, price_per_litre=90, effective_from=date(2026, 12, 1))
        running = _sub(c, p["uid"], p["cow"], approval="Approved")
        _sub(c, p["uid"], p["buffalo"], approval="Waiting", **WAITING)
        _sub(c, p["uid"], p["goat"], approval="Rejected", **WAITING)
    a = fresh_db
    with a.app.app_context():
        for d in (7, 8, 10, 15):
            assert [r["sub"]["id"] for r in a.milk_plan(date(2026, 12, d))] == ([running] if d >= 10 else [])
        assert a.settle_deliveries(date(2026, 12, 20)) == 10  # 10 to 19 December, the approved one only
        assert {r["subscription_id"] for r in a.q("SELECT subscription_id FROM milk_deliveries")} == {running}
        bill = a._bill_summary(date(2026, 12, 1), date(2026, 12, 31), p["uid"])[0]
        assert (bill["litres"], bill["milk"], bill["due"]) == (20, 1800, 1800)


# ---- 0014: room for the client's own Excel files

OLD_0014 = ("cattle", "health_records", "milk_records", "breedings")
NEW_0014 = ("heats", "calvings", "animal_names", "import_files")


def _herd(c):
    """A cow with a treatment, milk of 2.25 and 5 litres and a service; her calf. As the live code (512f306) saves them."""
    cow = _insert(c, "cattle", tag_no="C-1", name="Gauri", sex="Female", dob=date(2020, 5, 1), nakshatra="mula")
    calf = _insert(c, "cattle", tag_no="C-2", sex="Female", dam_id=cow)
    _insert(c, "health_records", cattle_id=cow, date=date(2026, 12, 1), kind="Treatment", treatment="Tablets", cost=150)
    for session, litres in (("Morning", "2.25"), ("Evening", "5")):
        _insert(c, "milk_records", cattle_id=cow, date=date(2026, 12, 1), session=session, litres=Decimal(litres))
    service = _insert(c, "breedings", cattle_id=cow, date=date(2026, 3, 1), method="AI")
    return cow, calf, service


def _name(c, key, cattle_id):
    c.execute("INSERT INTO animal_names (name_key, name, cattle_id) VALUES (%s, %s, %s)", (key, key.title(), cattle_id))


def _count_all(c, tables):
    return {t: c.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in tables}


def test_migration_0014_keeps_what_is_there(empty_db):
    alembic("downgrade", "base")
    alembic("upgrade", "0013")
    with _connect(empty_db) as c:
        cow = _herd(c)[0]
        before = _everything(c, OLD_0014)
    alembic("upgrade", "0014")
    with _connect(empty_db) as c:
        after = _everything(c, OLD_0014)
        for table in OLD_0014:
            for old, now in zip(before[table], after[table], strict=True):
                assert {k: now[k] for k in old} == old, table
        assert {(r["other_name"], r["birth_time"], r["left_on"], r["left_note"]) for r in after["cattle"]} == {(None,) * 4}
        assert [r["date_to"] for r in after["health_records"]] == [None]
        assert [r["litres"] for r in after["milk_records"]] == [Decimal("2.25"), Decimal("5")]
        _insert(c, "milk_records", cattle_id=cow, date=date(2026, 12, 2), session="Morning", litres=Decimal("2.125"))
        assert c.execute("SELECT litres FROM milk_records WHERE date='2026-12-02'").fetchone()["litres"] == Decimal("2.125")
        assert _count_all(c, NEW_0014) == dict.fromkeys(NEW_0014, 0)


def test_migration_0014_refuses_wrong_rows(empty_db):
    def refused(error, rule, fn, *args, **kw):
        with pytest.raises(error) as e:
            fn(*args, **kw)
        assert e.value.diag.constraint_name == rule or rule is None

    check, unique = psycopg.errors.CheckViolation, psycopg.errors.UniqueViolation
    with _connect(empty_db) as c:
        cow, calf, service = _herd(c)
        day = date(2026, 12, 1)
        refused(check, "health_records_date_to", _insert, c, "health_records", cattle_id=cow, date=day, kind="Treatment",
                date_to=date(2026, 11, 30))
        _insert(c, "health_records", cattle_id=cow, date=day, kind="Treatment", date_to=day)  # one day, written from-to

        _insert(c, "heats", cattle_id=cow, date=day)
        refused(unique, "heats_cattle_id_date_key", _insert, c, "heats", cattle_id=cow, date=day)
        _insert(c, "heats", cattle_id=calf, date=day)  # another animal on the same day

        twin = {"cattle_id": cow, "date": day, "kind": "Delivery", "calf_sex": "Female", "nakshatra": "rohini"}
        _insert(c, "calvings", calf_id=calf, breeding_id=service, **twin)
        _insert(c, "calvings", **twin)  # twins: two on the same day
        _insert(c, "calvings", cattle_id=cow, date=date(2025, 1, 1), kind="Abortion")
        for wrong in ({"kind": "Birth"}, {"calf_sex": "Calf"}, {"nakshatra": "pluto"}):
            refused(check, None, _insert, c, "calvings", **{**twin, **wrong})
        refused(psycopg.errors.NotNullViolation, None, _insert, c, "calvings", cattle_id=cow, date=day)  # no kind

        _name(c, "gauri", cow)
        refused(unique, "animal_names_pkey", _name, c, "gauri", calf)

        admin = _insert(c, "users", username="boss", password_hash="x", full_name="Boss", role="admin")
        file = {"user_id": admin, "kind": "milk", "filename": "milk.xlsx", "data": b"PK\x03\x04"}
        f = _insert(c, "import_files", nonce="n1", **file)
        row = c.execute("SELECT choices, created_at FROM import_files WHERE id=%s", (f,)).fetchone()
        assert row["choices"] == {} and row["created_at"] is not None
        refused(unique, "import_files_nonce_key", _insert, c, "import_files", nonce="n1", **file)


def test_migration_0014_deleting_an_animal_or_user(empty_db):
    with _connect(empty_db) as c:
        cow, calf, service = _herd(c)
        other = _insert(c, "cattle", tag_no="C-3", sex="Female")
        for animal in (cow, other):
            _insert(c, "heats", cattle_id=animal, date=date(2026, 12, 1))
            _name(c, f"name-{animal}", animal)
        born = _insert(c, "calvings", cattle_id=cow, date=date(2026, 12, 1), kind="Delivery", calf_id=calf,
                       breeding_id=service)
        _insert(c, "calvings", cattle_id=other, date=date(2026, 12, 1), kind="Abortion")
        c.execute("DELETE FROM breedings WHERE id=%s", (service,))
        c.execute("DELETE FROM cattle WHERE id=%s", (calf,))
        assert c.execute("SELECT calf_id, breeding_id FROM calvings WHERE id=%s", (born,)).fetchone() == \
            {"calf_id": None, "breeding_id": None}  # the calving stays on the mother's record
        c.execute("DELETE FROM cattle WHERE id=%s", (cow,))
        for table in ("heats", "calvings", "animal_names"):
            assert {r["cattle_id"] for r in c.execute(f"SELECT cattle_id FROM {table}")} == {other}, table
        admin = _insert(c, "users", username="boss", password_hash="x", full_name="Boss", role="admin")
        _insert(c, "import_files", nonce="n1", user_id=admin, kind="milk", filename="milk.xlsx", data=b"x")
        c.execute("DELETE FROM users WHERE id=%s", (admin,))
        assert _count_all(c, ["import_files"]) == {"import_files": 0}


def test_migration_0014_undo_with_new_rows_and_upgrade_again(empty_db):
    alembic("downgrade", "base")
    alembic("upgrade", "0013")
    with _connect(empty_db) as c:
        shape_0013 = _shape(c)
    alembic("upgrade", "0014")
    with _connect(empty_db) as c:
        shape_0014 = _shape(c)
        cow, calf, service = _herd(c)
        c.execute("UPDATE cattle SET other_name='Moti', birth_time='6-7 AM', left_on='2026-12-20', left_note='Sold'"
                  " WHERE id=%s", (calf,))
        c.execute("UPDATE health_records SET date_to='2026-12-05'")
        _insert(c, "milk_records", cattle_id=cow, date=date(2026, 12, 2), session="Morning", litres=Decimal("2.125"))
        _insert(c, "heats", cattle_id=cow, date=date(2026, 11, 1))
        _insert(c, "calvings", cattle_id=cow, date=date(2026, 12, 1), kind="Delivery", calf_id=calf, breeding_id=service)
        _name(c, "gauri", cow)
        admin = _insert(c, "users", username="boss", password_hash="x", full_name="Boss", role="admin")
        _insert(c, "import_files", nonce="n1", user_id=admin, kind="milk", filename="milk.xlsx", data=b"x")
        before = _everything(c, OLD_0014)
    alembic("downgrade", "0013")
    with _connect(empty_db) as c:
        assert _shape(c) == shape_0013  # nothing of 0014 is left
        after = _everything(c, OLD_0014)
        for table in OLD_0014:
            kept = lambda row: {k: row[k] for k in after[table][0] if k != "litres"}  # noqa: E731
            assert [kept(r) for r in after[table]] == [kept(r) for r in before[table]], table
        assert [str(r["litres"]) for r in after["milk_records"]] == ["2.25", "5.00", "2.13"]  # the third decimal rounds
    alembic("upgrade", "0014")
    with _connect(empty_db) as c:
        assert _shape(c) == shape_0014
        now = _everything(c, OLD_0014)
        assert {(r["other_name"], r["left_on"]) for r in now["cattle"]} == {(None, None)}
        assert [r["date_to"] for r in now["health_records"]] == [None]
        assert _count_all(c, NEW_0014) == dict.fromkeys(NEW_0014, 0)


def test_calvings_take_the_same_nakshatras_as_cattle(empty_db):
    from services import nakshatra as nak
    with _connect(empty_db) as c:
        rules = c.execute("SELECT conrelid::regclass::text AS t, pg_get_constraintdef(oid) AS def FROM pg_constraint"
                          " WHERE contype='c' AND conrelid IN ('cattle'::regclass, 'calvings'::regclass)"
                          " AND pg_get_constraintdef(oid) LIKE '%nakshatra%'").fetchall()
    defs = {r["t"]: r["def"] for r in rules}
    assert len(rules) == 2 and set(defs) == {"cattle", "calvings"}
    assert defs["calvings"] == defs["cattle"]
    assert re.findall(r"'(\w+)'", defs["calvings"]) == nak.KEYS
