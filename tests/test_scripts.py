"""Tests for the schema files, the Alembic migrations and the demo seed."""
import importlib.util
import os
import re
import subprocess
import sys

import psycopg
import pytest

from conftest import ROOT, TEST_URL, alembic, reset_db

# every table the migrations create, besides alembic_version
TABLES = {"users", "cattle", "products", "orders", "order_items", "health_records", "vaccinations", "feedings",
          "breedings", "milk_records", "tasks", "task_animals", "text_translations", "settings", "task_events",
          "milk_subscriptions", "milk_subscription_terms", "milk_pauses", "milk_prices", "milk_day_requests",
          "milk_deliveries", "milk_complaints", "milk_payments"}


MIGRATIONS = ["0001_initial_schema.py", "0002_tasks.py", "0003_text_translations.py", "0004_user_city_pincode.py",
              "0005_order_expected_delivery.py", "0006_home_delivery.py", "0007_breeding_reminders_genetics.py",
              "0008_task_review.py", "0009_cattle_nakshatra.py", "0010_milk_subscriptions.py",
              "0011_milk_unique_translation_fixes.py", "0012_payment_request_id.py"]  # in order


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
