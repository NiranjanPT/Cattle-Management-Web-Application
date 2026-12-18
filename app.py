"""VrushaA2 Dairy Tech: the company website and a cattle management web application (Flask + PostgreSQL)."""
import atexit
import io
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from zoneinfo import ZoneInfo

import flask
import psycopg
from dotenv import load_dotenv
from flask import (Flask, abort, flash, g, has_request_context, redirect, request, send_file, session,
                   url_for)
from werkzeug.exceptions import HTTPException
from itsdangerous import BadSignature, URLSafeTimedSerializer
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import i18n
import panchang
from services import breeding, bulk_io
from services import nakshatra as nak
from services import tasks as taskflow

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
TIMEZONE = "Asia/Kolkata"  # order times and "this month" are counted in farm time


def farm_today():
    """Today's date at the farm (India time). The server may run in UTC, a day behind until 5:30 AM IST."""
    return datetime.now(ZoneInfo(TIMEZONE)).date()

load_dotenv(os.path.join(BASE_DIR, ".env"))  # real environment variables win over .env


def _env(name):
    if not os.environ.get(name):
        raise SystemExit(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return os.environ[name]


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # photo uploads and import files
app.secret_key = _env("SECRET_KEY")
# Log out after an hour without a click. Every request restarts the hour, and Flask also refuses
# a login cookie older than this, so a browser that restores its tabs cannot keep someone signed in.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=1)

# ---------------------------------------------------------------- database


def _configure(conn):
    # set_config, not SET: SET cannot take a bound parameter
    conn.execute("SELECT set_config('TimeZone', %s, false)", (TIMEZONE,))


# Autocommit: each q()/ex() stands alone; group statements with `with get_db().transaction():`.
# prepare_threshold=None because Neon's pooled endpoint (PgBouncer) can't keep prepared statements.
# check_connection replaces connections that died while Neon's compute was asleep.
pool = ConnectionPool(_env("DATABASE_URL"), min_size=1, max_size=int(os.environ.get("DB_POOL_SIZE", 5)),
                      kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": None},
                      configure=_configure, check=ConnectionPool.check_connection, open=True)
atexit.register(pool.close)


def get_db():
    if "db" not in g:
        g.db = pool.getconn()
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        pool.putconn(db)


def q(sql, args=(), one=False):
    db = get_db()
    in_transaction = db.info.transaction_status != psycopg.pq.TransactionStatus.IDLE
    try:
        rows = db.execute(sql, args).fetchall()
    except psycopg.OperationalError:
        # Neon occasionally drops a connection mid-query. A read outside a transaction is
        # safe to repeat once on a fresh connection; writes (ex) are never retried.
        if in_transaction:
            raise
        pool.putconn(g.pop("db"))  # the pool discards it if it is no longer usable
        rows = get_db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows


def ex(sql, args=()):
    """Run an INSERT, UPDATE or DELETE. An INSERT returns the new row's id."""
    insert = sql.lstrip().upper().startswith("INSERT")
    if insert and "RETURNING" not in sql.upper():
        sql += " RETURNING id"
    cur = get_db().execute(sql, args)
    return cur.fetchone()["id"] if insert else None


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
    if uid is None:
        return None
    if "user" not in g:
        g.user = q("SELECT * FROM users WHERE id=%s AND active=1", (uid,), one=True)
    return g.user


def login_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            user = current_user()
            if user is None:
                return redirect(url_for("login", next=request.path))
            if roles and user["role"] not in roles:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


FARM = ("admin", "staff")


@app.before_request
def csrf_protect():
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


app.jinja_env.globals.update(_=tr, LANGS=i18n.LANGS, BRAND=i18n.BRAND, COMPANY=i18n.COMPANY,
                             TAGLINE=i18n.TAGLINE, NAKSHATRAS=nak.NAKSHATRAS, nakshatra_name=nak.name)

# Text people type (animal names, notes, product names...) is stored as typed. In Marathi it is shown
# machine-translated (i18n.machine_translate), each text once: the result is kept in text_translations.
DATA_TRANSLATION = os.environ.get("DATA_TRANSLATION", "on") != "off"
_translation_paused_until = 0.0  # after a failed attempt, so a slow or unreachable service doesn't slow pages


def _saved_translations():
    """English -> Marathi for typed text, read once per request; None before `alembic upgrade head`."""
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


def _translate_new(texts):
    """Translate texts no page has needed before and save them. True if any were saved."""
    global _translation_paused_until
    if not DATA_TRANSLATION or time.monotonic() < _translation_paused_until:
        return False
    found = i18n.machine_translate(sorted(texts)[:40], "mr", email=os.environ.get("MYMEMORY_EMAIL") or None)
    if not found:
        _translation_paused_until = time.monotonic() + 600
        return False
    with get_db().cursor() as cur:
        cur.executemany("INSERT INTO text_translations (source, lang, translated) VALUES (%s, 'mr', %s)"
                        " ON CONFLICT DO NOTHING", list(found.items()))
    g.pop("mr_saved", None)
    return True


def render_template(name, **context):
    """flask.render_template; a Marathi page showing newly typed text is drawn again once it is translated."""
    page = flask.render_template(name, **context)
    missing = g.pop("mr_missing", None)
    if missing and _translate_new(missing):
        page = flask.render_template(name, **context)
    return page


@app.route("/lang/<code>")
def set_lang(code):
    nxt = request.args.get("next", "")
    resp = redirect(nxt if nxt.startswith("/") and not nxt.startswith(("//", "/\\")) else url_for("index"))
    if code in i18n.LANGS:
        resp.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax", httponly=True)
    return resp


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
    user = current_user()
    # for the menu: the tasks waiting for this user (the admin: to review or to assign; staff: their own sent
    # back, or due today or overdue), and orders nobody has dealt with yet (a green count)
    tasks_due = new_orders = 0
    if user and user["role"] == "admin":
        tasks_due = q("SELECT COUNT(*) AS n FROM tasks WHERE status IN (%s, %s)",
                      (taskflow.SUBMITTED, taskflow.UNASSIGNED), one=True)["n"]
    elif user and user["role"] == "staff":
        tasks_due = q("SELECT COUNT(*) AS n FROM tasks WHERE assigned_to=%s AND (status=%s"
                      " OR (status=%s AND due_date<=%s))",
                      (user["id"], taskflow.REWORK, taskflow.ASSIGNED, farm_today()), one=True)["n"]
    if user and user["role"] in FARM:
        new_orders = q("SELECT COUNT(*) AS n FROM orders WHERE status='Pending'", one=True)["n"]
    return {"user": user, "csrf_token": session.get("csrf", ""), "tasks_due": tasks_due, "new_orders": new_orders,
            "home_delivery": home_delivery(),
            "cart_count": sum(cart.values()) if cart else 0, "today": farm_today(), "lang": lang()}


# ---------------------------------------------------------------- where each page sits: Back button and breadcrumbs

SITE_PAGES = {"site_about": "About us", "site_nakshatra": "Nakshatra cattle", "site_products": "Products",
              "site_order": "How to order", "site_contact": "Contact"}
TOP_PAGES = {"index", "website", "login", "dashboard"}  # no Back button on these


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
    return tr({"index": "Home", "website": "Home", "dashboard": "Dashboard", "cattle_list": "Cattle", "tasks": "Tasks",
               "products": "Products and stock", "manage_orders": "Customer orders", "users": "Users",
               "calendar": "Calendar", "shop": "Shop", "my_orders": "My orders", "login": "Log in",
               "import_page": "Import from a file", **SITE_PAGES}.get(ep, ep))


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


app.jinja_env.globals.update(page_url=page_url, page_numbers=page_numbers)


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

def nakshatra_counts():
    """Active animals in each nakshatra, cows and bulls apart, in one query: {key: {"Female": n, "Male": n}}."""
    return nak.counts_by_key(q("SELECT nakshatra, sex, COUNT(*) AS n FROM cattle WHERE status='Active'"
                               " AND nakshatra IS NOT NULL GROUP BY nakshatra, sex"))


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
    animals = q("SELECT tag_no, name, photo, breed, sex FROM cattle WHERE status='Active' AND nakshatra=%s"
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
                           products=q("SELECT * FROM products WHERE active=1 ORDER BY category, name"))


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
            session["user_id"] = user["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("index"))
        flash(tr("Wrong username or password, or the account is disabled."), "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    session.pop("cart", None)
    return redirect(url_for("login"))


PINCODE = re.compile(r"[1-9][0-9]{5}")  # an Indian pincode: 6 digits, not starting with 0


def _address(f, required):
    """(address, city, pincode, problem) from a form. The city is tidied ("navi mumbai" -> "Navi Mumbai"),
    the pincode must be 6 digits. `required`: a customer needs all three, for delivery and for the filters."""
    address = (f.get("address") or "").strip() or None
    city = " ".join((f.get("city") or "").split()) or None
    if city and city.isascii():
        city = city.title()
    pincode = re.sub(r"\s", "", f.get("pincode") or "") or None
    problem = None
    if required and not (address and city and pincode):
        problem = tr("Please enter your address, city and pincode.")
    elif pincode and not PINCODE.fullmatch(pincode):
        problem = tr("The pincode must be 6 digits, like 416416.")
    return address, city, pincode, problem


@app.route("/register", methods=["GET", "POST"])
def register():
    """Self sign-up creates a customer account for the shop."""
    if request.method == "POST":
        f = request.form
        address, city, pincode, problem = _address(f, required=True)
        if len(f["password"]) < 6:
            flash(tr("Password must be at least 6 characters."), "error")
        elif q("SELECT 1 FROM users WHERE username=%s", (f["username"].strip(),)):
            flash(tr("That username is taken."), "error")
        elif problem:
            flash(problem, "error")
        else:
            uid = ex("INSERT INTO users (username, password_hash, full_name, phone, email, address, city, pincode,"
                     " role) VALUES (%s,%s,%s,%s,%s,%s,%s,%s, 'customer')",
                     (f["username"].strip(), generate_password_hash(f["password"]), f["full_name"].strip(),
                      f.get("phone"), f.get("email"), address, city, pincode))
            session["user_id"] = uid
            flash(tr("Welcome! Your account is ready."), "ok")
            return redirect(url_for("shop"))
    return render_template("register.html", form=request.form)


@app.route("/profile", methods=["GET", "POST"])
@login_required()
def profile():
    user = current_user()
    if request.method == "POST":
        f = request.form
        address, city, pincode, problem = _address(f, required=user["role"] == "customer")
        if problem:
            flash(problem, "error")
            return redirect(url_for("profile"))
        ex("UPDATE users SET full_name=%s, phone=%s, email=%s, address=%s, city=%s, pincode=%s WHERE id=%s",
           (f["full_name"], f.get("phone"), f.get("email"), address, city, pincode, user["id"]))
        if f.get("new_password"):
            if not check_password_hash(user["password_hash"], f.get("old_password", "")):
                flash(tr("Current password is wrong; password not changed."), "error")
                return redirect(url_for("profile"))
            if len(f["new_password"]) < 6:
                flash(tr("New password must be at least 6 characters."), "error")
                return redirect(url_for("profile"))
            ex("UPDATE users SET password_hash=%s WHERE id=%s",
               (generate_password_hash(f["new_password"]), user["id"]))
        flash(tr("Profile saved."), "ok")
        return redirect(url_for("profile"))
    return render_template("profile.html")


# ---------------------------------------------------------------- admin: users

@app.route("/admin/users")
@login_required("admin")
def users():
    role, s = request.args.get("role", ""), request.args.get("q", "").strip()
    city, pin = _place_filters()
    sort = request.args.get("sort", "") if request.args.get("sort") in USER_SORTS else ""
    sql, args = "SELECT * FROM users WHERE TRUE", []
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


# the Users list's sort orders: (label, ORDER BY)
USER_SORTS = {"": ("Role and name", "role, full_name"), "name": ("Name", "lower(full_name)"),
              "city": ("City", "lower(city) NULLS LAST, lower(full_name)"),
              "pincode": ("Pincode", "pincode NULLS LAST, lower(full_name)"),
              "new": ("Newest first", "created_at DESC"), "old": ("Oldest first", "created_at")}


@app.route("/admin/users/new", methods=["GET", "POST"])
@app.route("/admin/users/<int:uid>/edit", methods=["GET", "POST"])
@login_required("admin")
def user_form(uid=None):
    u = q("SELECT * FROM users WHERE id=%s", (uid,), one=True) if uid else None
    if uid and not u:
        abort(404)
    if request.method == "POST":
        f = request.form
        # admins add farm staff (customers sign up themselves); an existing account's role can be changed
        role = (f.get("role") if f.get("role") in ("admin", "staff", "customer") else u["role"]) if u else "staff"
        active = 1 if f.get("active") else 0
        if u and u["id"] == current_user()["id"] and (role != "admin" or not active):
            flash(tr("You cannot remove your own admin access."), "error")
            return redirect(request.url)
        clash = q("SELECT id FROM users WHERE username=%s AND id<>%s", (f["username"].strip(), uid or 0))
        address, city, pincode, problem = _address(f, required=False)
        if clash:
            flash(tr("That username is taken."), "error")
        elif not u and len(f.get("password", "")) < 6:
            flash(tr("Password must be at least 6 characters."), "error")
        elif problem:
            flash(problem, "error")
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
    return render_template("user_form.html", u=u)


@app.route("/admin/users/<int:uid>/password", methods=["POST"])
@login_required("admin")
def user_password(uid):
    """An admin sets a new password for a staff member who forgot theirs. Customers' and admins' are their own."""
    u = q("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    if u["role"] != "staff":
        abort(403)
    pw, again = request.form.get("new_password", ""), request.form.get("confirm_password", "")
    if len(pw) < 6:
        flash(tr("New password must be at least 6 characters."), "error")
    elif pw != again:
        flash(tr("The two passwords do not match."), "error")
    else:
        ex("UPDATE users SET password_hash=%s WHERE id=%s", (generate_password_hash(pw), uid))
        flash(tr("Password reset for {name}. Give them the new password; they can change it on My profile.",
                 name=data_text(u["full_name"])), "ok")
    return redirect(url_for("user_form", uid=uid))


@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def user_delete(uid):
    u = q("SELECT * FROM users WHERE id=%s", (uid,), one=True) or abort(404)
    orders = q("SELECT COUNT(*) AS n FROM orders WHERE user_id=%s", (uid,), one=True)["n"]
    if uid == current_user()["id"]:
        flash(tr("You cannot remove your own account."), "error")
    elif orders:
        # orders keep the customer's name and address, so the sales history stays complete
        flash(tr("{name} has {n} orders, so the account is kept for the order history. "
                 "Untick 'Account active' to stop them logging in.", name=data_text(u["full_name"]), n=orders),
              "error")
        return redirect(url_for("user_form", uid=uid))
    else:
        with get_db().transaction():
            unassign_tasks_of(uid)  # their open tasks go back to To assign; the others keep their history
            ex("DELETE FROM users WHERE id=%s", (uid,))
        flash(tr("{name} removed.", name=data_text(u["full_name"])), "ok")
    return redirect(url_for("users"))


# ---------------------------------------------------------------- cattle

GENETICS_FIELDS = ["breed_purity", "cross_percent", "a2_status", "a2_test_date", "a2_test_lab", "inaph_id",
                   "registration_no"]
CATTLE_FIELDS = ["tag_no", "name", "species", "breed", "sex", "dob", "nakshatra", "color", "weight_kg", "source",
                 "purchase_date", "purchase_price", "dam_id", "sire", "status", "notes", *GENETICS_FIELDS]
SPECIES = ["Cow", "Buffalo", "Bull", "Ox", "Calf", "Heifer"]
BREEDS = ["Gir", "Sahiwal", "Red Sindhi", "Tharparkar", "Khillar", "Deoni", "Kankrej", "Ongole",
          "Hallikar", "HF Cross", "Jersey Cross", "Murrah", "Mehsana", "Jaffarabadi", "Pandharpuri", "Other"]
PURITY = ["Pure", "Cross"]
A2_STATUSES = ["A2A2", "A1A2", "A1A1", "Not tested"]


def _genetics(vals):
    """Tidy the Genetics box of the cattle form in place; returns a problem to show, or None."""
    vals["breed_purity"] = vals["breed_purity"] if vals["breed_purity"] in PURITY else None
    vals["a2_status"] = vals["a2_status"] if vals["a2_status"] in A2_STATUSES else None
    if vals["breed_purity"] != "Cross":
        vals["cross_percent"] = None  # a cross % only means something for a cross-bred animal
    elif vals["cross_percent"] is not None:
        try:
            pct = Decimal(vals["cross_percent"])
        except ArithmeticError:
            pct = None
        if pct is None or not 0 <= pct <= 100:
            return tr("Cross % must be a number from 0 to 100.")
    for k in ("a2_test_lab", "registration_no"):
        vals[k] = (vals[k] or "").strip() or None
    if vals["inaph_id"]:
        vals["inaph_id"] = re.sub(r"[\s-]", "", vals["inaph_id"])
        if not re.fullmatch(r"[0-9]{12}", vals["inaph_id"]):
            return tr("The INAPH / Pashu Aadhaar number must be 12 digits.")
    return None


def _birth_nakshatra(vals):
    """The form's nakshatra: one of the 27 keys, or blank. Blank with a birth date: worked out from the date."""
    if vals["nakshatra"] and vals["nakshatra"] not in nak.KEYS:
        return tr("Choose a nakshatra from the list.")
    if not vals["nakshatra"] and vals["dob"]:
        d = parse_date(vals["dob"])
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
              "pregnant_milking": "f.is_pregnant AND f.is_milking", "dry": "f.is_dry"}

# Each animal's flags, all false unless she is an active female:
#   is_pregnant: her latest breeding record is Confirmed and has no calving yet
#   is_milking:  she has calved (a calving on any breeding record, or a calf with her as its mother), has milk
#                recorded since breeding.milking_since(today), and her latest record is not marked completely
#                dry (a calving on that same record ends the dry period)
#   is_dry:      she has calved and is not milking
_CATTLE_SQL = (
    "SELECT c.*, d.tag_no AS dam_tag, f.is_pregnant, f.is_milking, f.is_dry FROM cattle c"
    " LEFT JOIN cattle d ON d.id=c.dam_id"
    " LEFT JOIN LATERAL (SELECT b.pregnancy, b.actual_calving, b.dried_off_on FROM breedings b"
    "  WHERE b.cattle_id=c.id ORDER BY b.date DESC, b.id DESC LIMIT 1) lb ON TRUE"
    " CROSS JOIN LATERAL (SELECT c.status='Active' AND c.sex='Female' AS herd,"
    "  COALESCE(lb.pregnancy='Confirmed' AND lb.actual_calving IS NULL, FALSE) AS pregnant,"
    "  (EXISTS (SELECT 1 FROM breedings x WHERE x.cattle_id=c.id AND x.actual_calving IS NOT NULL)"
    "   OR EXISTS (SELECT 1 FROM cattle k WHERE k.dam_id=c.id)) AS calved,"
    "  (EXISTS (SELECT 1 FROM milk_records m WHERE m.cattle_id=c.id AND m.date>=%s)"
    "   AND NOT COALESCE(lb.dried_off_on IS NOT NULL AND lb.actual_calving IS NULL, FALSE)) AS milked) h"
    " CROSS JOIN LATERAL (SELECT h.herd AND h.pregnant AS is_pregnant, h.herd AND h.calved AND h.milked AS is_milking,"
    "  h.herd AND h.calved AND NOT h.milked AS is_dry) f"
    " WHERE TRUE")


def _cattle_query(status, s, stage=None, nakshatra=None):
    """The register with its filters (the page and its Excel export), with each mother's tag and the
    is_pregnant / is_milking / is_dry flags of the quick filters (India time)."""
    sql, args = _CATTLE_SQL, [breeding.milking_since(farm_today())]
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
    sql, args = _cattle_query("Active", s, nakshatra=nakshatra)
    counts = ", ".join(f"COUNT(*) FILTER (WHERE {cond}) AS {k}" for k, cond in _STAGE_SQL.items())
    return q(f"SELECT {counts} FROM ({sql}) AS f", args, one=True)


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
        flash(tr("Photo must be a JPG, PNG, WEBP or GIF image."), "error")
        return None
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = secrets.token_hex(8) + "_" + secure_filename(file.filename)
    file.save(os.path.join(UPLOAD_DIR, name))
    return name


@app.route("/cattle/new", methods=["GET", "POST"])
@app.route("/cattle/<int:cid>/edit", methods=["GET", "POST"])
@login_required(*FARM)
def cattle_form(cid=None):
    c = q("SELECT * FROM cattle WHERE id=%s", (cid,), one=True) if cid else None
    if cid and not c:
        abort(404)
    if request.method == "POST":
        f = request.form
        vals = {k: (f.get(k) or None) for k in CATTLE_FIELDS}
        vals["tag_no"] = (vals["tag_no"] or "").strip()
        problem = _genetics(vals) or _birth_nakshatra(vals)
        if not vals["tag_no"]:
            flash(tr("Tag number is required."), "error")
        elif q("SELECT 1 FROM cattle WHERE tag_no=%s AND id<>%s", (vals["tag_no"], cid or 0)):
            flash(tr("Another animal already has that tag number."), "error")
        elif problem:
            flash(problem, "error")
        else:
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
    dams = q("SELECT id, tag_no, name FROM cattle WHERE sex='Female' AND id<>%s ORDER BY tag_no", (cid or 0,))
    # the birth date's own nakshatra: the form's script replaces it when the date changes, but not a choice made by hand
    calc = nak.from_birth_date(c["dob"]) if c and c["dob"] else ""
    return render_template("cattle_form.html", c=c, dams=dams, species=SPECIES, breeds=BREEDS, purity=PURITY,
                           a2_statuses=A2_STATUSES, nakshatra_calc=calc)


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
    back = request.form.get("back", "")  # the register sends its own URL, so search and filter are kept
    return redirect(back if back.startswith("/cattle") and not back.startswith("//") else url_for("cattle_list"))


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
                     " AND v2.vaccine=v.vaccine AND v2.date_given>v.date_given)")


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
    if request.method == "POST":
        f = request.form
        cattle_ids = f.getlist("cattle_id") if not r else [f.get("cattle_id")]
        cattle_ids = [int(x) for x in cattle_ids if x]
        vals = {name: (f.get(name) or None) for name, *_ in cfg["fields"]}
        missing = [n for n in cfg["required"] if not vals[n]]
        if not cattle_ids or missing:
            flash(tr("Please choose an animal and fill the required fields."), "error")
        else:
            done = None
            with get_db().transaction():  # all the records and the task, or nothing
                for cid in cattle_ids:
                    row = dict(vals)
                    if kind == "breeding" and not row["expected_calving"]:
                        species = q("SELECT species FROM cattle WHERE id=%s", (cid,), one=True)
                        days = breeding.gestation_days(species["species"] if species else None)
                        row["expected_calving"] = (date.fromisoformat(row["date"]) + timedelta(days=days)).isoformat()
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
            flash(tr("Saved {n} {what}.", n=len(cattle_ids),
                     what=tr(cfg["one"] + ("s" if len(cattle_ids) > 1 else ""))), "ok")
            if done:
                flash(tr("Submitted for approval: {title}.", title=data_text(done["title"])), "ok")
            return redirect(_safe_back(url_for("records", kind=kind)))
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
    return render_template("record_form.html", kind=kind, cfg=cfg, r=r, animals=animals, pre_ids=pre_ids,
                           prefill=prefill, task=task, due_dose=due, back=request.args.get("back", ""))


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
    return redirect(request.referrer or url_for("records", kind=kind))


# ---------------------------------------------------------------- bulk import (CSV / Excel) and Excel export
# The reading, checking, saving and spreadsheet writing are in services/bulk_io.py; these are the pages.

IMPORT_SPECS = bulk_io.make_specs(RECORDS, SPECIES, BREEDS)
# The checked file goes from the preview to "Confirm import" inside the page, signed with the secret key
# so it can't be changed on the way, and good for an hour. Nothing is stored on the server in between.
_import_signer = URLSafeTimedSerializer(app.secret_key, salt="bulk-import")


def say(m):
    """A bulk_io.Msg in the visitor's language. A column name ({col}) and a list of choices are translated too."""
    kw = {k: tr(v) if k == "col" else ", ".join(tr(x) for x in v) if isinstance(v, tuple) else v
          for k, v in m.values.items()}
    return tr(m.text, **kw)


def _animals_by_tag():
    return {a["tag_no"]: a for a in q("SELECT id, tag_no, sex, species FROM cattle")}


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
            for m in e.msgs:
                flash(say(m), "error")
        else:
            results = bulk_io.validate(spec, rows, found, _animals_by_tag())
            good = sum(r.ok for r in results)
            # all rows with problems (up to 300), then the first good ones, up to 500 shown
            bad_shown = [r for r in results if not r.ok][:300]
            shown = sorted(bad_shown + [r for r in results if r.ok][:500 - len(bad_shown)], key=lambda r: r.line)
            payload = _import_signer.dumps({"kind": spec.kind, "file": file.filename, "header": header,
                                            "rows": rows, "nonce": secrets.token_hex(8)})
            return render_template("import_preview.html", spec=spec, file=file.filename, results=shown,
                                   total=len(results), good=good, bad=len(results) - good, ignored=ignored,
                                   payload=payload, say=say)
    return render_template("import.html", spec=spec, specs=IMPORT_SPECS, max_rows=bulk_io.MAX_ROWS)


@app.route("/import/confirm", methods=["POST"])
@login_required(*FARM)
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
    results = bulk_io.validate(spec, [tuple(r) for r in data["rows"]], found, _animals_by_tag())
    try:
        imported = bulk_io.save(get_db(), spec, results, GESTATION_DAYS)
    except psycopg.Error as e:  # rolled back: nothing saved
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
    return q("SELECT t.*, u.full_name AS assignee, ap.full_name AS approver,"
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


def _admin_task_filter():
    """The admin's Tasks page and export: (tab, staff id, SQL, args, order) from ?tab= and ?staff=."""
    tab = request.args.get("tab")
    tab = tab if tab in taskflow.ADMIN_TABS else taskflow.DEFAULT_TAB
    staff_id = request.args.get("staff", type=int)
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


def _safe_back(default):
    back = request.values.get("back", "")
    return back if back.startswith("/") and not back.startswith("//") else default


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
    tab, staff_id, where, args, order = _admin_task_filter()
    # 25 a page, by their ids; then the full rows (with animals, assignee and remark) for that page
    ids, pager = paged(f"SELECT t.id, t.due_date, t.approved_at FROM tasks t WHERE {where}", args,
                       order=order.replace("t.", ""))
    rows = _task_rows("t.id = ANY(%s)", ([r["id"] for r in ids],), order=order) if ids else []
    by_staff = " WHERE assigned_to=%s" if staff_id else ""
    counts = {r["status"]: r["n"] for r in q(f"SELECT status, COUNT(*) AS n FROM tasks{by_staff} GROUP BY status",
                                              (staff_id,) if staff_id else ())}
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
            flash(tr("Please choose a date for the task."), "error")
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
    pre_date = parse_date(request.args.get("date")) or farm_today()
    pre_cattle = request.args.get("cattle_id", type=int)
    return render_template("task_form.html", t=t, animals=animals, staff=staff, items=items,
                           pre_date=pre_date, pre_cattle=pre_cattle, back=request.args.get("back", ""))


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
        flash(tr("Write a remark: it tells the staff member what to put right."), "error")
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


@app.route("/shop")
@login_required()
def shop():
    cat = request.args.get("category", "")
    sql = "SELECT * FROM products WHERE active=1" + (" AND category=%s" if cat else "") + " ORDER BY category, name"
    products = q(sql, (cat,) if cat else ())
    cats = [r["category"] for r in q("SELECT DISTINCT category FROM products WHERE active=1 ORDER BY category")]
    return render_template("shop.html", products=products, cats=cats, cat=cat)


def _cart_lines():
    cart = session.get("cart", {})
    lines, total = [], Decimal(0)
    for pid, qty in cart.items():
        p = q("SELECT * FROM products WHERE id=%s AND active=1", (int(pid),), one=True)
        if p:
            lines.append({"p": p, "qty": qty, "sub": p["price"] * qty})
            total += p["price"] * qty
    return lines, total


@app.route("/cart/add/<int:pid>", methods=["POST"])
@login_required()
def cart_add(pid):
    p = q("SELECT * FROM products WHERE id=%s AND active=1", (pid,), one=True) or abort(404)
    qty = max(request.form.get("qty", 1, type=int), 1)
    cart = session.get("cart", {})
    cart[str(pid)] = cart.get(str(pid), 0) + qty
    session["cart"] = cart
    flash(tr("Added {product} to your cart.", product=data_text(p["name"])), "ok")
    return redirect(request.referrer or url_for("shop"))


@app.route("/cart/remove/<int:pid>", methods=["POST"])
@login_required()
def cart_remove(pid):
    cart = session.get("cart", {})
    if cart.pop(str(pid), None) is not None:
        session["cart"] = cart
        p = q("SELECT name FROM products WHERE id=%s", (pid,), one=True)
        flash(tr("Removed {product} from your cart.", product=data_text(p["name"]) if p else tr("the item")), "ok")
    return redirect(url_for("cart"))


def _valid_phone(phone):
    """At least 10 digits; spaces, +, -, ( and ) allowed (e.g. +91 98220 00000)."""
    return bool(re.fullmatch(r"[0-9 +()-]+", phone)) and 10 <= len(re.sub(r"\D", "", phone)) <= 13


@app.route("/cart", methods=["GET", "POST"])
@login_required()
def cart():
    if request.method == "POST":
        new = {}
        for pid in session.get("cart", {}):
            qty = request.form.get(f"qty_{pid}", 0, type=int)
            if qty > 0:
                new[pid] = qty
        session["cart"] = new
        if request.form.get("action") != "checkout":
            return redirect(url_for("cart"))
        lines, total = _cart_lines()
        if not lines:
            flash(tr("Your cart is empty."), "error")
            return redirect(url_for("shop"))
        f = request.form
        phone, address = f.get("phone", "").strip(), f.get("address", "").strip()
        if not _valid_phone(phone) or not address:
            flash(tr("Please enter a phone number (at least 10 digits) and a delivery address."), "error")
            return render_template("cart.html", lines=lines, total=total, form=f)
        with get_db().transaction():
            # lock the products, then check stock, so two customers can't both buy the last one
            stock = {r["id"]: r["stock"] for r in q("SELECT id, stock FROM products WHERE id = ANY(%s) FOR UPDATE",
                                                   ([l["p"]["id"] for l in lines],))}
            short = [l["p"]["name"] for l in lines if l["qty"] > stock[l["p"]["id"]]]
            if not short:
                oid = ex("INSERT INTO orders (user_id, total, phone, address, notes) VALUES (%s,%s,%s,%s,%s)",
                         (current_user()["id"], total, phone, address, f.get("notes")))
                for l in lines:
                    ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s,%s,%s,%s,%s)",
                       (oid, l["p"]["id"], l["p"]["name"], l["p"]["price"], l["qty"]))
                    ex("UPDATE products SET stock=stock-%s WHERE id=%s", (l["qty"], l["p"]["id"]))
        if short:
            flash(tr("Not enough stock for: {products}", products=", ".join(short)), "error")
            return redirect(url_for("cart"))
        session["cart"] = {}
        flash(tr("Order #{id} placed. We will confirm it soon.", id=oid), "ok")
        return redirect(url_for("order_detail", oid=oid))
    lines, total = _cart_lines()
    return render_template("cart.html", lines=lines, total=total)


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
    items = q("SELECT * FROM order_items WHERE order_id=%s", (oid,))
    return render_template("order_detail.html", o=o, items=items, statuses=ORDER_STATUSES)


ORDER_STATUSES = ["Pending", "Confirmed", "Delivered", "Cancelled"]


@app.route("/admin/orders")
@login_required(*FARM)
def manage_orders():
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
    return render_template("orders.html", rows=rows, pager=pager, manage=True, status=status, s=s, city=city,
                           pin=pin, cities=cities, statuses=ORDER_STATUSES)


@app.route("/admin/orders/<int:oid>/status", methods=["POST"])
@login_required(*FARM)
def order_status(oid):
    new = request.form["status"]
    if new not in ORDER_STATUSES:
        abort(400)
    unavailable = bool(request.form.get("delivery_unavailable"))
    expected = None if unavailable else parse_date(request.form.get("expected_delivery"))
    with get_db().transaction():
        # the row lock stops two clicks on "Cancelled" from returning the stock twice
        o = q("SELECT * FROM orders WHERE id=%s FOR UPDATE", (oid,), one=True) or abort(404)
        if new == "Confirmed" and not unavailable:  # confirming promises a date, which the customer then sees
            problem = None
            if expected is None:
                problem = tr("Please enter the expected delivery date to confirm this order.")
            elif expected < farm_today() and expected != o["expected_delivery"]:
                problem = tr("The expected delivery date cannot be in the past.")  # a date already saved may have passed
            if problem:
                flash(problem, "error")
                return redirect(request.referrer or url_for("manage_orders"))
        # return stock when an order is cancelled, take it again if un-cancelled
        if new == "Cancelled" and o["status"] != "Cancelled":
            ex("UPDATE products SET stock=stock+(SELECT qty FROM order_items i WHERE i.order_id=%s AND"
               " i.product_id=products.id) WHERE id IN (SELECT product_id FROM order_items WHERE order_id=%s)",
               (oid, oid))
        elif o["status"] == "Cancelled" and new != "Cancelled":
            ex("UPDATE products SET stock=stock-(SELECT qty FROM order_items i WHERE i.order_id=%s AND"
               " i.product_id=products.id) WHERE id IN (SELECT product_id FROM order_items WHERE order_id=%s)",
               (oid, oid))
        if new == "Confirmed":
            ex("UPDATE orders SET status=%s, expected_delivery=%s, delivery_unavailable=%s WHERE id=%s",
               (new, expected, 1 if unavailable else 0, oid))
        else:  # what was promised stays on record
            ex("UPDATE orders SET status=%s WHERE id=%s", (new, oid))
    if new == "Confirmed" and unavailable:
        flash(tr("Order #{id} confirmed: delivery unavailable.", id=oid), "ok")
    elif new == "Confirmed":
        flash(tr("Order #{id} confirmed: expected delivery {date}.", id=oid, date=fdate(expected)), "ok")
    else:
        flash(tr("Order #{id} marked {status}.", id=oid, status=tr(new)), "ok")
    return redirect(request.referrer or url_for("manage_orders"))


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
    return render_template("products.html", rows=rows, pager=pager, s=s)


@app.route("/admin/products/new", methods=["GET", "POST"])
@app.route("/admin/products/<int:pid>/edit", methods=["GET", "POST"])
@login_required(*FARM)
def product_form(pid=None):
    p = q("SELECT * FROM products WHERE id=%s", (pid,), one=True) if pid else None
    if pid and not p:
        abort(404)
    if request.method == "POST":
        f = request.form
        try:
            vals = (f["name"].strip(), f["category"], f.get("description"), float(f["price"]), f["unit"],
                    float(f.get("stock") or 0), 1 if f.get("active") else 0)
        except ValueError:
            flash(tr("Price and stock must be numbers."), "error")
            return render_template("product_form.html", p=p, cats=PRODUCT_CATEGORIES)
        if p:
            ex("UPDATE products SET name=%s, category=%s, description=%s, price=%s, unit=%s, stock=%s, active=%s WHERE id=%s",
               vals + (pid,))
        else:
            ex("INSERT INTO products (name, category, description, price, unit, stock, active) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               vals)
        flash(tr("Product saved."), "ok")
        return redirect(url_for("products"))
    return render_template("product_form.html", p=p, cats=PRODUCT_CATEGORIES)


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
        overview.append({"first": first, "last": ds[-1], "purnima": purnima})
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
    stats = {
        "active": q("SELECT COUNT(*) n FROM cattle WHERE status='Active'", one=True)["n"],
        "female": q("SELECT COUNT(*) n FROM cattle WHERE status='Active' AND sex='Female'", one=True)["n"],
        "milk_today": q("SELECT COALESCE(SUM(litres),0) n FROM milk_records WHERE date=%s", (t,), one=True)["n"],
        "milk_month": q("SELECT COALESCE(SUM(litres),0) n FROM milk_records WHERE date>=%s", (t.replace(day=1),),
                        one=True)["n"],
        # orders waiting for a decision, and confirmed orders whose delivery day is today or has passed
        **q("SELECT COUNT(*) FILTER (WHERE status='Pending') AS pending_orders,"
            " COUNT(*) FILTER (WHERE status='Confirmed' AND expected_delivery<=%s) AS deliveries_due FROM orders",
            (t,), one=True),
    }
    vacc_due = q("SELECT v.id, v.cattle_id, v.vaccine, v.next_due, c.tag_no FROM vaccinations v"
                 f" JOIN cattle c ON c.id=v.cattle_id WHERE c.status='Active' AND v.next_due<=%s AND NOT {_VACC_GIVEN_LATER}"
                 " ORDER BY v.next_due LIMIT 8", (t + timedelta(days=VACC_DUE_SOON_DAYS),))
    # due in the next 30 days, or due already and not yet recorded as calved
    calvings = q("SELECT b.cattle_id, b.expected_calving, c.tag_no FROM breedings b JOIN cattle c ON c.id=b.cattle_id"
                 " WHERE c.status='Active' AND b.pregnancy='Confirmed' AND b.actual_calving IS NULL"
                 " AND b.expected_calving<=%s ORDER BY b.expected_calving LIMIT 8", (t + timedelta(days=30),))
    # one list, soonest first: vaccines due in 14 days and calvings in 30 (at most 8 of each, from the queries)
    upcoming = sorted([{"due": v["next_due"], "cattle_id": v["cattle_id"], "tag_no": v["tag_no"], "what": v["vaccine"],
                        "kind": "vaccine", "id": v["id"]} for v in vacc_due]
                      + [{"due": b["expected_calving"], "cattle_id": b["cattle_id"], "tag_no": b["tag_no"],
                          "what": "Calving", "kind": "calving"} for b in calvings],
                      key=lambda u: (u["due"], u["tag_no"]))
    # the latest events of every kind in one list, newest first: health, vaccine given, service, calving
    # (feeding and milk are daily routine and have their own pages)
    recent = q("SELECT e.*, c.tag_no FROM ("
               " SELECT date AS d, id, cattle_id, 'health' AS kind, kind AS what, diagnosis AS detail FROM health_records"
               " UNION ALL SELECT date_given, id, cattle_id, 'vaccine', vaccine, NULL FROM vaccinations"
               " UNION ALL SELECT date, id, cattle_id, 'service', method, bull_or_semen FROM breedings"
               " UNION ALL SELECT actual_calving, id, cattle_id, 'calving', NULL, calf_tag FROM breedings"
               "  WHERE actual_calving IS NOT NULL"
               ") e JOIN cattle c ON c.id=e.cattle_id WHERE e.d<=%s ORDER BY e.d DESC, e.id DESC LIMIT 10", (t,))
    days = [(t - timedelta(days=i)) for i in range(13, -1, -1)]
    by_day = {r["date"]: r["l"] for r in q("SELECT date, SUM(litres) l FROM milk_records WHERE date>=%s"
                                            " GROUP BY date", (days[0],))}  # keyed by date objects
    milk = [{"d": d, "l": by_day.get(d, 0)} for d in days]
    # tasks: the admin sees everyone's (what waits for review, what nobody has yet); staff only their own
    user = current_user()
    scope, scope_args = _task_scope()
    stats.update(q("SELECT COUNT(*) FILTER (WHERE status=%s) AS review, COUNT(*) FILTER (WHERE status=%s) AS to_assign,"
                   " COUNT(*) FILTER (WHERE status IN (%s, %s)) AS my_open, COUNT(*) FILTER (WHERE status=%s) AS rework"
                   f" FROM tasks t WHERE {scope}",
                   (taskflow.SUBMITTED, taskflow.UNASSIGNED, taskflow.ASSIGNED, taskflow.REWORK, taskflow.REWORK,
                    *scope_args), one=True))
    # this week's tasks not yet approved; for staff also everything sent back to them, whatever its date
    task_rows = _task_rows(f"t.status<>'Done' AND {scope} AND (t.due_date<=%s OR t.status=%s)",
                           (*scope_args, t + timedelta(days=7), taskflow.REWORK if user["role"] == "staff" else ""))
    # Nakshatra cattle: the wheel of active animals, each segment opening the register filtered to it
    nk_counts = nakshatra_counts()
    nk_missing = q("SELECT COUNT(*) n FROM cattle WHERE status='Active' AND nakshatra IS NULL", one=True)["n"]
    return render_template("dashboard.html", stats=stats, counts=_stage_counts(""), upcoming=upcoming, recent=recent,
                           milk=milk, milk_max=max([x["l"] for x in milk] + [1]), pt=panchang.day_info(t),
                           task_rows=task_rows, breeding_rows=breeding_reminders(t),
                           wheel=nakshatra_wheel(nk_counts, lambda k: url_for("cattle_list", nakshatra=k)),
                           nk_with=len(nk_counts), nk_missing=nk_missing)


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
