"""VrushaA2 Dairy Tech: the company website and the VrushaA2 web application (Flask + PostgreSQL)."""
import atexit
import copy
import io
import os
import re
import secrets
import threading
import weakref
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import flask
import psycopg
from dotenv import load_dotenv
from flask import (Flask, abort, flash, g, has_request_context, redirect, request, send_file, session,
                   url_for)
from werkzeug.exceptions import HTTPException
from itsdangerous import BadSignature, URLSafeTimedSerializer
from psycopg.rows import dict_row
import psycopg_pool
from psycopg_pool import ConnectionPool
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import i18n
import panchang
from services import analytics, breeding, bulk_io, checks
from services import milk as msub
from services import nakshatra as nak
from services import tasks as taskflow

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
TIMEZONE = "Asia/Kolkata"  # order times and "this month" are counted in farm time


def farm_now():
    """The time at the farm (India time), with its zone. The milk cutoff (8:30 PM) is checked against this."""
    return datetime.now(ZoneInfo(TIMEZONE))


def farm_today():
    """Today's date at the farm (India time). The server may run in UTC, a day behind until 5:30 AM IST."""
    return farm_now().date()

load_dotenv(os.path.join(BASE_DIR, ".env"))  # real environment variables win over .env


def _env(name):
    if not os.environ.get(name):
        raise SystemExit(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return os.environ[name]


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # photo uploads and import files
MAX_UPLOAD = app.config["MAX_CONTENT_LENGTH"] - 64 * 1024  # a chosen file, checked in the page before it is sent: the limit counts the whole form
app.secret_key = _env("SECRET_KEY")
# Log out after an hour without a click. Every request restarts the hour, and Flask also refuses
# a login cookie older than this, so a browser that restores its tabs cannot keep someone signed in.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=1)
# the login cookie: not sent by other sites' forms and links that post (Lax), and only over HTTPS on Vercel. A farm
# owner's own server with HTTPS needs the same (FIX_PLAN.md, before handover); local runs are plain HTTP.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("VERCEL"))

# ---------------------------------------------------------------- database


def _configure(conn):
    # set_config, not SET: SET cannot take a bound parameter
    conn.execute("SELECT set_config('TimeZone', %s, false)", (TIMEZONE,))


# Autocommit: each q()/ex() stands alone; group statements with `with get_db().transaction():`.
# prepare_threshold=None because Neon's pooled endpoint (PgBouncer) can't keep prepared statements.
# check_connection replaces connections that died while Neon's compute was asleep.
# A request waits at most POOL_WAIT_SECONDS for a free connection, then gets the "busy, please try again" page
# (db_busy below) instead of hanging; the pool keeps trying to connect in the background, so the next request works
# as soon as Neon answers again. The pool is not made bigger: every copy of the app on Vercel has its own.
# A dead or very slow connection is given up on quickly, instead of waiting for the operating system's own TCP
# give-up (about 21 s on Windows, many minutes on Linux): a new connection may take DB_CONNECT_TIMEOUT seconds to
# open (the pool keeps trying in the background); an idle one Neon dropped silently is noticed by TCP keepalive
# (idle 10 s, then probes 3 s apart) and replaced by check_connection before a request uses it; and data that goes
# unanswered for DB_TCP_USER_TIMEOUT_MS ends the connection (Linux, as on Vercel; other systems ignore it).
# On top of that, a time limit while a web request runs (scripts, migrations and the seed have none): a statement
# with no answer in DB_STATEMENT_LIMIT seconds is cut (its connection closed, never reused), and a page may spend
# DB_PAGE_LIMIT seconds on the database in all, its one repeated read included. A server that stays connected but
# silent otherwise makes a page wait until it answers. A route that needs more says so with @db_limits.
POOL_WAIT_SECONDS = 5
DB_STATEMENT_LIMIT = 8.0
DB_PAGE_LIMIT = 15.0
DB_CONNECT_TIMEOUT = 5
DB_TCP_USER_TIMEOUT_MS = 5000
DB_KEEPALIVE = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 3, "keepalives_count": 3}
_cut_connections = weakref.WeakSet()  # connections cut by the time limit: closed, never handed out again


def db_limits(statement=None, page=None):
    """A route that can need more time than DB_STATEMENT_LIMIT / DB_PAGE_LIMIT. Measured on two years of a large farm
    (Neon, 28 Dec): all 292,000 milk records exported in 42 s (one statement 24 s); 5,000 animals imported in 49 s
    (one statement 47 s); 5,000 milk rows imported in 15 s; Analytics for two years 12 s."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            g.db_limits = wrapper.db_limits
            return fn(*a, **kw)
        wrapper.db_limits = (statement or DB_STATEMENT_LIMIT, page or DB_PAGE_LIMIT)
        return wrapper
    return deco


def _db_time_left():
    """Seconds this page may still spend on the database; None outside a web request (no limit)."""
    if not has_request_context() or "started" not in g:
        return None
    return g.get("db_limits", (DB_STATEMENT_LIMIT, DB_PAGE_LIMIT))[1] - (time.perf_counter() - g.started)


_WaitTimeout = getattr(psycopg.errors, "_WaitTimeout", None)  # psycopg 3.2+: Connection.wait(timeout=) ran out


def _note_saving(conn, query):
    """A POST that has begun to change data can't be sure it wasn't saved if the database then fails (db_busy)."""
    if has_request_context() and (conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE or (
            isinstance(query, str) and query.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE"))):
        g.saving = True


class _LimitedCursor(psycopg.Cursor):
    def execute(self, query, params=None, **kw):
        _note_saving(self.connection, query)
        return super().execute(query, params, **kw)

    def executemany(self, query, params_seq, **kw):
        _note_saving(self.connection, query)
        return super().executemany(query, params_seq, **kw)


class _LimitedConnection(psycopg.Connection):
    """The app's connections. Every wait for the server's answer (a statement, a pipeline, BEGIN, COMMIT, the pool's
    check) is limited while a web request runs: DB_STATEMENT_LIMIT, or less if the page's DB_PAGE_LIMIT is nearer.
    When it runs out the connection is closed (the pool never hands it out again) and the statement fails as a lost
    connection: a read may be repeated once, a save never is (db_busy then says it may have been saved)."""

    def wait(self, gen, interval=0.1, timeout=None):
        left = _db_time_left()
        if left is None or _WaitTimeout is None:
            return super().wait(gen, interval=interval, timeout=timeout)
        limit = max(min(g.get("db_limits", (DB_STATEMENT_LIMIT,))[0], left), 0.5)
        if timeout is not None and timeout <= limit:
            return super().wait(gen, interval=interval, timeout=timeout)
        try:
            return super().wait(gen, interval=interval, timeout=limit)
        except _WaitTimeout:
            g.db_cut = g.get("db_cut", 0) + 1
            _cut_connections.add(self)
            self.pgconn.finish()  # mid-statement: its state is unknown, so it is not used again
            raise psycopg.OperationalError(f"no answer from the database within {limit:.1f} s (time limit)") from None

    def transaction(self, *args, **kw):
        if has_request_context():
            g.saving = True
        return super().transaction(*args, **kw)


def _give_back(conn):
    """Return a connection to the pool; one cut by the time limit is closed first, so it is never reused."""
    if conn in _cut_connections:
        conn.close()
    pool.putconn(conn)


pool = ConnectionPool(_env("DATABASE_URL"), min_size=1, max_size=int(os.environ.get("DB_POOL_SIZE", 5)),
                      connection_class=_LimitedConnection,
                      kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": None,
                              "cursor_factory": _LimitedCursor,
                              "connect_timeout": DB_CONNECT_TIMEOUT, "tcp_user_timeout": DB_TCP_USER_TIMEOUT_MS,
                              **DB_KEEPALIVE},
                      configure=_configure, check=ConnectionPool.check_connection, timeout=POOL_WAIT_SECONDS,
                      open=True)
atexit.register(pool.close)
QUERY_STATS = os.environ.get("QUERY_STATS") == "1"  # a Server-Timing header with each page's queries (local use)


def get_db():
    if "db" not in g:
        left = _db_time_left()
        g.db = pool.getconn(timeout=POOL_WAIT_SECONDS if left is None else max(min(POOL_WAIT_SECONDS, left), 0.5))
    return g.db


def give_back_db():
    """Return this request's connection to the pool now (before a slow call to another service), if it holds no
    open transaction: nothing unsaved, no locks. True if it was given back (get_db() takes one again)."""
    db = g.get("db")
    if db is None:
        return True
    if db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        return False
    _give_back(g.pop("db"))
    return True


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        _give_back(db)  # also after an error: the pool rolls back anything left open before reusing it


def _timed(run):
    t = time.perf_counter()
    try:
        return run()
    finally:
        if has_request_context():
            g.qcount = g.get("qcount", 0) + 1
            g.qms = g.get("qms", 0.0) + (time.perf_counter() - t) * 1000


def q(sql, args=(), one=False):
    db = get_db()
    in_transaction = db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE
    try:
        rows = _timed(lambda: db.execute(sql, args).fetchall())
    except psycopg.OperationalError:
        # Neon occasionally drops a connection mid-query, or the time limit cut it. A read outside a transaction
        # is safe to repeat once on a fresh connection, if the page still has time; writes (ex) never are.
        if in_transaction or not _time_for_a_repeat():
            raise
        _give_back(g.pop("db"))  # the pool discards it if it is no longer usable
        rows = _timed(lambda: get_db().execute(sql, args).fetchall())
    return (rows[0] if rows else None) if one else rows


def q_many(*queries):
    """Several reads [(sql, args), ...] sent together in one round trip (a psycopg pipeline): [rows, ...].
    Rows keep their column types (dates, Decimals) as with q()."""
    def run(db):
        with db.pipeline():
            curs = [db.execute(sql, args) for sql, args in queries]
        return [c.fetchall() for c in curs]
    db = get_db()
    in_transaction = db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE
    try:
        out = _timed(lambda: run(db))
    except psycopg.OperationalError:  # as in q(): reads outside a transaction are repeated once, if time is left
        if in_transaction or not _time_for_a_repeat():
            raise
        _give_back(g.pop("db"))
        out = _timed(lambda: run(get_db()))
    if has_request_context():
        g.qcount = g.get("qcount", 0) + len(queries) - 1  # each statement counts, as with q()
    return out


def _time_for_a_repeat():
    left = _db_time_left()
    return left is None or left > 1.0


def ex(sql, args=()):
    """Run an INSERT, UPDATE or DELETE. An INSERT returns the new row's id."""
    insert = sql.lstrip().upper().startswith("INSERT")
    if insert and "RETURNING" not in sql.upper():
        sql += " RETURNING id"
    cur = _timed(lambda: get_db().execute(sql, args))
    return cur.fetchone()["id"] if insert else None


@app.after_request
def page_headers(resp):
    """Browser safety on every answer: no page of the app inside another site's frame (a hidden click on Delete),
    files are what their type says, and other sites are not told which page a link was on.
    A page seen while logged in is not kept by the browser: after Log out, Back shows the login page, not the
    last farm page, to the next person on a shared phone or PC. Static files stay cached."""
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if has_request_context() and request.endpoint != "static" and session.get("user_id") is not None:
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.after_request
def query_stats(resp):
    if QUERY_STATS and has_request_context():
        resp.headers["Server-Timing"] = f'db;desc="{g.get("qcount", 0)} queries";dur={g.get("qms", 0.0):.0f}'
    return resp


def init_db():
    """Create a first admin account if there are no users. Tables come from `alembic upgrade head`."""
    with app.app_context():
        if q("SELECT to_regclass('public.users') AS t", one=True)["t"] is None:
            raise SystemExit("The database has no tables yet. Run: alembic upgrade head")
        if not q("SELECT 1 FROM users LIMIT 1"):
            ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
               ("admin", generate_password_hash("admin123"), "Farm Administrator", "admin"))
            print("Created admin account: username 'admin', password 'admin123'. Change it after logging in.")


# ---------------------------------------------------------------- auth & helpers

def current_user():
    uid = session.get("user_id")
    if uid is None or g.get("db_down"):  # the busy page draws without the database
        return None
    if "user" not in g:
        user = q("SELECT u.*, COALESCE(s.value, '0') AS login_count FROM users u LEFT JOIN settings s"
                 " ON s.key = 'login:' || u.id WHERE u.id=%s AND u.active=1", (uid,), one=True)
        # Log out, a password change or reset raises the user's login count: every login made before it ends,
        # also a copy of the cookie. No count yet (in the settings table or in the session) is 0.
        if user is not None and user.pop("login_count") != session.get("login_count", "0"):
            user = None
            _forget_login()
        g.user = user
    return g.user


def _log_in(uid):
    """This browser is logged in as uid, with the user's login count of now (see current_user)."""
    row = q("SELECT value FROM settings WHERE key=%s", (f"login:{uid}",), one=True)
    session["user_id"], session["login_count"] = uid, row["value"] if row else "0"
    g.pop("user", None)


def _end_logins(uid):
    """Ends every login of uid (all browsers and copies of the cookie) by raising the login count; returns it."""
    return _timed(lambda: get_db().execute(
        "INSERT INTO settings (key, value) VALUES (%s, '1') ON CONFLICT (key) DO UPDATE"
        " SET value = (settings.value::int + 1)::text RETURNING value", (f"login:{uid}",)).fetchone())["value"]


def _forget_login():
    for key in ("user_id", "login_count", "cart", "milk_cart", "milk_when"):
        session.pop(key, None)


def login_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            user = current_user()
            if user is None:
                if request.method == "GET" and not _wants_json():  # an inline button gets no page to show it on
                    flash(tr("Please log in to continue."), "ok")
                # back to the same page after logging in, with what followed "?" (the milk and litres chosen)
                return redirect(url_for("login", next=request.full_path.rstrip("?") if request.method == "GET"
                                        else request.path))
            if roles and user["role"] not in roles:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


FARM = ("admin", "staff")


@app.before_request
def csrf_protect():
    g.started = time.perf_counter()  # for the busy log: how long the request had run
    session.permanent = True  # a cookie with an expiry date (see PERMANENT_SESSION_LIFETIME)
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400, tr("Form expired, please go back and try again."))


# ---------------------------------------------------------------- language: English or Marathi

def lang():
    """The visitor's language, chosen with the switch in the header and kept in a cookie."""
    code = request.cookies.get("lang") if has_request_context() else None
    return code if code in i18n.LANGS else "en"


def tr(text, **kw):
    """Interface text in the visitor's language. Templates call it as _('...')."""
    return i18n.translate(text, lang(), **kw)


@app.template_filter("fdate")
def fdate(d, fmt="%d %b %Y"):
    """A date with month and weekday names in the visitor's language."""
    return i18n.date_text(d, fmt, lang()) if d else ""


REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")


def new_request_id():
    """A one-time id for a form that must be saved once (a payment): drawn with the page, sent with the form."""
    return secrets.token_urlsafe(16)


def short_months():
    """Jan … Dec in the visitor's language, as fdate writes them (for dates the browser writes, e.g. a confirm)."""
    return [fdate(date(2001, m, 1), "%b") for m in range(1, 13)]


def plural(n, one, many, shown=None, **kw):
    """Templates: {{ plural(total, '{n} animal', '{n} animals') }} (i18n.plural, in the visitor's language)."""
    return i18n.plural(n, one, many, lang(), shown=shown, **kw)


app.jinja_env.globals.update(_=tr, plural=plural, cutoff_text=lambda: cutoff_text(), short_months=short_months, new_request_id=new_request_id, LANGS=i18n.LANGS, BRAND=i18n.BRAND, COMPANY=i18n.COMPANY,
                             TAGLINE=i18n.TAGLINE, NAKSHATRAS=nak.NAKSHATRAS, nakshatra_name=nak.name)

# Text people type (animal names, notes, product names...) is stored as typed. In Marathi it is shown
# machine-translated (i18n.machine_translate), each text once: the result is kept in text_translations.
DATA_TRANSLATION = os.environ.get("DATA_TRANSLATION", "on") != "off"
_translation_paused_until = 0.0  # after a failed attempt, so a slow or unreachable service doesn't slow pages
_names_paused_until = 0.0  # the same for Google Input Tools (names written by sound); each service has its own pause


def _saved_translations():
    """English -> Marathi for typed text, read once per request; None before `alembic upgrade head`."""
    if "mr_saved" not in g and g.get("db_down"):
        g.mr_saved = {}
    if "mr_saved" not in g:
        try:
            g.mr_saved = {r["source"]: r["translated"]
                          for r in q("SELECT source, translated FROM text_translations WHERE lang='mr'")}
        except psycopg.errors.UndefinedTable:
            g.mr_saved = None
    return g.mr_saved


@app.template_filter("dv")
def data_text(text):
    """Text someone typed, in the visitor's language. Not yet translated: English, and noted for translation."""
    if not isinstance(text, str) or lang() != "mr" or not re.search("[A-Za-z]", text):
        return "" if text is None else text
    if text in i18n.MR:  # a breed, vaccine, feed... from the lists
        return i18n.MR[text]
    saved = _saved_translations()
    if saved is None:
        return text
    if text not in saved:
        g.setdefault("mr_missing", set()).add(text)
    return saved.get(text, text)


def _saved_names():
    """word -> its Marathi letters (lang 'mr-name'; Google Input Tools or an admin's correction), once per request."""
    if "mr_names" not in g:
        try:
            g.mr_names = {} if g.get("db_down") else {
                r["source"]: r["translated"] for r in q("SELECT source, translated FROM text_translations"
                                                        " WHERE lang='mr-name'")}
        except psycopg.errors.UndefinedTable:
            g.mr_names = None
    return g.mr_names


@app.template_filter("dn")
def data_name(text):
    """A name someone typed (a person, an animal, a place, an address), in Marathi written by sound, not translated:
    Patil is पाटील. Phones, emails, pincodes, tags and other numbers stay as typed (i18n.keep_as_typed). A word not
    yet written: as typed, and noted, so the page asks Google Input Tools (render_template)."""
    if not isinstance(text, str) or lang() != "mr" or not re.search("[A-Za-z]", text):
        return "" if text is None else text
    if text in i18n.MR:  # a place from the lists (Sangli)
        return i18n.MR[text]
    saved = _saved_names()
    if saved is None:
        return text
    local = g.get("mr_local_names", {})

    def look(word):
        if word in saved:
            return saved[word]
        if word in local:
            return local[word]
        g.setdefault("mr_missing_names", set()).add(word)
        return None
    return i18n.by_sound(text, look)


_translating = set()  # (kind, text) some request is sending to a service right now
_translating_lock = threading.Lock()


def _ask_other_service(kind, texts, call):
    """call(texts not yet in flight) with this request's database connection given back meanwhile: the answer, or
    None when nothing was asked (all in flight, or inside a transaction, which never lets its connection go).

    A text another request is already sending is not sent again: that page shows it as typed and the next one in
    Marathi. Without this, many pages showing the same new text all waited on the service together and then all
    wanted a database connection back at the same moment."""
    with _translating_lock:
        mine = sorted(t for t in set(texts) if (kind, t) not in _translating)[:40]
        if not mine or not give_back_db():
            return None
        _translating.update((kind, t) for t in mine)
    asked = time.perf_counter()
    try:
        return call(mine)
    finally:
        with _translating_lock:
            _translating.difference_update((kind, t) for t in mine)
        if "started" in g:  # the page's database time limit doesn't count the wait for the other service
            g.started += time.perf_counter() - asked


def _save_found(lang_code, found):
    """Automatic translations are added, never written over a row already there (an admin's correction stays)."""
    with get_db().cursor() as cur:
        cur.executemany("INSERT INTO text_translations (source, lang, translated) VALUES (%s, %s, %s)"
                        " ON CONFLICT DO NOTHING", [(src, lang_code, out) for src, out in found.items()])


def _translate_new(texts):
    """Translate texts no page has needed before and save them. True if any were saved."""
    global _translation_paused_until
    if not DATA_TRANSLATION or time.monotonic() < _translation_paused_until:
        return False
    found = _ask_other_service("mr", texts, lambda mine: i18n.machine_translate(
        mine, "mr", email=os.environ.get("MYMEMORY_EMAIL") or None))
    if found is None:
        return False
    if not found:
        _translation_paused_until = time.monotonic() + 600
        return False
    _save_found("mr", found)
    g.pop("mr_saved", None)
    return True


def _transliterate_new(words):
    """Names' words no page has needed before, written by sound: Google Input Tools first, saved. When it can't be
    reached (it is then left alone for 10 minutes), i18n.translit_local's rules write them for this page only, not
    saved, so Google is asked again later. True if the page should be drawn again."""
    global _names_paused_until
    if not DATA_TRANSLATION:
        return False
    if time.monotonic() < _names_paused_until:
        found = {}
    else:
        found = _ask_other_service("mr-name", words, i18n.transliterate)
        if found is None:
            return False
        if found:
            _save_found("mr-name", found)
            g.pop("mr_names", None)
        else:
            _names_paused_until = time.monotonic() + 600
    rest = {w: i18n.translit_local(w) for w in words if w not in found}
    g.mr_local_names = {**g.get("mr_local_names", {}), **{w: t for w, t in rest.items() if t != w}}
    return bool(found) or bool(g.mr_local_names)


def render_template(name, **context):
    """flask.render_template; a Marathi page showing newly typed text is drawn again once it is translated (and
    once its new names are written by sound)."""
    page = flask.render_template(name, **context)
    missing, names = g.pop("mr_missing", None), g.pop("mr_missing_names", None)
    redraw = bool(missing) and _translate_new(missing)
    redraw = (bool(names) and _transliterate_new(names)) or redraw
    if redraw:
        page = flask.render_template(name, **context)
        g.pop("mr_missing", None), g.pop("mr_missing_names", None)
    return page


@app.route("/lang/<code>")
def set_lang(code):
    resp = redirect(safe_local_url(request.args.get("next"), url_for("index")))
    if code in i18n.LANGS:
        resp.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax", httponly=True)
    return resp


def milk_cutoff():
    """Until when customers can change tomorrow's milk: the time set on Milk Settings (settings 'milk_cutoff'),
    8:30 PM until it is set. Read once per request."""
    if "milk_cutoff" not in g:
        try:
            row = None if g.get("db_down") else q("SELECT value FROM settings WHERE key='milk_cutoff'", one=True)
        except psycopg.errors.UndefinedTable:
            row = None
        g.milk_cutoff = (msub.parse_cutoff(row["value"]) if row else None) or msub.CUTOFF
    return g.milk_cutoff


def cutoff_text():
    """The cutoff as the page says it: 8:30 PM, in Marathi रात्री 8:30."""
    return i18n.clock_text(milk_cutoff(), lang())


def home_delivery():
    """Whether the farm is taking home deliveries; the owner switches it on Customer orders. Off until then."""
    try:
        row = q("SELECT value FROM settings WHERE key='home_delivery'", one=True)
    except psycopg.errors.UndefinedTable:  # before `alembic upgrade head`
        return False
    return bool(row) and row["value"] == "on"


@app.context_processor
def inject():
    cart = session.get("cart", {})
    if g.get("db_down"):  # the busy page: nothing from the database
        return {"user": None, "csrf_token": session.get("csrf", ""), "tasks_due": 0, "new_orders": 0,
                "milk_requests": 0, "milk_complaints": 0, "home_delivery": False, "cart_count": 0,
                "today": farm_today(), "lang": lang()}
    user = current_user()
    # for the menu: the tasks waiting for this user (the admin: to review or to assign; staff: their own sent
    # back, or due today or overdue), and orders nobody has dealt with yet (a green count)
    tasks_due = new_orders = milk_requests = milk_complaints = 0
    if user and user["role"] == "admin":
        tasks_due = q("SELECT COUNT(*) AS n FROM tasks WHERE status IN (%s, %s)",
                      (taskflow.SUBMITTED, taskflow.UNASSIGNED), one=True)["n"]
        # milk: requests for more milk waiting for an answer, and "not received" complaints to look at
        milk_requests, milk_complaints = milk_waiting(farm_today())
    elif user and user["role"] == "staff":
        tasks_due = q("SELECT COUNT(*) AS n FROM tasks WHERE assigned_to=%s AND (status=%s"
                      " OR (status=%s AND due_date<=%s))",
                      (user["id"], taskflow.REWORK, taskflow.ASSIGNED, farm_today()), one=True)["n"]
    if user and user["role"] in FARM:
        new_orders = q("SELECT COUNT(*) AS n FROM orders WHERE status='Pending'", one=True)["n"]
    return {"user": user, "csrf_token": session.get("csrf", ""), "tasks_due": tasks_due, "new_orders": new_orders,
            "milk_requests": milk_requests, "milk_complaints": milk_complaints,
            "home_delivery": home_delivery(),
            "cart_count": (sum(cart.values()) if cart else 0) + len(session.get("milk_cart") or {}),  # milk: 1 a line
            "today": farm_today(), "lang": lang()}


# ---------------------------------------------------------------- where each page sits: Back button and breadcrumbs

SITE_PAGES = {"site_about": "About us", "site_nakshatra": "Nakshatra cattle", "site_products": "Products",
              "site_order": "How to order", "site_contact": "Contact"}
TOP_PAGES = {"index", "website", "login", "dashboard"}  # no Back button on these (Analytics has one: to the dashboard)


def _home_of(user):
    """The first page of each kind of user: the dashboard, the shop, or the website."""
    if user is None:
        return "index", {}
    return ("dashboard" if user["role"] in FARM else "shop"), {}


def _request_kind():
    """The record type a page is about (/records/milk, /import?kind=milk, or the import form's choice).

    The form is read only if it can be: for an upload over the size limit, reading it raises the 413 again.
    """
    kind = (request.view_args or {}).get("kind") or request.args.get("kind")
    if kind is None and request.method == "POST":
        try:
            kind = request.form.get("kind")
        except HTTPException:
            kind = None
    return kind


def _parent(ep, args, user):
    """The page above (endpoint, view args), as (endpoint, args); None for a top page."""
    if ep in TOP_PAGES:
        return None
    kind = args.get("kind") or _request_kind()
    customer = user is not None and user["role"] == "customer"
    site_home = ("website" if user else "index"), {}
    parents = {
        "cattle_list": ("dashboard", {}), "cattle_profile": ("cattle_list", {}),
        "cattle_form": ("cattle_profile", {"cid": args["cid"]}) if args.get("cid") else ("cattle_list", {}),
        "records": ("dashboard", {}), "record_form": ("records", {"kind": kind}),
        "import_page": ("records", {"kind": kind}) if kind in RECORDS else ("cattle_list", {}),
        "import_confirm": ("import_page", {}), "tasks": ("dashboard", {}), "task_form": ("tasks", {}), "task_detail": ("tasks", {}),
        "products": ("dashboard", {}), "product_form": ("products", {}), "manage_orders": ("dashboard", {}),
        "users": ("dashboard", {}), "user_form": ("users", {}), "nakshatras": ("calendar", {}),
        "shop": site_home if customer else ("dashboard", {}), "cart": ("shop", {}), "my_orders": ("shop", {}),
        "order_detail": ("my_orders", {}) if customer else ("manage_orders", {}),
        "register": ("login", {}), **{p: site_home for p in SITE_PAGES},
        "milk_bill": ("milk_my", {}), "milk_settings": ("milk_my", {}), "milk_new": ("milk_my", {}),
        "farm_milk": ("dashboard", {}), "farm_milk_customers": ("farm_milk", {}), "farm_milk_bills": ("farm_milk", {}),
        "farm_milk_settings": ("farm_milk", {}), "milk_sub_new": ("farm_milk_customers", {}),
        "farm_milk_kind": ("farm_milk_settings", {}),
        "milk_bill_admin": ("farm_milk_bills", {}),
    }
    if ep in parents:
        return parents[ep]
    return site_home if ep in ("calendar", "profile") and user is None else _home_of(user)


def _page_label(ep, args):
    if ep == "records":
        return tr(RECORDS[args["kind"]]["title"])
    if ep == "cattle_profile":
        c = q("SELECT tag_no FROM cattle WHERE id=%s", (args["cid"],), one=True)
        return c["tag_no"] if c else tr("Animal")
    return tr({"index": "Home", "website": "Home", "dashboard": "Dashboard", "admin_analytics": "Analytics",
               "cattle_list": "Cattle", "tasks": "Tasks",
               "products": "Products and stock", "manage_orders": "Customer orders", "users": "Users",
               "calendar": "Calendar", "shop": "Shop", "my_orders": "My orders", "login": "Log in",
               "import_page": "Import from a file", "milk_my": "My milk", "milk_bill": "My bill",
               "milk_settings": "Milk settings", "milk_new": "Start a milk subscription",
               "farm_milk": "Milk", "farm_milk_customers": "Customers", "farm_milk_bills": "Bills",
               "farm_milk_settings": "Settings", "milk_sub_new": "New subscription", "farm_milk_kind": "Milk",
               **SITE_PAGES}.get(ep, ep))


@app.context_processor
def page_place():
    """trail: the pages above this one, [(label, url)] from the top; back_to: where "← Back" goes (None: no button).

    The Back button goes to the page above (a record form to its list, an animal to the register...), or to
    the page that sent you here when the link said so (?back=/cattle/12), so a form opened from an animal
    returns to it. The script in app.js uses the browser history when a page is not in this map.
    """
    if not has_request_context():
        return {}
    user, ep = current_user(), request.endpoint
    if ep is None or ep == "static":  # a page that was not found: back home
        url = url_for(_home_of(user)[0])
        return {"trail": [(_page_label(_home_of(user)[0], {}), url)], "back_to": url, "back_known": False,
                "page_kind": None}
    place = _page_place(user, ep)
    place["page_kind"] = _request_kind()  # for the menu: which record type is open
    return place


def _page_place(user, ep):
    trail, cur, seen = [], (ep, dict(request.view_args or {})), set()
    while (cur := _parent(*cur, user)) is not None and cur[0] not in seen and len(trail) < 6:
        seen.add(cur[0])
        if cur[0] == "records" and cur[1].get("kind") not in RECORDS:
            cur = ("dashboard", {})
        trail.insert(0, (_page_label(*cur), url_for(cur[0], **cur[1])))
    if ep in TOP_PAGES or not trail:
        return {"trail": [], "back_to": None, "back_known": True}
    back = request.args.get("back", "")
    back = back if back.startswith("/") and not back.startswith(("//", "/\\")) else trail[-1][1]
    return {"trail": trail, "back_to": back, "back_known": True}


# ---------------------------------------------------------------- lists: 25 rows a page

PER_PAGE = 25


def paged(sql, args, order):
    """One page of a list: (rows, pager). `sql` without ORDER BY; ?page=N in the address picks the page."""
    total = q(f"SELECT COUNT(*) AS n FROM ({sql}) AS x", args, one=True)["n"]
    pages = max(1, -(-total // PER_PAGE))
    page = min(max(request.args.get("page", 1, type=int) or 1, 1), pages)
    rows = q(f"{sql} ORDER BY {order} LIMIT {PER_PAGE} OFFSET {(page - 1) * PER_PAGE}", args)
    return rows, {"page": page, "pages": pages, "total": total,
                  "first": (page - 1) * PER_PAGE + 1 if total else 0, "last": min(page * PER_PAGE, total)}


def page_url(n):
    """This page's address with ?page=n, keeping the search and filters."""
    params = {k: v for k, v in request.args.items() if k != "page"}
    return url_for(request.endpoint, **(request.view_args or {}), **params, **({"page": n} if n > 1 else {}))


def page_numbers(pager):
    """1 … 4 5 [6] 7 8 … 42: the pages to link to, None for a gap."""
    p, last = pager["page"], pager["pages"]
    shown = sorted({1, last, *range(max(1, p - 2), min(last, p + 2) + 1)})
    out = []
    for n in shown:
        if out and n - out[-1] > 1:
            out.append(None)
        out.append(n)
    return out


app.jinja_env.globals.update(page_url=page_url, page_numbers=page_numbers, MAX_UPLOAD=MAX_UPLOAD)


# NUMERIC columns arrive as Decimal; Decimal(str(v)) also takes ints and floats from Python code
@app.template_filter("money")
def money(v):
    return f"₹{Decimal(str(v or 0)):,.2f}"


@app.template_filter("num")
def num(v):
    if v is None:
        return ""
    return f"{Decimal(str(v)):,.1f}".rstrip("0").rstrip(".")


@app.template_filter("dt")
def dt(v, fmt=None):
    """A TIMESTAMPTZ shown in farm time: its date and 12-hour time (07 Nov 2026, 8:15 AM), or `fmt` for just a date."""
    if not v:
        return ""
    local = v.astimezone(ZoneInfo(TIMEZONE))
    if fmt:
        return i18n.date_text(local, fmt, lang())
    return tr("{date}, {time}", date=i18n.date_text(local, "%d %b %Y", lang()), time=i18n.clock_text(local, lang()))


@app.template_filter("clock")
def clock(t, day=None):
    """A time of day on the 12-hour clock in farm time. Given the calendar `day` it belongs to, a time on another
    date (after midnight) also shows that date, so it can't be read as the wrong day: 6:32 AM, 8 Nov."""
    if not t:
        return ""
    local = t.astimezone(ZoneInfo(TIMEZONE)) if getattr(t, "tzinfo", None) else t
    text = i18n.clock_text(local, lang())
    if day is not None and local.date() != day:
        return tr("{time}, {date}", time=text, date=i18n.date_text(local.date(), "%d %b", lang()))
    return text


def age_text(dob):
    if not dob:
        return ""
    d = dob if isinstance(dob, date) else date.fromisoformat(dob)
    months = (farm_today().year - d.year) * 12 + farm_today().month - d.month
    if farm_today().day < d.day:
        months -= 1
    y, m = divmod(max(months, 0), 12)
    return tr("{y} y {m} m", y=y, m=m) if y else tr("{m} m", m=m)


app.jinja_env.globals["age_text"] = age_text


def parse_date(s, default=None):
    try:
        return date.fromisoformat(s) if s else default
    except ValueError:
        return default


# ---------------------------------------------------------------- login, register, profile

# buffaloes on their own ('Buffalo' in place of the sex), so the website says "2 buffaloes", not "2 cows"
_NAKSHATRA_COUNTS_SQL = ("SELECT nakshatra, CASE WHEN species='Buffalo' THEN 'Buffalo' ELSE sex END AS sex,"
                         " COUNT(*) AS n FROM cattle WHERE status='Active' AND nakshatra IS NOT NULL GROUP BY 1, 2")


def nakshatra_counts():
    """Active animals in each nakshatra, cows, buffaloes and bulls apart, in one query:
    {key: {"Female": n, "Male": n, "Buffalo": n}} (nak.counts_by_key)."""
    return nak.counts_by_key(q(_NAKSHATRA_COUNTS_SQL))


def nakshatra_wheel(counts, link, selected=None):
    """The segments of templates/_nakshatra_wheel.html in the visitor's language."""
    return nak.wheel(counts, link, lang(), tr, selected)


def _website():
    """The home page: one screen with the logo, the tagline, two buttons, the Nakshatra cattle band and the facts."""
    stats = {"cattle": q("SELECT COUNT(*) AS n FROM cattle WHERE status='Active'", one=True)["n"],
             "products": q("SELECT COUNT(*) AS n FROM products WHERE active=1", one=True)["n"],
             "nakshatras": len(nakshatra_counts())}
    return render_template("home.html", stats=stats)


@app.route("/nakshatra")
@app.route("/nakshatra/<key>")
def site_nakshatra(key=None):
    """The public Nakshatra cattle page: the wheel, and the active animals of the nakshatra chosen on it.

    Only what a visitor may see: name (or tag), photo, breed and sex of active animals. Never c.*, so prices,
    purchase details, health records and notes can't reach this page.
    """
    if key is not None and nak.by_key(key) is None:
        abort(404)
    animals = q("SELECT tag_no, name, photo, breed, sex, species FROM cattle WHERE status='Active' AND nakshatra=%s"
                " ORDER BY sex, name NULLS LAST, tag_no", (key,)) if key else []
    counts = nakshatra_counts()
    wheel = nakshatra_wheel(counts, lambda k: url_for("site_nakshatra", key=k) + "#animals", key)
    chosen = next((s for s in wheel if s["key"] == key), None)
    return render_template("site_nakshatra.html", wheel=wheel, chosen=chosen, animals=animals,
                           with_animals=len(counts))


# The website's other pages, one each for the menu
@app.route("/about")
def site_about():
    t = farm_today()
    return render_template("site_about.html", pt=panchang.day_info(t), pmonth=panchang.month_of(t),
                           location=panchang.LOCATION)


@app.route("/products")
def site_products():
    return render_template("site_products.html",
                           products=with_milk_price(q("SELECT * FROM products WHERE active=1 ORDER BY category, name")))


@app.route("/how-to-order")
def site_order():
    return render_template("site_order.html")


@app.route("/contact")
def site_contact():
    # BRAND_ADDRESS, BRAND_PHONE and BRAND_EMAIL in .env (and on Vercel); blank ones are not shown
    contact = {k: os.environ.get(f"BRAND_{k.upper()}", "").strip() for k in ("address", "phone", "email")}
    return render_template("site_contact.html", contact=contact, location=panchang.LOCATION)


@app.route("/")
def index():
    """The company website; logged-in users go straight to their part of the app."""
    user = current_user()
    if user is None:
        return _website()
    return redirect(url_for("shop" if user["role"] == "customer" else "dashboard"))


@app.route("/home")
def website():
    return _website()


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = q("SELECT * FROM users WHERE username=%s", (request.form["username"].strip(),), one=True)
        if user and user["active"] and check_password_hash(user["password_hash"], request.form["password"]):
            _log_in(user["id"])
            return redirect(safe_local_url(request.args.get("next"), url_for("index")))
        # typed again: only the password. The message does not say which of the two is wrong
        return render_template("login.html", username=request.form["username"].strip(), errors={
            "password": tr("Wrong username or password, or the account is disabled.")})
    return render_template("login.html", username="", errors={})


@app.route("/logout")
def logout():
    """Logs out everywhere: this browser, the user's other phones and PCs, and any copy of the login cookie."""
    uid = session.get("user_id")
    _forget_login()
    if uid is not None:
        _end_logins(uid)
    return redirect(url_for("login"))


PINCODE = re.compile(r"[1-9][0-9]{5}")  # an Indian pincode: 6 digits, not starting with 0


def _address(f, required):
    """(address, city, pincode, {field: problem}) from a form. The city is tidied ("navi mumbai" -> "Navi Mumbai"),
    the pincode must be 6 digits. `required`: a customer needs all three, for delivery and for the filters."""
    address = (f.get("address") or "").strip() or None
    city = " ".join((f.get("city") or "").split()) or None
    if city and city.isascii():
        city = city.title()
    pincode = re.sub(r"\s", "", f.get("pincode") or "") or None
    problems = {}
    if required and not address:
        problems["address"] = tr("Please enter your address.")
    if required and not city:
        problems["city"] = tr("Please enter your city.")
    if required and not pincode:
        problems["pincode"] = tr("Please enter your pincode.")
    elif pincode and not PINCODE.fullmatch(pincode):
        problems["pincode"] = tr("The pincode must be 6 digits, like 416416.")
    return address, city, pincode, problems


@app.route("/register", methods=["GET", "POST"])
def register():
    """Self sign-up creates a customer account for the shop. With any problem nothing is saved: the form comes back
    with what was typed (not the password) and every problem beside its field."""
    errors = {}
    if request.method == "POST":
        f = request.form
        address, city, pincode, errors = _address(f, required=True)
        if len(f["password"]) < 6:
            errors["password"] = tr("Password must be at least 6 characters.")
        if q("SELECT 1 FROM users WHERE username=%s", (f["username"].strip(),)):
            errors["username"] = tr("That username is taken.")
        if errors:
            flash(tr("Please correct the fields marked below."), "error")
        else:
            # ON CONFLICT: two people (or a double click) taking the same new name at the same moment
            row = _timed(lambda: get_db().execute(
                "INSERT INTO users (username, password_hash, full_name, phone, email, address, city, pincode, role)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s, 'customer') ON CONFLICT (username) DO NOTHING RETURNING id",
                (f["username"].strip(), generate_password_hash(f["password"]), f["full_name"].strip(),
                 f.get("phone"), f.get("email"), address, city, pincode)).fetchone())
            if row is None:
                errors["username"] = tr("That username is taken.")
                flash(tr("Please correct the fields marked below."), "error")
                return render_template("register.html", form=request.form, errors=errors)
            _log_in(row["id"])
            flash(tr("Welcome! Your account is ready."), "ok")
            return redirect(safe_local_url(request.args.get("next"), url_for("shop")))  # e.g. the milk chosen
    return render_template("register.html", form=request.form, errors=errors)


@app.route("/profile", methods=["GET", "POST"])
@login_required()
def profile():
    """The user's own details and password. Everything is checked first: with any problem nothing is saved, and
    the form comes back with what was typed and the problem beside its field."""
    user = current_user()
    if request.method != "POST":
        return render_template("profile.html", form=user, errors={})
    f = request.form
    address, city, pincode, errors = _address(f, required=user["role"] == "customer")
    if f.get("new_password"):
        if not check_password_hash(user["password_hash"], f.get("old_password", "")):
            errors["old_password"] = tr("Current password is wrong.")
        elif len(f["new_password"]) < 6:
            errors["new_password"] = tr("New password must be at least 6 characters.")
    if errors:
        flash(tr("Nothing was saved: please correct the fields marked below."), "error")
        return render_template("profile.html", form=f, errors=errors)
    with get_db().transaction():
        ex("UPDATE users SET full_name=%s, phone=%s, email=%s, address=%s, city=%s, pincode=%s WHERE id=%s",
           (f["full_name"], f.get("phone"), f.get("email"), address, city, pincode, user["id"]))
        if f.get("new_password"):
            ex("UPDATE users SET password_hash=%s WHERE id=%s", (generate_password_hash(f["new_password"]), user["id"]))
            session["login_count"] = _end_logins(user["id"])  # the other logins end; this browser stays in
    flash(tr("Profile saved."), "ok")
    return redirect(url_for("profile"))


# ---------------------------------------------------------------- admin: users

@app.route("/admin/users")
@login_required("admin")
def users():
    role, s = request.args.get("role", ""), request.args.get("q", "").strip()
    city, pin = _place_filters()
    sort = request.args.get("sort", "") if request.args.get("sort") in USER_SORTS else ""
    sql, args = f"SELECT users.*, {_USER_KEPT_SQL} FROM users WHERE TRUE", []
    if role:
        sql += " AND role=%s"
        args.append(role)
    if s:
        sql += (" AND (full_name ILIKE %s OR username ILIKE %s OR phone ILIKE %s OR email ILIKE %s"
                " OR address ILIKE %s OR city ILIKE %s)")
        args += [f"%{s}%"] * 6
    if city:
        sql += " AND lower(city)=lower(%s)"
        args.append(city)
    if pin:  # 416 finds every pincode starting 416: a whole district
        sql += " AND pincode LIKE %s"
        args.append(pin + "%")
    rows, pager = paged(sql, args, order=USER_SORTS[sort][1])
    # the cities to choose from, with how many accounts (of the chosen role) are in each
    cities = q("SELECT min(city) AS city, COUNT(*) AS n FROM users WHERE city IS NOT NULL"
               + (" AND role=%s" if role else "") + " GROUP BY lower(city) ORDER BY lower(min(city))",
               (role,) if role else ())
    return render_template("users.html", users=rows, pager=pager, role=role, s=s, city=city, pin=pin, sort=sort,
                           cities=cities, sorts=USER_SORTS)


def _place_filters():
    """?city= and ?pincode= of a list (the pincode as digits, so "416 416" works)."""
    return request.args.get("city", "").strip(), re.sub(r"\D", "", request.args.get("pincode", ""))


# why an account cannot be removed (user_delete refuses it): 'milk' (subscriptions or payments make up its bills),
# 'orders' (the sales history), or NULL. The Users list and the user form show this in place of Remove.
_USER_KEPT_SQL = ("CASE WHEN EXISTS (SELECT 1 FROM milk_subscriptions ms WHERE ms.customer_id=users.id)"
                  " OR EXISTS (SELECT 1 FROM milk_payments mp WHERE mp.customer_id=users.id) THEN 'milk'"
                  " WHEN EXISTS (SELECT 1 FROM orders o WHERE o.user_id=users.id) THEN 'orders' END AS kept_reason")
USER_KEPT = {"milk": "Kept: milk bills", "orders": "Kept: orders"}

# the Users list's sort orders: (label, ORDER BY)
USER_SORTS = {"": ("Role and name", "role, full_name"), "name": ("Name", "lower(full_name)"),
              "city": ("City", "lower(city) NULLS LAST, lower(full_name)"),
              "pincode": ("Pincode", "pincode NULLS LAST, lower(full_name)"),
              "new": ("Newest first", "created_at DESC"), "old": ("Oldest first", "created_at")}


@app.route("/admin/users/new", methods=["GET", "POST"])
@app.route("/admin/users/<int:uid>/edit", methods=["GET", "POST"])
@login_required("admin")
def user_form(uid=None):
    u = q(f"SELECT users.*, {_USER_KEPT_SQL} FROM users WHERE id=%s", (uid,), one=True) if uid else None
    if uid and not u:
        abort(404)
    errors, form = {}, dict(u) if u else {"active": 1}
    if request.method == "POST":
        f = request.form
        # admins add farm staff (customers sign up themselves); an existing account's role can be changed
        role = (f.get("role") if f.get("role") in ("admin", "staff", "customer") else u["role"]) if u else "staff"
        active = 1 if f.get("active") else 0
        address, city, pincode, errors = _address(f, required=False)
        if u and u["id"] == current_user()["id"]:
            own = tr("You cannot remove your own admin access.")
            errors.update({k: own for k, lost in (("role", role != "admin"), ("active", not active)) if lost})
        if q("SELECT id FROM users WHERE username=%s AND id<>%s", (f["username"].strip(), uid or 0)):
            errors["username"] = tr("That username is taken.")
        if not u and len(f.get("password", "")) < 6:
            errors["password"] = tr("Password must be at least 6 characters.")
        if errors:  # nothing saved: the form comes back with what was typed, but never the password
            flash(tr("Please correct the fields marked below."), "error")
            form = {**f.to_dict(), "role": role, "active": active}
            form.pop("password", None)
        else:
            vals = (f["username"].strip(), f["full_name"], f.get("phone"), f.get("email"),
                    address, city, pincode, role, active)
            if u:
                # never the password: it is set when a staff account is added, changed by its owner on
                # My profile, and for staff only, reset by an admin (user_password below)
                with get_db().transaction():
                    ex("UPDATE users SET username=%s, full_name=%s, phone=%s, email=%s, address=%s, city=%s,"
                       " pincode=%s, role=%s, active=%s WHERE id=%s", vals + (uid,))
                    if u["role"] == "staff" and (role != "staff" or not active):
                        unassign_tasks_of(uid)  # their open tasks go back to To assign
            else:
                ex("INSERT INTO users (username, full_name, phone, email, address, city, pincode, role, active,"
                   " password_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                   vals + (generate_password_hash(f["password"]),))
            flash(tr("User saved."), "ok")
            return redirect(url_for("users"))
    return render_template("user_form.html", u=u, form=form, errors=errors)


@app.route("/admin/users/<int:uid>/password", methods=["POST"])
@login_required("admin")
def user_password(uid):
    """An admin sets a new password for a staff member who forgot theirs. Customers' and admins' are their own."""
    u = q("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    if u["role"] != "staff":
        abort(403)
    pw, again = request.form.get("new_password", ""), request.form.get("confirm_password", "")
    if len(pw) < 6:
        flash(tr("New password must be at least 6 characters."), "error:new_password")
    elif pw != again:
        flash(tr("The two passwords do not match."), "error:confirm_password")
    else:
        ex("UPDATE users SET password_hash=%s WHERE id=%s", (generate_password_hash(pw), uid))
        _end_logins(uid)  # whoever is logged in with the old password is logged out
        flash(tr("Password reset for {name}. Give them the new password; they can change it on My profile.",
                 name=data_name(u["full_name"])), "ok")
    return redirect(url_for("user_form", uid=uid))


@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def user_delete(uid):
    """Remove an account, unless its records must stay (milk bills, orders): _USER_KEPT_SQL, shown on the pages."""
    u = q("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    orders = q("SELECT COUNT(*) AS n FROM orders WHERE user_id=%s", (uid,), one=True)["n"]
    milk_history = q("SELECT EXISTS (SELECT 1 FROM milk_subscriptions WHERE customer_id=%s)"
                     " OR EXISTS (SELECT 1 FROM milk_payments WHERE customer_id=%s) AS x", (uid, uid), one=True)["x"]
    if uid == current_user()["id"]:
        flash(tr("You cannot delete your own account."), "error")
    elif milk_history:
        # subscriptions, deliveries and payments make up the customer's bills, so they are kept
        flash(tr("{name} has milk subscription and billing records, so the account is kept. "
                 "Untick 'Account active' to stop them logging in.", name=data_name(u["full_name"])), "error")
        return redirect(url_for("user_form", uid=uid))
    elif orders:
        # orders keep the customer's name and address, so the sales history stays complete
        flash(tr("{name} has {n} orders, so the account is kept for the order history. "
                 "Untick 'Account active' to stop them logging in.", name=data_name(u["full_name"]), n=orders),
              "error")
        return redirect(url_for("user_form", uid=uid))
    else:
        with get_db().transaction():
            unassign_tasks_of(uid)  # their open tasks go back to To assign; the others keep their history
            ex("DELETE FROM users WHERE id=%s", (uid,))
        flash(tr("Account of {name} deleted.", name=data_name(u["full_name"])), "ok")
    return redirect(url_for("users"))


# ---------------------------------------------------------------- cattle

GENETICS_FIELDS = ["breed_purity", "cross_percent", "a2_status", "a2_test_date", "a2_test_lab", "inaph_id",
                   "registration_no"]
CATTLE_FIELDS = ["tag_no", "name", "species", "breed", "sex", "dob", "nakshatra", "color", "weight_kg", "source",
                 "purchase_date", "purchase_price", "dam_id", "sire", "status", "notes", *GENETICS_FIELDS]
SPECIES = ["Cow", "Buffalo", "Bull", "Ox", "Calf", "Heifer"]
BREEDS = ["Gir", "Sahiwal", "Red Sindhi", "Tharparkar", "Khillar", "Deoni", "Kankrej", "Ongole",
          "Hallikar", "HF Cross", "Jersey Cross", "Murrah", "Mehsana", "Jaffarabadi", "Pandharpuri", "Other"]
PURITY, A2_STATUSES = checks.PURITY, checks.A2_STATUSES
CATTLE_LABELS = {"tag_no": "Tag number", "weight_kg": "Weight (kg)", "dob": "Date of birth",
                 "purchase_date": "Purchase date", "purchase_price": "Purchase price (₹)", "a2_test_date": "A2 test date",
                 "dam_id": "Mother (dam)", "sire": "Father (sire / semen)", "cross_percent": "Cross %"}


UNREADABLE = "{col}: {value} is not a number.", "{col}: {value} is not a date written YYYY-MM-DD."


def form_problem_status(problems):
    """400 when a value could not even be read (text in a number or date field), with the message saying so;
    200 when values were read but break a rule (a form shown again with its problems)."""
    if any(m.text in UNREADABLE for _, m in problems):
        flash(tr("Some values are not valid: please correct the fields marked below."), "error")
        return 400
    flash(tr("Please correct the fields marked below."), "error")
    return 200


def field_errors(problems):
    """{field: message in the visitor's language} from services/checks.py's [(field, Msg)]: the first per field."""
    out = {}
    for name, m in problems:
        out.setdefault(name, say(m))
    return out


def _read_fields(f, types, labels):
    """(values, problems) from a form: "date" and "number" fields read into date / Decimal; a value that can't be
    read is a problem for its field (and the typed text stays in the form)."""
    vals, problems = {}, []
    for k, kind in types.items():
        raw = f.get(k)
        if kind == "date":
            vals[k], bad = checks.parse_day(raw)
            if bad:
                problems.append((k, bulk_io.msg("{col}: {value} is not a date written YYYY-MM-DD.",
                                                col=labels.get(k, k), value=raw)))
        elif kind == "number":
            vals[k], bad = checks.parse_number(raw)
            if bad:
                problems.append((k, bulk_io.msg("{col}: {value} is not a number.", col=labels.get(k, k), value=raw)))
        else:
            vals[k] = (raw or "").strip() or None
    return vals, problems


def _birth_nakshatra(vals):
    """The form's nakshatra: one of the 27 keys, or blank. Blank with a birth date: worked out from the date."""
    if vals["nakshatra"] and vals["nakshatra"] not in nak.KEYS:
        return tr("Choose a nakshatra from the list.")
    if not vals["nakshatra"] and vals["dob"]:
        d = vals["dob"] if isinstance(vals["dob"], date) else parse_date(vals["dob"])
        vals["nakshatra"] = nak.from_birth_date(d) if d and 1900 <= d.year <= 2100 else None
    return None


def _cattle_filters():
    """(status, search, stage, nakshatra) from the address; an unknown ?stage= or ?nakshatra= is ignored.

    nakshatra: one of the 27 keys, "none" (animals without one) or None (all).
    """
    stage, nk = request.args.get("stage"), request.args.get("nakshatra")
    return (request.args.get("status", "Active"), request.args.get("q", "").strip(),
            stage if stage in breeding.STAGES else None, nk if nk in nak.KEYS or nk == nak.NONE else None)


# the WHERE condition of each quick filter (breeding.STAGES), on the flags _cattle_query works out
_STAGE_SQL = {"pregnant": "f.is_pregnant", "milking": "f.is_milking",
              "pregnant_milking": "f.is_pregnant AND f.is_milking", "dry": "f.is_dry",
              "heifer": "f.is_heifer", "calf": "f.is_calf"}

# Each animal's flags, all false unless she is an active female:
#   is_pregnant: her latest breeding record is Confirmed and has no calving yet
#   is_milking:  she has calved (a calving on any breeding record, or a calf with her as its mother), has milk
#                recorded since breeding.milking_since(today), and her latest record is not marked completely
#                dry (a calving on that same record ends the dry period)
#   is_dry:      she has calved and is not milking
#   is_calf:     any active animal born since breeding.calf_since(today), or with no birth date and of type Calf
#   is_heifer:   an active female who is not a calf and has never calved
_CATTLE_SQL = (
    "SELECT c.*, d.tag_no AS dam_tag, f.is_pregnant, f.is_milking, f.is_dry, f.is_heifer, f.is_calf FROM cattle c"
    " LEFT JOIN cattle d ON d.id=c.dam_id"
    " LEFT JOIN LATERAL (SELECT b.pregnancy, b.actual_calving, b.dried_off_on FROM breedings b"
    "  WHERE b.cattle_id=c.id ORDER BY b.date DESC, b.id DESC LIMIT 1) lb ON TRUE"
    " CROSS JOIN LATERAL (SELECT c.status='Active' AND c.sex='Female' AS herd,"
    "  COALESCE(lb.pregnancy='Confirmed' AND lb.actual_calving IS NULL, FALSE) AS pregnant,"
    "  (EXISTS (SELECT 1 FROM breedings x WHERE x.cattle_id=c.id AND x.actual_calving IS NOT NULL)"
    "   OR EXISTS (SELECT 1 FROM cattle k WHERE k.dam_id=c.id)) AS calved,"
    "  (EXISTS (SELECT 1 FROM milk_records m WHERE m.cattle_id=c.id AND m.date>=%s)"
    "   AND NOT COALESCE(lb.dried_off_on IS NOT NULL AND lb.actual_calving IS NULL, FALSE)) AS milked,"
    "  COALESCE(c.dob >= %s OR (c.dob IS NULL AND c.species='Calf'), FALSE) AS young) h"
    " CROSS JOIN LATERAL (SELECT h.herd AND h.pregnant AS is_pregnant, h.herd AND h.calved AND h.milked AS is_milking,"
    "  h.herd AND h.calved AND NOT h.milked AS is_dry, c.status='Active' AND h.young AS is_calf,"
    "  h.herd AND NOT h.young AND NOT h.calved AS is_heifer) f"
    " WHERE TRUE")


def _cattle_query(status, s, stage=None, nakshatra=None):
    """The register with its filters (the page and its Excel export), with each mother's tag and the
    is_pregnant / is_milking / is_dry flags of the quick filters (India time)."""
    sql, args = _CATTLE_SQL, [breeding.milking_since(farm_today()), breeding.calf_since(farm_today())]
    if status:
        sql += " AND c.status=%s"
        args.append(status)
    if s:
        sql += " AND (c.tag_no ILIKE %s OR c.name ILIKE %s OR c.breed ILIKE %s)"
        args += [f"%{s}%"] * 3
    if stage:
        sql += f" AND {_STAGE_SQL[stage]}"
    if nakshatra == nak.NONE:
        sql += " AND c.nakshatra IS NULL"
    elif nakshatra:
        sql += " AND c.nakshatra=%s"
        args.append(nakshatra)
    return sql, args


def _cattle_rows(status, s, stage=None, nakshatra=None):
    sql, args = _cattle_query(status, s, stage, nakshatra)
    return q(sql + " ORDER BY c.tag_no", args)


def _stage_counts(s, nakshatra=None):
    """How many active animals each quick filter shows, with the search and nakshatra applied: {stage: n}."""
    return q(*_stage_counts_sql(s, nakshatra), one=True)


def _stage_counts_sql(s, nakshatra=None):
    sql, args = _cattle_query("Active", s, nakshatra=nakshatra)
    counts = ", ".join(f"COUNT(*) FILTER (WHERE {cond}) AS {k}" for k, cond in _STAGE_SQL.items())
    return f"SELECT {counts} FROM ({sql}) AS f", args


@app.route("/cattle")
@login_required(*FARM)
def cattle_list():
    status, s, stage, nk = _cattle_filters()
    rows, pager = paged(*_cattle_query(status, s, stage, nk), order="tag_no")
    if stage:
        sql, args = _cattle_query(status, s, nakshatra=nk)
        everyone = q(f"SELECT COUNT(*) AS n FROM ({sql}) AS x", args, one=True)["n"]
    else:
        everyone = pager["total"]
    return render_template("cattle_list.html", rows=rows, pager=pager, status=status, s=s, stage=stage,
                           nk=nk, stages=breeding.STAGES, counts=_stage_counts(s, nk), everyone=everyone)


@app.route("/cattle/nakshatra-for")
@login_required(*FARM)
def nakshatra_for():
    """The cattle form's suggestion: the birth nakshatra of ?dob=YYYY-MM-DD. {"key": null} for a bad or future date."""
    d = parse_date(request.args.get("dob"))
    if d is None or d > farm_today() or d.year < 1900:
        return {"key": None, "name": None}
    key = nak.from_birth_date(d)
    return {"key": key, "name": nak.name(key, lang())}


def _save_photo(file):
    if not file or not file.filename:
        return None
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        flash(tr("The animal is saved. The photo is not: use a JPG, PNG, WebP or GIF picture."), "error")
        return None
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = secrets.token_hex(8) + "_" + secure_filename(file.filename)
    file.save(os.path.join(UPLOAD_DIR, name))
    return name


CATTLE_TYPES = {"weight_kg": "number", "purchase_price": "number", "cross_percent": "number", "dob": "date",
                "purchase_date": "date", "a2_test_date": "date"}


def _cattle_check(vals, cid):
    """The cattle rules (services/checks.py) for a form's values: [(field, Msg)]."""
    problems = []
    if not vals["tag_no"]:
        problems.append(("tag_no", bulk_io.msg("Tag number is required.")))
    # the page always sends one of the list; an old page or a hand-made form may not (an animal saved earlier with
    # another type keeps it)
    saved = q("SELECT species FROM cattle WHERE id=%s", (cid,), one=True) if cid else None
    if vals.get("species") not in SPECIES and not (saved and vals.get("species") == saved["species"]):
        problems.append(("species", bulk_io.msg("{col}: choose one of the list.", col="Type")))
    elif q("SELECT 1 FROM cattle WHERE lower(regexp_replace(tag_no, '\\s', '', 'g'))=%s AND id<>%s",
           (checks.norm_tag(vals["tag_no"]), cid or 0)):
        problems.append(("tag_no", bulk_io.msg("Another animal already has that tag number.")))
    dam = q("SELECT id, sex, tag_no FROM cattle WHERE id=%s", (vals["dam_id"],), one=True) \
        if str(vals.get("dam_id") or "").isdigit() else None
    if vals.get("dam_id") and dam is None:
        problems.append(("dam_id", bulk_io.msg("{col}: choose an animal from the list.", col="Mother (dam)")))
    sire_animal = None
    if vals.get("sire"):
        same = q("SELECT id, sex, tag_no FROM cattle WHERE lower(regexp_replace(tag_no, '\\s', '', 'g'))=%s",
                 (checks.norm_tag(vals["sire"]),))
        sire_animal = same[0] if len(same) == 1 else None
    problems += checks.cattle_problems(vals, farm_today(), CATTLE_LABELS, self_tag=vals["tag_no"], self_id=cid,
                                       dam=dam, sire_animal=sire_animal)
    problems += checks.genetics_problems(vals, CATTLE_LABELS)
    nak_problem = _birth_nakshatra(vals)
    if nak_problem:
        problems.append(("nakshatra", bulk_io.msg(nak_problem)))
    return problems


@app.route("/cattle/new", methods=["GET", "POST"])
@app.route("/cattle/<int:cid>/edit", methods=["GET", "POST"])
@login_required(*FARM)
def cattle_form(cid=None):
    c = q("SELECT * FROM cattle WHERE id=%s", (cid,), one=True) if cid else None
    if cid and not c:
        abort(404)
    errors, form, status = {}, dict(c) if c else {}, 200
    if request.method == "POST":
        f = request.form
        form = f.to_dict()  # what was typed comes back on the form if anything is wrong
        vals, problems = _read_fields(f, {k: CATTLE_TYPES.get(k, "text") for k in CATTLE_FIELDS}, CATTLE_LABELS)
        vals["tag_no"] = vals["tag_no"] or ""
        problems += [p for p in _cattle_check(vals, cid) if p[0] not in {x[0] for x in problems}]
        errors = field_errors(problems)
        if not errors:
            photo = _save_photo(request.files.get("photo"))
            if photo:
                vals["photo"] = photo
            cols = list(vals)
            if c:
                ex(f"UPDATE cattle SET {', '.join(k + '=%s' for k in cols)} WHERE id=%s",
                   [vals[k] for k in cols] + [cid])
            else:
                cid = ex(f"INSERT INTO cattle ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)})",
                         [vals[k] for k in cols])
            flash(tr("Animal saved."), "ok")
            return redirect(url_for("cattle_profile", cid=cid))
        status = form_problem_status(problems)
    dams = q("SELECT id, tag_no, name FROM cattle WHERE sex='Female' AND id<>%s ORDER BY tag_no", (cid or 0,))
    # the birth date's own nakshatra: the form's script replaces it when the date changes, but not a choice made by hand
    calc = nak.from_birth_date(c["dob"]) if c and c["dob"] else ""
    return render_template("cattle_form.html", c=c, form=form, errors=errors, dams=dams, species=SPECIES,
                           breeds=BREEDS, purity=PURITY, a2_statuses=A2_STATUSES, nakshatra_calc=calc), status


@app.route("/cattle/<int:cid>")
@login_required(*FARM)
def cattle_profile(cid):
    c = q("SELECT c.*, d.tag_no AS dam_tag, d.name AS dam_name FROM cattle c"
          " LEFT JOIN cattle d ON d.id=c.dam_id WHERE c.id=%s", (cid,), one=True)
    if not c:
        abort(404)
    data = {k: q(f"SELECT * FROM {cfg['table']} WHERE cattle_id=%s ORDER BY {cfg['date']} DESC LIMIT 10", (cid,))
            for k, cfg in RECORDS.items()}
    calves = q("SELECT id, tag_no, name, dob FROM cattle WHERE dam_id=%s ORDER BY dob", (cid,))
    milk30 = q("SELECT COALESCE(SUM(litres),0) t, COUNT(DISTINCT date) d FROM milk_records"
               " WHERE cattle_id=%s AND date>=%s", (cid, (farm_today() - timedelta(days=30)).isoformat()), one=True)
    scope, scope_args = _task_scope()  # staff: only their own tasks
    task_rows = _task_rows(f"t.status<>'Done' AND {scope} AND (t.all_animals=1 OR EXISTS (SELECT 1 FROM task_animals x"
                           " WHERE x.task_id=t.id AND x.cattle_id=%s))", (*scope_args, cid))
    today = farm_today()
    latest = q("SELECT * FROM breedings WHERE cattle_id=%s ORDER BY date DESC, id DESC LIMIT 1", (cid,), one=True)
    return render_template("cattle_profile.html", c=c, data=data, calves=calves, milk30=milk30,
                           records=RECORDS, task_rows=task_rows,
                           breeding_status=breeding.status_of(latest, today) if c["sex"] == "Female" else None,
                           breeding_rows=breeding_reminders(today, cid))


@app.route("/cattle/<int:cid>/delete", methods=["POST"])
@login_required("admin")
def cattle_delete(cid):
    ex("DELETE FROM cattle WHERE id=%s", (cid,))
    flash(tr("Animal and all its records deleted."), "ok")
    # the register sends its own URL, so search and filter are kept
    back = safe_local_url(request.form.get("back"), url_for("cattle_list"))
    return redirect(back if back.startswith("/cattle") else url_for("cattle_list"))


# ---------------------------------------------------------------- health, vaccination, feeding, breeding, milk

# field: (name, label, type, options). type is date | text | number | select | textarea
RECORDS = {
    "health": {
        "table": "health_records", "title": "Health records", "one": "health record", "date": "date",
        "fields": [("date", "Date", "date", None),
                   ("kind", "Type", "select", ["Check-up", "Illness", "Treatment", "Deworming", "Injury", "Surgery"]),
                   ("diagnosis", "Diagnosis / symptoms", "text", None),
                   ("treatment", "Treatment / medicine", "text", None),
                   ("vet_name", "Vet name", "text", None),
                   ("cost", "Cost (₹)", "number", None),
                   ("notes", "Notes", "textarea", None)],
        "required": ["date", "kind"], "list": ["date", "kind", "diagnosis", "treatment", "cost"],
    },
    "vaccinations": {
        "table": "vaccinations", "title": "Vaccinations", "one": "vaccination", "date": "date_given",
        "fields": [("date_given", "Date given", "date", None),
                   ("vaccine", "Vaccine", "select", ["FMD (Foot and Mouth)", "HS (Haemorrhagic Septicaemia)",
                                                     "BQ (Black Quarter)", "Brucellosis", "Theileriosis",
                                                     "Lumpy Skin Disease", "Anthrax", "Rabies", "Other"]),
                   ("dose", "Dose", "text", None),
                   ("next_due", "Next due", "date", None),
                   ("given_by", "Given by", "text", None),
                   ("cost", "Cost (₹)", "number", None),
                   ("notes", "Notes", "textarea", None)],
        "required": ["date_given", "vaccine"], "list": ["date_given", "vaccine", "dose", "next_due"],
    },
    "feeding": {
        "table": "feedings", "title": "Feeding records", "one": "feeding record", "date": "date",
        "fields": [("date", "Date", "date", None),
                   ("feed_type", "Feed", "select", ["Green fodder", "Dry fodder", "Silage", "Concentrate",
                                                    "Cattle feed pellets", "Oil cake", "Mineral mixture", "Other"]),
                   ("quantity_kg", "Quantity (kg)", "number", None),
                   ("cost", "Cost (₹)", "number", None),
                   ("notes", "Notes", "textarea", None)],
        "required": ["date", "feed_type", "quantity_kg"], "list": ["date", "feed_type", "quantity_kg", "cost"],
    },
    "breeding": {
        "table": "breedings", "title": "Breeding records", "one": "breeding record", "date": "date",
        "fields": [("date", "Service date", "date", None),
                   ("method", "Method", "select", ["Artificial insemination", "Natural service"]),
                   ("bull_or_semen", "Bull / semen ID", "text", None),
                   ("technician", "Technician", "text", None),
                   ("pregnancy", "Pregnancy", "select", ["Pending", "Confirmed", "Not pregnant"]),
                   ("expected_calving", "Expected calving (blank = auto)", "date", None),
                   ("actual_calving", "Actual calving", "date", None),
                   ("calf_tag", "Calf tag no.", "text", None),
                   ("notes", "Notes", "textarea", None)],
        "required": ["date", "method"], "list": ["date", "method", "pregnancy", "expected_calving", "actual_calving"],
    },
    "milk": {
        "table": "milk_records", "title": "Milk production", "one": "milk record", "date": "date",
        "fields": [("date", "Date", "date", None),
                   ("session", "Session", "select", ["Morning", "Evening"]),
                   ("litres", "Litres", "number", None),
                   ("notes", "Notes", "textarea", None)],
        "required": ["date", "session", "litres"], "list": ["date", "session", "litres"],
    },
}
GESTATION_DAYS = breeding.GESTATION_DAYS  # others: breeding.DEFAULT_GESTATION_DAYS (283); set in services/breeding.py
VACC_DUE_SOON_DAYS = 14  # a vaccine shows as due (dashboard, Mark as given) from 14 days before its next due date
# a vaccination is still due until a later dose of the same vaccine is recorded for the animal; `v` is the row
_VACC_GIVEN_LATER = ("EXISTS (SELECT 1 FROM vaccinations v2 WHERE v2.cattle_id=v.cattle_id"
                     " AND v2.vaccine=v.vaccine AND (v2.date_given>v.date_given"
                     " OR (v2.date_given=v.date_given AND v2.id>v.id)))")


def _record_filters():
    # a malformed date in the URL is ignored rather than sent to a DATE column
    return (request.args.get("cattle_id", type=int), parse_date(request.args.get("from")),
            parse_date(request.args.get("to")))


def _record_where(cfg, cid, d_from, d_to):
    sql, args = " WHERE TRUE", []
    if cid:
        sql += " AND r.cattle_id=%s"
        args.append(cid)
    if d_from:
        sql += f" AND r.{cfg['date']}>=%s"
        args.append(d_from)
    if d_to:
        sql += f" AND r.{cfg['date']}<=%s"
        args.append(d_to)
    return sql, args


def _record_query(cfg, cid, d_from, d_to):
    where, args = _record_where(cfg, cid, d_from, d_to)
    extra = (", " + _VACC_GIVEN_LATER.replace("v.", "r.") + " AS given_later") if cfg["table"] == "vaccinations" else ""
    return (f"SELECT r.*, c.tag_no, c.name AS cname{extra} FROM {cfg['table']} r JOIN cattle c ON c.id=r.cattle_id"
            + where, args)


def _record_rows(cfg, cid, d_from, d_to):
    """A record page's rows with its filters, newest first: all of them, for the Excel export."""
    sql, args = _record_query(cfg, cid, d_from, d_to)
    return q(sql + f" ORDER BY r.{cfg['date']} DESC, r.id DESC", args)


@app.route("/records/<kind>")
@login_required(*FARM)
def records(kind):
    cfg = RECORDS.get(kind) or abort(404)
    cid, d_from, d_to = _record_filters()
    rows, pager = paged(*_record_query(cfg, cid, d_from, d_to), order=f"{cfg['date']} DESC, id DESC")
    animals = q("SELECT id, tag_no, name FROM cattle ORDER BY tag_no")
    labels = {f[0]: f[1] for f in cfg["fields"]}
    return render_template("records.html", kind=kind, cfg=cfg, rows=rows, pager=pager, animals=animals, cid=cid,
                           d_from=d_from or "", d_to=d_to or "", labels=labels,
                           due_by=farm_today() + timedelta(days=VACC_DUE_SOON_DAYS))


@app.route("/records/<kind>/new", methods=["GET", "POST"])
@app.route("/records/<kind>/<int:rid>/edit", methods=["GET", "POST"])
@login_required(*FARM)
def record_form(kind, rid=None):
    cfg = RECORDS.get(kind) or abort(404)
    r = q(f"SELECT * FROM {cfg['table']} WHERE id=%s", (rid,), one=True) if rid else None
    if rid and not r:
        abort(404)
    # opened from a task by the staff member it is assigned to: pre-fill it, and hand the task in for the
    # admin's approval when the records are saved
    task_id = None if r else request.values.get("task", type=int)
    user = current_user()
    task = (_task_rows("t.id=%s AND t.kind=%s AND t.status=%s AND t.assigned_to=%s",
                       (task_id, kind, taskflow.ASSIGNED, user["id"])) or [None])[0] \
        if task_id and user["role"] == "staff" else None
    errors, form, dup_link, status = {}, dict(r) if r else {}, None, 200
    if request.method == "POST":
        f = request.form
        form = f.to_dict()  # what was typed comes back on the form if anything is wrong
        cattle_ids = f.getlist("cattle_id") if not r else [f.get("cattle_id")]
        cattle_ids = [int(x) for x in cattle_ids if x and x.isdigit()]
        labels = {name: label for name, label, *_ in cfg["fields"]}
        types = {name: ftype if ftype in ("date", "number") else "text" for name, _, ftype, _ in cfg["fields"]}
        vals, problems = _read_fields(f, types, labels)
        bad = {p[0] for p in problems}
        problems += [(n, bulk_io.msg("{col}: required.", col=labels[n])) for n in cfg["required"]
                     if vals[n] is None and n not in bad]
        if not cattle_ids:
            problems.append(("cattle_id", bulk_io.msg("Choose at least one animal.")))
        bad = {p[0] for p in problems}
        problems += [p for p in checks.record_problems(kind, cfg["fields"], vals, farm_today()) if p[0] not in bad]
        if kind == "milk" and cattle_ids and not ({"date", "session"} & {p[0] for p in problems}):
            dup = _milk_taken(cattle_ids, vals["date"], vals["session"], rid)
            if dup:
                problems.append(("session", _milk_dup_msg(dup)))
                dup_link = url_for("record_form", kind="milk", rid=dup["id"])
        errors = field_errors(problems)
        if not errors:
            try:
                done = _save_records(kind, cfg, r, rid, cattle_ids, vals, task, user, f)
            except psycopg.errors.UniqueViolation:  # the same cow's session saved by someone else a moment ago
                dup = _milk_taken(cattle_ids, vals["date"], vals["session"], rid) if kind == "milk" else None
                errors = {"session": say(_milk_dup_msg(dup)) if dup else tr("This record is already saved.")}
                dup_link = url_for("record_form", kind="milk", rid=dup["id"]) if dup else None
                status = 409
            else:
                flash(tr("Saved {n} {what}.", n=len(cattle_ids),
                         what=tr(cfg["one"] + ("s" if len(cattle_ids) > 1 else ""))), "ok")
                if done:
                    flash(tr("Submitted for approval: {title}.", title=data_text(done["title"])), "ok")
                return redirect(_safe_back(url_for("records", kind=kind)))
        if status != 409:
            status = form_problem_status(problems)
        else:
            flash(tr("Please correct the fields marked below."), "error")
    animals = q("SELECT id, tag_no, name, sex FROM cattle WHERE status='Active' OR id=%s ORDER BY tag_no",
                (r["cattle_id"] if r else 0,))
    due = _due_vaccination(request.args.get("given", type=int)) if kind == "vaccinations" and not r and not task else None
    if task:
        pre_ids = {a["id"] for a in animals} if task["all_animals"] else set(task["cattle_ids"])
        prefill = {TASK_ITEM_FIELD[kind]: task["item"]} if task["item"] else {}
    elif due:
        pre_ids, prefill = {due["cattle_id"]}, _given_prefill(due, farm_today())
    else:
        pre_ids, prefill = {request.args.get("cattle_id", type=int)}, {}
    if request.method == "POST":  # a problem: the animals chosen stay chosen
        pre_ids = {int(x) for x in request.form.getlist("cattle_id") if x.isdigit()}
    return render_template("record_form.html", kind=kind, cfg=cfg, r=r, animals=animals, pre_ids=pre_ids,
                           prefill=prefill, task=task, due_dose=due, back=request.values.get("back", ""),
                           errors=errors, form=form, dup_link=dup_link), status


def _milk_taken(cattle_ids, day, session, rid=None):
    """A milk record already saved for one of these animals on that day and session (not record rid itself)."""
    if not (cattle_ids and day and session):
        return None
    return q("SELECT m.id, m.date, m.session, c.tag_no FROM milk_records m JOIN cattle c ON c.id=m.cattle_id"
             " WHERE m.cattle_id = ANY(%s) AND m.date=%s AND m.session=%s AND m.id<>%s ORDER BY c.tag_no LIMIT 1",
             (cattle_ids, day, session, rid or 0), one=True)


def _milk_dup_msg(dup):
    return bulk_io.msg("{tag} already has the {session} milk record for {date}.", tag=dup["tag_no"],
                       session=tr(dup["session"]), date=fdate(dup["date"]))


def _save_records(kind, cfg, r, rid, cattle_ids, vals, task, user, f):
    """Save the record (one per animal) and hand the task in, all in one transaction: all of it or nothing.
    Returns the task handed in, or None. A refused row (e.g. the milk index) rolls everything back."""
    done = None
    with get_db().transaction():
        for cid in cattle_ids:
            row = dict(vals)
            if kind == "breeding" and not row["expected_calving"]:
                species = q("SELECT species FROM cattle WHERE id=%s", (cid,), one=True)
                days = breeding.gestation_days(species["species"] if species else None)
                row["expected_calving"] = row["date"] + timedelta(days=days)
            row["cattle_id"] = cid
            cols = list(row)
            if r:
                ex(f"UPDATE {cfg['table']} SET {', '.join(k + '=%s' for k in cols)} WHERE id=%s",
                   [row[k] for k in cols] + [rid])
            else:
                ex(f"INSERT INTO {cfg['table']} ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)})",
                   [row[k] for k in cols])
        if task:  # locked and checked again: a second click hands nothing in twice
            done = q("SELECT * FROM tasks WHERE id=%s FOR UPDATE", (task["id"],), one=True)
            if done and done["status"] == taskflow.ASSIGNED and taskflow.can_submit(done, user):
                submit_task(done, (f.get("task_note") or "").strip())
            else:
                done = None
    return done


def _due_vaccination(vid):
    """The vaccination record whose next dose is being given, with its animal's tag; None if there is no such
    record, it has no next due date, or a later dose is already recorded."""
    if not vid:
        return None
    return q("SELECT v.*, c.tag_no FROM vaccinations v JOIN cattle c ON c.id=v.cattle_id"
             f" WHERE v.id=%s AND v.next_due IS NOT NULL AND NOT {_VACC_GIVEN_LATER}", (vid,), one=True)


def _given_prefill(due, today):
    """The new dose's form: given today, the same vaccine, dose and vaccinator, and the next dose after the same
    interval as last time (e.g. 6 months), which can be changed before saving."""
    out = {k: due[k] for k in ("vaccine", "dose", "given_by") if due[k]}
    if due["date_given"] and due["next_due"] > due["date_given"]:
        out["next_due"] = (today + (due["next_due"] - due["date_given"])).isoformat()
    return out


@app.route("/records/<kind>/<int:rid>/delete", methods=["POST"])
@login_required(*FARM)
def record_delete(kind, rid):
    cfg = RECORDS.get(kind) or abort(404)
    ex(f"DELETE FROM {cfg['table']} WHERE id=%s", (rid,))
    flash(tr("Record deleted."), "ok")
    return redirect(safe_local_url(request.referrer, url_for("records", kind=kind)))


# ---------------------------------------------------------------- bulk import (CSV / Excel) and Excel export
# The reading, checking, saving and spreadsheet writing are in services/bulk_io.py; these are the pages.

IMPORT_SPECS = bulk_io.make_specs(RECORDS, SPECIES, BREEDS)
# The checked file goes from the preview to "Confirm import" inside the page, signed with the secret key
# so it can't be changed on the way, and good for an hour. Nothing is stored on the server in between.
_import_signer = URLSafeTimedSerializer(app.secret_key, salt="bulk-import")


def say(m):
    """A bulk_io.Msg in the visitor's language. A column name ({col}) and a list of choices are translated too."""
    kw = {k: tr(v) if k in ("col", "session") else ", ".join(tr(x) for x in v) if isinstance(v, tuple) else v
          for k, v in m.values.items()}
    return tr(m.text, **kw)


def _animals_by_tag():
    return {a["tag_no"]: a for a in q("SELECT id, tag_no, sex, species FROM cattle")}


def _milk_sessions_taken(keys):
    """Of these (cattle_id, date, session), the ones that already have a milk record (one query for the file)."""
    keys = list(keys)
    if not keys:
        return set()
    rows = q("SELECT m.cattle_id, m.date, m.session FROM milk_records m JOIN unnest(%s::int[], %s::date[], %s::text[])"
             " AS k(cattle_id, date, session) USING (cattle_id, date, session)",
             ([k[0] for k in keys], [k[1] for k in keys], [k[2] for k in keys]))
    return {(r["cattle_id"], r["date"], r["session"]) for r in rows}


def _unsign(token):
    try:
        return _import_signer.loads(token or "", max_age=3600)
    except BadSignature:  # also SignatureExpired
        return None


def _spreadsheet(data, name):
    resp = send_file(io.BytesIO(data), mimetype=bulk_io.XLSX, as_attachment=True, download_name=name)
    resp.headers["Cache-Control"] = "no-store"  # farm data: not kept in shared caches
    return resp


@app.route("/import", methods=["GET", "POST"])
@login_required(*FARM)
def import_page():
    kind = request.values.get("kind", "cattle")
    spec = IMPORT_SPECS.get(kind) or IMPORT_SPECS["cattle"]
    errors = {}
    if request.method == "POST":
        file = request.files.get("file")
        try:
            if not file or not file.filename:
                raise bulk_io.FileProblem(bulk_io.msg("Choose a file to import."))
            header, rows = bulk_io.read_table(file.filename, file.read(bulk_io.MAX_BYTES + 1))
            found, ignored, problems = bulk_io.match_columns(spec, header)
            if problems:  # e.g. a cattle register file sent with "Health records" chosen
                fits = bulk_io.best_fit(IMPORT_SPECS, header)
                if fits is None:
                    raise bulk_io.FileProblem(*problems)
                flash(tr("This file has the columns of {right}, not {chosen}, so it is checked as {right}.",
                         right=tr(fits.title), chosen=tr(spec.title)), "ok")
                spec = fits
                found, ignored, problems = bulk_io.match_columns(spec, header)
        except bulk_io.FileProblem as e:
            errors["file"] = " ".join(say(m) for m in e.msgs)
            flash(tr("Please correct the fields marked below."), "error")
        else:
            results = bulk_io.validate(spec, rows, found, _animals_by_tag(), farm_today(), _milk_sessions_taken)
            good = sum(r.ok for r in results)
            # all rows with problems (up to 300), then the first good ones, up to 500 shown
            bad_shown = [r for r in results if not r.ok][:300]
            shown = sorted(bad_shown + [r for r in results if r.ok][:500 - len(bad_shown)], key=lambda r: r.line)
            payload = _import_signer.dumps({"kind": spec.kind, "file": file.filename, "header": header,
                                            "rows": rows, "nonce": secrets.token_hex(8)})
            # the columns to show: those the file must have, and those with a value in any row (shown or not)
            columns = [i for i, c in enumerate(spec.columns) if c.required or any(r.cells[i] for r in results)]
            empty = [tr(c.label) for i, c in enumerate(spec.columns) if i not in columns]
            return render_template("import_preview.html", spec=spec, file=file.filename, results=shown,
                                   columns=columns, empty=empty,
                                   total=len(results), good=good, bad=len(results) - good, ignored=ignored,
                                   payload=payload, say=say)
    return render_template("import.html", spec=spec, specs=IMPORT_SPECS, max_rows=bulk_io.MAX_ROWS, errors=errors)


@app.route("/import/confirm", methods=["POST"])
@login_required(*FARM)
@db_limits(statement=60, page=120)  # up to bulk_io.MAX_ROWS rows in one transaction (cut: nothing kept)
def import_confirm():
    data = _unsign(request.form.get("payload"))
    if not data or data.get("kind") not in IMPORT_SPECS:
        flash(tr("This preview has expired. Please upload the file again."), "error")
        return redirect(url_for("import_page"))
    spec = IMPORT_SPECS[data["kind"]]
    if data["nonce"] in session.get("imports_done", []):  # "Confirm" pressed twice, or the page sent again
        flash(tr("This file has already been imported."), "error")
        return redirect(url_for("import_page", kind=spec.kind))
    found, _, _ = bulk_io.match_columns(spec, data["header"])
    # checked again: the register may have changed since the preview
    results = bulk_io.validate(spec, [tuple(r) for r in data["rows"]], found, _animals_by_tag(), farm_today(),
                                _milk_sessions_taken)
    try:
        with get_db().transaction():
            # once per preview, also for two clicks at the same moment (or two tabs): the preview's nonce is kept in
            # the database in the same transaction as the rows. A second request waits here until the first has
            # saved (then finds the nonce and saves nothing) or has been rolled back (then saves the file itself).
            # Older nonces go: a preview is only valid for an hour (_unsign).
            get_db().execute("DELETE FROM settings WHERE key LIKE 'import:%%' AND value < %s",
                             ((farm_now() - timedelta(days=1)).isoformat(),))
            if not get_db().execute("INSERT INTO settings (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING"
                                    " RETURNING key", ("import:" + data["nonce"], farm_now().isoformat())).fetchone():
                flash(tr("This file has already been imported."), "error")
                return redirect(url_for("import_page", kind=spec.kind))
            imported = bulk_io.save(get_db(), spec, results, GESTATION_DAYS)
    except psycopg.errors.UniqueViolation:  # rolled back: a milk record saved by someone else since the check
        flash(tr("Nothing was imported: a milk record in this file was saved meanwhile by someone else. "
                 "Check the file again."), "error")
        return redirect(url_for("import_page", kind=spec.kind))
    except psycopg.OperationalError:  # the connection was lost or cut: db_busy says it may or may not have saved
        raise
    except psycopg.Error as e:  # the database refused a row: rolled back, nothing saved
        app.logger.warning("bulk import of %s refused: %s", spec.kind, type(e).__name__)
        flash(tr("Nothing was imported: the database refused one of the rows. Please check the file "
                 "and try again."), "error")
        return redirect(url_for("import_page", kind=spec.kind))
    session["imports_done"] = (session.get("imports_done", []) + [data["nonce"]])[-10:]
    skipped = [[r.line, *r.cells, "; ".join(say(m) for m in r.errors)] for r in results if not r.ok]
    return render_template("import_done.html", spec=spec, file=data["file"], imported=imported,
                           skipped=len(skipped), skipped_payload=_import_signer.dumps(
                               {"kind": spec.kind, "rows": skipped}) if skipped else "")


@app.route("/import/skipped", methods=["POST"])
@login_required(*FARM)
def import_skipped():
    """The rows an import skipped, with the reasons, as a CSV to fix and import again."""
    data = _unsign(request.form.get("payload"))
    if not data or data.get("kind") not in IMPORT_SPECS:
        flash(tr("This preview has expired. Please upload the file again."), "error")
        return redirect(url_for("import_page"))
    spec = IMPORT_SPECS[data["kind"]]
    header = [tr("Row")] + [tr(label) for label in spec.labels()] + [tr("Problems")]
    resp = flask.Response(bulk_io.csv_bytes(header, data["rows"]), mimetype="text/csv")
    resp.headers["Content-Disposition"] = f'attachment; filename="{spec.slug}-skipped-{farm_today()}.csv"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/import/template/<kind>.xlsx")
@login_required(*FARM)
def import_template(kind):
    spec = IMPORT_SPECS.get(kind) or abort(404)
    return _spreadsheet(bulk_io.template(spec, tr), f"{spec.slug}-template.xlsx")


@app.route("/cattle/export.xlsx")
@login_required(*FARM)
def cattle_export():
    spec = IMPORT_SPECS["cattle"]
    def cell(c, col):
        if col.name == "mother_tag":
            return c["dam_tag"]
        if col.name == "nakshatra":  # the English name, which the import reads back
            return nak.name(c["nakshatra"]) or None
        return c[col.name]
    rows = [[cell(c, col) for col in spec.columns] for c in _cattle_rows(*_cattle_filters())]
    return _spreadsheet(bulk_io.workbook(tr(spec.title), [tr(label) for label in spec.labels()], rows),
                        f"{spec.slug}-{farm_today()}.xlsx")


@app.route("/records/<kind>/export.xlsx")
@login_required(*FARM)
@db_limits(statement=60, page=120)  # every record of a kind: hundreds of thousands of milk records
def records_export(kind):
    cfg = RECORDS.get(kind) or abort(404)
    spec = IMPORT_SPECS[kind]
    cols = [c for c in spec.columns if c.name != "tag_no"]
    header = [tr("Tag number"), tr("Name")] + [tr(c.label.replace(" (blank = auto)", "")) for c in cols]
    rows = [[r["tag_no"], r["cname"]] + [r[c.name] for c in cols] for r in _record_rows(cfg, *_record_filters())]
    return _spreadsheet(bulk_io.workbook(tr(spec.title), header, rows), f"{spec.slug}-{farm_today()}.xlsx")


# ---------------------------------------------------------------- tasks

# A task's kind is a record module (completed by saving that record) or havan / other (marked done directly).
TASK_KINDS = {"vaccinations": "Vaccination", "health": "Health / deworming", "feeding": "Feeding",
              "breeding": "Breeding / AI", "milk": "Milking", "havan": "Havan / puja", "other": "Other"}
REPEATS = {"none": "Does not repeat", "daily": "Every day", "weekly": "Every week",
           "monthly": "Every month", "yearly": "Every year"}
# the record-form field a task's "item" fills in, e.g. which vaccine
TASK_ITEM_FIELD = {"vaccinations": "vaccine", "health": "kind", "feeding": "feed_type",
                   "breeding": "method", "milk": "session"}


def _step(d, repeat):
    if repeat == "daily":
        return d + timedelta(days=1)
    if repeat == "weekly":
        return d + timedelta(weeks=1)
    return breeding.add_months(d, 1 if repeat == "monthly" else 12)  # 31 Jan + 1 month = 28/29 Feb


def next_occurrence(due, repeat, after):
    """The next date of a repeating task: at least one step past `due`, and after `after` (today)."""
    if repeat not in REPEATS or repeat == "none":
        return None
    d = _step(due, repeat)
    while d <= after:  # a task done late does not leave a trail of overdue copies
        d = _step(d, repeat)
    return d


def _task_rows(where="TRUE", args=(), order="t.due_date, t.id"):
    """Tasks with their assignee, approver, animals (tags as text, ids as a list) and the admin's latest remark."""
    return q(*_task_rows_sql(where, args, order))


def _task_rows_sql(where="TRUE", args=(), order="t.due_date, t.id"):
    return ("SELECT t.*, u.full_name AS assignee, ap.full_name AS approver,"
             " COALESCE(string_agg(c.tag_no, ', ' ORDER BY c.tag_no), '') AS tags,"
             " array_remove(array_agg(c.id ORDER BY c.tag_no), NULL) AS cattle_ids,"
             " (SELECT e.note FROM task_events e WHERE e.task_id=t.id AND e.action='rework'"
             "  ORDER BY e.created_at DESC, e.id DESC LIMIT 1) AS remark"
             " FROM tasks t LEFT JOIN users u ON u.id=t.assigned_to LEFT JOIN users ap ON ap.id=t.approved_by"
             " LEFT JOIN task_animals ta ON ta.task_id=t.id LEFT JOIN cattle c ON c.id=ta.cattle_id"
             f" WHERE {where} GROUP BY t.id, u.full_name, ap.full_name ORDER BY {order}", args)


def _task_scope():
    """The tasks this user may see, as SQL on `t`: every task for the admin, only their own for staff."""
    user = current_user()
    return ("TRUE", ()) if user["role"] == "admin" else ("t.assigned_to=%s", (user["id"],))


def _task_or_404(tid, lock=False):
    """The task, if this user may see it (404 for another staff member's), locked when `lock` (in a transaction)."""
    scope, args = _task_scope()
    return q(f"SELECT * FROM tasks t WHERE t.id=%s AND {scope}" + (" FOR UPDATE" if lock else ""),
             (tid, *args), one=True) or abort(404)


def _task_event(tid, action, note=None):
    """One line of a task's history: create, assign (note: who), submit, rework (note: the remark), approve."""
    get_db().execute("INSERT INTO task_events (task_id, user_id, action, note) VALUES (%s, %s, %s, %s)",
                     (tid, current_user()["id"], action, note or None))


def _assignable_staff():
    return q("SELECT id, full_name FROM users WHERE role='staff' AND active=1 ORDER BY full_name")


def submit_task(t, note=None):
    """The assigned staff member hands the task in for the admin's approval. Call in a transaction, t locked."""
    ex("UPDATE tasks SET status=%s, submitted_at=now(), submitted_by=%s WHERE id=%s",
       (taskflow.SUBMITTED, current_user()["id"], t["id"]))
    _task_event(t["id"], "submit", note)


def approve_task(t, note=None):
    """The admin approves a submitted task (Done) and its next repeat is scheduled, for the same staff member
    if they still work here. Call inside a transaction with t locked. Returns the next date, or None."""
    ex("UPDATE tasks SET status=%s, approved_at=now(), approved_by=%s WHERE id=%s",
       (taskflow.DONE, current_user()["id"], t["id"]))
    _task_event(t["id"], "approve", note)
    nxt = next_occurrence(t["due_date"], t["repeat"], farm_today())
    if nxt:
        staff = {s["id"]: s["full_name"] for s in _assignable_staff()}
        owner = t["assigned_to"] if t["assigned_to"] in staff else None
        new_id = ex("INSERT INTO tasks (title, kind, item, due_date, repeat, all_animals, assigned_to, notes,"
                    " created_by, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (t["title"], t["kind"], t["item"], nxt, t["repeat"], t["all_animals"], owner, t["notes"],
                     t["created_by"], taskflow.status_after_assignment(taskflow.UNASSIGNED, owner)))
        # task_animals has no id column, so not ex() (which adds RETURNING id)
        get_db().execute("INSERT INTO task_animals (task_id, cattle_id)"
                         " SELECT %s, cattle_id FROM task_animals WHERE task_id=%s", (new_id, t["id"]))
        _task_event(new_id, "create")
        if owner:
            _task_event(new_id, "assign", staff[owner])
    return nxt


def _approved_message(t, nxt):
    return tr("Approved: {title}.", title=data_text(t["title"])) + (
        " " + tr("Next one scheduled for {date}.", date=fdate(nxt)) if nxt else "")


def unassign_tasks_of(uid):
    """A staff member who leaves (account removed, disabled or no longer staff): their tasks still to do, or sent
    back, go to To assign. A submitted task stays in the admin's review."""
    rows = q("SELECT id FROM tasks WHERE assigned_to=%s AND status IN (%s, %s) FOR UPDATE",
             (uid, taskflow.ASSIGNED, taskflow.REWORK))
    for r in rows:
        ex("UPDATE tasks SET assigned_to=NULL, status=%s WHERE id=%s", (taskflow.UNASSIGNED, r["id"]))
        _task_event(r["id"], "assign")
    return len(rows)


def _task_counts(staff_id):
    """{status: number of tasks}, of one staff member's when staff_id."""
    by_staff = " WHERE assigned_to=%s" if staff_id else ""
    return {r["status"]: r["n"] for r in q(f"SELECT status, COUNT(*) AS n FROM tasks{by_staff} GROUP BY status",
                                           (staff_id,) if staff_id else ())}


def _admin_task_filter(counts=None):
    """The admin's Tasks page and export: (tab, staff id, SQL, args, order) from ?tab= and ?staff=. With no tab
    asked for, the first tab with work waiting (taskflow.first_tab_with_work), so the page never opens empty while
    tasks wait in another tab. counts: _task_counts(staff_id) if the caller has them already."""
    tab = request.args.get("tab")
    staff_id = request.args.get("staff", type=int)
    if tab not in taskflow.ADMIN_TABS:
        tab = taskflow.first_tab_with_work(counts if counts is not None else _task_counts(staff_id))
    status = taskflow.ADMIN_TABS[tab]
    where, args = ("t.status=%s", [status]) if status else ("TRUE", [])
    if staff_id:
        where += " AND t.assigned_to=%s"
        args.append(staff_id)
    order = "t.approved_at DESC NULLS LAST, t.id DESC" if tab == "done" else "t.due_date, t.id"
    return tab, staff_id, where, args, order


def next_havan_day(d, within=30):
    """The first day after d with Agni on earth (Prithvi), within `within` days."""
    for i in range(1, within + 1):
        if panchang.day_info(d + timedelta(days=i))["agni"]["good_for_havan"]:
            return d + timedelta(days=i)
    return None


def safe_local_url(url, default):
    """`url` if it is an address inside this app, else `default`. Accepts a path ("/records/milk?cattle_id=1") or a
    full address on this same site (a browser's Referer); never another site ("//x", "/\\x", "https://x")."""
    url = (url or "").strip()
    if not url or any(ord(ch) < 32 for ch in url) or "\\" in url:
        return default
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        if parts.scheme not in ("http", "https") or parts.netloc != request.host:
            return default
        url = parts.path + (f"?{parts.query}" if parts.query else "")
    return url if url.startswith("/") and not url.startswith("//") else default


def _safe_back(default):
    return safe_local_url(request.values.get("back", ""), default)


app.jinja_env.globals.update(USER_KEPT=USER_KEPT)
app.jinja_env.globals.update(TASK_KINDS=TASK_KINDS, REPEATS=REPEATS, BREEDING=breeding, TASKFLOW=taskflow,
                             RECORD_KINDS=tuple(TASK_ITEM_FIELD),
                             agni_on=lambda d: panchang.day_info(d)["agni"],
                             agni_periods=panchang.agni_periods, agni_nakshatra_change=panchang.agni_nakshatra_change)


@app.route("/tasks")
@login_required(*FARM)
def tasks():
    """The admin: every task, by tab (To assign, Assigned, Submitted for review, Needs rework, Done) and staff
    member. Staff: their own tasks only: sent back, to do, waiting for approval, recently done."""
    user = current_user()
    if user["role"] != "admin":
        mine = lambda status, order="t.due_date, t.id": _task_rows(  # noqa: E731
            "t.assigned_to=%s AND t.status=%s", (user["id"], status), order=order)
        return render_template("tasks.html", admin=False, rework_rows=mine(taskflow.REWORK),
                               todo_rows=mine(taskflow.ASSIGNED), waiting_rows=mine(taskflow.SUBMITTED),
                               done_rows=mine(taskflow.DONE, "t.approved_at DESC NULLS LAST, t.id DESC LIMIT 20"))
    counts = _task_counts(request.args.get("staff", type=int))
    tab, staff_id, where, args, order = _admin_task_filter(counts)
    # 25 a page, by their ids; then the full rows (with animals, assignee and remark) for that page
    ids, pager = paged(f"SELECT t.id, t.due_date, t.approved_at FROM tasks t WHERE {where}", args,
                       order=order.replace("t.", ""))
    rows = _task_rows("t.id = ANY(%s)", ([r["id"] for r in ids],), order=order) if ids else []
    staff = q("SELECT id, full_name, active FROM users WHERE role='staff' ORDER BY active DESC, full_name")
    return render_template("tasks.html", admin=True, tab=tab, staff_id=staff_id, rows=rows, pager=pager,
                           counts=counts, staff=staff)


@app.route("/tasks/<int:tid>")
@login_required(*FARM)
def task_detail(tid):
    """One task: what, when, who; the admin's latest remark; the next step for this user; and its history."""
    scope, args = _task_scope()
    t = (_task_rows(f"t.id=%s AND {scope}", (tid, *args)) or [None])[0] or abort(404)
    events = q("SELECT e.*, u.full_name FROM task_events e LEFT JOIN users u ON u.id=e.user_id"
               " WHERE e.task_id=%s ORDER BY e.created_at, e.id", (tid,))
    user = current_user()
    return render_template("task_detail.html", t=t, events=events, can_submit=taskflow.can_submit(t, user),
                           can_review=taskflow.can_review(t, user), can_edit=taskflow.can_edit(t, user),
                           back=_safe_back(url_for("tasks")))


@app.route("/tasks/new", methods=["GET", "POST"])
@app.route("/tasks/<int:tid>/edit", methods=["GET", "POST"])
@login_required("admin")
def task_form(tid=None):
    """The admin plans a task and assigns it to a staff member (or leaves it in To assign)."""
    t = (_task_rows("t.id=%s", (tid,)) or [None])[0] if tid else None
    if tid and not t:
        abort(404)
    if t and t["status"] == taskflow.DONE:
        flash(tr("An approved task cannot be changed."), "error")
        return redirect(url_for("task_detail", tid=tid))
    staff = _assignable_staff()
    if t and t["assigned_to"] and t["assigned_to"] not in {s["id"] for s in staff}:
        staff.append({"id": t["assigned_to"], "full_name": t["assignee"]})  # keep a disabled owner choosable
    names = {s["id"]: s["full_name"] for s in staff}
    # the form's values: the saved task, or a new one's; after a problem, what was typed
    pre_cattle = request.args.get("cattle_id", type=int)
    form = dict(t) if t else {"kind": "vaccinations", "repeat": "none", "cattle_ids": [pre_cattle] if pre_cattle else [],
                              "due_date": parse_date(request.args.get("date")) or farm_today()}
    errors = {}
    if request.method == "POST":
        f = request.form
        kind = f.get("kind") if f.get("kind") in TASK_KINDS else "other"
        due = parse_date(f.get("due_date"))
        repeat = f.get("repeat") if f.get("repeat") in REPEATS else "none"
        item = (f.get("item") or "").strip() or None
        title = (f.get("title") or "").strip() or TASK_KINDS[kind] + (f": {item}" if item else "")
        all_animals = 1 if f.get("all_animals") else 0
        wanted = [] if all_animals else [int(x) for x in f.getlist("cattle_id") if x.isdigit()]
        cattle_ids = [r["id"] for r in q("SELECT id FROM cattle WHERE id = ANY(%s) ORDER BY id", (wanted,))]
        assigned = f.get("assigned_to", type=int)
        assigned = assigned if assigned in names else None
        if not due:
            errors["due_date"] = tr("Please choose a date for the task.")
            flash(tr("Please correct the fields marked below."), "error")
            form = {**f.to_dict(), "kind": kind, "assigned_to": assigned, "all_animals": all_animals,
                    "cattle_ids": [int(x) for x in f.getlist("cattle_id") if x.isdigit()]}
        else:
            vals = (title, kind, item, due, repeat, all_animals, assigned, f.get("notes") or None)
            with get_db().transaction():
                if t:
                    cur = q("SELECT * FROM tasks WHERE id=%s FOR UPDATE", (tid,), one=True)
                    if not cur or cur["status"] == taskflow.DONE:  # approved meanwhile: leave it as it is
                        flash(tr("An approved task cannot be changed."), "error")
                        return redirect(url_for("task_detail", tid=tid))
                    status = taskflow.status_after_assignment(cur["status"], assigned)
                    ex("UPDATE tasks SET title=%s, kind=%s, item=%s, due_date=%s, repeat=%s, all_animals=%s,"
                       " assigned_to=%s, notes=%s, status=%s WHERE id=%s", vals + (status, tid))
                    get_db().execute("DELETE FROM task_animals WHERE task_id=%s", (tid,))
                    if assigned != cur["assigned_to"]:
                        _task_event(tid, "assign", names.get(assigned))
                else:
                    status = taskflow.status_after_assignment(taskflow.UNASSIGNED, assigned)
                    tid = ex("INSERT INTO tasks (title, kind, item, due_date, repeat, all_animals, assigned_to,"
                             " notes, created_by, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                             vals + (current_user()["id"], status))
                    _task_event(tid, "create")
                    if assigned:
                        _task_event(tid, "assign", names[assigned])
                for cid in cattle_ids:
                    get_db().execute("INSERT INTO task_animals (task_id, cattle_id) VALUES (%s, %s)", (tid, cid))
            flash(tr("Task saved: {title}, {date}.", title=data_text(title), date=fdate(due)), "ok")
            agni = panchang.day_info(due)["agni"]
            if kind == "havan" and not agni["good_for_havan"]:
                good = next_havan_day(due)
                flash(tr("{date}: {note}.", date=fdate(due, "%d %b"), note=tr(agni["note"]))
                      + (" " + tr("Next day with Agni on earth: {date}.", date=fdate(good, "%a %d %b"))
                         if good else ""), "error")
            return redirect(_safe_back(url_for("tasks", tab="assigned" if assigned else "to_assign")))
    animals = q("SELECT id, tag_no, name FROM cattle WHERE status='Active'"
                " OR id = ANY(%s) ORDER BY tag_no", (t["cattle_ids"] if t else [],))
    items = {k: next((opts for name, _, _, opts in RECORDS[k]["fields"] if name == field), [])
             for k, field in TASK_ITEM_FIELD.items()}
    return render_template("task_form.html", t=t, animals=animals, staff=staff, items=items, form=form,
                           errors=errors, back=request.values.get("back", ""))


@app.route("/tasks/<int:tid>/submit", methods=["POST"])
@login_required(*FARM)
def task_submit(tid):
    """The assigned staff member hands in the task, with an optional note, for the admin's approval.

    A record task (vaccination, health...) done for the first time is handed in by saving its record form,
    filled in; after a rework the record is corrected with its Edit link and the task handed in again here."""
    user = current_user()
    if user["role"] != "staff":
        abort(403)  # the admin reviews tasks; they are not handed in to themselves
    back = _safe_back(url_for("tasks"))
    with get_db().transaction():
        t = _task_or_404(tid, lock=True)  # someone else's task: 404
        if not taskflow.can_submit(t, user):
            flash(tr("This task is already submitted, or is not yours to submit."), "ok")
        elif t["status"] == taskflow.ASSIGNED and t["kind"] in TASK_ITEM_FIELD:
            return redirect(url_for("record_form", kind=t["kind"], task=tid, back=back))
        else:
            submit_task(t, (request.form.get("note") or "").strip())
            flash(tr("Submitted for approval: {title}.", title=data_text(t["title"])), "ok")
    return redirect(back)


@app.route("/tasks/<int:tid>/approve", methods=["POST"])
@login_required("admin")
def task_approve(tid):
    with get_db().transaction():
        t = _task_or_404(tid, lock=True)
        if taskflow.can_review(t, current_user()):
            flash(_approved_message(t, approve_task(t, (request.form.get("note") or "").strip())), "ok")
        else:  # a second click, or an old page
            flash(tr("This task is not waiting for review."), "ok")
    return redirect(_safe_back(url_for("tasks", tab="submitted")))


@app.route("/tasks/<int:tid>/rework", methods=["POST"])
@login_required("admin")
def task_rework(tid):
    """The admin sends a submitted task back; the remark (required) is what the staff member sees."""
    remark = (request.form.get("remark") or "").strip()
    if not remark:
        flash(tr("Write a remark: it tells the staff member what to put right."), "error:remark")
        return redirect(url_for("task_detail", tid=tid))
    with get_db().transaction():
        t = _task_or_404(tid, lock=True)
        if taskflow.can_review(t, current_user()):
            ex("UPDATE tasks SET status=%s WHERE id=%s", (taskflow.REWORK, tid))
            _task_event(tid, "rework", remark)
            flash(tr("Sent back for rework: {title}.", title=data_text(t["title"])), "ok")
        else:
            flash(tr("This task is not waiting for review."), "ok")
    return redirect(_safe_back(url_for("tasks", tab="submitted")))


@app.route("/tasks/<int:tid>/delete", methods=["POST"])
@login_required("admin")
def task_delete(tid):
    ex("DELETE FROM tasks WHERE id=%s", (tid,))
    flash(tr("Task deleted."), "ok")
    return redirect(_safe_back(url_for("tasks")))


def _farm_time(v):
    """A TIMESTAMPTZ as farm time without the zone, for Excel (which has no time zones)."""
    return v.astimezone(ZoneInfo(TIMEZONE)).replace(tzinfo=None) if v else None


@app.route("/tasks/export.xlsx")
@login_required("admin")
def tasks_export():
    """The admin's Tasks page as an Excel file: the chosen tab and staff member, every row."""
    tab, staff_id, where, args, order = _admin_task_filter()
    header = [tr(h) for h in ("Due", "Task", "What", "Animals", "Assigned to", "Status", "Submitted", "Approved",
                              "Approved by", "Last remark")]
    rows = [[t["due_date"], t["title"], tr(TASK_KINDS[t["kind"]]),
             tr("Whole herd") if t["all_animals"] else t["tags"], t["assignee"],
             tr(taskflow.STATUS_LABELS[t["status"]]), _farm_time(t["submitted_at"]), _farm_time(t["approved_at"]),
             t["approver"], t["remark"]] for t in _task_rows(where, args, order)]
    return _spreadsheet(bulk_io.workbook(tr("Tasks"), header, rows), f"tasks-{tab}-{farm_today()}.xlsx")


# ---------------------------------------------------------------- breeding reminders
# Worked out from each animal's latest breeding record by services/breeding.py, where the day and month
# counts are set. The buttons on a reminder save the answer on that record; a heat seen adds a task.

_LATEST_BREEDING = ("SELECT DISTINCT ON (b.cattle_id) b.*, c.tag_no, c.name AS cname, c.species FROM breedings b"
                    " JOIN cattle c ON c.id=b.cattle_id WHERE c.status='Active' AND c.sex='Female'{where}"
                    " ORDER BY b.cattle_id, b.date DESC, b.id DESC")


def breeding_reminders(today, cattle_id=None):
    """The breeding reminders due today or overdue, for the herd or one animal, the longest-waiting first."""
    rows = q(_LATEST_BREEDING.format(where=" AND b.cattle_id=%s" if cattle_id else ""),
             (cattle_id,) if cattle_id else ())
    out = [{**r, "b": b} for b in rows for r in breeding.reminders_for(b, today)]
    return sorted(out, key=lambda r: (r["due"], r["b"]["tag_no"]))


def _expected_calving(b):
    return b["expected_calving"] or b["date"] + timedelta(days=breeding.gestation_days(b["species"]))


def _breeding_to_answer(bid):
    """The breeding record (locked) and the kinds of reminder it has due now. Call inside a transaction.

    Only the animal's latest record has reminders, so an old page's button, or a second click, finds
    nothing to answer and changes nothing."""
    b = q("SELECT b.*, c.tag_no, c.species, c.status AS cattle_status, c.sex FROM breedings b"
          " JOIN cattle c ON c.id=b.cattle_id WHERE b.id=%s FOR UPDATE OF b", (bid,), one=True) or abort(404)
    newer = q("SELECT 1 FROM breedings WHERE cattle_id=%s AND (date, id) > (%s, %s)",
              (b["cattle_id"], b["date"], b["id"]))
    active = b["cattle_status"] == "Active" and b["sex"] == "Female" and not newer
    return b, {r["kind"] for r in breeding.reminders_for(b, farm_today())} if active else set()


def _answered(b):
    flash(tr("{tag}: this reminder was already answered.", tag=b["tag_no"]), "ok")


@app.route("/breeding/<int:bid>/heat", methods=["POST"])
@login_required(*FARM)
def breeding_heat(bid):
    """Heat observed? Yes: the service did not take, re-inseminate. No: wait for the pregnancy check."""
    seen = request.form.get("seen")
    if seen not in ("yes", "no"):
        abort(400)
    today = farm_today()
    with get_db().transaction():
        b, due = _breeding_to_answer(bid)
        if breeding.HEAT not in due:
            _answered(b)
        elif seen == "yes":
            ex("UPDATE breedings SET pregnancy='Not pregnant', heat_result='Heat', heat_checked_on=%s WHERE id=%s",
               (today, bid))
            # the stored title is English, shown in Marathi through i18n.MR like other texts from the lists
            # unassigned: it waits in the admin's To assign tab for someone to be given it
            tid = ex("INSERT INTO tasks (title, kind, item, due_date, created_by, status)"
                     " VALUES (%s, 'breeding', %s, %s, %s, %s)",
                     (breeding.REINSEMINATE, b["method"], today, current_user()["id"], taskflow.UNASSIGNED))
            get_db().execute("INSERT INTO task_animals (task_id, cattle_id) VALUES (%s, %s)", (tid, b["cattle_id"]))
            _task_event(tid, "create")
            flash(tr("{tag}: heat observed, so the service of {date} has not taken. "
                     "A Re-inseminate task for today is waiting for the admin to assign.", tag=b["tag_no"], date=fdate(b["date"])), "ok")
        elif b["pregnancy"] == "Pending":
            ex("UPDATE breedings SET heat_result='No heat', heat_checked_on=%s WHERE id=%s", (today, bid))
            flash(tr("{tag}: no heat seen. Pregnancy check due on {date}.", tag=b["tag_no"],
                     date=fdate(b["date"] + timedelta(days=breeding.PREG_CHECK_DAY))), "ok")
        else:  # open: no heat in this cycle, so watch the next one
            nxt = breeding.heat_anchor(b, today) + timedelta(days=breeding.CYCLE_DAYS)
            ex("UPDATE breedings SET heat_watch_from=%s, heat_checked_on=%s WHERE id=%s", (nxt, today, bid))
            flash(tr("{tag}: no heat seen. Watch for heat again from {date}.", tag=b["tag_no"],
                     date=fdate(nxt + timedelta(days=breeding.HEAT_WATCH_FROM))), "ok")
    return redirect(_safe_back(url_for("dashboard")))


@app.route("/breeding/<int:bid>/pregnancy", methods=["POST"])
@login_required(*FARM)
def breeding_pregnancy(bid):
    """The pregnancy check: Pregnant schedules drying off; Not pregnant starts the heat watch again."""
    result = request.form.get("result")
    if result not in ("pregnant", "open"):
        abort(400)
    today = farm_today()
    with get_db().transaction():
        b, due = _breeding_to_answer(bid)
        if breeding.PREG_CHECK not in due:
            _answered(b)
        elif result == "pregnant":
            calving = _expected_calving(b)
            ex("UPDATE breedings SET pregnancy='Confirmed', pregnancy_checked_on=%s, expected_calving=%s WHERE id=%s",
               (today, calving, bid))
            flash(tr("{tag} is pregnant. Start drying off on {dry}; expected calving {date}.", tag=b["tag_no"],
                     dry=fdate(breeding.add_months(b["date"], breeding.DRY_OFF_START_MONTHS)), date=fdate(calving)),
                  "ok")
        else:  # her next heat is one cycle after the one this service was in
            nxt = b["date"] + timedelta(days=breeding.CYCLE_DAYS)
            ex("UPDATE breedings SET pregnancy='Not pregnant', pregnancy_checked_on=%s, heat_watch_from=%s,"
               " heat_result=NULL WHERE id=%s", (today, nxt, bid))
            first = breeding.heat_anchor({**b, "pregnancy": "Not pregnant", "heat_watch_from": nxt}, today)
            flash(tr("{tag} is not pregnant. Watch for heat from {date}.", tag=b["tag_no"],
                     date=fdate(first + timedelta(days=breeding.HEAT_WATCH_FROM))), "ok")
    return redirect(_safe_back(url_for("dashboard")))


@app.route("/breeding/<int:bid>/dry", methods=["POST"])
@login_required(*FARM)
def breeding_dry(bid):
    """Drying off started (month 6), or the animal is completely dry (month 7)."""
    step = request.form.get("step")
    kind, col = {"start": (breeding.DRY_START, "dry_off_started_on"),
                 "dry": (breeding.DRY_FULL, "dried_off_on")}.get(step) or abort(400)
    with get_db().transaction():
        b, due = _breeding_to_answer(bid)
        if kind not in due:
            _answered(b)
        else:
            ex(f"UPDATE breedings SET {col}=%s WHERE id=%s", (farm_today(), bid))
            flash(tr("{tag}: drying off started.", tag=b["tag_no"]) if step == "start"
                  else tr("{tag}: completely dry. Milking stopped until calving.", tag=b["tag_no"]), "ok")
    return redirect(_safe_back(url_for("dashboard")))


# ---------------------------------------------------------------- shop

PRODUCT_CATEGORIES = ["Milk", "Ghee", "Curd & Buttermilk", "Paneer", "Butter", "Sweets", "Gomutra & Ayurvedic",
                      "Organic manure", "Other"]
# the general product form's list: milk is added and changed only in Milk > Settings (farm_milk_kind)
OTHER_CATEGORIES = [c for c in PRODUCT_CATEGORIES if c != "Milk"]


@app.route("/shop")
@login_required()
def shop():
    cat = request.args.get("category", "")
    sql = "SELECT * FROM products WHERE active=1" + (" AND category=%s" if cat else "") + " ORDER BY category, name"
    products = with_milk_price(q(sql, (cat,) if cat else ()))
    cats = [r["category"] for r in q("SELECT DISTINCT category FROM products WHERE active=1 ORDER BY category")]
    milk_next, d = [], msub.request_date(farm_now())  # a customer with milk: "Tomorrow: 1 L", linking to that day
    if current_user()["role"] == "customer":
        milk_next = _plan_rows(_subs("s.customer_id=%s AND s.start_date<=%s AND (s.end_date IS NULL OR s.end_date>=%s)",
                                     (current_user()["id"], d, d), order="s.start_date, p.name"), d)
    # from the website's milk card (also after logging in or signing up): that milk, with the litres chosen
    chosen, qty = request.args.get("product_id", type=int), msub.parse_qty(request.args.get("qty", ""), allow_zero=False)
    return render_template("shop.html", products=products, cats=cats, cat=cat, milk_next=milk_next,
                           milk_date=d, chosen=chosen, chosen_qty=num(qty) if qty else "1")


def _cart_cut_to_stock(short):
    """Place order met too little stock: no order, no stock taken. Each product short is cut to what is in stock (or
    taken out of the cart when none is left), and the customer is told what changed and to press Place order again."""
    cart = session.get("cart", {})
    flash(tr("Not enough stock for: {products}", products=", ".join(data_text(p["name"]) for p in short)), "error")
    for p in short:
        left = int(p["stock"]) if p["stock"] > 0 else 0
        if left:
            cart[str(p["id"])] = left
            flash(tr("{product}: only {n} in stock, so your cart now has {n}.", product=data_text(p["name"]), n=left),
                  f"error:qty_{p['id']}")
        else:
            cart.pop(str(p["id"]), None)
            flash(tr("{product} is out of stock and was taken out of your cart.", product=data_text(p["name"])), "error")
    session["cart"] = cart
    flash(tr("Nothing was ordered yet. Check your cart and press Place order again."), "error")


ORDER_LOCK = 20261229  # pg_advisory_xact_lock(ORDER_LOCK, customer id): one Place order at a time per customer


def _milk_cart():
    """{product id (text): litres (Decimal)}: the one-time milk in the cart. It is kept in session["milk_cart"], apart
    from session["cart"], whose whole numbers the version before this one adds up. Milk put in session["cart"] by that
    version moves here as it is, and the customer chooses its day in the cart."""
    cart, milk = session.get("cart", {}), dict(session.get("milk_cart", {}))
    if cart:
        old = [str(r["id"]) for r in q("SELECT id FROM products WHERE id = ANY(%s) AND category='Milk'",
                                       ([int(k) for k in cart],))]
        if old:
            cart = dict(cart)
            for pid in old:
                milk[pid] = str(Decimal(str(milk.get(pid, 0))) + Decimal(str(cart.pop(pid))))
            session["cart"], session["milk_cart"] = cart, milk
    return {k: Decimal(str(v)) for k, v in milk.items()}


def _save_milk_cart(milk):
    session["milk_cart"] = {k: str(v) for k, v in milk.items()}


def _milk_when():
    """(day, slot) chosen in the cart for all of its milk; None for what is not chosen (or not valid)."""
    w = session.get("milk_when") or {}
    return parse_date(w.get("date")), (w.get("slot") if w.get("slot") in msub.SLOTS else None)


def _milk_days():
    """(first, last) day one-time milk can be ordered for now: tomorrow until the cutoff of Milk > Settings, then the
    day after; never today, and at most msub.AHEAD_DAYS ahead."""
    now = farm_now()
    return msub.earliest_start(now, milk_cutoff()), now.date() + timedelta(days=msub.AHEAD_DAYS)


def _milk_day_problem(d):
    """Why one-time milk cannot be ordered for day d (in the visitor's language), or None."""
    first, last = _milk_days()
    if d is None:
        return tr("Choose the day for your milk.")
    if d < first:
        if d == farm_today() + timedelta(days=1):
            return tr("Milk for tomorrow can be ordered until {time}. Choose a later day.", time=cutoff_text())
        return tr("Choose a day from {date}.", date=fdate(first))
    if d > last:
        return tr("Milk can be ordered at most {n} days ahead.", n=msub.AHEAD_DAYS)
    return None


def _cart_lines(day=None):
    """(lines, total) of the cart. A line: {"p", "qty", "price", "sub", "milk", "blocked"}.
    Other products: at their price, as before (a hidden one drops out). Milk: litres at its price on `day` (the milk
    day chosen, else the first possible one). A hidden milk, or one with no price that day, stays in the cart with
    "blocked" saying why, counts for nothing and cannot be ordered."""
    milk = _milk_cart()  # first: it takes any milk out of an old cart
    lines, total = [], Decimal(0)
    for pid, qty in session.get("cart", {}).items():
        p = q("SELECT * FROM products WHERE id=%s AND active=1", (int(pid),), one=True)
        if p and p["category"] != "Milk":
            lines.append({"p": p, "qty": qty, "price": p["price"], "sub": p["price"] * qty, "milk": False,
                          "blocked": None})
            total += p["price"] * qty
    if milk:
        day = day or _milk_days()[0]
        rows = {str(r["id"]): r for r in q("SELECT * FROM products WHERE id = ANY(%s) AND category='Milk'",
                                           ([int(k) for k in milk],))}
        history = _price_history([r["id"] for r in rows.values()])
        for pid, qty in milk.items():
            p = rows.get(pid)
            if p is None:  # deleted
                continue
            price = msub.price_on(history[p["id"]], day)
            blocked = tr("Not for sale") if not p["active"] else tr("Price not set yet") if price is None else None
            sub = Decimal(0) if blocked else msub.amount(qty, price)
            lines.append({"p": p, "qty": qty, "price": None if blocked else price, "sub": sub, "milk": True,
                          "blocked": blocked, "history": [(d.isoformat(), str(v)) for d, v in history[p["id"]]]})
            total += sub
    return lines, total


@app.route("/cart/add/<int:pid>", methods=["POST"])
@login_required()
def cart_add(pid):
    p = with_milk_price([q("SELECT * FROM products WHERE id=%s AND active=1", (pid,), one=True) or abort(404)])[0]
    if p["category"] == "Milk":
        return _milk_add(p)
    raw = (request.form.get("qty") or "").strip()
    qty = int(raw) if raw.isdigit() else 0  # empty or not a whole number: nothing is added, the message says why
    cart = session.get("cart", {})
    total = cart.get(str(pid), 0) + qty
    if qty < 1:
        flash(tr("Choose a quantity of 1 or more."), "error:qty")
    elif total > p["stock"]:  # the whole cart, not only this click, must fit the stock
        flash(_stock_msg(p, cart.get(str(pid), 0)), "error:qty")
    else:
        cart[str(pid)] = total
        session["cart"] = cart
        flash(tr("Added {product} to your cart.", product=data_text(p["name"])), "ok")
    return redirect(safe_local_url(request.referrer, url_for("shop")))


def _milk_add(p):
    """Order once: litres of one milk into the cart, in half litres, at most msub.MAX_LITRES of it in all. No stock:
    milk never runs out in the shop. The day and Morning/Evening are chosen in the cart."""
    qty, milk = msub.parse_qty(request.form.get("qty", ""), allow_zero=False), _milk_cart()
    had = milk.get(str(p["id"]), Decimal(0))
    if p["price"] is None:
        flash(tr("Price not set yet for {milk}. Please choose another milk or ask the farm.", milk=data_text(p["name"])),
              "error")
    elif qty is None:
        flash(tr("Choose 0.5 to 50 litres, in steps of half a litre."), "error:qty")
    elif had + qty > msub.MAX_LITRES:
        flash(tr("At most {n} L of each milk per order: your cart already has {c} L.", n=num(msub.MAX_LITRES),
                 c=num(had)), "error:qty")
    else:
        milk[str(p["id"])] = had + qty
        _save_milk_cart(milk)
        flash(tr("Added {qty} L of {product} to your cart.", qty=num(qty), product=data_text(p["name"])), "ok")
    return redirect(safe_local_url(request.referrer, url_for("shop")))


def _stock_msg(p, in_cart):
    """Only n in stock (and how many are already in the cart)."""
    n = num(p["stock"])
    return (tr("Only {n} of {product} in stock; {c} already in your cart.", n=n, product=data_text(p["name"]),
               c=in_cart) if in_cart else tr("Only {n} of {product} in stock.", n=n, product=data_text(p["name"])))


@app.route("/cart/remove/<int:pid>", methods=["POST"])
@login_required()
def cart_remove(pid):
    cart, milk = session.get("cart", {}), _milk_cart()
    if cart.pop(str(pid), None) is not None or milk.pop(str(pid), None) is not None:
        session["cart"] = cart
        _save_milk_cart(milk)
        p = q("SELECT name FROM products WHERE id=%s", (pid,), one=True)
        flash(tr("Removed {product} from your cart.", product=data_text(p["name"]) if p else tr("the item")), "ok")
    return redirect(url_for("cart"))


def _valid_phone(phone):
    """At least 10 digits; spaces, +, -, ( and ) allowed (e.g. +91 98220 00000)."""
    return bool(re.fullmatch(r"[0-9 +()-]+", phone)) and 10 <= len(re.sub(r"\D", "", phone)) <= 13


def _last_order_id(uid):
    return q("SELECT COALESCE(max(id), 0) AS id FROM orders WHERE user_id=%s", (uid,), one=True)["id"]


def _cart_page(lines, total, day, slot, **extra):
    """The cart. With milk: one day and Morning/Evening for all of it (the day from the first possible one), its
    price on that day, and while home delivery is off the box "I will collect it from the farm". The page sends back
    the prices it shows and the customer's newest order number: Place order checks both."""
    first, last = _milk_days()
    has_milk = any(l["milk"] for l in lines)
    uid = current_user()["id"]
    return render_template("cart.html", lines=lines, total=total, has_milk=has_milk, milk_day=day or first,
                           milk_slot=slot, milk_first=first, milk_last=last, pickup_needed=has_milk and not home_delivery(),
                           subscriber=is_milk_subscriber(uid), last_order=_last_order_id(uid), **extra)


def _cart_update(f):
    """Update quantities (and the first part of Place order): saves the quantities, the litres, the milk day and
    Morning/Evening. True when something typed was refused (the cart then opens again with the message)."""
    milk = _milk_cart()  # first: it takes any milk out of an old cart
    new, too_many = {}, []
    old = session.get("cart", {})
    for pid in old:
        qty = f.get(f"qty_{pid}", 0, type=int) or 0
        p = q("SELECT id, name, stock FROM products WHERE id=%s", (int(pid),), one=True)
        if qty > 0 and p and qty > p["stock"]:
            too_many.append(p)
            qty = old[pid] if old[pid] <= p["stock"] else int(p["stock"])  # keep what fits, never more
        if qty > 0:
            new[pid] = qty
    session["cart"] = new
    if too_many and f.get("action") == "checkout":  # the same answer as the locked check of Place order
        _cart_cut_to_stock(too_many)
        return True
    for m in too_many:
        flash(_stock_msg(m, 0), f"error:qty_{m['id']}")
    refused = bool(too_many)
    for pid in list(milk):
        raw = f.get(f"litres_{pid}")
        if raw is None:
            continue
        qty = msub.parse_qty(raw)
        if qty is None:
            flash(tr("Choose 0.5 to 50 litres, in steps of half a litre."), f"error:litres_{pid}")
            refused = True
        elif qty == 0:
            milk.pop(pid)
        else:
            milk[pid] = qty
    _save_milk_cart(milk)
    if "milk_date" in f or "milk_slot" in f:
        session["milk_when"] = {"date": f.get("milk_date", ""), "slot": f.get("milk_slot", "")}
    return refused


@app.route("/cart", methods=["GET", "POST"])
@login_required()
def cart():
    if request.method == "POST":
        if _cart_update(request.form) or request.form.get("action") != "checkout":
            return redirect(url_for("cart"))
        return _place_order(request.form)
    day, slot = _milk_when()
    return _cart_page(*_cart_lines(day), day, slot)


def _place_order(f):
    """Place order. Nothing is ordered (and no stock taken) when a field is wrong, a milk cannot be ordered, a price
    is not the one the page showed (the new one is shown: press Place order again), there is too little stock, or an
    order was placed since the page was shown (a double click: the order already placed is shown). The order waits
    for the farm (Pending). Milk: on the day and Morning/Evening chosen, at its price that day, paid on delivery; while
    home delivery is off the customer confirms collecting the whole order from the farm."""
    uid = current_user()["id"]
    day, slot = _milk_when()
    lines, total = _cart_lines(day)
    if not lines:
        flash(tr("Your cart is empty."), "error")
        return redirect(url_for("shop"))
    has_milk = any(l["milk"] for l in lines)
    phone, address = f.get("phone", "").strip(), f.get("address", "").strip()
    on_bill = 1 if not has_milk and is_milk_subscriber(uid) and f.get("bill_with_milk") else 0
    pickup = has_milk and not home_delivery()
    errors = {}
    if not _valid_phone(phone):
        errors["phone"] = tr("Please enter a phone number of 10 to 13 digits.")
    if not address:
        errors["address"] = tr("Please enter the delivery address.")
    if has_milk:
        if problem := _milk_day_problem(day):
            errors["milk_date"] = problem
        if slot is None:
            errors["milk_slot"] = tr("Choose Morning or Evening.")
        if pickup and not f.get("pickup"):
            errors["pickup"] = tr("There is no home delivery for now: tick that you will collect the order from the farm.")
    blocked = [l for l in lines if l["blocked"]]
    for l in blocked:
        flash(tr("{product} cannot be ordered now ({why}). Remove it from your cart to order the rest.",
                 product=data_text(l["p"]["name"]), why=l["blocked"]), "error")
    if errors or blocked:
        if errors:
            flash(tr("Please correct the fields marked below."), "error")
        return _cart_page(lines, total, day, slot, form=f, errors=errors)
    shown_last = f.get("last_order", type=int)
    oid = dup = None
    changed, short = [], []
    with get_db().transaction():
        get_db().execute("SELECT pg_advisory_xact_lock(%s, %s)", (ORDER_LOCK, uid))  # a second click waits here
        last = _last_order_id(uid)
        if shown_last is not None and last > shown_last:
            dup = last
        else:
            # lock the products, then check prices and stock, so two customers can't both buy the last one
            ids = [l["p"]["id"] for l in lines]
            now = {r["id"]: r for r in q("SELECT id, stock, price, active FROM products WHERE id = ANY(%s) FOR UPDATE",
                                         (ids,))}
            history = _price_history([l["p"]["id"] for l in lines if l["milk"]])
            for l in lines:
                p = now[l["p"]["id"]]
                price = (msub.price_on(history[p["id"]], day) if p["active"] else None) if l["milk"] else p["price"]
                if price is None or msub.parse_money(f.get(f"price_{p['id']}", "")) != price:
                    changed.append((l, price))
                if not l["milk"] and l["qty"] > p["stock"]:
                    short.append({**l["p"], "stock": p["stock"]})
            if not changed and not short:
                oid = ex("INSERT INTO orders (user_id, status, total, phone, address, notes, bill_with_milk, milk_slot,"
                         " expected_delivery, farm_pickup) VALUES (%s,'Pending',%s,%s,%s,%s,%s,%s,%s,%s)",
                         (uid, total, phone, address, f.get("notes"), on_bill, slot if has_milk else None,
                          day if has_milk else None, 1 if pickup else 0))
                for l in lines:
                    ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,%s,%s,%s)",
                       (oid, l["p"]["id"], l["p"]["name"], l["price"], l["qty"]))
                    if not l["milk"]:  # milk has no stock
                        ex("UPDATE products SET stock=stock-%s WHERE id=%s", (l["qty"], l["p"]["id"]))
    if dup:
        placed = {(i["product_id"], Decimal(str(i["qty"]))) for i in q("SELECT * FROM order_items WHERE order_id=%s",
                                                                         (dup,))}
        if placed == {(l["p"]["id"], Decimal(str(l["qty"]))) for l in lines}:  # the same cart: a second click
            _empty_cart()
            flash(tr("Order #{id} is already placed.", id=dup), "ok")
            return redirect(url_for("order_detail", oid=dup))
        flash(tr("An order was placed since this page was opened. Check your cart and press Place order again."), "error")
        return redirect(url_for("cart"))
    if changed or short:  # nothing was ordered and no stock was taken
        for l, price in changed:
            name = data_text(l["p"]["name"])
            flash(tr("{product} cannot be ordered now.", product=name) if price is None
                  else tr("The price of {product} is now {price}.", product=name, price=money(price)), "error")
        if short:  # the cart is cut to what is left, to check again
            _cart_cut_to_stock(short)
        else:
            flash(tr("Nothing was ordered yet. Check your cart and press Place order again."), "error")
        return redirect(url_for("cart"))
    _empty_cart()
    flash(tr("Order #{id} placed. We will confirm it soon.", id=oid), "ok")
    if has_milk:
        flash(tr("Milk on {date}, {slot}. The order waits for the farm's approval.", date=fdate(day, "%a %d %b %Y"),
                 slot=tr(slot)), "ok")
    if pickup:
        flash(tr("You will collect the order from the farm."), "ok")
    if on_bill:
        flash(tr("It comes with your milk and is added to your monthly milk bill."), "ok")
    return redirect(url_for("order_detail", oid=oid))


def _empty_cart():
    session["cart"] = {}
    session.pop("milk_cart", None)
    session.pop("milk_when", None)


@app.route("/orders")
@login_required()
def my_orders():
    rows, pager = paged("SELECT * FROM orders WHERE user_id=%s", (current_user()["id"],), order="id DESC")
    return render_template("orders.html", rows=rows, pager=pager, manage=False, status="", s="")


@app.route("/orders/<int:oid>")
@login_required()
def order_detail(oid):
    o = q("SELECT o.*, u.full_name, u.username FROM orders o JOIN users u ON u.id=o.user_id WHERE o.id=%s",
          (oid,), one=True) or abort(404)
    if current_user()["role"] == "customer" and o["user_id"] != current_user()["id"]:
        abort(403)
    items = q("SELECT * FROM order_items WHERE order_id=%s ORDER BY id", (oid,))
    return render_template("order_detail.html", o=o, items=items, statuses=ORDER_STATUSES)


ORDER_STATUSES = ["Pending", "Confirmed", "Delivered", "Cancelled"]
# what the pages call them (the saved values stay); a Cancelled order with the rejected mark is "Rejected"
ORDER_WORDS = {"Pending": "Waiting for approval", "Confirmed": "Approved", "Delivered": "Delivered",
               "Cancelled": "Cancelled"}
ORDER_REASON_MAX = PICKUP_MESSAGE_MAX = 200


def order_word(o):
    """An order's status as shown: Waiting for approval, Approved, Delivered, Cancelled or Rejected (English)."""
    return "Rejected" if o["status"] == "Cancelled" and o.get("rejected") else ORDER_WORDS[o["status"]]


app.jinja_env.globals.update(order_word=order_word, ORDER_WORDS=ORDER_WORDS)


def _order_lines(ids):
    """{order id: [its items, with "milk": true for milk]}."""
    out = {i: [] for i in ids}
    if ids:
        for i in q("SELECT i.*, (p.category='Milk') AS milk FROM order_items i LEFT JOIN products p ON p.id=i.product_id"
                   " WHERE i.order_id = ANY(%s) ORDER BY i.id", (list(ids),)):
            out[i["order_id"]].append(i)
    return out


@app.route("/admin/orders")
@login_required(*FARM)
def manage_orders():
    """Customer orders. First the orders waiting for approval, oldest first, each with what was ordered, its day
    and Morning/Evening, phone, and home delivery or farm pickup: the admin approves (a day; Morning/Evening for
    milk; a collection time for pickup) or rejects with a reason. Then every order, as a list to filter."""
    status, s = request.args.get("status", ""), request.args.get("q", "").strip().lstrip("#")
    city, pin = _place_filters()
    sql, args = "SELECT o.*, u.full_name, u.city, u.pincode FROM orders o JOIN users u ON u.id=o.user_id WHERE TRUE", []
    if status:
        sql += " AND o.status=%s"
        args.append(status)
    if city:  # the customer's city and pincode, for planning deliveries by area
        sql += " AND lower(u.city)=lower(%s)"
        args.append(city)
    if pin:
        sql += " AND u.pincode LIKE %s"
        args.append(pin + "%")
    if s:  # an order number or part of the customer's name
        sql += " AND (o.id::text=%s OR u.full_name ILIKE %s OR u.username ILIKE %s)"
        args += [s, f"%{s}%", f"%{s}%"]
    rows, pager = paged(sql, args, order="id DESC")
    cities = q("SELECT min(u.city) AS city, COUNT(*) AS n FROM orders o JOIN users u ON u.id=o.user_id"
               " WHERE u.city IS NOT NULL GROUP BY lower(u.city) ORDER BY lower(min(u.city))")
    # the same search and area; none while another status is chosen
    waiting = [] if status not in ("", "Pending") else q(
        sql.replace("WHERE TRUE", "WHERE o.status='Pending'", 1) + " ORDER BY o.id", args)
    lines = _order_lines([o["id"] for o in waiting])
    # a filter that hides some: the page still says how many wait in all, with a link to all of them
    all_waiting = q("SELECT COUNT(*) AS n FROM orders WHERE status='Pending'", one=True)["n"]
    return render_template("orders.html", rows=rows, pager=pager, manage=True, status=status, s=s, city=city,
                           pin=pin, cities=cities, statuses=ORDER_STATUSES, all_waiting=all_waiting,
                           waiting=[{**o, "lines": lines[o["id"]]} for o in waiting])


def _parse_clock(text):
    """A time typed in a form (6:00, 06:00 or 18:30:00) as a time of day; None if it isn't one."""
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime((text or "").strip(), fmt).time()
        except ValueError:
            pass
    return None


def _approval(o, f):
    """(values to save, None) for Approved, or (None, (field, problem)). The day (required unless "Delivery
    unavailable", which an order with milk never is; when answering, not in the past; a day saved before may have
    passed); Morning/Evening for milk; for farm pickup the collection time, from and to, and a short message. A form
    without a field keeps what is saved (the list's row has no collection time)."""
    answering, today = o["status"] == "Pending", farm_today()
    unavailable = bool(f.get("delivery_unavailable")) and not o["milk_slot"]
    expected = None if unavailable else parse_date(f.get("expected_delivery"))
    if not unavailable:  # approving promises a date, which the customer then sees
        if expected is None:
            return None, ("expected_delivery", tr("Please enter the expected delivery date to confirm this order."))
        if expected < today and (answering or expected != o["expected_delivery"]):
            return None, ("expected_delivery", tr("The expected delivery date cannot be in the past."))
    slot = o["milk_slot"]
    if slot and "milk_slot" in f:
        slot = f.get("milk_slot")
        if slot not in msub.SLOTS:
            return None, ("milk_slot", tr("Choose Morning or Evening."))
    start, end, message = o["collect_from"], o["collect_to"], o["pickup_message"]
    if o["farm_pickup"] and (answering or "collect_from" in f):
        start, end = _parse_clock(f.get("collect_from")), _parse_clock(f.get("collect_to"))
        message = " ".join((f.get("pickup_message") or "").split()) or None
        if start is None:
            return None, ("collect_from", tr("Enter the collection time: from when."))
        if end is None:
            return None, ("collect_to", tr("Enter the collection time: until when."))
        if end <= start:
            return None, ("collect_to", tr("The collection time must end after it starts."))
        if message and len(message) > PICKUP_MESSAGE_MAX:
            return None, ("pickup_message", tr("Keep the message to {n} characters or fewer.", n=PICKUP_MESSAGE_MAX))
    return {"expected_delivery": expected, "delivery_unavailable": 1 if unavailable else 0, "milk_slot": slot,
            "collect_from": start, "collect_to": end, "pickup_message": message}, None


@app.route("/admin/orders/<int:oid>/status", methods=["POST"])
@login_required(*FARM)
def order_status(oid):
    """The admin's answer to an order and any later status. Waiting for approval: Approve (Approved, with its day,
    Morning/Evening for milk and the collection time for pickup; prices and total never change) or Reject with a
    reason (Cancelled with the rejected mark). Staff only mark an approved order Delivered (refused here too, not only
    hidden). One answer only: the row is locked, and a form sent from the waiting list (answer=1) finds the order
    answered already and says so. Stock of products that are not milk returns once on cancel, and is taken again on
    un-cancel (which drops the rejected mark)."""
    f = request.form
    new = f.get("status")
    if new not in ORDER_STATUSES:
        abort(400)
    back = safe_local_url(request.referrer, url_for("manage_orders"))
    with get_db().transaction():
        # the row lock: a second click, or a second admin, waits here and then sees the first answer
        o = q("SELECT * FROM orders WHERE id=%s FOR UPDATE", (oid,), one=True) or abort(404)
        if current_user()["role"] != "admin" and not (o["status"] == "Confirmed" and new == "Delivered"):
            abort(403)
        if f.get("answer") and o["status"] != "Pending":
            flash(tr("Order #{id} was already answered: {status}. Nothing was changed.", id=oid,
                     status=tr(order_word(o))), "error")
            return redirect(back)
        if o["status"] == "Pending" and new == "Delivered":
            flash(tr("Approve order #{id} before it is delivered.", id=oid), "error")
            return redirect(back)
        rejecting = o["status"] == "Pending" and new == "Cancelled"
        vals, problem = _approval(o, f) if new == "Confirmed" else ({}, None)
        reason = " ".join((f.get("reason") or "").split())
        if rejecting and not reason:
            problem = ("reason", tr("Write the reason for rejecting the order."))
        elif rejecting and len(reason) > ORDER_REASON_MAX:
            problem = ("reason", tr("Keep the reason to {n} characters or fewer.", n=ORDER_REASON_MAX))
        if problem:
            flash(problem[1], f"error:{problem[0]}")
            return redirect(back)
        # return stock when an order is cancelled, take it again if un-cancelled (never for milk: it has no stock)
        if new == "Cancelled" and o["status"] != "Cancelled":
            ex("UPDATE products SET stock=stock+(SELECT qty FROM order_items i WHERE i.order_id=%s AND"
               " i.product_id=products.id) WHERE id IN (SELECT product_id FROM order_items WHERE order_id=%s)"
               " AND category<>'Milk'", (oid, oid))
        elif o["status"] == "Cancelled" and new != "Cancelled":
            # un-cancelled: its products are taken from stock again (once: the order row is locked), and only if
            # there is enough of each; milk has no stock
            q("SELECT p.id FROM products p JOIN order_items i ON i.product_id=p.id WHERE i.order_id=%s"
              " AND p.category<>'Milk' ORDER BY p.id FOR UPDATE OF p", (oid,))  # lock first, then compare
            short = q("SELECT p.name FROM products p JOIN order_items i ON i.product_id=p.id WHERE i.order_id=%s"
                      " AND p.category<>'Milk' AND i.qty > p.stock ORDER BY p.name", (oid,))
            if short:
                flash(tr("Not enough stock to restore order #{id}: {products}. Nothing was changed.", id=oid,
                         products=", ".join(data_text(p["name"]) for p in short)), "error")
                return redirect(back)
            ex("UPDATE products SET stock=stock-(SELECT qty FROM order_items i WHERE i.order_id=%s AND"
               " i.product_id=products.id) WHERE id IN (SELECT product_id FROM order_items WHERE order_id=%s)"
               " AND category<>'Milk'", (oid, oid))
        me = current_user()["id"]
        if new == "Confirmed":
            ex("UPDATE orders SET status='Confirmed', expected_delivery=%s, delivery_unavailable=%s, milk_slot=%s,"
               " collect_from=%s, collect_to=%s, pickup_message=%s, rejected=0,"
               " owner_remark=CASE WHEN status='Cancelled' THEN NULL ELSE owner_remark END,"
               " decided_by=CASE WHEN status='Pending' THEN %s ELSE decided_by END,"
               " decided_at=CASE WHEN status='Pending' THEN now() ELSE decided_at END WHERE id=%s",
               (vals["expected_delivery"], vals["delivery_unavailable"], vals["milk_slot"], vals["collect_from"],
                vals["collect_to"], vals["pickup_message"], me, oid))
        elif rejecting:
            ex("UPDATE orders SET status='Cancelled', rejected=1, owner_remark=%s, decided_by=%s, decided_at=now()"
               " WHERE id=%s", (reason, me, oid))
        else:  # what was promised stays on record; leaving Cancelled drops the rejected mark
            ex("UPDATE orders SET status=%s, rejected=CASE WHEN %s='Cancelled' THEN rejected ELSE 0 END,"
               " owner_remark=CASE WHEN %s='Cancelled' OR status<>'Cancelled' THEN owner_remark END WHERE id=%s",
               (new, new, new, oid))
    if rejecting:
        flash(tr("Order #{id} rejected: {reason}", id=oid, reason=reason), "ok")
    elif new == "Confirmed" and vals["delivery_unavailable"]:
        flash(tr("Order #{id} approved: delivery unavailable.", id=oid), "ok")
    elif new == "Confirmed" and vals["milk_slot"]:
        flash(tr("Order #{id} approved: milk on {date}, {slot}.", id=oid, date=fdate(vals["expected_delivery"]),
                 slot=tr(vals["milk_slot"])), "ok")
    elif new == "Confirmed":
        flash(tr("Order #{id} approved: expected delivery {date}.", id=oid, date=fdate(vals["expected_delivery"])), "ok")
    else:
        flash(tr("Order #{id} marked {status}.", id=oid, status=tr(ORDER_WORDS[new])), "ok")
    if new == "Confirmed" and vals["collect_from"]:
        flash(tr("Collection from the farm: {start} to {end}.", start=clock(vals["collect_from"]),
                 end=clock(vals["collect_to"])), "ok")
    return redirect(back)


@app.route("/admin/home-delivery", methods=["POST"])
@login_required("admin")
def set_home_delivery():
    """The owner's switch: customers see whether the farm is taking home deliveries."""
    on = request.form.get("value") == "on"
    get_db().execute("INSERT INTO settings (key, value) VALUES ('home_delivery', %s)"
                     " ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", ("on" if on else "off",))
    flash(tr("Customers now see that you are accepting home delivery.") if on
          else tr("Customers now see that there is no home delivery for now."), "ok")
    return redirect(url_for("manage_orders"))


@app.route("/admin/products")
@login_required(*FARM)
def products():
    s = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM products WHERE TRUE", []
    if s:
        sql += " AND (name ILIKE %s OR category ILIKE %s)"
        args += [f"%{s}%"] * 2
    rows, pager = paged(sql, args, order="active DESC, category, name")
    # milk: its one price (milk_prices), no stock, and Edit opens the milk form and comes back to this page
    back = request.full_path.rstrip("?")
    return render_template("products.html", rows=with_milk_price(rows), pager=pager, s=s, back=back)


@app.route("/admin/products/new", methods=["GET", "POST"])
@app.route("/admin/products/<int:pid>/edit", methods=["GET", "POST"])
@login_required(*FARM)
def product_form(pid=None):
    """Every product but milk: milk has no stock and its price is in milk_prices, so it has its own form in
    Milk > Settings (the admin's only). An old link to a milk here goes there, coming back to where it was opened.
    Only the admin adds a product or changes a price; staff change the rest (stock, name...), refused here too."""
    admin = current_user()["role"] == "admin"
    if pid is None and not admin:
        abort(403)
    p = q("SELECT * FROM products WHERE id=%s", (pid,), one=True) if pid else None
    if pid and not p:
        abort(404)
    if p and p["category"] == "Milk":
        if current_user()["role"] != "admin":
            abort(403)
        return redirect(url_for("farm_milk_kind", pid=pid, back=_safe_back(url_for("products"))))
    errors, form, status = {}, {**p, "stock_seen": p["stock"]} if p else {"stock": 0, "active": 1}, 200
    if request.method == "POST":
        f = request.form
        form = {**f.to_dict(), "active": 1 if f.get("active") else 0}
        labels = {"price": "Price", "stock": "Stock"}
        vals, problems = _read_fields(f, {"name": "text", "category": "text", "price": "number", "stock": "number",
                                          "unit": "text", "description": "text"}, labels)
        bad = {x[0] for x in problems}
        problems += [x for x in checks.product_problems(vals, OTHER_CATEGORIES) if x[0] not in bad]
        if not vals["unit"]:
            problems.append(("unit", bulk_io.msg("Unit: required.")))
        if not admin and "price" not in bad and vals["price"] != p["price"]:
            problems.append(("price", bulk_io.msg("Only the admin can change prices.")))
        errors = field_errors(problems)
        if not errors:
            typed = vals["stock"] if vals["stock"] is not None else Decimal(0)
            with get_db().transaction():
                if p:
                    # the stock is a count that orders and returns change all day: the stock the form was opened
                    # with (stock_seen) tells whether it changed meanwhile, so a sale is never saved over
                    now = q("SELECT stock FROM products WHERE id=%s FOR UPDATE", (pid,), one=True)["stock"]
                    seen, bad_seen = checks.parse_number(f.get("stock_seen"))
                    if seen is not None and not bad_seen and typed == seen:
                        typed = now  # the Stock box was not changed: keep what the database has now
                    elif typed != now and (seen is None or bad_seen or seen != now):
                        problems.append(("stock", bulk_io.msg(
                            "The stock changed to {n} since you opened this form (orders or returns). Check the stock"
                            " and save again.", n=num(now))))
                        form["stock_seen"] = now
                    if not problems:
                        ex("UPDATE products SET name=%s, category=%s, description=%s, price=%s, unit=%s, stock=%s,"
                           " active=%s WHERE id=%s", (vals["name"], vals["category"], vals["description"],
                                                      vals["price"], vals["unit"], typed, form["active"], pid))
                else:
                    ex("INSERT INTO products (name, category, description, price, unit, stock, active)"
                       " VALUES (%s,%s,%s,%s,%s,%s,%s)", (vals["name"], vals["category"], vals["description"],
                                                         vals["price"], vals["unit"], typed, form["active"]))
            if not problems:
                flash(tr("Product saved."), "ok")
                return redirect(url_for("products"))
            errors = field_errors(problems)
        status = form_problem_status(problems)
    return render_template("product_form.html", p=p, cats=OTHER_CATEGORIES, form=form, errors=errors), status


# ---------------------------------------------------------------- milk subscriptions
# Regular customers get milk on their delivery days and pay a monthly bill. The rules (delivery days, the 8:30 PM
# cutoff, what a request does) are in services/milk.py; here are the data and the pages.
#   customers: My milk (a month calendar: change, pause or report any day; Settings: plan, address, stop), My bill
#   farm staff: the delivery list and marking deliveries (never prices, bills, requests or complaints)
#   the admin: also prices, requests, complaints, subscriptions, monthly bills and payments
# Every planned delivery is billed unless staff mark it otherwise: settle_deliveries() writes the past days.

MILK_LOCK = 20261219  # pg_advisory_xact_lock key: one settling or marking of deliveries at a time

_SUB_SQL = ("SELECT s.*, u.full_name, u.username, u.phone, u.city, u.pincode, p.name AS milk"
            " FROM milk_subscriptions s JOIN users u ON u.id=s.customer_id JOIN products p ON p.id=s.product_id")
# the delivery round: morning first, then by area, then by name
_ROUND_ORDER = "s.slot='Evening', lower(u.city) NULLS LAST, u.pincode NULLS LAST, lower(u.full_name), p.name"

app.jinja_env.globals.update(MILK=msub)


def milk_products(active_only=True):
    """The kinds of milk a subscription can be for: products in the Milk category (Cow A2, Buffalo...)."""
    return q("SELECT id, name, unit, active, description FROM products WHERE category='Milk'"
             + (" AND active=1" if active_only else "") + " ORDER BY name")


def _price_history(product_ids):
    """{product id: [(effective_from, price per litre), oldest first]}: what msub.price_on reads."""
    out = {pid: [] for pid in product_ids}
    if out:
        for r in q("SELECT product_id, effective_from, price_per_litre FROM milk_prices WHERE product_id = ANY(%s)"
                   " ORDER BY effective_from", (list(out),)):
            out[r["product_id"]].append((r["effective_from"], r["price_per_litre"]))
    return out


def milk_price_today(product_ids):
    """{product id: the price per litre valid today, None if there is none yet}. Milk has this one price: the
    subscriptions and bills, the shop, the website, the cart and Products & stock all read milk_prices."""
    today = farm_today()
    return {pid: msub.price_on(h, today) for pid, h in _price_history(product_ids).items()}


def with_milk_price(rows):
    """Product rows as dicts, each milk with its price from milk_prices (None: price not set yet, so it cannot be
    ordered). products.price of a milk is only a copy of it (_copy_milk_price), never read for milk."""
    rows = [dict(r) for r in rows]
    prices = milk_price_today([r["id"] for r in rows if r["category"] == "Milk"])
    for r in rows:
        if r["id"] in prices:
            r["price"] = prices[r["id"]]
    return rows


def _copy_milk_price(pid):
    """Keeps products.price of a milk equal to today's price: the new code never reads it, but the version before
    it does (if the site must go back to it)."""
    now = milk_price_today([pid])[pid]
    if now is not None:
        ex("UPDATE products SET price=%s WHERE id=%s AND price<>%s", (now, pid, now))


def _save_milk_price(pid, price, start):
    """Saves a price per litre from a date (replacing one from the same date) and prices the deliveries from that
    date again; the days before keep theirs. Call inside a transaction holding MILK_LOCK."""
    get_db().execute("INSERT INTO milk_prices (product_id, price_per_litre, effective_from, created_by)"
                     " VALUES (%s,%s,%s,%s) ON CONFLICT (product_id, effective_from) DO UPDATE"
                     " SET price_per_litre=EXCLUDED.price_per_litre, created_by=EXCLUDED.created_by,"
                     " created_at=now()", (pid, price, start, current_user()["id"]))
    _price_deliveries("s.product_id=%s AND d2.date>=%s", (pid, start))
    _copy_milk_price(pid)


def _subs(where="TRUE", args=(), order="lower(u.full_name), p.name"):
    """Subscriptions the farm approved, with their customer's name, phone and area, and the milk's name. A customer's
    request still waiting, or rejected, is never one of them (see _asked): it is saved as stopped before it started,
    and this keeps it out everywhere, also from the customer's own changes (_sub_or_404)."""
    return q(f"{_SUB_SQL} WHERE s.approval='Approved' AND ({where}) ORDER BY {order}", args)


def _sub_details(ids):
    """({id: [terms, oldest first]}, {id: [pauses]}) for these subscriptions."""
    terms, pauses = {i: [] for i in ids}, {i: [] for i in ids}
    if ids:
        for t in q("SELECT * FROM milk_subscription_terms WHERE subscription_id = ANY(%s) ORDER BY effective_from", (ids,)):
            terms[t["subscription_id"]].append(t)
        for p in q("SELECT * FROM milk_pauses WHERE subscription_id = ANY(%s) ORDER BY from_date", (ids,)):
            pauses[p["subscription_id"]].append(p)
    return terms, pauses


def _plan_rows(subs, d):
    """What each of these subscriptions gets on day d (services/milk.py plan_day), with its request for that day and
    whether it starts or changes that day: [{"sub", "qty", "regular", "reason", "terms", "open", "request", ...}]."""
    ids = [s["id"] for s in subs]
    terms, pauses = _sub_details(ids)
    reqs = {r["subscription_id"]: r for r in q("SELECT * FROM milk_day_requests WHERE date=%s AND subscription_id"
                                               " = ANY(%s)", (d, ids))} if ids else {}
    return [_plan_row(s, terms[s["id"]], pauses[s["id"]], reqs.get(s["id"]), d) for s in subs]


def _plan_row(s, terms, pauses, req, d):
    """One subscription's row of the plan for day d (see _plan_rows)."""
    p = msub.plan_day(s, terms, pauses, req, d)
    t = p["terms"]
    return {**p, "sub": s, "request": req, "new": s["start_date"] == d,
            "changed": bool(t) and t["effective_from"] == d and d != s["start_date"],
            "all_terms": terms, "pauses": pauses}


def milk_plan(d, where="TRUE", args=()):
    """Every subscription running on day d with what it gets that day, in delivery-round order."""
    return _plan_rows(_subs(f"s.start_date<=%s AND (s.end_date IS NULL OR s.end_date>=%s) AND {where}",
                            (d, d, *args), order=_ROUND_ORDER), d)


def is_milk_subscriber(uid):
    """Whether the customer has a subscription that is running or about to start (for the cart's bill choice)."""
    return bool(q("SELECT 1 FROM milk_subscriptions WHERE customer_id=%s AND approval='Approved'"
                  " AND (end_date IS NULL OR end_date>=%s)", (uid, farm_today())))


def milk_waiting(today):
    """(requests waiting for the owner, complaints waiting for the owner): the counts in the admin's menu. Requests:
    day requests, new subscriptions and requests for more milk."""
    r = q("SELECT (SELECT COUNT(*) FROM milk_day_requests WHERE status='Pending' AND date>=%s)"
          " + (SELECT COUNT(*) FROM milk_subscriptions WHERE approval='Waiting')"
          " + (SELECT COUNT(*) FROM milk_plan_requests WHERE status='Waiting') AS requests,"
          " (SELECT COUNT(*) FROM milk_complaints WHERE status='Open') AS complaints", (today,), one=True)
    return r["requests"], r["complaints"]


def _price_deliveries(where, args):
    """Set rate and amount on the deliveries matching `where` (on d2, the delivery, and s, its subscription) from the
    price valid on each delivery's day. No price yet: both stay empty until one is added. Not delivered: 0."""
    get_db().execute(
        "UPDATE milk_deliveries d SET rate=x.rate, amount=CASE WHEN d.qty=0 THEN 0 ELSE round(d.qty * x.rate, 2) END"
        " FROM (SELECT d2.id, (SELECT mp.price_per_litre FROM milk_prices mp WHERE mp.product_id=s.product_id"
        "  AND mp.effective_from<=d2.date ORDER BY mp.effective_from DESC LIMIT 1) AS rate"
        f"  FROM milk_deliveries d2 JOIN milk_subscriptions s ON s.id=d2.subscription_id WHERE {where}) x"
        " WHERE d.id=x.id", args)


def _decline_pending(through):
    """Requests still pending for days up to `through` are declined: nobody answered them by delivery time."""
    get_db().execute("UPDATE milk_day_requests SET status='Declined', owner_remark=COALESCE(owner_remark, %s),"
                     " decided_at=now() WHERE status='Pending' AND date<=%s", (msub.NOT_ANSWERED, through))


_TO_SETTLE = ("SELECT id FROM milk_subscriptions WHERE approval='Approved' AND start_date<=%(last)s"
              " AND COALESCE(settled_through, start_date - 1) < LEAST(%(last)s, COALESCE(end_date, %(last)s))")


def settle_deliveries(today=None):
    """Billing by default. Every day before today on which a subscription had milk planned, and that nobody marked,
    gets a delivery at the planned quantity (source Auto). What staff marked or a complaint set is never touched.
    Each subscription remembers the last day settled, so a run only looks at new days; a pending request from
    those days is declined first. Returns how many deliveries were added."""
    today = today or farm_today()
    last = today - timedelta(days=1)
    todo = q(f"SELECT EXISTS ({_TO_SETTLE}) AS settle, EXISTS (SELECT 1 FROM milk_day_requests"
             " WHERE status='Pending' AND date<%(today)s) AS pending", {"last": last, "today": today}, one=True)
    if not (todo["settle"] or todo["pending"]):
        return 0  # the usual case, in one query: nothing new since the last run
    rows = []
    with get_db().transaction():
        get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
        _decline_pending(last)
        ids = [r["id"] for r in q(_TO_SETTLE, {"last": last})]  # again, now that we hold the lock
        if not ids:
            return 0
        subs = _subs("s.id = ANY(%s)", (ids,))
        terms, pauses = _sub_details(ids)
        reqs = {(r["subscription_id"], r["date"]): r for r in q(
            "SELECT * FROM milk_day_requests WHERE subscription_id = ANY(%s) AND date<=%s", (ids, last))}
        for s in subs:
            first = (s["settled_through"] or s["start_date"] - timedelta(days=1)) + timedelta(days=1)
            for d in msub.days(first, min(last, s["end_date"] or last)):
                p = msub.plan_day(s, terms[s["id"]], pauses[s["id"]], reqs.get((s["id"], d)), d)
                if p["qty"] > 0:
                    rows.append((s["id"], d, p["qty"]))
        if rows:
            with get_db().cursor() as cur:
                cur.executemany("INSERT INTO milk_deliveries (subscription_id, date, qty, status, source)"
                                " VALUES (%s, %s, %s, 'Delivered', 'Auto') ON CONFLICT (subscription_id, date) DO NOTHING",
                                rows)
            _price_deliveries("d2.source='Auto' AND d2.rate IS NULL AND d2.subscription_id = ANY(%s)", (ids,))
        get_db().execute("UPDATE milk_subscriptions SET settled_through=%s WHERE id = ANY(%s)", (last, ids))
    return len(rows)


def _bill_summary(first, last, uid=None):
    """Each customer with milk or billed orders or payments: opening balance (everything before `first`), this
    period's milk (and its litres), products and payments, and the balance due. Unpaid months carry forward.

    One pass over each table, grouped by customer (not once per customer): with many customers and years of
    deliveries this stays fast. With `uid` only that customer's rows are read."""
    one = bool(uid)
    rows = q(
        "WITH milk AS (SELECT s.customer_id AS uid,"
        "  SUM(COALESCE(d.amount, 0)) FILTER (WHERE d.date < %(first)s) AS before,"
        "  SUM(COALESCE(d.amount, 0)) FILTER (WHERE d.date BETWEEN %(first)s AND %(last)s) AS milk,"
        "  SUM(d.qty) FILTER (WHERE d.date BETWEEN %(first)s AND %(last)s) AS litres"
        "  FROM milk_deliveries d JOIN milk_subscriptions s ON s.id=d.subscription_id"
        + (" WHERE s.customer_id=%(uid)s" if one else "") + " GROUP BY s.customer_id),"
        " shop AS (SELECT o.user_id AS uid,"
        "  SUM(o.total) FILTER (WHERE COALESCE(o.expected_delivery, o.created_at::date) < %(first)s) AS before,"
        "  SUM(o.total) FILTER (WHERE COALESCE(o.expected_delivery, o.created_at::date)"
        "   BETWEEN %(first)s AND %(last)s) AS products"
        "  FROM orders o WHERE o.bill_with_milk=1 AND o.status='Delivered'"
        + (" AND o.user_id=%(uid)s" if one else "") + " GROUP BY o.user_id),"
        " pay AS (SELECT p.customer_id AS uid,"
        "  SUM(p.amount) FILTER (WHERE p.date < %(first)s) AS before,"
        "  SUM(p.amount) FILTER (WHERE p.date BETWEEN %(first)s AND %(last)s) AS paid"
        "  FROM milk_payments p" + (" WHERE p.customer_id=%(uid)s" if one else "") + " GROUP BY p.customer_id),"
        " people AS (SELECT uid FROM milk UNION SELECT uid FROM shop UNION SELECT uid FROM pay"
        "  UNION SELECT customer_id FROM milk_subscriptions WHERE approval='Approved'"
        + (" AND customer_id=%(uid)s" if one else "") + ")"
        " SELECT u.id, u.full_name, u.username, u.phone, u.city, u.pincode,"
        "  COALESCE(milk.before, 0) + COALESCE(shop.before, 0) - COALESCE(pay.before, 0) AS opening,"
        "  COALESCE(milk.milk, 0) AS milk, COALESCE(shop.products, 0) AS products, COALESCE(pay.paid, 0) AS paid,"
        "  COALESCE(milk.litres, 0) AS litres"
        " FROM people JOIN users u ON u.id=people.uid LEFT JOIN milk ON milk.uid=u.id"
        " LEFT JOIN shop ON shop.uid=u.id LEFT JOIN pay ON pay.uid=u.id"
        " ORDER BY lower(u.full_name)", {"first": first, "last": last, "uid": uid})
    return [{**r, **msub.bill_totals(r["opening"], r["milk"], r["products"], r["paid"])} for r in rows]


_BILL_DAYS_SQL = ("SELECT d.*, p.name AS milk, c.id AS complaint_id, c.status AS complaint,"
                  " c.owner_remark AS complaint_remark, c.reported_qty FROM milk_deliveries d"
                  " JOIN milk_subscriptions s ON s.id=d.subscription_id JOIN products p ON p.id=s.product_id"
                  " LEFT JOIN milk_complaints c ON c.subscription_id=d.subscription_id AND c.date=d.date"
                  " WHERE s.customer_id=%s AND d.date BETWEEN %s AND %s")


def _bill_days(uid, first, last, sid=None):
    """The milk on a customer's bill from first to last (one subscription's with `sid`): each recorded delivery
    with its rate, amount and any complaint. The bill and the My milk calendar both read these rows."""
    return q(_BILL_DAYS_SQL + (" AND s.id=%s" if sid else "") + " ORDER BY d.date, p.name",
             (uid, first, last, sid) if sid else (uid, first, last))


def customer_bill(uid, first, last):
    """One customer's bill for a month: every delivery day, the shop orders on the bill, payments and totals."""
    settle_deliveries()
    summary = (_bill_summary(first, last, uid) or [msub.bill_totals(0, 0, 0, 0)])[0]
    deliveries = _bill_days(uid, first, last)
    orders = q("SELECT o.*, COALESCE(o.expected_delivery, o.created_at::date) AS day FROM orders o"
               " WHERE o.user_id=%s AND o.bill_with_milk=1 AND o.status='Delivered'"
               " AND COALESCE(o.expected_delivery, o.created_at::date) BETWEEN %s AND %s ORDER BY day, o.id",
               (uid, first, last))
    items = {}
    for i in q("SELECT * FROM order_items WHERE order_id = ANY(%s) ORDER BY id", ([o["id"] for o in orders],)) \
            if orders else []:
        items.setdefault(i["order_id"], []).append(i)
    payments = q("SELECT * FROM milk_payments WHERE customer_id=%s AND date BETWEEN %s AND %s ORDER BY date, id",
                 (uid, first, last))
    return {"days": deliveries, "orders": [{**o, "lines": items.get(o["id"], [])} for o in orders],
            "payments": payments, "totals": summary, "litres": sum((d["qty"] for d in deliveries), Decimal(0)),
            "missing_price": any(d["amount"] is None for d in deliveries)}


def _sub_or_404(sid):
    """The subscription, if this user may change it: a customer their own, the admin any."""
    user = current_user()
    where, args = ("s.id=%s", (sid,)) if user["role"] == "admin" else ("s.id=%s AND s.customer_id=%s", (sid, user["id"]))
    return (_subs(where, args) or [None])[0] or abort(404)


def _earliest(now=None):
    """The first day a change can take effect: for a customer, tomorrow until 8:30 PM and the day after once the
    cutoff has passed; the owner can change from today (days before today are already billed)."""
    now = now or farm_now()
    return now.date() if current_user()["role"] == "admin" else msub.earliest_start(now, milk_cutoff())


def _milk_back(sub):
    default = url_for("farm_milk_customers", open=sub["id"]) if current_user()["role"] == "admin" else url_for("milk_my")
    return redirect(_safe_back(default))


def _terms_from(f):
    """(litres, frequency, weekdays, problem) from a subscription form. problem: (field, message) or None."""
    qty = msub.parse_qty(f.get("qty", ""), allow_zero=False)
    freq = f.get("frequency") if f.get("frequency") in msub.FREQUENCIES else None
    wd = sorted({int(x) for x in f.getlist("weekdays") if x.isdigit() and int(x) < 7})
    problem = None
    if qty is None:
        problem = "qty", tr("Litres must be in steps of half a litre, like 0.5, 1 or 1.5.")
    elif not freq:
        problem = "frequency", tr("Choose how often the milk comes.")
    elif freq == "weekdays" and not wd:
        problem = "weekdays", tr("Choose at least one weekday.")
    return qty, freq, (wd if freq == "weekdays" else None), problem


def _typed_sub(f):
    """What was typed on a new-subscription form, to show again after a problem (weekdays: a list of numbers)."""
    return {**f.to_dict(), "weekdays": [int(x) for x in f.getlist("weekdays") if x.isdigit()]}


def _lock_sub(sid):
    return q("SELECT * FROM milk_subscriptions WHERE id=%s FOR UPDATE", (sid,), one=True)


def create_subscription(customer_id, f, earliest, *, approval):
    """A new subscription from a form. Returns (subscription id, problem); problem: (field, message) or None.
    approval (no default, so the caller always says it): "Approved" when the admin adds it; "Waiting" when the
    customer asks. A waiting one is saved as Stopped, ending the day before today (always before its first day), so
    no version of the app delivers or bills it before the admin approves it (approve_subscription)."""
    if approval not in ("Waiting", "Approved"):
        raise ValueError(approval)
    products = {p["id"]: p for p in milk_products()}
    pid, start = f.get("product_id", type=int), parse_date(f.get("start_date"))
    slot = f.get("slot") if f.get("slot") in msub.SLOTS else None
    address = (f.get("address") or "").strip()
    qty, freq, wd, problem = _terms_from(f)
    if pid not in products:
        problem = "product_id", tr("Choose the milk.")
    elif problem:
        pass
    elif start is None or start < earliest:
        problem = "start_date", tr("The start date must be {date} or later.", date=fdate(earliest))
    elif not slot:
        problem = "slot", tr("Choose morning or evening delivery.")
    elif not address:
        problem = "address", tr("Please enter the delivery address.")
    if problem:
        return None, problem
    with get_db().transaction():
        q("SELECT id FROM users WHERE id=%s FOR UPDATE", (customer_id,))  # one new subscription at a time
        name = data_text(products[pid]["name"])
        if q("SELECT 1 FROM milk_subscriptions WHERE customer_id=%s AND product_id=%s AND approval='Waiting'",
             (customer_id, pid)):
            return None, ("product_id", tr("A request for {milk} is already waiting for the farm's answer.", milk=name))
        if q("SELECT 1 FROM milk_subscriptions WHERE customer_id=%s AND product_id=%s AND approval='Approved'"
             " AND (status<>'Stopped' OR end_date>=%s)", (customer_id, pid, start)):
            return None, ("product_id", tr("There is already a subscription for {milk}: change that one instead.",
                                           milk=name))
        waiting = approval == "Waiting"
        sid = ex("INSERT INTO milk_subscriptions (customer_id, product_id, slot, address, start_date, created_by,"
                 " approval, status, end_date) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                 (customer_id, pid, slot, address, start, current_user()["id"], approval,
                  "Stopped" if waiting else "Active", farm_today() - timedelta(days=1) if waiting else None))
        ex("INSERT INTO milk_subscription_terms (subscription_id, effective_from, qty, frequency, weekdays, anchor)"
           " VALUES (%s,%s,%s,%s,%s,%s)", (sid, start, qty, freq, wd, start))
    return sid, None


# ---- customers: My milk and My bill

def _reportable(uid, today):
    """The days a customer can report as not received: today and the 3 days before, on which a subscription of
    theirs had milk recorded or planned. [{"sub", "date", "qty"}], newest first."""
    first, last = msub.complaint_window(today)
    subs = _subs("s.customer_id=%s AND s.start_date<=%s AND (s.end_date IS NULL OR s.end_date>=%s)", (uid, last, first))
    if not subs:
        return []
    ids = [s["id"] for s in subs]
    recorded = {(r["subscription_id"], r["date"]): r for r in q(
        "SELECT * FROM milk_deliveries WHERE subscription_id = ANY(%s) AND date BETWEEN %s AND %s", (ids, first, last))}
    reqs = {(r["subscription_id"], r["date"]): r for r in q(
        "SELECT * FROM milk_day_requests WHERE subscription_id = ANY(%s) AND date BETWEEN %s AND %s", (ids, first, last))}
    terms, pauses = _sub_details(ids)
    out = []
    for d in reversed(msub.days(first, last)):
        for s in subs:
            rec = recorded.get((s["id"], d))
            qty = rec["qty"] if rec else msub.plan_day(s, terms[s["id"]], pauses[s["id"]], reqs.get((s["id"], d)), d)["qty"]
            if qty > 0:
                out.append({"sub": s, "date": d, "qty": qty})
    return out


def _jnum(v):
    """A Decimal for the calendar's JSON (litres in half steps and rupees are exact as floats); None stays None."""
    return None if v is None else float(v)


def sub_month(sub, first, last):
    """Everything the calendar needs for one subscription and month, read in one round trip: terms, pauses,
    requests and complaints of the month, its recorded deliveries (the bill's rows) and the milk's price history."""
    sid = sub["id"]
    span = (sid, first, last)
    terms, pauses, reqs, comps, days, prices = q_many(
        ("SELECT * FROM milk_subscription_terms WHERE subscription_id=%s ORDER BY effective_from", (sid,)),
        ("SELECT * FROM milk_pauses WHERE subscription_id=%s ORDER BY from_date", (sid,)),
        ("SELECT * FROM milk_day_requests WHERE subscription_id=%s AND date BETWEEN %s AND %s", span),
        ("SELECT * FROM milk_complaints WHERE subscription_id=%s AND date BETWEEN %s AND %s", span),
        (_BILL_DAYS_SQL + " AND s.id=%s ORDER BY d.date, p.name", (sub["customer_id"], first, last, sid)),
        ("SELECT effective_from, price_per_litre FROM milk_prices WHERE product_id=%s ORDER BY effective_from",
         (sub["product_id"],)))
    return {"terms": terms, "pauses": pauses, "reqs": {r["date"]: r for r in reqs},
            "complaints": {c["date"]: c for c in comps}, "days": days,
            "prices": [(r["effective_from"], r["price_per_litre"]) for r in prices]}


def calendar_month(sub, first, last, now, data=None):
    """One subscription's month for the My milk calendar: each day's litres, state, price and amount, whether the
    customer can still change it (and why not), its request, pauses and "not received" report. Days before today
    come from _bill_days, the rows the bill shows; later days from msub.plan_day at the price valid that day, so
    the calendar and the bill agree. Dates as YYYY-MM-DD, words already translated."""
    today = now.date()
    data = data or sub_month(sub, first, last)
    terms, pauses, reqs, complaints, prices = (data[k] for k in ("terms", "pauses", "reqs", "complaints", "prices"))
    recorded = {r["date"]: r for r in data["days"]}
    win_first, win_last = msub.complaint_window(today)
    days = []
    for d in msub.days(first, last):
        p = msub.plan_day(sub, terms, pauses, reqs.get(d), d)
        rec, comp, req = recorded.get(d), complaints.get(d), reqs.get(d)
        if rec:
            qty, rate, amt = rec["qty"], rec["rate"], rec["amount"]
        elif d < today:
            qty, rate, amt = Decimal(0), None, None  # nothing recorded, nothing billed
        else:
            rate = msub.price_on(prices, d)
            qty = p["qty"]
            amt = msub.amount(qty, rate)
        state = msub.day_state(p, rec, comp, d, today)
        locked = msub.locked_reason(now, d, milk_cutoff())
        if locked is None and p["reason"] in ("not_started", "stopped"):
            locked = msub.REASONS[p["reason"]]
        word, icon = msub.STATES[state]
        days.append({
            "date": d.isoformat(), "day": d.day, "weekday": d.weekday(), "title": fdate(d, "%a %d %b"),
            "today": d == today, "qty": _jnum(qty), "regular": _jnum(p["regular"]), "reason": p["reason"],
            "reason_label": tr(msub.REASONS[p["reason"]]), "state": state, "label": tr(word), "icon": icon,
            "rate": _jnum(rate), "amount": _jnum(amt), "amount_text": money(amt) if amt is not None else None,
            "editable": locked is None, "locked": tr(locked, time=cutoff_text()) if locked else None,
            "request": {"kind": req["kind"], "kind_label": tr(msub.KINDS[req["kind"]]), "qty": _jnum(req["qty"]),
                        "status": req["status"], "status_label": tr(msub.SHOWN.get(req["status"], req["status"])),
                        "remark": data_text(req["owner_remark"]) if req["owner_remark"] else None} if req else None,
            "pauses": [{"id": pz["id"], "from": pz["from_date"].isoformat(),
                        "to": pz["to_date"].isoformat() if pz["to_date"] else None,
                        "text": f"{fdate(pz['from_date'], '%d %b')} – "
                                + (fdate(pz["to_date"], "%d %b %Y") if pz["to_date"] else tr("until resumed"))}
                       for pz in pauses if pz["from_date"] <= d and (pz["to_date"] is None or d <= pz["to_date"])],
            "reportable": win_first <= d <= win_last and qty > 0 and (comp is None or comp["status"] == "Open"),
            "complaint": {"id": comp["id"], "status": comp["status"],
                          "label": tr("Under review" if comp["status"] == "Open" else
                                      "Complaint approved" if comp["status"] == "Accepted" else "Complaint rejected"),
                          "qty": _jnum(comp["reported_qty"]),
                          "remark": data_text(comp["owner_remark"]) if comp["owner_remark"] else None} if comp else None,
        })
    prev, nxt = _month_links(first)
    end = sub["end_date"]
    return {"month": first.strftime("%Y-%m"), "title": fdate(first, "%b %Y"), "lead": first.weekday(),
            "prev": prev.strftime("%Y-%m") if prev >= sub["start_date"].replace(day=1) else None,
            "next": nxt.strftime("%Y-%m") if nxt <= today + timedelta(days=msub.AHEAD_DAYS)
            and (end is None or nxt <= end) else None,
            "month_total": _jnum(sum((r["amount"] or 0 for r in recorded.values()), Decimal(0))), "days": days}


def _subscribe_offer(user, now):
    """What the subscribe form needs: the kinds of milk the customer doesn't have yet, each with its price on the
    first possible start day and its price history (the page picks the price valid on the chosen start day)."""
    today = now.date()
    taken = {s["product_id"] for s in _subs("s.customer_id=%s AND (s.end_date IS NULL OR s.end_date>=%s)",
                                            (user["id"], today))}
    taken |= {r["product_id"] for r in q("SELECT product_id FROM milk_subscriptions WHERE customer_id=%s"
                                         " AND approval='Waiting'", (user["id"],))}  # asked already
    products = [p for p in milk_products() if p["id"] not in taken]
    history, earliest = _price_history([p["id"] for p in products]), msub.earliest_start(now, milk_cutoff())
    return {"products": [{**p, "price": msub.price_on(history[p["id"]], earliest),
                          "history": [[d.isoformat(), str(v)] for d, v in history[p["id"]]]} for p in products],
            "earliest": earliest, "first": not taken}  # first: no milk yet (the page's title says so)


@app.route("/milk")
@login_required("customer")
def milk_my():
    """The customer's milk: a one-line summary and a month calendar (drawn by static/app.js from month.json) where
    each coming day can be changed, paused or resumed and the last days reported. No subscription: the form."""
    user, now = current_user(), farm_now()
    today = now.date()
    settle_deliveries(today)  # also closes requests nobody answered
    subs, asks, plan_asks = _my_milk(user["id"], today)  # also what waits for the farm's answer, or was rejected
    if not subs:
        return render_template("milk_my.html", sub=None, offer=_subscribe_offer(user, now), asks=asks, plan_asks={})
    sub = next((s for s in subs if s["id"] == request.args.get("sub", type=int)), subs[0])
    day = parse_date(request.args.get("day"))
    month, month_last = msub.month_of(request.args.get("month") or (day.strftime("%Y-%m") if day else ""), today)
    data = sub_month(sub, month, month_last)  # one round trip: the page's summary and the calendar's first month
    terms, pauses = data["terms"], data["pauses"]
    on = max(today, sub["start_date"])
    this_first, this_last = msub.month_of("", today)
    this_month = data["days"] if this_first == month else _bill_days(user["id"], this_first, this_last, sub["id"])
    return render_template(
        "milk_my.html", sub=sub, subs=subs, month=month, day=day, now_terms=msub.terms_on(terms, on),
        asks=asks, plan_asks=plan_asks,
        price=msub.price_on(data["prices"], on),
        away=[p for p in pauses if p["from_date"] <= today and (p["to_date"] is None or p["to_date"] >= today)],
        so_far=sum((r["amount"] or 0 for r in this_month), Decimal(0)),
        earliest=msub.earliest_start(now, milk_cutoff()), win_first=msub.complaint_window(today)[0],
        first_month=calendar_month(sub, month, month_last, now, data))


@app.route("/milk/<int:sid>/month.json")
@login_required("customer", "admin")  # the admin: a customer's calendar on the Milk page's Customers tab
def milk_month(sid):
    sub, now = _sub_or_404(sid), farm_now()
    settle_deliveries(now.date())
    first, last = msub.month_of(request.args.get("month"), now.date())
    return calendar_month(sub, first, last, now)


@app.route("/milk/<int:sid>/settings")
@login_required("customer")
def milk_settings(sid):
    """Change plan, delivery time and address, pauses and stop: the forms the admin's subscription page has too."""
    sub, now = _sub_or_404(sid), farm_now()
    today = now.date()
    row = _plan_rows([sub], today + timedelta(days=1))[0]
    row["now_terms"] = msub.terms_on(row["all_terms"], max(today, sub["start_date"]))
    row["coming"] = [t for t in row["all_terms"] if t["effective_from"] > max(today, sub["start_date"])]
    row["away"] = [p for p in row["pauses"] if p["to_date"] is None or p["to_date"] >= today]
    row["plan_ask"] = _customer_asks(current_user()["id"])[1].get(sid)
    return render_template("milk_settings.html", r=row, earliest=msub.earliest_start(now, milk_cutoff()),
                           more=bool(_subscribe_offer(current_user(), now)["products"]))


@app.route("/milk/new", methods=["GET", "POST"])
@login_required("customer")
def milk_new():
    """Start a subscription: a request the farm approves (create_subscription). From the shop's Subscribe,
    ?product_id= and ?qty= fill in the milk and the litres (also after logging in or signing up first)."""
    user, now = current_user(), farm_now()
    if request.method == "GET":
        qty = msub.parse_qty(request.args.get("qty", ""), allow_zero=False)
        typed = {k: v for k, v in (("product_id", request.args.get("product_id", "")),
                                   ("qty", num(qty) if qty else "")) if v}
        return render_template("milk_subscribe.html", offer=_subscribe_offer(user, now), form=typed, errors={})
    f = request.form
    products = {p["id"]: p for p in milk_products()}
    pid, start = f.get("product_id", type=int), parse_date(f.get("start_date"))
    sid = problem = None
    if pid in products and start and msub.price_on(_price_history([pid])[pid], start) is None:
        problem = "product_id", tr("Price not set yet for {milk}. Please choose another milk or ask the farm.",
                                   milk=data_text(products[pid]["name"]))
    else:
        sid, problem = create_subscription(user["id"], f, msub.earliest_start(now, milk_cutoff()), approval="Waiting")
    if problem:  # nothing saved: the form comes back with what was typed and the problem beside its field
        offer = _subscribe_offer(user, now)
        flash(tr("Please correct the fields marked below.") if offer["products"] else problem[1], "error")
        return render_template("milk_subscribe.html", offer=offer, form=_typed_sub(f), errors=dict([problem]))
    flash(tr("Your request for {milk} from {date} is waiting for the farm's approval. No milk is delivered or billed "
             "before that.", milk=data_text(products[pid]["name"]), date=fdate(start)), "ok")
    return redirect(url_for("milk_my"))


def _set_day(sub, d, action, qty_text):
    """A customer's milk for day d: less or skip (accepted at once), more or on a non-delivery day (the owner
    decides), or back to the regular quantity. The caller has checked that d can still be changed."""
    sid = sub["id"]
    with get_db().transaction():
        _lock_sub(sid)
        row = _plan_rows([sub], d)[0]
        if not row["open"]:
            flash(tr("There is no delivery on {date}: the subscription is paused, stopped or not started yet.",
                     date=fdate(d)), "error")
            return
        wanted = Decimal(0) if action == "skip" else row["regular"] if action == "regular" else \
            msub.parse_qty(qty_text)
        if wanted is None:
            flash(tr("Litres must be in steps of half a litre, like 0.5, 1 or 1.5."), "error:qty")
            return
        kind = msub.classify(row["regular"], wanted)
        if kind is None:
            get_db().execute("DELETE FROM milk_day_requests WHERE subscription_id=%s AND date=%s", (sid, d))
            flash(tr("{date}: your regular milk.", date=fdate(d)) if row["regular"] else
                  tr("No milk on {date}.", date=fdate(d)), "ok")
        else:
            get_db().execute(
                "INSERT INTO milk_day_requests (subscription_id, date, kind, qty, status) VALUES (%s,%s,%s,%s,%s)"
                " ON CONFLICT (subscription_id, date) DO UPDATE SET kind=EXCLUDED.kind, qty=EXCLUDED.qty,"
                " status=EXCLUDED.status, owner_remark=NULL, decided_by=NULL, decided_at=NULL, created_at=now()",
                (sid, d, kind[0], wanted, kind[1]))
            flash(tr("No milk on {date}.", date=fdate(d)) if wanted == 0 else
                  tr("Done: {qty} L on {date}.", qty=num(wanted), date=fdate(d)) if kind[1] == "Accepted" else
                  tr("Asked for {qty} L on {date}. The farm will approve or reject it; until then your regular milk "
                     "applies.", qty=num(wanted), date=fdate(d)), "ok")


def _resume_pause(sid, p, resume_from):
    """The milk comes again from resume_from: a pause starting then or later is removed, one started earlier ends
    the day before. Then the subscription is Active again unless a pause with no end is left."""
    if p["from_date"] >= resume_from:
        ex("DELETE FROM milk_pauses WHERE id=%s", (p["id"],))
    elif p["to_date"] is None or p["to_date"] >= resume_from:
        ex("UPDATE milk_pauses SET to_date=%s WHERE id=%s", (resume_from - timedelta(days=1), p["id"]))
    if not q("SELECT 1 FROM milk_pauses WHERE subscription_id=%s AND to_date IS NULL", (sid,)):
        ex("UPDATE milk_subscriptions SET status='Active' WHERE id=%s AND status='Paused'", (sid,))


@app.route("/milk/<int:sid>/day", methods=["POST"])
@login_required("customer")
def milk_day(sid):
    """A day on the calendar: set its litres (0 = skip), back to regular, or resume a pause from that day. Days
    after tomorrow any time; tomorrow until 8:30 PM; today and earlier never (services/milk.py locked_reason)."""
    sub, now, f = _sub_or_404(sid), farm_now(), request.form
    d = parse_date(f.get("date"))
    back = redirect(_safe_back(url_for("milk_my", sub=sid, month=d.strftime("%Y-%m") if d else None)))
    reason = msub.locked_reason(now, d, milk_cutoff()) if d else "Choose a day."
    if reason:
        flash(tr(reason, time=cutoff_text()), "error")
        return back
    if f.get("action") == "resume":
        with get_db().transaction():
            _lock_sub(sid)
            covering = q("SELECT * FROM milk_pauses WHERE subscription_id=%s AND from_date<=%s"
                         " AND (to_date IS NULL OR to_date>=%s) FOR UPDATE", (sid, d, d))
            for p in covering:
                _resume_pause(sid, p, d)
        if covering:
            flash(tr("Milk again from {date}.", date=fdate(d)), "ok")
        return back
    _set_day(sub, d, f.get("action"), f.get("qty", ""))
    return back


@app.route("/milk/<int:sid>/tomorrow", methods=["POST"])
@login_required("customer")
def milk_tomorrow(sid):
    """Change tomorrow's milk (the calendar's /day for tomorrow). Only until 8:30 PM, farm time."""
    sub, now = _sub_or_404(sid), farm_now()
    if not msub.requests_open(now, milk_cutoff()):
        flash(tr("Changes for tomorrow closed at {time}. You can change the day after tomorrow from midnight.",
                 time=cutoff_text()), "error")
    else:
        _set_day(sub, msub.request_date(now), request.form.get("action"), request.form.get("qty", ""))
    return redirect(url_for("milk_my"))


@app.route("/milk/complaint", methods=["POST"])
@login_required("customer")
def milk_complaint():
    """ "Milk not received": the customer reports a day of the last 3 as not received, or received less."""
    f, today = request.form, farm_today()
    sid, _, day = f.get("day", "").partition(":")  # "12:2026-12-18": subscription and day, from the form's list
    sub = _sub_or_404(int(sid) if sid.isdigit() else 0)
    d = parse_date(day)
    first, last = msub.complaint_window(today)
    back = redirect(_safe_back(url_for("milk_my")))
    if d is None or not first <= d <= last:
        flash(tr("You can report a day from {first} to today.", first=fdate(first)), "error")
        return back
    billed = next((r["qty"] for r in _reportable(current_user()["id"], today)
                   if r["sub"]["id"] == sub["id"] and r["date"] == d), None)
    got = msub.parse_qty(f.get("qty", "0") or "0")
    if billed is None:
        flash(tr("No milk was due on {date}, so there is nothing to report.", date=fdate(d)), "error")
        return back
    if got is None or got >= billed:
        flash(tr("Enter the litres you did receive: less than the {qty} L on your bill (0 if none came).",
                 qty=num(billed)), "error:qty")
        return back
    note = (f.get("note") or "").strip()[:500] or None
    with get_db().transaction():
        old = q("SELECT * FROM milk_complaints WHERE subscription_id=%s AND date=%s FOR UPDATE", (sub["id"], d), one=True)
        if old and old["status"] != "Open":
            flash(tr("The farm has already answered your report for {date}.", date=fdate(d)), "error")
            return back
        get_db().execute("INSERT INTO milk_complaints (subscription_id, date, reported_qty, note) VALUES (%s,%s,%s,%s)"
                         " ON CONFLICT (subscription_id, date) DO UPDATE SET reported_qty=EXCLUDED.reported_qty,"
                         " note=EXCLUDED.note, created_at=now()", (sub["id"], d, got, note))
    flash(tr("Thank you. The farm will look at {date}; until then the day stays on your bill, marked Under review.",
             date=fdate(d)), "ok")
    return back


@app.route("/milk/complaint/<int:cid>/delete", methods=["POST"])
@login_required("customer")
def milk_complaint_delete(cid):
    c = q("SELECT c.* FROM milk_complaints c JOIN milk_subscriptions s ON s.id=c.subscription_id"
          " WHERE c.id=%s AND s.customer_id=%s", (cid, current_user()["id"]), one=True) or abort(404)
    if c["status"] == "Open":
        ex("DELETE FROM milk_complaints WHERE id=%s AND status='Open'", (cid,))
        flash(tr("Report withdrawn."), "ok")
    return redirect(_safe_back(url_for("milk_my")))


# ---- changing a subscription: the customer (their own, from tomorrow or the day after) or the admin (any, from today)

@app.route("/milk/<int:sid>/change", methods=["POST"])
@login_required("customer", "admin")
def milk_change(sid):
    """New litres or frequency from a chosen date; the days before keep the old terms. A customer asking for more
    milk (more litres a delivery or a month, msub.is_more) sends a request instead: the plan stays as it is until the
    admin answers, and a new request replaces a waiting one. The same or less milk is done at once and withdraws a
    waiting request; so does any change by the admin."""
    sub, f = _sub_or_404(sid), request.form
    qty, freq, wd, problem = _terms_from(f)
    start, earliest = parse_date(f.get("from_date")), max(_earliest(), sub["start_date"])
    if not problem and (start is None or start < earliest):
        problem = "from_date", tr("The change can start on {date} or later.", date=fdate(earliest))
    if not problem and sub["end_date"] is not None and start > sub["end_date"]:
        problem = "from_date", tr("This subscription stops before that date.")
    if problem:
        flash(problem[1], "error:" + problem[0])
        return _milk_back(sub)
    with get_db().transaction():
        locked = _lock_sub(sid)
        terms = q("SELECT * FROM milk_subscription_terms WHERE subscription_id=%s ORDER BY effective_from", (sid,))
        if current_user()["role"] != "admin" and msub.is_more(msub.terms_on(terms, start), qty, freq, wd):
            withdrawn = _withdraw_plan_request(sid)
            get_db().execute("INSERT INTO milk_plan_requests (subscription_id, from_date, qty, frequency, weekdays,"
                             " plan_before, status) VALUES (%s,%s,%s,%s,%s,%s,'Waiting')",
                             (sid, start, qty, freq, wd, msub.plan_text(terms[-1], locked["slot"], locked["status"])))
            asked = True
        else:
            asked, withdrawn = False, _withdraw_plan_request(sid)
            cleared = _save_terms(sid, terms, start, qty, freq, wd)
    if asked:
        flash(tr("Asked for {qty} L, {how}, from {date}. The farm will approve or reject it; until then your plan stays "
                 "as it is.", qty=num(qty), how=tr(msub.FREQUENCIES[freq]), date=fdate(start)), "ok")
        if withdrawn:
            flash(tr("It replaces your earlier request for more milk."), "ok")
        return _milk_back(sub)
    flash(tr("From {date}: {qty} L, {how}.", date=fdate(start), qty=num(qty), how=tr(msub.FREQUENCIES[freq])), "ok")
    if withdrawn:
        flash(tr("Your request for more milk was withdrawn."), "ok")
    if cleared:
        flash(tr("Day-by-day changes from {date} were cleared: set them again on the calendar if you still need them.",
                 date=fdate(start)), "ok")
    return _milk_back(sub)


def _save_terms(sid, terms, start, qty, freq, wd):
    """New terms from `start` (the subscription is locked; `terms`: its terms now). Returns how many day changes were
    cleared. Used by a change and by the admin approving a request for more milk."""
    anchor = msub.anchor_for(msub.terms_on(terms, start - timedelta(days=1)), freq, start)
    # a later change already planned is replaced by this one
    get_db().execute("DELETE FROM milk_subscription_terms WHERE subscription_id=%s AND effective_from>%s", (sid, start))
    # day changes from then on were made against the old litres and days: a "less" on a day that is no
    # longer a delivery day would become free milk, so they go (today's milk is already on its way)
    cleared = get_db().execute("DELETE FROM milk_day_requests WHERE subscription_id=%s AND date>=%s",
                               (sid, max(start, farm_today() + timedelta(days=1)))).rowcount
    get_db().execute("INSERT INTO milk_subscription_terms (subscription_id, effective_from, qty, frequency, weekdays,"
                     " anchor) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (subscription_id, effective_from) DO UPDATE"
                     " SET qty=EXCLUDED.qty, frequency=EXCLUDED.frequency, weekdays=EXCLUDED.weekdays,"
                     " anchor=EXCLUDED.anchor", (sid, start, qty, freq, wd, anchor))
    return cleared


def _withdraw_plan_request(sid):
    """A waiting request for more milk is withdrawn (deleted) when the plan is lowered, paused or stopped, changed by
    the admin, or asked again. True if there was one. Call with the subscription locked."""
    return get_db().execute("DELETE FROM milk_plan_requests WHERE subscription_id=%s AND status='Waiting'",
                            (sid,)).rowcount > 0


@app.route("/milk/<int:sid>/details", methods=["POST"])
@login_required("customer", "admin")
def milk_details(sid):
    """Delivery slot and address: they change at once."""
    sub, f = _sub_or_404(sid), request.form
    slot, address = f.get("slot"), (f.get("address") or "").strip()
    if slot not in msub.SLOTS:
        flash(tr("Choose morning or evening delivery."), "error:slot")
    elif not address:
        flash(tr("Please enter the delivery address."), "error:address")
    else:
        ex("UPDATE milk_subscriptions SET slot=%s, address=%s WHERE id=%s", (slot, address, sid))
        flash(tr("Delivery details saved."), "ok")
    return _milk_back(sub)


@app.route("/milk/<int:sid>/pause", methods=["POST"])
@login_required("customer", "admin")
def milk_pause(sid):
    """Away from–to: no milk on those days. The admin may leave the end open (paused until resumed)."""
    sub, f = _sub_or_404(sid), request.form
    start, end, earliest = parse_date(f.get("from_date")), parse_date(f.get("to_date")), _earliest()
    admin = current_user()["role"] == "admin"
    if start is None or start < earliest:
        flash(tr("The pause can start on {date} or later.", date=fdate(earliest)), "error:from_date")
    elif end is None and not admin:
        flash(tr("Choose the last day you are away."), "error:to_date")
    elif end is not None and end < start:
        flash(tr("The last day cannot be before the first."), "error:to_date")
    else:
        with get_db().transaction():
            _lock_sub(sid)
            ex("INSERT INTO milk_pauses (subscription_id, from_date, to_date, created_by) VALUES (%s,%s,%s,%s)",
               (sid, start, end, current_user()["id"]))
            withdrawn = _withdraw_plan_request(sid)
            # a change or a request for more on a paused day means nothing now: off the owner's list
            get_db().execute("DELETE FROM milk_day_requests WHERE subscription_id=%s AND date>=%s"
                             " AND (%s::date IS NULL OR date<=%s)", (sid, start, end, end))
            if end is None:
                ex("UPDATE milk_subscriptions SET status='Paused' WHERE id=%s AND status='Active'", (sid,))
        flash(tr("Paused from {start} to {end}.", start=fdate(start), end=fdate(end)) if end else
              tr("Paused from {start} until resumed.", start=fdate(start)), "ok")
        if withdrawn:
            flash(tr("Your request for more milk was withdrawn."), "ok")
    return _milk_back(sub)


@app.route("/milk/<int:sid>/pause/<int:pid>/end", methods=["POST"])
@login_required("customer", "admin")
def milk_pause_end(sid, pid):
    """Remove a pause that has not started, or end one early: the milk comes again from the earliest day allowed,
    or from a later from_date if one is given."""
    sub = _sub_or_404(sid)
    earliest = max(_earliest(), parse_date(request.form.get("from_date")) or date.min)
    with get_db().transaction():
        _lock_sub(sid)
        p = q("SELECT * FROM milk_pauses WHERE id=%s AND subscription_id=%s FOR UPDATE", (pid, sid), one=True) or abort(404)
        _resume_pause(sid, p, earliest)
    flash(tr("Milk again from {date}.", date=fdate(max(earliest, p["from_date"]))), "ok")
    return _milk_back(sub)


@app.route("/milk/<int:sid>/stop", methods=["POST"])
@login_required("customer", "admin")
def milk_stop(sid):
    """Stop the subscription: no milk from the chosen date. Its deliveries and bills stay."""
    sub, earliest = _sub_or_404(sid), _earliest()
    start = parse_date(request.form.get("from_date"))
    if start is None or start < earliest:
        flash(tr("The milk can stop from {date} or later.", date=fdate(earliest)), "error:from_date")
        return _milk_back(sub)
    end = max(start, sub["start_date"]) - timedelta(days=1)  # stopping before it starts: it never starts
    with get_db().transaction():
        _lock_sub(sid)
        ex("UPDATE milk_subscriptions SET status='Stopped', end_date=LEAST(COALESCE(end_date, %s), %s) WHERE id=%s",
           (end, end, sid))
        get_db().execute("DELETE FROM milk_day_requests WHERE subscription_id=%s AND date>%s", (sid, end))
        withdrawn = _withdraw_plan_request(sid)
    flash(tr("The milk stops from {date}.", date=fdate(max(start, sub["start_date"]))), "ok")
    if withdrawn:
        flash(tr("Your request for more milk was withdrawn."), "ok")
    return _milk_back(sub)


@app.route("/milk/bill")
@login_required("customer")
def milk_bill():
    first, last = msub.month_of(request.args.get("month"), farm_today())
    return _bill_page(current_user(), first, last)


@app.route("/milk/bill.xlsx")
@login_required("customer")
def milk_bill_export():
    first, last = msub.month_of(request.args.get("month"), farm_today())
    return _bill_xlsx(current_user(), first, last)


def _month_links(first):
    prev = (first - timedelta(days=1)).replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return prev, nxt


def _bill_page(customer, first, last, admin=False):
    today = farm_today()
    win_first, win_last = msub.complaint_window(today)
    prev, nxt = _month_links(first)
    return render_template("milk_bill.html", customer=customer, bill=customer_bill(customer["id"], first, last),
                           first=first, last=last, prev=prev, nxt=nxt if nxt <= today else None, admin=admin,
                           win_first=win_first, win_last=win_last, pay_modes=msub.PAY_MODES)


def _bill_xlsx(customer, first, last):
    bill = customer_bill(customer["id"], first, last)
    header = [tr(h) for h in ("Date", "Item", "Litres / qty", "Rate", "Amount", "Status")]
    rows = [[d["date"], d["milk"], d["qty"], d["rate"], d["amount"],
             tr(d["status"]) + (f" · {tr('Under review')}" if d["complaint"] == "Open" else "")] for d in bill["days"]]
    for o in bill["orders"]:
        for i in o["lines"]:
            rows.append([o["day"], f"#{o['id']} {i['name']}", i["qty"], i["price"],
                         (i["price"] * i["qty"]).quantize(msub.CENT), tr("Delivered")])
    t = bill["totals"]
    rows += [[], [tr("Previous balance"), None, None, None, t["opening"]], [tr("Milk this month"), None, bill["litres"],
             None, t["milk"]], [tr("Products this month"), None, None, None, t["products"]],
             [tr("Paid this month"), None, None, None, -t["paid"]], [tr("Balance due"), None, None, None, t["due"]]]
    name = re.sub(r"[^A-Za-z0-9-]+", "-", customer["username"]).strip("-") or "customer"
    return _spreadsheet(bulk_io.workbook(tr("Milk bill") + f" {first:%Y-%m}", header, rows),
                        f"milk-bill-{name}-{first:%Y-%m}.xlsx")


# ---- the farm: delivery list and marking deliveries (admin and staff; no prices on these pages)

def _delivery_orders(d):
    """Shop orders to bring with the milk on day d (confirmed, on the monthly bill): {customer id: [order]}."""
    orders = q("SELECT o.*, u.full_name FROM orders o JOIN users u ON u.id=o.user_id WHERE o.bill_with_milk=1"
               " AND o.status='Confirmed' AND o.expected_delivery=%s ORDER BY o.id", (d,))
    items = {}
    for i in q("SELECT * FROM order_items WHERE order_id = ANY(%s) ORDER BY id", ([o["id"] for o in orders],)) \
            if orders else []:
        items.setdefault(i["order_id"], []).append(i)
    out = {}
    for o in orders:
        out.setdefault(o["user_id"], []).append({**o, "lines": items.get(o["id"], [])})
    return out


def _one_time_orders(d):
    """Approved one-time milk for day d, in delivery-round order (morning first, then by area): each order with its
    "milk" lines (the milk's name now, litres) and "other" products. Delivered ones stay on the list, marked. It is
    paid on delivery: never on a monthly bill (bill_with_milk is 0 for these orders)."""
    orders = q("SELECT o.*, u.full_name, u.city, u.pincode FROM orders o JOIN users u ON u.id=o.user_id"
               " WHERE o.milk_slot IS NOT NULL AND o.status IN ('Confirmed', 'Delivered') AND o.expected_delivery=%s"
               " ORDER BY o.milk_slot='Evening', o.farm_pickup, lower(u.city) NULLS LAST, u.pincode NULLS LAST,"
               " lower(u.full_name), o.id", (d,))
    lines = {o["id"]: {"milk": [], "other": []} for o in orders}
    if orders:
        for i in q("SELECT i.*, p.category, COALESCE(p.name, i.name) AS now_name FROM order_items i"
                   " LEFT JOIN products p ON p.id=i.product_id WHERE i.order_id = ANY(%s) ORDER BY i.id",
                   ([o["id"] for o in orders],)):
            lines[i["order_id"]]["milk" if i["category"] == "Milk" else "other"].append(i)
    return [{**o, **lines[o["id"]]} for o in orders]


def _delivery_sheet(d):
    """The delivery list for day d: who gets milk, who doesn't (and why), totals by milk and slot (subscriptions and
    approved one-time milk), the shop orders that come with the milk, and the one-time milk orders."""
    rows = milk_plan(d)
    going = [r for r in rows if r["qty"] > 0]
    not_going = [r for r in rows if r["qty"] == 0 and r["reason"] in ("Skip", "paused")]
    once = _one_time_orders(d)
    totals = {}
    for r in going:
        key = (r["sub"]["milk"], r["sub"]["slot"])
        totals[key] = totals.get(key, Decimal(0)) + r["qty"]
    for o in once:
        for i in o["milk"]:
            key = (i["now_name"], o["milk_slot"])
            totals[key] = totals.get(key, Decimal(0)) + i["qty"]
    by_milk = {}
    for (milk, _), litres in totals.items():
        by_milk[milk] = by_milk.get(milk, Decimal(0)) + litres
    return going, not_going, totals, by_milk, _delivery_orders(d), once


def _once_text(o):
    """The mark of a one-time milk order on the delivery list."""
    return tr("Farm pickup") if o["farm_pickup"] else tr("One time")


def _change_text(r):
    """What is different about a row of the delivery list, or "" for the regular milk."""
    parts = [] if r["reason"] in ("regular",) else [tr(msub.REASONS[r["reason"]])]
    if r["new"]:
        parts.append(tr("New customer"))
    elif r["changed"]:
        parts.append(tr("New quantity from today"))
    return " · ".join(parts)


@app.route("/milk/delivery")
@login_required(*FARM)
def milk_delivery():
    """The old delivery list: now the Milk page's Today tab."""
    return redirect(url_for("farm_milk", date=request.args.get("date") or None))


@app.route("/milk/delivery.xlsx")
@login_required(*FARM)
def milk_delivery_export():
    d = parse_date(request.args.get("date")) or farm_today() + timedelta(days=1)
    going, not_going, totals, by_milk, orders, once = _delivery_sheet(d)
    header = [tr(h) for h in ("Slot", "Customer", "Phone", "Address", "City", "Pincode", "Milk", "Litres", "Change",
                              "Also bring")]

    def bring(uid):
        return "; ".join(f"{i['name']} × {num(i['qty'])}" for o in orders.get(uid, []) for i in o["lines"])
    rows = [[tr(r["sub"]["slot"]), r["sub"]["full_name"], r["sub"]["phone"], r["sub"]["address"], r["sub"]["city"],
             r["sub"]["pincode"], r["sub"]["milk"], r["qty"], _change_text(r), bring(r["sub"]["customer_id"])]
            for r in going]
    rows += [[tr(r["sub"]["slot"]), r["sub"]["full_name"], r["sub"]["phone"], r["sub"]["address"], r["sub"]["city"],
              r["sub"]["pincode"], r["sub"]["milk"], 0, _change_text(r), ""] for r in not_going]
    rows += [[tr(o["milk_slot"]), o["full_name"], o["phone"], tr("Farm pickup") if o["farm_pickup"] else o["address"],
              o["city"], o["pincode"], i["now_name"], i["qty"], _once_text(o),
              "; ".join(f"{x['name']} × {num(x['qty'])}" for x in o["other"])] for o in once for i in o["milk"]]
    rows += [[]] + [[tr(slot), tr("Total"), None, None, None, None, milk, litres, None, None]
                    for (milk, slot), litres in sorted(totals.items(), key=lambda x: (x[0][1] == "Evening", x[0][0]))]
    return _spreadsheet(bulk_io.workbook(tr("Delivery list") + f" {d}", header, rows), f"milk-delivery-{d}.xlsx")


def _mark_rows(d):
    """Mark deliveries: each subscription with milk planned on day d, or a delivery already recorded, with what is
    recorded (or else planned) and whether an accepted complaint has fixed the day."""
    plan = milk_plan(d)
    ids = [r["sub"]["id"] for r in plan]
    rec = {r["subscription_id"]: r for r in q("SELECT d.*, u.full_name AS marked_by FROM milk_deliveries d"
                                              " LEFT JOIN users u ON u.id=d.delivered_by WHERE d.date=%s"
                                              " AND d.subscription_id = ANY(%s)", (d, ids))} if ids else {}
    fixed = {r["subscription_id"] for r in q("SELECT subscription_id FROM milk_complaints WHERE date=%s"
                                             " AND status='Accepted'", (d,))}
    out = []
    for p in plan:
        sid, r = p["sub"]["id"], rec.get(p["sub"]["id"])
        if p["qty"] > 0 or r:
            out.append({**p, "rec": r, "locked": sid in fixed, "qty_now": r["qty"] if r else p["qty"],
                        "status_now": r["status"] if r else "Delivered"})
    return out


@app.route("/milk/deliveries")
@login_required(*FARM)
def milk_mark():
    """The old Mark deliveries page: its address now opens the Today tab (old bookmarks). Deliveries are marked one
    row at a time there (farm_milk_mark); the old form that marked many at once is gone."""
    d = parse_date(request.values.get("date"))
    return redirect(url_for("farm_milk", date=d.isoformat()) if d else url_for("farm_milk", show="today"))


# ---- the admin: prices, requests, complaints, subscriptions, bills and payments

@app.route("/admin/milk/prices", methods=["GET", "POST"])
@login_required("admin")
def milk_prices():
    """Save a price per litre from a date (the Settings tab's form). Each day is billed at the price valid that day,
    so a date in the past bills the deliveries from then again. GET: the Settings tab."""
    if request.method == "GET":
        return redirect(url_for("farm_milk_settings"))
    products, today, f = milk_products(active_only=False), farm_today(), request.form
    pid, price, start = f.get("product_id", type=int), msub.parse_money(f.get("price", "")), parse_date(f.get("effective_from"))
    if pid not in {p["id"] for p in products}:
        flash(tr("Choose the milk."), "error:product_id")
    elif price is None:
        flash(tr("Enter the price per litre, like 90 or 92.50."), "error:price")
    elif price >= MILK_PRICE_MAX:
        flash(_price_max_text(), "error:price")
    elif start is None:
        flash(tr("Choose the date the price applies from."), "error:effective_from")
    elif start < today and f.get("confirm") != _price_confirm(start, price) \
            and msub.price_on(_price_history([pid])[pid], start) != price:
        # a past date bills delivered days again: first the old and the new price, then Save again. The answer
        # holds only for this date and price: if either is changed, the question comes again
        old = msub.price_on(_price_history([pid])[pid], start)
        flash(tr("From {date}: {old} → {new} per litre. The deliveries from that date will be billed again."
                 " Press Save price again to confirm.", date=fdate(start),
                 old=money(old) if old is not None else tr("Price not set yet"), new=money(price)), "error")
        return redirect(url_for("farm_milk_settings", ask=pid, price=f"{price:.2f}", start=start.isoformat(),
                                _anchor=f"price-{pid}"))
    else:
        with get_db().transaction():
            get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
            _save_milk_price(pid, price, start)
        flash(tr("Price saved: {price} per litre from {date}.", price=money(price), date=fdate(start)), "ok")
        if start < today:
            flash(tr("Deliveries from {date} have been billed again at the new price.", date=fdate(start)), "ok")
    return redirect(url_for("farm_milk_settings"))


@app.route("/admin/milk/prices/<int:mid>/delete", methods=["POST"])
@login_required("admin")
def milk_price_delete(mid):
    with get_db().transaction():
        get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
        p = q("SELECT * FROM milk_prices WHERE id=%s", (mid,), one=True) or abort(404)
        ex("DELETE FROM milk_prices WHERE id=%s", (mid,))
        _price_deliveries("s.product_id=%s AND d2.date>=%s", (p["product_id"], p["effective_from"]))
        _copy_milk_price(p["product_id"])
    flash(tr("Price deleted. Deliveries from {date} use the price before it.", date=fdate(p["effective_from"])), "ok")
    return redirect(url_for("farm_milk_settings"))


MILK_NAME_MAX, MILK_ABOUT_MAX = 80, 300
# per litre, in both price forms: a slip like 9225 for 92.25 is refused, not billed on every delivery from that date
MILK_PRICE_MAX = Decimal("1000")


def _price_max_text():
    return tr("The price per litre must be below {max}.", max=money(MILK_PRICE_MAX))


def _price_confirm(start, price):
    """The answer to "billed again?" for one date and one price (the Settings form sends it back when asked)."""
    return f"{start.isoformat()}|{price:.2f}"


@app.route("/farm/milk/settings/milk/new", methods=["GET", "POST"])
@app.route("/farm/milk/settings/milk/<int:pid>", methods=["GET", "POST"])
@login_required("admin")
def farm_milk_kind(pid=None):
    """Add or change one milk (Cow A2, Buffalo...), the admin only: name, price per litre, short description and
    whether it is available. No stock and no unit (always a litre). The price applies from today and joins the
    price history, so subscriptions, bills, the shop and Products & stock show it; an unchanged price adds nothing
    and the days before today keep their price. Not available: hidden from the shop and from new subscriptions
    (running ones continue). Saving goes back to Milk > Settings, or to the page in ?back= (Products & stock)."""
    p = (q("SELECT * FROM products WHERE id=%s AND category='Milk'", (pid,), one=True) or abort(404)) if pid else None
    back = _safe_back(url_for("farm_milk_settings"))
    now_price = milk_price_today([pid])[pid] if p else None
    form = ({"name": p["name"], "description": p["description"] or "", "active": p["active"],
             "price": now_price if now_price is not None else p["price"]} if p else {"active": 1})
    errors = {}
    if request.method == "POST":
        f = request.form
        form = {"name": " ".join(f.get("name", "").split()), "price": f.get("price", "").strip(),
                "description": f.get("description", "").strip(), "active": 1 if f.get("active") else 0}
        price = msub.parse_money(form["price"])
        if not form["name"]:
            errors["name"] = tr("Please enter the name of the milk.")
        elif len(form["name"]) > MILK_NAME_MAX:
            errors["name"] = tr("Keep the name to {n} characters or fewer.", n=MILK_NAME_MAX)
        elif q("SELECT 1 FROM products WHERE category='Milk' AND lower(name)=lower(%s) AND id<>%s",
               (form["name"], pid or 0), one=True):
            errors["name"] = tr("There is already a milk with this name.")
        if price is None:
            errors["price"] = tr("Enter the price per litre, like 90 or 92.50.")
        elif price >= MILK_PRICE_MAX:
            errors["price"] = _price_max_text()
        if len(form["description"]) > MILK_ABOUT_MAX:
            errors["description"] = tr("Keep the description to {n} characters or fewer.", n=MILK_ABOUT_MAX)
        if not errors:
            with get_db().transaction():
                get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
                if p:
                    ex("UPDATE products SET name=%s, description=%s, active=%s, unit='litre' WHERE id=%s",
                       (form["name"], form["description"] or None, form["active"], pid))
                else:  # products.price: a copy of the milk price for the old code; stock is not used for milk
                    pid = ex("INSERT INTO products (name, category, description, price, unit, stock, active)"
                             " VALUES (%s,'Milk',%s,%s,'litre',0,%s)",
                             (form["name"], form["description"] or None, price, form["active"]))
                changed = milk_price_today([pid])[pid] != price  # read again under the lock
                if changed:
                    _save_milk_price(pid, price, farm_today())
            name = data_text(form["name"])
            if not p:
                flash(tr("{milk} added: {price} per litre from today.", milk=name, price=money(price)), "ok")
            elif changed:
                flash(tr("{milk} saved: {price} per litre from today. Days before today keep their price.",
                         milk=name, price=money(price)), "ok")
            else:
                flash(tr("{milk} saved.", milk=name), "ok")
            return redirect(back)
        flash(tr("Please correct the fields marked below."), "error")
    return render_template("milk_kind_form.html", tab="settings", p=p, form=form, errors=errors, back=back,
                           now_price=now_price, name_max=MILK_NAME_MAX, about_max=MILK_ABOUT_MAX,
                           price_max=MILK_PRICE_MAX - Decimal("0.01"))


# ---- approval: a customer's new subscription and a request for more milk wait for the admin's answer.
# Both are answered on the Milk page's Today tab ("Needs your answer"); one answer only (rows locked, status checked).

ASK_REASON_MAX = 200


def _ask_reason(f):
    """The reason for rejecting, tidied: (reason, problem)."""
    reason = " ".join((f.get("reason") or "").split())
    if not reason:
        return None, tr("Write the reason for rejecting the request.")
    if len(reason) > ASK_REASON_MAX:
        return None, tr("Keep the reason to {n} characters or fewer.", n=ASK_REASON_MAX)
    return reason, None


def _suggested_day(asked, today):
    """The first day the admin's approval suggests: the day asked for, or tomorrow once that has passed."""
    return asked if asked > today else today + timedelta(days=1)


def _asked(where, args):
    """Subscription requests (not approved) with the customer, the milk and their terms: [{**sub, "terms"}]."""
    rows = q(f"{_SUB_SQL} WHERE s.approval<>'Approved' AND ({where}) ORDER BY s.id", args)
    terms, _ = _sub_details([r["id"] for r in rows])
    return [{**r, "terms": (terms[r["id"]] or [None])[0]} for r in rows]


def _plan_asks(where, args):
    """Requests for more milk with the subscription, the customer, the milk and the plan in force on the asked day."""
    rows = q("SELECT r.*, s.customer_id, s.slot, s.status AS sub_status, s.end_date, u.full_name, u.phone, p.name AS milk"
             " FROM milk_plan_requests r JOIN milk_subscriptions s ON s.id=r.subscription_id"
             " JOIN users u ON u.id=s.customer_id JOIN products p ON p.id=s.product_id"
             f" WHERE {where} ORDER BY r.id", args)
    terms, pauses = _sub_details(list({r["subscription_id"] for r in rows}))
    return [{**r, "now": msub.terms_on(terms[r["subscription_id"]], r["from_date"]) or terms[r["subscription_id"]][-1],
             "problem": _plan_ask_problem(r, terms[r["subscription_id"]], pauses[r["subscription_id"]])} for r in rows]


def _plan_ask_problem(r, terms, pauses, sub=None):
    """Why a waiting request for more milk can no longer be approved (only rejected), or None: the plan stopped, or
    was changed or paused after the request (plan_before; a pause with a last day leaves the status Active, so its
    created_at counts too). This also catches changes made in an older version of the app."""
    status, slot, end = (sub["status"], sub["slot"], sub["end_date"]) if sub else (r["sub_status"], r["slot"], r["end_date"])
    if status == "Stopped" or (end is not None and end < farm_today()):
        return tr("The plan has stopped: the request can only be rejected.")
    if not terms or msub.plan_text(terms[-1], slot, status) != r["plan_before"]:
        return tr("The plan was changed after the request: it can only be rejected.")
    if any(p["created_at"] > r["created_at"] for p in pauses):
        return tr("The plan was paused after the request: it can only be rejected.")
    return None


def _open_asks():
    """What waits for the admin's approval: (new subscriptions, requests for more milk), oldest first, each with the
    first day the approval suggests."""
    today = farm_today()
    return ([{**s, "suggest": _suggested_day(s["start_date"], today)} for s in _asked("s.approval='Waiting'", ())],
            [{**r, "suggest": _suggested_day(r["from_date"], today)} for r in _plan_asks("r.status='Waiting'", ())])


@app.route("/admin/milk/subscriptions/<int:sid>/answer", methods=["POST"])
@login_required("admin")
def milk_sub_answer(sid):
    """Approve a customer's new subscription, from a first day (never in the past), or reject it with a reason (the
    customer can ask again). Approving makes it Active with no end and moves its terms to the first day; nothing is
    billed before that day. A subscription for the same milk running meanwhile (asked in an older version) blocks it."""
    f, today, back = request.form, farm_today(), url_for("farm_milk")
    action = f.get("action")
    if action not in ("approve", "reject"):
        abort(400)
    with get_db().transaction():
        s = q("SELECT * FROM milk_subscriptions WHERE id=%s FOR UPDATE", (sid,), one=True)
        if s is None:
            flash(tr("This request was withdrawn by the customer."), "error")
            return redirect(back)
        if s["approval"] != "Waiting":
            flash(tr("This request was already answered: {answer}. Nothing was changed.",
                     answer=tr(ASK_WORDS[s["approval"]])), "error")
            return redirect(back)
        name = data_name(q("SELECT full_name FROM users WHERE id=%s", (s["customer_id"],), one=True)["full_name"])
        if action == "reject":
            reason, problem = _ask_reason(f)
            if problem:
                flash(problem, "error:reason")
                return redirect(back)
            ex("UPDATE milk_subscriptions SET approval='Rejected', owner_remark=%s, decided_by=%s, decided_at=now()"
               " WHERE id=%s", (reason, current_user()["id"], sid))
            flash(tr("{name}: the subscription request was rejected.", name=name), "ok")
            return redirect(back)
        start = parse_date(f.get("start_date")) or _suggested_day(s["start_date"], today)
        if start < today:
            flash(tr("The first day cannot be in the past."), "error:start_date")
            return redirect(back)
        if q("SELECT 1 FROM milk_subscriptions WHERE customer_id=%s AND product_id=%s AND approval='Approved'"
             " AND (status<>'Stopped' OR end_date>=%s)", (s["customer_id"], s["product_id"], start)):
            flash(tr("{name} already has a running subscription for this milk: reject this request.", name=name), "error")
            return redirect(back)
        ex("UPDATE milk_subscriptions SET approval='Approved', status='Active', end_date=NULL, start_date=%s,"
           " settled_through=NULL, decided_by=%s, decided_at=now() WHERE id=%s", (start, current_user()["id"], sid))
        ex("UPDATE milk_subscription_terms SET effective_from=%s, anchor=%s WHERE subscription_id=%s",
           (start, start, sid))
    flash(tr("{name}: the subscription is approved. The milk starts on {date}.", name=name, date=fdate(start)), "ok")
    return redirect(back)


@app.route("/admin/milk/plan-requests/<int:rid>/answer", methods=["POST"])
@login_required("admin")
def milk_plan_answer(rid):
    """Approve a request for more milk, from a day (never in the past), or reject it with a reason. It cannot be
    approved once the plan was changed, paused or stopped after it (_plan_ask_problem): then only rejected."""
    f, today, back = request.form, farm_today(), url_for("farm_milk")
    action = f.get("action")
    if action not in ("approve", "reject"):
        abort(400)
    first = q("SELECT subscription_id FROM milk_plan_requests WHERE id=%s", (rid,), one=True)
    if first is None:
        flash(tr("This request was withdrawn by the customer."), "error")
        return redirect(back)
    with get_db().transaction():
        sub = _lock_sub(first["subscription_id"])  # the subscription first, then its request: as a change does
        r = q("SELECT * FROM milk_plan_requests WHERE id=%s FOR UPDATE", (rid,), one=True)
        if r is None:
            flash(tr("This request was withdrawn by the customer."), "error")
            return redirect(back)
        if r["status"] != "Waiting":
            flash(tr("This request was already answered: {answer}. Nothing was changed.",
                     answer=tr(ASK_WORDS[r["status"]])), "error")
            return redirect(back)
        sid = sub["id"]
        if action == "reject":
            reason, problem = _ask_reason(f)
            if problem:
                flash(problem, "error:reason")
                return redirect(back)
            ex("UPDATE milk_plan_requests SET status='Rejected', owner_remark=%s, decided_by=%s, decided_at=now()"
               " WHERE id=%s", (reason, current_user()["id"], rid))
            flash(tr("The request for more milk was rejected."), "ok")
            return redirect(back)
        terms, pauses = (x[sid] for x in _sub_details([sid]))
        problem = _plan_ask_problem(r, terms, pauses, sub)
        start = parse_date(f.get("from_date")) or _suggested_day(r["from_date"], today)
        if problem is None and start < today:
            problem = tr("The first day cannot be in the past.")
        if problem is None and sub["end_date"] is not None and start > sub["end_date"]:
            problem = tr("This subscription stops before that date.")
        if problem:
            flash(problem, "error")
            return redirect(back)
        _save_terms(sid, terms, start, r["qty"], r["frequency"], r["weekdays"])
        ex("UPDATE milk_plan_requests SET status='Approved', from_date=%s, decided_by=%s, decided_at=now() WHERE id=%s",
           (start, current_user()["id"], rid))
    flash(tr("More milk approved: {qty} L, {how}, from {date}.", qty=num(r["qty"]),
             how=tr(msub.FREQUENCIES[r["frequency"]]), date=fdate(start)), "ok")
    return redirect(back)


ASK_WORDS = {"Waiting": "Waiting for approval", "Approved": "Approved", "Rejected": "Rejected"}
app.jinja_env.globals.update(ASK_WORDS=ASK_WORDS)


@app.route("/milk/requests/<int:sid>/withdraw", methods=["POST"])
@login_required("customer")
def milk_sub_withdraw(sid):
    """The customer withdraws a subscription request still waiting: it is deleted."""
    n = get_db().execute("DELETE FROM milk_subscriptions WHERE id=%s AND customer_id=%s AND approval='Waiting'",
                         (sid, current_user()["id"])).rowcount
    flash(tr("Your request was withdrawn.") if n else tr("This request was already answered."), "ok" if n else "error")
    return redirect(url_for("milk_my"))


@app.route("/milk/<int:sid>/plan-request/withdraw", methods=["POST"])
@login_required("customer")
def milk_plan_withdraw(sid):
    """The customer withdraws a waiting request for more milk: it is deleted; the plan stays as it is."""
    sub = _sub_or_404(sid)
    with get_db().transaction():
        _lock_sub(sid)
        n = _withdraw_plan_request(sid)
    flash(tr("Your request for more milk was withdrawn.") if n else tr("This request was already answered."),
          "ok" if n else "error")
    return _milk_back(sub)


_MY_MILK_SQL = _SUB_SQL.replace(" FROM milk_subscriptions", (
    ", (SELECT row_to_json(t) FROM (SELECT qty, frequency, weekdays FROM milk_subscription_terms t"
    "   WHERE t.subscription_id=s.id ORDER BY effective_from LIMIT 1) t) AS first_terms,"
    " (SELECT row_to_json(x) FROM (SELECT id, from_date, qty, frequency, weekdays, status, owner_remark, decided_at"
    "   FROM milk_plan_requests r WHERE r.subscription_id=s.id ORDER BY r.id DESC LIMIT 1) x"
    "   WHERE x.status='Waiting' OR (x.status='Rejected' AND x.decided_at > now() - interval '30 days')) AS plan_ask"
    " FROM milk_subscriptions"), 1)


def _my_milk(uid, today):
    """A customer's milk in one query: (running or coming subscriptions, requests, {subscription id: request for
    more milk}). Requests: new subscriptions waiting for the farm, or rejected in the last 30 days and not asked again
    (each with its terms); a request for more milk: the newest of a plan, waiting or rejected in the last 30 days."""
    rows = q(_MY_MILK_SQL + " WHERE s.customer_id=%s AND ((s.approval='Approved' AND (s.end_date IS NULL OR"
             " s.end_date>=%s)) OR s.approval='Waiting' OR (s.approval='Rejected' AND s.decided_at > now()"
             " - interval '30 days')) ORDER BY s.start_date, p.name", (uid, today))
    newest = {}
    for r in rows:
        newest[r["product_id"]] = max(newest.get(r["product_id"], 0), r["id"])
    subs = [r for r in rows if r["approval"] == "Approved"]
    asks = [{**r, "terms": r["first_terms"]} for r in rows
            if r["approval"] == "Waiting" or (r["approval"] == "Rejected" and newest[r["product_id"]] == r["id"])]
    plans = {r["id"]: {**r["plan_ask"], "from_date": date.fromisoformat(r["plan_ask"]["from_date"])}
             for r in subs if r["plan_ask"]}
    return subs, asks, plans


def _customer_asks(uid):
    """(requests, {subscription id: request for more milk}) of a customer: see _my_milk."""
    return _my_milk(uid, farm_today())[1:]


@app.route("/admin/milk/requests")
@login_required("admin")
def milk_requests():
    """The old requests page: requests are answered on the Milk page's Today tab now."""
    return redirect(url_for("farm_milk"))


@app.route("/admin/milk/requests/<int:rid>/decide", methods=["POST"])
@login_required("admin")
def milk_request_decide(rid):
    action, remark = request.form.get("action"), (request.form.get("remark") or "").strip()[:500] or None
    if action not in ("accept", "decline"):
        abort(400)
    with get_db().transaction():
        r = q("SELECT * FROM milk_day_requests WHERE id=%s FOR UPDATE", (rid,), one=True) or abort(404)
        if r["status"] != "Pending" or r["date"] < farm_today():
            return _reply(tr("This request has already been answered."), ok=False, status=409)
        ex("UPDATE milk_day_requests SET status=%s, owner_remark=%s, decided_by=%s, decided_at=now() WHERE id=%s",
           ("Accepted" if action == "accept" else "Declined", remark, current_user()["id"], rid))
    page_html = {}
    if _wants_json():  # the Today tab's "Tomorrow" line, which an answer for tomorrow changes
        top_line = flask.get_template_attribute("_milk_top.html", "top_line")
        page_html["milk-top"] = str(top_line(_milk_top(farm_today() + timedelta(days=1))))
    return _reply(tr("Approved: {qty} L on {date}.", qty=num(r["qty"]), date=fdate(r["date"])) if action == "accept"
                  else tr("Rejected: the regular milk applies on {date}.", date=fdate(r["date"])), page_html=page_html)


@app.route("/admin/milk/complaints")
@login_required("admin")
def milk_complaints():
    """The old complaints page: complaints are answered on the Milk page's Today tab now."""
    return redirect(url_for("farm_milk"))


@app.route("/admin/milk/complaints/<int:cid>/decide", methods=["POST"])
@login_required("admin")
def milk_complaint_decide(cid):
    """Accept: the day is billed at the litres the customer received (0: not billed). Reject: it stays as recorded."""
    action, remark = request.form.get("action"), (request.form.get("remark") or "").strip()[:500] or None
    if action not in ("accept", "reject"):
        abort(400)
    with get_db().transaction():
        get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
        c = q("SELECT * FROM milk_complaints WHERE id=%s FOR UPDATE", (cid,), one=True) or abort(404)
        if c["status"] != "Open":
            return _reply(tr("This report has already been answered."), ok=False, status=409)
        if action == "accept":
            got = c["reported_qty"]
            get_db().execute(
                "INSERT INTO milk_deliveries (subscription_id, date, qty, status, source, delivered_by)"
                " VALUES (%s,%s,%s,%s,'Complaint',%s) ON CONFLICT (subscription_id, date) DO UPDATE SET qty=EXCLUDED.qty,"
                " status=EXCLUDED.status, source='Complaint', delivered_by=EXCLUDED.delivered_by, marked_at=now(),"
                " rate=NULL, amount=NULL",
                (c["subscription_id"], c["date"], got, "Delivered" if got else "Not delivered", current_user()["id"]))
            _price_deliveries("d2.subscription_id=%s AND d2.date=%s", (c["subscription_id"], c["date"]))
        ex("UPDATE milk_complaints SET status=%s, owner_remark=%s, decided_by=%s, decided_at=now() WHERE id=%s",
           ("Accepted" if action == "accept" else "Rejected", remark, current_user()["id"], cid))
    return _reply(tr("Report approved: {date} is now billed at {qty} L.", date=fdate(c["date"]), qty=num(c["reported_qty"]))
                  if action == "accept" else
                  tr("Report rejected: {date} stays on the bill as recorded.", date=fdate(c["date"])))


@app.route("/admin/milk/subscriptions")
@login_required("admin")
def milk_subscriptions():
    """The old subscriptions list: the Milk page's Customers tab."""
    status = request.args.get("status") if request.args.get("status") in msub.SUB_STATUSES else None
    return redirect(url_for("farm_milk_customers", status=status))


@app.route("/admin/milk/subscriptions/new", methods=["GET", "POST"])
@login_required("admin")
def milk_sub_new():
    customers = q("SELECT id, full_name, username, address, city, pincode FROM users WHERE role='customer' AND active=1"
                  " ORDER BY lower(full_name)")
    form, problem = {}, None
    if request.method == "POST":
        f, cid = request.form.copy(), request.form.get("customer_id", type=int)
        form = _typed_sub(request.form)
        chosen = next((c for c in customers if c["id"] == cid), None)
        if chosen is None:
            problem = "customer_id", tr("Choose the customer.")
        else:
            if not (f.get("address") or "").strip():  # blank: the address on the customer's account
                f["address"] = "\n".join(x for x in (chosen["address"], " - ".join(
                    y for y in (chosen["city"], chosen["pincode"]) if y)) if x)
            sid, problem = create_subscription(cid, f, farm_today(), approval="Approved")  # the admin's: at once
            if not problem:
                flash(tr("Subscription saved."), "ok")
                return redirect(url_for("farm_milk_customers", open=sid))
        flash(tr("Please correct the fields marked below."), "error")
    return render_template("milk_subscription_form.html", customers=customers, products=milk_products(), form=form,
                           errors=dict([problem] if problem else []), pre_customer=request.args.get("customer", type=int))


@app.route("/admin/milk/subscriptions/<int:sid>")
@login_required("admin")
def milk_sub_detail(sid):
    """The old page of one subscription: the Customers tab with its sheet open."""
    return redirect(url_for("farm_milk_customers", open=_sub_or_404(sid)["id"]))


@app.route("/admin/milk/bills")
@login_required("admin")
def milk_bills():
    """The old monthly bills page: the Milk page's Bills tab."""
    return redirect(url_for("farm_milk_bills", month=request.args.get("month") or None))


@app.route("/admin/milk/bills.xlsx")
@login_required("admin")
def milk_bills_export():
    first, last = msub.month_of(request.args.get("month"), farm_today())
    settle_deliveries()
    header = [tr(h) for h in ("Customer", "Phone", "City", "Previous balance", "Milk", "Products", "Paid", "Balance due")]
    rows = [[r["full_name"], r["phone"], r["city"], r["opening"], r["milk"], r["products"], r["paid"], r["due"]]
            for r in _bill_summary(first, last)]
    return _spreadsheet(bulk_io.workbook(tr("Monthly bills") + f" {first:%Y-%m}", header, rows),
                        f"milk-bills-{first:%Y-%m}.xlsx")


def _customer_or_404(uid):
    return q("SELECT * FROM users WHERE id=%s AND role='customer'", (uid,), one=True) or abort(404)


@app.route("/admin/milk/bills/<int:uid>")
@login_required("admin")
def milk_bill_admin(uid):
    first, last = msub.month_of(request.args.get("month"), farm_today())
    return _bill_page(_customer_or_404(uid), first, last, admin=True)


@app.route("/admin/milk/bills/<int:uid>.xlsx")
@login_required("admin")
def milk_bill_admin_export(uid):
    first, last = msub.month_of(request.args.get("month"), farm_today())
    return _bill_xlsx(_customer_or_404(uid), first, last)


@app.route("/admin/milk/payments", methods=["POST"])
@login_required("admin")
def milk_payment_add():
    """A payment received. The Bills tab and a customer's sheet send it inline and get the row's new paid and
    balance back (for the month in `month`, this month if none).

    Saved once: the form carries a one-time request_id (new_request_id, drawn with the page). The same form sent again
    (a double click, a retry after a slow or busy page, Back and send) finds the payment already saved with that id
    and saves nothing. If the details differ (the first save worked but its answer was lost, then the amount was
    changed), the page says what was saved and that the new values were not. Every inline answer brings a fresh id
    for the next payment; a payment refused for a mistake used none, so the corrected form saves once."""
    f = request.form
    uid, d, amount = f.get("customer_id", type=int), parse_date(f.get("date")), msub.parse_money(f.get("amount", ""))
    mode = f.get("mode") if f.get("mode") in msub.PAY_MODES else None
    note = (f.get("note") or "").strip()[:500] or None
    rid = f.get("request_id", "").strip()
    rid = rid if REQUEST_ID.fullmatch(rid) else None  # missing or odd (an old page): saved, without the protection
    problem = None
    if not uid or not q("SELECT 1 FROM users WHERE id=%s AND role='customer'", (uid,)):
        problem = "customer_id", tr("Choose the customer.")
    elif d is None or d > farm_today():
        problem = "date", tr("Choose the date the money was received (today or earlier).")
    elif amount is None:
        problem = "amount", tr("Enter the amount received, like 1500 or 1499.50.")
    elif not mode:
        problem = "mode", tr("Choose how it was paid.")
    if problem:
        return _reply(problem[1], ok=False, field=problem[0], back=url_for("farm_milk_bills"),
                      request_id=new_request_id())
    saved = _timed(lambda: get_db().execute(
        "INSERT INTO milk_payments (customer_id, date, amount, mode, note, recorded_by, request_id)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (request_id) DO NOTHING RETURNING id",
        (uid, d, amount, mode, note, current_user()["id"], rid)).fetchone())
    ok, status = True, None
    if saved:
        message = tr("Payment of {amount} recorded.", amount=money(amount))
    else:  # this form's payment was saved already
        before = q("SELECT customer_id, date, amount, mode, note FROM milk_payments WHERE request_id=%s", (rid,),
                   one=True)
        if before and (before["customer_id"], before["date"], before["amount"], before["mode"], before["note"]) == (
                uid, d, amount, mode, note):
            message = tr("This payment was already recorded.")
        else:
            ok, status = False, 409
            message = tr("A payment of {amount} on {date} was already saved from this form. The new values were not"
                         " saved: check the bill, then record it again if it is a new payment.",
                         amount=money(before["amount"]) if before else "?",
                         date=fdate(before["date"]) if before else "?")
    first, last = msub.month_of(f.get("month"), farm_today())
    rows = _bill_summary(first, last)
    row = next((r for r in rows if r["id"] == uid), msub.bill_totals(0, 0, 0, 0))
    total = msub.bill_totals(*(sum((r[k] for r in rows), Decimal(0)) for k in ("opening", "milk", "products", "paid")))
    cells = {"paid": money(row["paid"]), "due": money(row["due"])}
    # the Bills tab's totals row, and the customer's balance in the Customers table beside the sheet
    page_cells = {"total-paid": money(total["paid"]), "total-due": money(total["due"]), f"due-{uid}": money(row["due"])}
    return _reply(message, ok=ok, status=status, back=url_for("farm_milk_bills"), cells=cells, page_cells=page_cells,
                  request_id=new_request_id())


@app.route("/admin/milk/payments/<int:pid>/delete", methods=["POST"])
@login_required("admin")
def milk_payment_delete(pid):
    ex("DELETE FROM milk_payments WHERE id=%s", (pid,))
    flash(tr("Payment deleted."), "ok")
    return redirect(_safe_back(url_for("farm_milk_bills")))


# ---- the farm's Milk page: one menu item, four tabs. Today (admin and staff: tomorrow's totals, what is waiting for
# the owner, the delivery list and its exceptions); Customers, Bills and Settings (the admin). The old pages'
# addresses redirect here; their POST endpoints stay and answer the inline buttons with JSON (_reply).

FARM_SHOWS = ("morning", "evening", "today")


def _wants_json():
    return request.accept_mimetypes.best == "application/json"


def _reply(message, ok=True, back=None, status=None, field=None, **data):
    """The answer to a milk action: JSON for the Milk page's inline buttons (with the menu's new count for the
    admin), or a flash and a redirect for a plain form. field: the form's field a problem is about."""
    if _wants_json():
        body = {"ok": ok, "message": message, **({"field": field} if field else {}), **data}
        if current_user()["role"] == "admin":
            body["waiting"] = sum(milk_waiting(farm_today()))
            body["waiting_text"] = tr("Waiting for an answer: {n}", n=body["waiting"])  # the badge's screen-reader text
        return body, 200 if ok else (status or 400)
    flash(message, "ok" if ok else f"error:{field}" if field else "error")
    return redirect(_safe_back(back or url_for("farm_milk")))


def _mark_one(r, d, qty, status, user):
    """Record one delivery as given (a row of _mark_rows(d); the caller holds MILK_LOCK and prices it afterwards).
    0 litres is Not delivered. Returns whether anything changed."""
    status = "Not delivered" if qty == 0 else status
    if (qty, status) == (r["qty_now"], r["status_now"]):
        return False  # as recorded or planned: nothing to save
    get_db().execute(
        "INSERT INTO milk_deliveries (subscription_id, date, qty, status, source, delivered_by)"
        " VALUES (%s,%s,%s,%s,'Staff',%s) ON CONFLICT (subscription_id, date) DO UPDATE SET qty=EXCLUDED.qty,"
        " status=EXCLUDED.status, source='Staff', delivered_by=EXCLUDED.delivered_by, marked_at=now(),"
        " rate=NULL, amount=NULL", (r["sub"]["id"], d, qty, status, user["id"]))
    return True


def _open_requests(today):
    """Requests for more milk (or milk on a day without delivery) waiting for the owner, with that day's plan row."""
    pending = q("SELECT * FROM milk_day_requests WHERE status='Pending' AND date>=%s ORDER BY date, id", (today,))
    if not pending:
        return []
    # every waiting day at once (not the whole plan again per day): the subscriptions asked about, their terms and
    # pauses, each planned for its own day. One request per subscription and day, so it is that day's request
    subs = {s["id"]: s for s in _subs("s.id = ANY(%s)", ([r["subscription_id"] for r in pending],))}
    terms, pauses = _sub_details(list(subs))
    out = []
    for r in pending:
        s = subs.get(r["subscription_id"])
        if s is not None and s["start_date"] <= r["date"] and (s["end_date"] is None or s["end_date"] >= r["date"]):
            out.append({**r, "p": _plan_row(s, terms[s["id"]], pauses[s["id"]], r, r["date"])})
    return out


def _open_complaints():
    """"Milk not received" reports waiting for the owner, beside what was recorded and planned for that day."""
    rows = q("SELECT c.*, s.customer_id, u.full_name, u.phone, p.name AS milk, d.qty AS rec_qty, d.status AS rec_status,"
             " d.source AS rec_source, mu.full_name AS marked_by FROM milk_complaints c"
             " JOIN milk_subscriptions s ON s.id=c.subscription_id JOIN users u ON u.id=s.customer_id"
             " JOIN products p ON p.id=s.product_id"
             " LEFT JOIN milk_deliveries d ON d.subscription_id=c.subscription_id AND d.date=c.date"
             " LEFT JOIN users mu ON mu.id=d.delivered_by WHERE c.status='Open' ORDER BY c.date DESC, c.id DESC")
    planned = {}
    for d in {r["date"] for r in rows}:
        for p in milk_plan(d):
            planned[(p["sub"]["id"], d)] = p["qty"]
    return [{**r, "planned": planned.get((r["subscription_id"], r["date"]))} for r in rows]


def _milk_top(tomorrow):
    """The Today tab's first line: tomorrow's litres in all and by milk, customers getting milk, and paused."""
    going, not_going, _, by_milk, _, once = _delivery_sheet(tomorrow)
    return {"litres": sum(by_milk.values(), Decimal(0)), "by_milk": sorted(by_milk.items()),
            "customers": len({r["sub"]["customer_id"] for r in going} | {o["user_id"] for o in once}),
            "paused": len(not_going)}


@app.route("/farm/milk")
@login_required(*FARM)
def farm_milk():
    """Today: tomorrow's litres in one line, what is waiting for the owner, and a delivery list (tomorrow morning,
    tomorrow evening, or today, where staff note what was not delivered; ?date= for another day)."""
    user, today = current_user(), farm_today()
    tomorrow = today + timedelta(days=1)
    settle_deliveries(today)  # also declines requests nobody answered in time
    show = request.args.get("show") if request.args.get("show") in FARM_SHOWS else None
    d = parse_date(request.args.get("date")) if not show else None
    if d is None:
        show = show or "morning"
        d = today if show == "today" else tomorrow
    elif d == today:
        show = "today"
    slot = {"morning": "Morning", "evening": "Evening"}.get(show)
    top = _milk_top(tomorrow)
    going, not_going, totals, by_milk, orders, once = _delivery_sheet(d)
    markable = d <= today
    rows = _mark_rows(d) if markable else going
    if slot:
        rows = [r for r in rows if r["sub"]["slot"] == slot]
        not_going = [r for r in not_going if r["sub"]["slot"] == slot]
        once = [o for o in once if o["milk_slot"] == slot]
    with_milk = {r["sub"]["customer_id"] for r in rows}
    admin = user["role"] == "admin"
    return render_template(
        "milk_farm_today.html", tab="today", d=d, show=show, tomorrow=tomorrow, top=top, rows=rows,
        not_going=not_going, totals=totals, by_milk=by_milk, orders=orders, markable=markable,
        other_orders=[o for uid, os in orders.items() if uid not in with_milk for o in os],
        requests=_open_requests(today) if admin else [], complaints=_open_complaints() if admin else [],
        asks=_open_asks() if admin else ([], []), change_text=_change_text, once=once, once_text=_once_text)


@app.route("/farm/milk/deliveries/<int:sid>", methods=["POST"])
@login_required(*FARM)
def farm_milk_mark(sid):
    """One row of the delivery list, today or earlier: Not delivered, the litres given, or back as planned."""
    user, today, f = current_user(), farm_today(), request.form
    d = parse_date(f.get("date"))
    back = url_for("farm_milk", show="today") if d == today else url_for("farm_milk", date=d.isoformat() if d else None)
    if d is None or d > today:
        return _reply(tr("Deliveries can be marked for today or earlier."), ok=False, back=back)
    with get_db().transaction():
        get_db().execute("SELECT pg_advisory_xact_lock(%s)", (MILK_LOCK,))
        _decline_pending(d)  # the milk has gone out: unanswered requests for that day count as declined
        r = next((x for x in _mark_rows(d) if x["sub"]["id"] == sid), None)
        if r is None:
            return _reply(tr("No milk was planned for this customer on {date}.", date=fdate(d)), ok=False, back=back,
                          status=404)
        if r["locked"] and user["role"] != "admin":
            return _reply(tr("A report the farm approved has fixed this day: only the owner can change it."),
                          ok=False, back=back, status=403)
        if f.get("action") == "undo":
            qty, status = r["qty"], "Delivered"
        elif f.get("status") == "Not delivered":
            qty, status = Decimal(0), "Not delivered"
        else:
            qty, status = msub.parse_qty(f.get("qty", "")), "Delivered"
            if qty is None:
                return _reply(tr("Litres must be in steps of half a litre, like 0.5, 1 or 1.5."), ok=False, back=back,
                              field="qty")
        if _mark_one(r, d, qty, status, user):
            _price_deliveries("d2.date=%s AND d2.subscription_id=%s", (d, sid))
    name = data_name(r["sub"]["full_name"])
    if qty == 0:
        msg, note = tr("{name}: not delivered on {date}.", name=name, date=fdate(d)), tr("Not delivered")
    elif qty != r["qty"]:
        msg, note = tr("{name}: {qty} L on {date}.", name=name, qty=num(qty), date=fdate(d)), \
            tr("Gave {qty} L", qty=num(qty))
    else:
        msg, note = tr("{name}: delivered as planned on {date}.", name=name, date=fdate(d)), ""
    return _reply(msg, back=back, cells={"note": note}, exception=bool(note))


@app.route("/farm/milk/orders/<int:oid>/delivered", methods=["POST"])
@login_required(*FARM)
def farm_milk_order_done(oid):
    """✓ on the delivery list, on the day or later: a shop order on the milk bill, brought with the milk (Delivered,
    so it goes on the customer's bill), or an approved one-time milk order (paid on delivery, never on the bill)."""
    o = q("SELECT * FROM orders WHERE id=%s AND (bill_with_milk=1 OR milk_slot IS NOT NULL)", (oid,), one=True) \
        or abort(404)
    back = url_for("farm_milk", show="today")
    if o["status"] != "Confirmed" or o["expected_delivery"] is None or o["expected_delivery"] > farm_today():
        return _reply(tr("Order #{id} can't be marked delivered now.", id=oid), ok=False, back=back, status=409)
    ex("UPDATE orders SET status='Delivered' WHERE id=%s AND status='Confirmed'", (oid,))
    if o["bill_with_milk"]:
        return _reply(tr("Order #{id} delivered: it goes on the milk bill.", id=oid), back=back)
    return _reply(tr("Order #{id} delivered.", id=oid), back=back)


@app.route("/farm/milk/customers")
@login_required("admin")
def farm_milk_customers():
    """Every subscription with its litres, frequency, state and the customer's balance; ?q= searches, ?open= opens
    one customer's sheet."""
    today = farm_today()
    settle_deliveries(today)
    status = request.args.get("status") if request.args.get("status") in msub.SUB_STATUSES else ""
    text = (request.args.get("q") or "").strip()[:100]
    where, args = "TRUE", []
    if status:
        where += " AND s.status=%s"
        args.append(status)
    if text:
        where += (" AND (u.full_name ILIKE %s OR u.username ILIKE %s OR COALESCE(u.phone, '') ILIKE %s"
                  " OR COALESCE(u.city, '') ILIKE %s OR COALESCE(u.pincode, '') ILIKE %s OR s.address ILIKE %s)")
        args += [f"%{text}%"] * 6
    rows = _plan_rows(_subs(where, args, order="s.status='Stopped', lower(u.full_name), p.name"), today)
    for r in rows:
        r["now_terms"] = msub.terms_on(r["all_terms"], max(today, r["sub"]["start_date"]))
        r["away"] = [p for p in r["pauses"] if p["to_date"] is None or p["to_date"] >= today]
    first, last = msub.month_of(None, today)
    dues = {b["id"]: b["due"] for b in _bill_summary(first, last)}
    sid = request.args.get("open", type=int)
    panel = _panel_context(sid) if sid else {}  # ?open=: the sheet on the page itself (the script moves it aside)
    return render_template("milk_farm_customers.html", tab="customers", rows=rows, dues=dues, status=status,
                           q=text, panel=bool(panel), **panel)


def _panel_context(sid):
    """What a customer's sheet shows: the subscription's plan row, this month's bill line and the forms' context."""
    sub, today = _sub_or_404(sid), farm_today()
    row = _plan_rows([sub], today + timedelta(days=1))[0]
    row["now_terms"] = msub.terms_on(row["all_terms"], max(today, sub["start_date"]))
    row["coming"] = [t for t in row["all_terms"] if t["effective_from"] > max(today, sub["start_date"])]
    row["away"] = [p for p in row["pauses"] if p["to_date"] is None or p["to_date"] >= today]
    first, last = msub.month_of(None, today)
    bill = (_bill_summary(first, last, sub["customer_id"]) or [msub.bill_totals(0, 0, 0, 0)])[0]
    return {"r": row, "earliest": today, "bill": bill, "month": first.strftime("%Y-%m"), "pay_modes": msub.PAY_MODES,
            "back_url": url_for("farm_milk_customers", open=sid)}


@app.route("/farm/milk/customers/<int:sid>/panel")
@login_required("admin")
def farm_milk_panel(sid):
    """One customer's sheet on the Customers tab, as an HTML piece the page loads into its side sheet: the plan, the
    month calendar, the forms to change, pause or stop it, and a payment."""
    return render_template("_milk_farm_panel.html", **_panel_context(sid))


@app.route("/farm/milk/bills")
@login_required("admin")
def farm_milk_bills():
    """Every customer's bill for a month: litres, this month's charges, paid, balance; payments inline."""
    today = farm_today()
    first, last = msub.month_of(request.args.get("month"), today)
    settle_deliveries(today)
    rows = _bill_summary(first, last)
    total = msub.bill_totals(*(sum((r[k] for r in rows), Decimal(0)) for k in ("opening", "milk", "products", "paid")))
    prev, nxt = _month_links(first)
    return render_template("milk_farm_bills.html", tab="bills", rows=rows, total=total,
                           litres=sum((r["litres"] for r in rows), Decimal(0)), first=first, prev=prev,
                           nxt=nxt if nxt <= today else None, pay_modes=msub.PAY_MODES)


@app.route("/farm/milk/settings", methods=["GET", "POST"])
@login_required("admin")
def farm_milk_settings():
    """The price per litre of each milk today, each in a box to change from a date; the history below. And the
    cutoff: until when customers can change tomorrow's milk (POST: 12:00 to 23:30, in steps of 5 minutes)."""
    errors, typed = {}, None
    if request.method == "POST":
        typed = (request.form.get("cutoff") or "").strip()
        cutoff = msub.parse_cutoff(typed)
        if cutoff is None:
            errors["cutoff"] = tr("Choose a time from 12:00 noon to 11:30 PM, in steps of 5 minutes.")
        else:
            _timed(lambda: get_db().execute(  # settings has no id column: not through ex()
                "INSERT INTO settings (key, value) VALUES ('milk_cutoff', %s) ON CONFLICT (key) DO UPDATE"
                " SET value=EXCLUDED.value", (cutoff.strftime("%H:%M"),)))
            g.pop("milk_cutoff", None)
            flash(tr("Cutoff saved: changes for tomorrow close at {time}.", time=cutoff_text()), "ok")
            return redirect(url_for("farm_milk_settings"))
    products, today = milk_products(active_only=False), farm_today()
    history = q("SELECT mp.*, u.full_name AS by_name FROM milk_prices mp LEFT JOIN users u ON u.id=mp.created_by"
                " ORDER BY mp.effective_from DESC, mp.id DESC")
    prices = _price_history([p["id"] for p in products])
    current = {p["id"]: msub.price_on(prices[p["id"]], today) for p in products}
    # a price from a past date waiting for "Save again": that milk's form shows the date and price asked about
    ask = None
    a_price, a_start = msub.parse_money(request.args.get("price", "")), parse_date(request.args.get("start"))
    if request.args.get("ask", type=int) in prices and a_price is not None and a_start is not None:
        ask = {"pid": request.args.get("ask", type=int), "price": f"{a_price:.2f}", "start": a_start,
               "confirm": _price_confirm(a_start, a_price)}
    return render_template("milk_farm_settings.html", tab="settings", products=products, history=history,
                           current=current, names={p["id"]: p["name"] for p in products}, errors=errors, ask=ask,
                           price_max=MILK_PRICE_MAX - Decimal("0.01"),
                           cutoff_value=typed if typed is not None else milk_cutoff().strftime("%H:%M"))


# approved one-time milk for a day as {milk: litres as text}: one value, so the dashboard reads it in a statement it
# sends anyway (its order counts)
_ONCE_LITRES_SQL = ("(SELECT COALESCE(json_object_agg(x.milk, x.litres::text), '{}') FROM (SELECT p.name AS milk,"
                    " SUM(i.qty) AS litres FROM orders o JOIN order_items i ON i.order_id=o.id JOIN products p ON"
                    " p.id=i.product_id WHERE o.milk_slot IS NOT NULL AND o.status IN ('Confirmed', 'Delivered')"
                    " AND o.expected_delivery=%s AND p.category='Milk' GROUP BY p.name) x)")


def milk_dashboard(today, admin, once):
    """The dashboard's milk tile: tomorrow's litres by milk, subscriptions and approved one-time milk (`once`:
    {milk: litres} from _ONCE_LITRES_SQL); for the admin also requests, complaints and dues."""
    by_milk = {}
    for r in milk_plan(today + timedelta(days=1)):
        if r["qty"] > 0:
            by_milk[r["sub"]["milk"]] = by_milk.get(r["sub"]["milk"], Decimal(0)) + r["qty"]
    for milk, litres in once.items():
        by_milk[milk] = by_milk.get(milk, Decimal(0)) + Decimal(litres)
    card = {"litres": sum(by_milk.values(), Decimal(0)), "by_milk": sorted(by_milk.items())}
    if admin:
        settle_deliveries(today)
        first, last = msub.month_of(None, today)
        card["requests"], card["complaints"] = milk_waiting(today)
        card["dues"] = sum((r["due"] for r in _bill_summary(first, last) if r["due"] > 0), Decimal(0))
    return card


# ---------------------------------------------------------------- Hindu calendar

@app.route("/calendar")
@login_required()
def calendar():
    today = farm_today()
    year = request.args.get("year", type=int) or panchang.year_for(today)
    year = min(max(year, 1900), 2100)
    months = panchang.lunar_months(year)
    sel = request.args.get("m", type=int)
    if sel is None:
        cur = panchang.month_of(today)
        sel = next((i for i, m in enumerate(months) if cur and m["start_dt"] == cur["start_dt"]), 0)
    sel = min(max(sel, 0), len(months) - 1)
    month = months[sel]
    days = [panchang.day_info(d) for d in panchang.month_days(month)]
    events = {}
    if current_user()["role"] in FARM and days:
        lo, hi = days[0]["date"].isoformat(), days[-1]["date"].isoformat()
        for r in q("SELECT v.next_due d, c.tag_no, v.vaccine FROM vaccinations v JOIN cattle c ON c.id=v.cattle_id"
                   f" WHERE v.next_due BETWEEN %s AND %s AND NOT {_VACC_GIVEN_LATER}", (lo, hi)):
            # events are worded in the template, so typed text in them can be shown in Marathi
            events.setdefault(r["d"].isoformat(), []).append({"kind": "vaccine", "tag": r["tag_no"],
                                                              "what": r["vaccine"]})
        for r in q("SELECT b.expected_calving d, c.tag_no FROM breedings b JOIN cattle c ON c.id=b.cattle_id"
                   " WHERE b.actual_calving IS NULL AND b.pregnancy<>'Not pregnant'"
                   " AND b.expected_calving BETWEEN %s AND %s", (lo, hi)):
            events.setdefault(r["d"].isoformat(), []).append({"kind": "calving", "tag": r["tag_no"]})
        scope, scope_args = _task_scope()  # staff: only their own tasks
        for t in _task_rows(f"t.due_date BETWEEN %s AND %s AND {scope}", (lo, hi, *scope_args)):
            events.setdefault(t["due_date"].isoformat(), []).append(
                {"kind": "done" if t["status"] == "Done" else "task", "what": t["title"],
                 "herd": bool(t["all_animals"]), "tags": t["tags"]})
    # Shaka and (Chaitradi) Vikram Samvat years both begin at Chaitra
    overview = []
    for m in months:
        ds = panchang.month_days(m)
        info = [panchang.day_info(d) for d in ds]
        # a tithi can be skipped (kshaya) when it starts and ends between two sunrises
        purnima = next((i["date"] for i in info if i["tithi"] == "Purnima"),
                       max((i["date"] for i in info if i["paksha"] == "Shukla"), default=None))
        first = ds[0] if info[0]["tithi"] == "Pratipada" else ds[0] - timedelta(days=1)
        overview.append({"first": first, "start": ds[0], "last": ds[-1], "purnima": purnima})  # start..last: its days
    return render_template("calendar.html", months=months, overview=overview, sel=sel, month=month, days=days, year=year,
                           shaka=year - 78, vikram=year + 57, events=events, nakshatras=panchang.NAKSHATRAS,
                           lead_blanks=days[0]["date"].weekday() if days else 0, location=panchang.LOCATION)


@app.route("/calendar/nakshatras")
@login_required()
def nakshatras():
    rows = []
    for i, n in enumerate(panchang.NAKSHATRAS):
        start = i * panchang.NAK_SPAN
        rows.append({"no": i + 1, "name": n[0], "dev": n[1], "lord": n[2], "deity": n[3], "symbol": n[4],
                     "rashi": panchang.RASHIS[int(start // 30)],
                     "from": f"{int(start)}°{round((start % 1) * 60):02d}′",
                     "to": f"{int(start + panchang.NAK_SPAN)}°{round(((start + panchang.NAK_SPAN) % 1) * 60):02d}′"})
    return render_template("nakshatras.html", rows=rows, today=panchang.day_info(farm_today()))


# ---------------------------------------------------------------- dashboard

@app.route("/dashboard")
@login_required(*FARM)
def dashboard():
    """The counts, then today's work (breeding reminders, tasks) and what is coming up (calvings, vaccines), then
    the 14-day milk chart and the recent events. Farm staff only: customers are sent to the shop."""
    t = farm_today()
    days = [(t - timedelta(days=i)) for i in range(13, -1, -1)]
    user = current_user()
    scope, scope_args = _task_scope()
    # the page's own reads go together in one round trip, so it holds its database connection for less time
    (counts, orders, vacc_due, calvings, recent, by_day, task_counts, task_rows, nk_rows, stage_counts) = q_many(
        ("SELECT COUNT(*) AS active, COUNT(*) FILTER (WHERE sex='Female') AS female,"
         " COUNT(*) FILTER (WHERE nakshatra IS NULL) AS nk_missing,"
         " (SELECT COALESCE(SUM(litres),0) FROM milk_records WHERE date=%s) AS milk_today,"
         " (SELECT COALESCE(SUM(litres),0) FROM milk_records WHERE date>=%s) AS milk_month"
         " FROM cattle WHERE status='Active'", (t, t.replace(day=1))),
        # orders waiting for a decision, and confirmed orders whose delivery day is today or has passed
        # and, for the milk tile, tomorrow's approved one-time milk
        ("SELECT COUNT(*) FILTER (WHERE status='Pending') AS pending_orders,"
         " COUNT(*) FILTER (WHERE status='Confirmed' AND expected_delivery<=%s) AS deliveries_due,"
         f" {_ONCE_LITRES_SQL} AS once_milk FROM orders", (t, t + timedelta(days=1))),
        ("SELECT v.id, v.cattle_id, v.vaccine, v.next_due, c.tag_no FROM vaccinations v"
         f" JOIN cattle c ON c.id=v.cattle_id WHERE c.status='Active' AND v.next_due<=%s AND NOT {_VACC_GIVEN_LATER}"
         " ORDER BY v.next_due LIMIT 8", (t + timedelta(days=VACC_DUE_SOON_DAYS),)),
        # due in the next 30 days, or due already and not yet recorded as calved
        ("SELECT b.cattle_id, b.expected_calving, c.tag_no FROM breedings b JOIN cattle c ON c.id=b.cattle_id"
         " WHERE c.status='Active' AND b.pregnancy='Confirmed' AND b.actual_calving IS NULL"
         " AND b.expected_calving<=%s ORDER BY b.expected_calving LIMIT 8", (t + timedelta(days=30),)),
        # the latest events of every kind in one list, newest first: health, vaccine given, service, calving
        # (feeding and milk are daily routine and have their own pages)
        ("SELECT e.*, c.tag_no FROM ("
         " SELECT date AS d, id, cattle_id, 'health' AS kind, kind AS what, diagnosis AS detail FROM health_records"
         " UNION ALL SELECT date_given, id, cattle_id, 'vaccine', vaccine, NULL FROM vaccinations"
         " UNION ALL SELECT date, id, cattle_id, 'service', method, bull_or_semen FROM breedings"
         " UNION ALL SELECT actual_calving, id, cattle_id, 'calving', NULL, calf_tag FROM breedings"
         "  WHERE actual_calving IS NOT NULL"
         ") e JOIN cattle c ON c.id=e.cattle_id WHERE e.d<=%s ORDER BY e.d DESC, e.id DESC LIMIT 10", (t,)),
        ("SELECT date, SUM(litres) l FROM milk_records WHERE date>=%s GROUP BY date", (days[0],)),
        # tasks: the admin sees everyone's (what waits for review, what nobody has yet); staff only their own
        ("SELECT COUNT(*) FILTER (WHERE status=%s) AS review, COUNT(*) FILTER (WHERE status=%s) AS to_assign,"
         " COUNT(*) FILTER (WHERE status IN (%s, %s)) AS my_open, COUNT(*) FILTER (WHERE status=%s) AS rework"
         f" FROM tasks t WHERE {scope}",
         (taskflow.SUBMITTED, taskflow.UNASSIGNED, taskflow.ASSIGNED, taskflow.REWORK, taskflow.REWORK, *scope_args)),
        # this week's tasks not yet approved; for staff also everything sent back to them, whatever its date
        _task_rows_sql(f"t.status<>'Done' AND {scope} AND (t.due_date<=%s OR t.status=%s)",
                       (*scope_args, t + timedelta(days=7), taskflow.REWORK if user["role"] == "staff" else "")),
        (_NAKSHATRA_COUNTS_SQL, ()),
        _stage_counts_sql(""))
    counts = counts[0]
    nk_missing = counts.pop("nk_missing")
    once = orders[0].pop("once_milk")
    stats = {**counts, **orders[0], **task_counts[0]}
    # one list, soonest first: vaccines due in 14 days and calvings in 30 (at most 8 of each, from the queries)
    upcoming = sorted([{"due": v["next_due"], "cattle_id": v["cattle_id"], "tag_no": v["tag_no"], "what": v["vaccine"],
                        "kind": "vaccine", "id": v["id"]} for v in vacc_due]
                      + [{"due": b["expected_calving"], "cattle_id": b["cattle_id"], "tag_no": b["tag_no"],
                          "what": "Calving", "kind": "calving"} for b in calvings],
                      key=lambda u: (u["due"], u["tag_no"]))
    by_day = {r["date"]: r["l"] for r in by_day}  # keyed by date objects
    milk = [{"d": d, "l": by_day.get(d, 0)} for d in days]
    # Nakshatra cattle: the wheel of active animals, each segment opening the register filtered to it
    nk_counts = nak.counts_by_key(nk_rows)
    return render_template("dashboard.html", stats=stats, milk_card=milk_dashboard(t, user["role"] == "admin", once), counts=stage_counts[0], upcoming=upcoming, recent=recent,
                           milk=milk, milk_max=max([x["l"] for x in milk] + [1]), pt=panchang.day_info(t),
                           task_rows=task_rows, breeding_rows=breeding_reminders(t),
                           wheel=nakshatra_wheel(nk_counts, lambda k: url_for("cattle_list", nakshatra=k)),
                           nk_with=len(nk_counts), nk_missing=nk_missing)


# ---------------------------------------------------------------- analytics (the admin: sales and cattle, one screen)
# The numbers are worked out in services/analytics.py, one JSON for the whole page; money from the bills' own
# functions, so the totals match the Bills tab. Kept 60 seconds per period (analytics.cached).

@app.route("/admin/analytics")
@login_required("admin")
def admin_analytics():
    """The page; its numbers come from analytics.json. The tiles' links are drawn here for the default period, so
    they work before (and without) the script, which changes them with the period."""
    today = farm_today()
    return render_template("analytics.html", default_period=analytics.DEFAULT_PERIOD,
                           kpi_links=_kpi_links(analytics.period(analytics.DEFAULT_PERIOD, today)))


def _kpi_links(p):
    """Where each Analytics tile goes, for the period p (the same days as its number)."""
    start, end = p["start"], p["end"]
    bills = url_for("farm_milk_bills", month=end.strftime("%Y-%m"))
    return {"sales": bills, "milk_sold": bills, "outstanding": bills,
            "customers": url_for("farm_milk_customers", status="Active"),
            "produced": url_for("records", kind="milk", **{"from": start.isoformat(), "to": end.isoformat()}),
            "herd": url_for("cattle_list")}


def _analytics_report(p, today):
    settle_deliveries(today)  # as the Bills tab does: days nobody marked are billed first
    due = lambda rows: sum((r["due"] for r in rows), Decimal(0))  # noqa: E731
    sql, args = _cattle_query("Active", "")
    return analytics.report(
        q, p, cattle_sql=sql, cattle_args=args, today=today,
        outstanding_now=due(_bill_summary(p["start"], p["end"])),
        reminder_kinds=[r["kind"] for r in breeding_reminders(today)],
        unpaid=analytics.unpaid_from_bills(_bill_summary(today - timedelta(days=analytics.UNPAID_DAYS), today)),
        vacc_due_by=today + timedelta(days=VACC_DUE_SOON_DAYS), vacc_given_later=_VACC_GIVEN_LATER)


def _analytics_links(data, p, today):
    """The cached report in the visitor's language, with the address each tile, bar, row and name opens."""
    data = copy.deepcopy(data)
    start, end = p["start"], p["end"]
    month = end.strftime("%Y-%m")
    fmt = {"day": "%d %b", "week": "%d %b", "month": "%b %Y"}[p["bucket"]]
    data["labels"] = [fdate(date.fromisoformat(b[0]), fmt) for b in data["buckets"]]
    data["range_text"] = tr("{start} to {end}", start=fdate(start), end=fdate(end))
    data["prev_text"] = tr("{start} to {end}", start=fdate(p["prev_start"]), end=fdate(p["prev_end"]))
    for k, href in _kpi_links(p).items():
        data["kpis"][k]["href"] = href
    for sl in data["charts"]["slices"]:
        sl["label"] = data_text(sl["label"]) if sl["kind"] == "milk" else tr(sl["label"])
    for b in data["charts"]["herd"]["breeds"]:
        b["breed"] = data_text(b["breed"])
    data["charts"]["herd"]["links"] = {k: url_for("cattle_list", stage=k) for k in analytics.STAGE_KEYS}
    for rows in [data["top"]["customers"], *data["top"]["by_slice"].values()]:
        for c in rows:
            c["href"] = (url_for("milk_bill_admin", uid=c["uid"], month=month) if c["milk"]
                         else url_for("manage_orders", q=c["name"]))
            c["name"] = data_name(c["name"])
    for c in data["top"]["cows"]:
        c["href"] = url_for("cattle_profile", cid=c["id"])
        c["name"] = data_name(c["name"]) if c["name"] else ""
    where = {"calvings": url_for("cattle_list", stage="pregnant"), "heats": url_for("dashboard") + "#breeding-title",
             "complaints": url_for("farm_milk"), "preg_checks": url_for("dashboard") + "#breeding-title",
             "vaccines": url_for("dashboard") + "#upcoming-title",
             "sick": url_for("records", kind="health",
                             **{"from": (today - timedelta(days=analytics.SICK_DAYS - 1)).isoformat()}),
             "unpaid": url_for("farm_milk_bills")}
    for a in data["attention"]:
        a["href"] = where[a["key"]]
        if "amount" in a:
            a["amount_fmt"] = analytics.inr(a["amount"])
    return data


@app.route("/admin/analytics.json")
@login_required("admin")
@db_limits(page=30)  # many reads, none long: a long period on a big farm takes about 12 s in all
def admin_analytics_json():
    """Every number of the Analytics page for ?period= (a chip) or ?period=custom&from=&to=, in one answer."""
    today, began = farm_today(), time.perf_counter()
    p = analytics.period(request.args.get("period"), today, parse_date(request.args.get("from")),
                         parse_date(request.args.get("to")))
    data, hit = analytics.cached((p["key"], p["start"], p["end"], today), lambda: _analytics_report(p, today))
    data = _analytics_links(data, p, today)
    data.update(cached=hit, ms=round((time.perf_counter() - began) * 1000))
    return data


def _error_chain(e):
    """The error and what led to it, first line of each: "PoolTimeout: ... <- OperationalError: server closed..."."""
    parts, seen = [], set()
    while e is not None and id(e) not in seen and len(parts) < 5:
        seen.add(id(e))
        text = str(e).strip().splitlines()
        parts.append(f"{type(e).__name__}: {text[0]}" if text else type(e).__name__)
        e = e.__cause__ or e.__context__
    return " <- ".join(parts)


@app.errorhandler(psycopg_pool.PoolTimeout)
@app.errorhandler(psycopg.OperationalError)
def db_busy(e):
    """No connection to the database within POOL_WAIT_SECONDS, or it dropped: a friendly page, not a bare 500.
    The connection (if any) goes back to the pool, which replaces broken ones, so the next request just works."""
    took = time.perf_counter() - g.get("started", time.perf_counter())
    app.logger.warning("database busy or unreachable: %s %s after %.1f s%s: %s; pool %s", request.method,
                       request.path, took, f" (time limit reached {g.db_cut}x)" if g.get("db_cut") else "",
                       _error_chain(e), pool.get_stats())
    g.db_down = True
    db = g.pop("db", None)
    if db is not None:
        _give_back(db)
    if request.method == "POST" and g.get("saving"):
        # the database may have saved it just before the connection was lost: never say that nothing was saved
        message = tr("We could not confirm that this was saved. Please check before trying again.")
    else:
        message = tr("The farm app is busy, please try again in a moment.")
    if _wants_json():
        resp = flask.jsonify({"ok": False, "message": message})
    else:
        resp = flask.make_response(flask.render_template("error.html", code=503, msg=message))
    resp.status_code = 503
    resp.headers["Retry-After"] = str(POOL_WAIT_SECONDS)
    return resp


@app.errorhandler(500)
def server_error(e):
    """A bug: logged with its cause, and the app's own page in the visitor's language instead of the bare server text.
    Drawn like the busy page, without the database (it may be why the bug happened): no user, menu counts,
    settings or data translations are read; the language comes from its cookie."""
    cause = getattr(e, "original_exception", None) or e
    app.logger.error("unexpected error: %s %s: %s", request.method, request.path, _error_chain(cause),
                     exc_info=(type(cause), cause, cause.__traceback__))
    g.db_down = True
    msg = tr("Something went wrong on our side. Please go back and try again; if it happens again, tell the farm.")
    if _wants_json():
        return flask.jsonify({"ok": False, "message": msg}), 500
    return render_template("error.html", code=500, msg=msg), 500


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, msg=tr("You don't have access to this page.")), 403


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", code=413, msg=tr("The file is too big: the limit is 5 MB.")), 413


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, msg=tr("Page not found.")), 404


@app.errorhandler(psycopg.errors.DataError)
def bad_value(e):
    # e.g. a date or number typed by hand that PostgreSQL can't read; SQLite used to store it as text
    return render_template("error.html", code=400, msg=tr("Some of the values entered are not valid. "
                                                          "Please go back and check dates and numbers.")), 400


init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=bool(os.environ.get("DEBUG")))
