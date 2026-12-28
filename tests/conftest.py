"""Shared test setup.

The tests WIPE their database. By default they use only DATABASE_URL_TEST_LOCAL: PostgreSQL on this PC, host
127.0.0.1 or localhost, database cattle_test. `pytest --neon` runs them on the Neon test branch (DATABASE_URL_TEST)
instead, for a last check before going live. Either way the run stops before touching anything if the setting is
missing or points anywhere else; it never falls back to another database, and never uses DATABASE_URL (main).
"""
import html
import os
import re
import sys
from urllib.parse import urlsplit

import pytest
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
load_dotenv(os.path.join(ROOT, ".env"))

LOCAL_HOSTS = ("127.0.0.1", "localhost")
LOCAL_DATABASE = "cattle_test"
TEST_URL = None  # the database this run wipes and uses, chosen in pytest_configure (before any test file loads)


def _target(url):
    u = urlsplit(url)
    return (u.hostname or "").replace("-pooler", ""), u.port, u.path


def pytest_addoption(parser):
    parser.addoption("--neon", action="store_true",
                     help="run on the Neon test branch (DATABASE_URL_TEST) instead of the local cattle_test database")


def _choose_test_database(neon):
    """The database to wipe and use; stops the run (and names only the setting, never its value) otherwise."""
    main = os.environ.get("DATABASE_URL")
    if neon:
        url = os.environ.get("DATABASE_URL_TEST")
        if not url:
            pytest.exit("--neon: DATABASE_URL_TEST is not set. Nothing was touched.", returncode=2)
        if main and _target(url)[0] == _target(main)[0]:
            pytest.exit("--neon: DATABASE_URL_TEST is on the same host as DATABASE_URL (main); refusing to run."
                        " Nothing was touched.", returncode=2)
        return url
    url = os.environ.get("DATABASE_URL_TEST_LOCAL")
    if not url:
        pytest.exit("DATABASE_URL_TEST_LOCAL is not set. The tests wipe their database, so they run only on the local"
                    f" {LOCAL_DATABASE} database (or the Neon test branch with --neon). Nothing was touched.",
                    returncode=2)
    u = urlsplit(url)
    if u.hostname not in LOCAL_HOSTS or u.path.lstrip("/") != LOCAL_DATABASE:
        pytest.exit(f"DATABASE_URL_TEST_LOCAL must point at the {LOCAL_DATABASE} database on 127.0.0.1 or localhost;"
                    " refusing to run. Nothing was touched.", returncode=2)
    return url


# ------------------------------------------------------------------ one test run at a time
# Two runs on the same test database wipe it under each other: one drops the schema while the other holds locks or
# connections, and every request then waits for a connection (PoolTimeout). The first run takes a PostgreSQL
# advisory lock for its whole session; a second run finds it taken and stops before touching anything. A session
# lock needs a session of its own, so it goes to the endpoint directly, not through the -pooler (PgBouncer) host.
RUN_LOCK_KEY = 2026122701
_run_lock = None
_DB_KEY = pytest.StashKey[str]()


def _direct(url):
    u = urlsplit(url)
    return url.replace(u.hostname, u.hostname.replace("-pooler", ""), 1) if u.hostname else url


def pytest_configure(config):
    global _run_lock, TEST_URL
    import psycopg
    TEST_URL = _choose_test_database(config.getoption("--neon"))
    os.environ["DATABASE_URL"] = TEST_URL  # app.py reads DATABASE_URL; set before app is imported (in a fixture)
    os.environ["DATABASE_URL_TEST"] = TEST_URL  # seed_demo.py (run by test_scripts) seeds only that database
    os.environ["DATA_TRANSLATION"] = "off"  # no calls to the translation service; tests that need it fake it
    config.stash[_DB_KEY] = "Neon test branch" if config.getoption("--neon") else f"local {LOCAL_DATABASE}"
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
    cfg.attributes["url"] = _direct(TEST_URL)  # migrations go to the endpoint itself, not through the pooler
    cfg.attributes["skip_logging"] = True
    getattr(command, cmd)(cfg, rev)


RESET_RETRIES = []  # (India time, error) of each reset tried again; listed at the end of the run


def reset_db():
    """Wipe the test database whatever state it is in, then build it with `alembic upgrade head`.

    Both go to the endpoint directly, not through Neon's pooler (PgBouncer): run through the pooler, the migrations'
    one long transaction lost its connection several times on 28 Dec ("server closed the connection unexpectedly"),
    and Neon advises direct connections for schema changes. The app's own pool stays on the pooler. Should the
    connection still be lost, the reset (which drops the schema first) is tried once more, and every retry is
    listed at the end of the run."""
    import psycopg
    from sqlalchemy.exc import OperationalError as SAOperationalError

    def once():
        with psycopg.connect(_direct(TEST_URL), prepare_threshold=None, autocommit=True) as c:
            # IF EXISTS: a connection lost between these two lines leaves no schema, and the next run must still start
            c.execute("DROP SCHEMA IF EXISTS public CASCADE")
            c.execute("CREATE SCHEMA public")
        alembic("upgrade", "head")
    try:
        once()
    except (psycopg.OperationalError, SAOperationalError) as e:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        RESET_RETRIES.append((datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M:%S IST"),
                              str(e).strip().splitlines()[0][:200]))
        once()


def pytest_report_header(config):
    return f"test database: {config.stash.get(_DB_KEY, '?')}"


def pytest_terminal_summary(terminalreporter):
    for when, error in RESET_RETRIES:
        terminalreporter.write_line(f"Test database reset tried again at {when} after: {error}", yellow=True)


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


def beside(page, name):
    """The problem drawn beside the field `name` ('' if there is none): in the page right after that field, with no
    other field in between, and tied to it for screen readers (a group of boxes: its message is in the group)."""
    m = re.search(rf'<span class="field-error" id="err-{re.escape(name)}" role="alert">(.*?)</span>', page, re.S)
    if m is None:
        return ""
    before = page[:m.start()]
    field = before.rindex(f'name="{name}"')
    assert set(re.findall(r'(?<![-\w])name="([^"]*)"', before[field:])) == {name}, f"{name}: the message is beside another field"
    tag = before[before.rindex("<", 0, field):]
    if not re.match(r'<input[^>]*type="(checkbox|radio)"', tag):
        assert f'aria-invalid="true" aria-describedby="err-{name}' in tag[:tag.index(">")], f"{name}: not tied to its message"
    return html.unescape(m[1])
