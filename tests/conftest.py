"""Shared test setup.

The tests WIPE their database, so they only ever use DATABASE_URL_TEST (a separate Neon
branch or a local Postgres) and refuse to start if it is missing or is the main database.
"""
import os
import sys
from urllib.parse import urlsplit

import pytest
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
load_dotenv(os.path.join(ROOT, ".env"))


def _target(url):
    u = urlsplit(url)
    return (u.hostname or "").replace("-pooler", ""), u.port, u.path


TEST_URL = os.environ.get("DATABASE_URL_TEST")
if not TEST_URL:
    pytest.exit("DATABASE_URL_TEST is not set. The tests wipe their database, so they never use DATABASE_URL.",
                returncode=2)
if os.environ.get("DATABASE_URL") and _target(TEST_URL) == _target(os.environ["DATABASE_URL"]):
    pytest.exit("DATABASE_URL_TEST points at the same database as DATABASE_URL; refusing to run.", returncode=2)
os.environ["DATABASE_URL"] = TEST_URL  # app.py reads DATABASE_URL; set it before app is imported
os.environ["DATA_TRANSLATION"] = "off"  # no calls to the translation service; tests that need it fake it


# ------------------------------------------------------------------ one test run at a time
# Two runs on the same test database wipe it under each other: one drops the schema while the other holds locks or
# connections, and every request then waits for a connection (PoolTimeout). The first run takes a PostgreSQL
# advisory lock for its whole session; a second run finds it taken and stops before touching anything. A session
# lock needs a session of its own, so it goes to the endpoint directly, not through the -pooler (PgBouncer) host.
RUN_LOCK_KEY = 2026122701
_run_lock = None


def _direct(url):
    u = urlsplit(url)
    return url.replace(u.hostname, u.hostname.replace("-pooler", ""), 1) if u.hostname else url


def pytest_configure(config):
    global _run_lock
    import psycopg
    _run_lock = psycopg.connect(_direct(TEST_URL), autocommit=True, application_name="pytest run lock")
    if not _run_lock.execute("SELECT pg_try_advisory_lock(%s)", (RUN_LOCK_KEY,)).fetchone()[0]:
        holder = _run_lock.execute(
            "SELECT a.application_name, a.client_addr, now() - a.backend_start AS running FROM pg_locks l"
            " JOIN pg_stat_activity a ON a.pid = l.pid WHERE l.locktype = 'advisory' AND l.objid = %s",
            (RUN_LOCK_KEY % 2**32,)).fetchone()
        _run_lock.close()
        _run_lock = None
        pytest.exit("Another test run is using the test database"
                    + (f" (running for {holder[2]})" if holder else "") + ". Wait for it to end, or stop it and"
                    " every python.exe it started, then try again.", returncode=3)


def pytest_unconfigure(config):
    global _run_lock
    if _run_lock is not None:  # closing the session frees the lock (so does a run that dies: the socket closes)
        _run_lock.close()
        _run_lock = None


def alembic(cmd, rev):
    from alembic import command
    from alembic.config import Config
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.attributes["url"] = TEST_URL
    cfg.attributes["skip_logging"] = True
    getattr(command, cmd)(cfg, rev)


def reset_db():
    """Wipe the test database whatever state it is in, then build it with `alembic upgrade head`."""
    import psycopg
    with psycopg.connect(TEST_URL, prepare_threshold=None, autocommit=True) as c:
        # IF EXISTS: a connection lost between these two lines leaves no schema, and the next run must still start
        c.execute("DROP SCHEMA IF EXISTS public CASCADE")
        c.execute("CREATE SCHEMA public")
    alembic("upgrade", "head")


class _PoolErrors:
    """Keeps the pool's last "error connecting" message, so a run that can't connect says why."""
    def __init__(self):
        import logging
        self.last = None
        self.handler = logging.Handler()
        self.handler.emit = lambda record: setattr(self, "last", record.getMessage())
        logging.getLogger("psycopg.pool").addHandler(self.handler)


@pytest.fixture(scope="session")
def app_module():
    errors = _PoolErrors()
    reset_db()  # app.py checks for tables when imported
    import app
    import psycopg_pool
    app.app.config["TESTING"] = True
    try:  # can the app's pool connect at all? If not, stop now with the reason, not with a PoolTimeout per test
        app.pool.wait(timeout=20)
    except psycopg_pool.PoolTimeout:
        pytest.exit("The app's connection pool could not connect to the test database within 20 s"
                    f" ({app.pool.get_stats()}). Last connection error: {errors.last or 'none logged'}", returncode=4)
    yield app
    app.pool.close()  # every connection back to the server before the run ends


@pytest.fixture(scope="module")
def fresh_db(app_module):
    """Each test module starts from an empty, freshly migrated database with only the admin user."""
    reset_db()
    app_module.init_db()
    return app_module


def farm_today():
    """Today at the farm (India time), as the app counts it. Read it when a test uses it, never once when a file
    loads: a full run can cross midnight, and the app's "today" moves on with it."""
    import app
    return app.farm_today()


class Browser:
    """A logged-in test client that adds the CSRF token to every POST."""

    def __init__(self, client):
        self.client = client

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, data=None, **kw):
        with self.client.session_transaction() as s:
            token = s.get("csrf")
        return self.client.post(url, data={**(data or {}), "csrf": token}, **kw)


def login(app_module, username, password):
    b = Browser(app_module.app.test_client())
    b.get("/login")  # sets the CSRF token in the session
    r = b.post("/login", {"username": username, "password": password})
    assert r.status_code == 302, f"login failed for {username}"
    return b
