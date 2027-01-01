"""Every request gives its database connection back to the pool, whatever happens in it (a form with problems, two
saves at once refused by the unique index, an import the database refuses, an unexpected error inside a transaction),
and the connection goes back clean: no open transaction, so no locks are left behind."""
import io
import re
from datetime import timedelta

import psycopg
import pytest
from werkzeug.security import generate_password_hash

from conftest import login


@pytest.fixture(scope="module")
def farm(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('staff', %s, 'Staff', 'staff')",
             (generate_password_hash("staff123"),))
        ids["cow"] = a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('GIR-1','Gauri','Cow','Female')")
    return ids


def out_of_pool(a):
    """Connections handed out and not yet given back."""
    s = a.pool.get_stats()
    return s["pool_size"] - s["pool_available"]


def pooled_connections_are_clean(a):
    """Take every idle connection out of the pool, check none is inside a transaction, and put them back."""
    taken = []
    try:
        for _ in range(a.pool.get_stats()["pool_available"]):
            taken.append(a.pool.getconn(timeout=5))
        return all(c.info.transaction_status == psycopg.pq.TransactionStatus.IDLE for c in taken)
    finally:
        for c in taken:
            a.pool.putconn(c)


def check(a):
    """Nothing held. A broken connection given back is replaced by a new one opened in the pool's background thread,
    counted until it is open, so wait for that (a connection really kept by the app never comes back)."""
    import time
    deadline = time.monotonic() + 10
    while out_of_pool(a) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert out_of_pool(a) == 0
    assert pooled_connections_are_clean(a)


def test_a_page_and_a_form_with_problems_give_their_connection_back(fresh_db, farm):
    a = fresh_db
    b = login(a, "staff", "staff123")
    check(a)
    b.get("/cattle")
    check(a)
    r = b.post("/cattle/new", {"tag_no": "gir-1", "sex": "Female", "species": "Cow", "status": "Active"})
    assert r.status_code == 200 and "Another animal already has that tag number." in r.get_data(as_text=True)
    check(a)


def test_two_saves_at_once_give_their_connection_back(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    day = str(a.farm_today() - timedelta(days=3))
    form = {"cattle_id": str(farm["cow"]), "date": day, "session": "Morning", "litres": "4"}
    assert b.post("/records/milk/new", form).status_code == 302
    calls = []
    real = a._milk_taken
    monkeypatch.setattr(a, "_milk_taken", lambda *x: (calls.append(x), None)[1] if not calls else real(*x))
    assert b.post("/records/milk/new", form).status_code == 409  # the unique index refused it, rolled back
    check(a)


def test_an_import_the_database_refuses_gives_its_connection_back(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    day = str(a.farm_today() - timedelta(days=8))
    body = f"Tag number,Date,Session,Litres\nGIR-1,{day},Morning,4\n".encode()
    page = b.post("/import/lists", {"kind": "milk", "file": (io.BytesIO(body), "m.csv")},
                  content_type="multipart/form-data").get_data(as_text=True)
    with a.app.app_context():
        a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 5)",
             (farm["cow"], day))
    check(a)
    real = a.bulk_io.validate
    monkeypatch.setattr(a.bulk_io, "validate", lambda *x, **k: real(*x[:4], x[4] if len(x) > 4 else None, None))
    r = b.post("/import/confirm", {"payload": re.search(r'name="payload" value="([^"]+)"', page).group(1)})
    assert r.status_code == 302
    check(a)


def test_an_error_inside_a_transaction_gives_back_a_clean_connection(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")

    def broken(*args):
        with a.get_db().transaction():
            a.ex("UPDATE cattle SET name='changed' WHERE id=%s", (farm["cow"],))  # holds a row lock
            raise RuntimeError("something unexpected")
    monkeypatch.setattr(a, "_save_records", broken)
    with pytest.raises(RuntimeError):  # testing mode lets the error through instead of a 500 page
        b.post("/records/milk/new", {"cattle_id": str(farm["cow"]), "date": str(a.farm_today() - timedelta(days=20)),
                                     "session": "Evening", "litres": "4"})
    check(a)  # back in the pool, rolled back: no lock left on the row
    with a.app.app_context():
        assert a.q("SELECT name FROM cattle WHERE id=%s", (farm["cow"],), one=True)["name"] == "Gauri"


# ------------------------------------------------------------------ a temporary Neon connection problem

def _drop(conn):
    """Cut the TCP connection under libpq, as when Neon drops it (see test_app.py)."""
    import socket
    dup = socket.fromfd(conn.pgconn.socket, socket.AF_INET, socket.SOCK_STREAM)
    dup.shutdown(socket.SHUT_RDWR)
    dup.close()


@pytest.mark.parametrize("lang, words", [("en", "The farm app is busy, please try again in a moment."),
                                         ("mr", "फार्म ॲप सध्या व्यस्त आहे")])
def test_no_connection_gives_the_busy_page_then_the_next_request_works(fresh_db, farm, monkeypatch, lang, words):
    a = fresh_db
    b = login(a, "staff", "staff123")
    b.get(f"/lang/{lang}")
    real, calls = a.pool.getconn, []

    def neon_unreachable_once(*args, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise a.psycopg_pool.PoolTimeout("couldn't get a connection after 5.00 sec")
        return real(*args, **kw)
    monkeypatch.setattr(a.pool, "getconn", neon_unreachable_once)
    r = b.get("/cattle")
    page = r.get_data(as_text=True)
    assert r.status_code == 503 and words in page and r.headers["Retry-After"] == str(a.POOL_WAIT_SECONDS)
    assert "Traceback" not in page and "PoolTimeout" not in page
    r = b.get("/cattle")  # the same running app, no restart
    assert r.status_code == 200 and "GIR-1" in r.get_data(as_text=True)
    b.get("/lang/en")
    check(a)


def _stale_then(a, monkeypatch, answers):
    """getconn as on 1 Jan 2027: each "stale" wait throws dead idle connections away (connections_lost goes up) and
    times out; "down" times out with nothing thrown away (Neon unreachable); "ok" gives a real connection."""
    real, real_stats, lost, calls = a.pool.getconn, a.pool.get_stats, [0], []

    def getconn(*args, **kw):
        what = answers[min(len(calls), len(answers) - 1)]
        calls.append(what)
        if what == "ok":
            return real(*args, **kw)
        if what == "stale":
            lost[0] += 4
        raise a.psycopg_pool.PoolTimeout("couldn't get a connection after 5.00 sec")
    monkeypatch.setattr(a.pool, "getconn", getconn)
    monkeypatch.setattr(a.pool, "get_stats", lambda: {**real_stats(), "connections_lost": lost[0]})
    return calls


def test_a_page_view_waits_once_more_after_stale_connections_were_replaced(fresh_db, farm, monkeypatch, caplog):
    a = fresh_db
    b = login(a, "staff", "staff123")
    calls = _stale_then(a, monkeypatch, ["stale", "ok"])
    with caplog.at_level("WARNING"):
        r = b.get("/cattle")
    assert r.status_code == 200 and "GIR-1" in r.get_data(as_text=True) and calls == ["stale", "ok"]
    assert any("stale database connections replaced: GET /cattle" in x.getMessage() for x in caplog.records)
    monkeypatch.undo()
    check(a)


@pytest.mark.parametrize("answers, expected", [(["down", "ok"], ["down"]),            # Neon unreachable: no second wait
                                               (["stale", "stale", "ok"], ["stale", "stale"])])  # once more only
def test_a_page_view_waits_again_only_once_and_only_for_stale_connections(fresh_db, farm, monkeypatch, answers,
                                                                          expected):
    a = fresh_db
    b = login(a, "staff", "staff123")
    calls = _stale_then(a, monkeypatch, answers)
    r = b.get("/cattle")
    assert r.status_code == 503 and calls == expected
    monkeypatch.undo()
    assert b.get("/cattle").status_code == 200
    check(a)


def test_a_save_never_waits_a_second_time(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    before = count_cattle(a)
    calls = _stale_then(a, monkeypatch, ["stale", "ok"])
    r = b.post("/cattle/new", {"tag_no": "STALE-1", "sex": "Female", "species": "Cow", "status": "Active"})
    assert r.status_code == 503 and calls == ["stale"]
    monkeypatch.undo()
    assert count_cattle(a) == before
    check(a)


def count_cattle(a):
    with a.app.app_context():
        return a.q("SELECT count(*) AS n FROM cattle", one=True)["n"]


def test_an_inline_button_gets_the_busy_answer_as_json(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")

    def unreachable(*args, **kw):
        raise a.psycopg_pool.PoolTimeout("no connection")
    monkeypatch.setattr(a.pool, "getconn", unreachable)
    r = b.get("/cattle", headers={"Accept": "application/json"})
    assert r.status_code == 503 and r.get_json() == {
        "ok": False, "message": "The farm app is busy, please try again in a moment."}


def test_a_connection_dropped_during_a_save_gives_the_busy_page_and_the_next_save_works(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    real = a._save_records

    def dropped(*args):
        _drop(a.get_db())  # Neon cuts the connection just as the record is written
        return real(*args)
    monkeypatch.setattr(a, "_save_records", dropped)
    form = {"cattle_id": str(farm["cow"]), "date": str(a.farm_today() - timedelta(days=30)), "session": "Evening",
            "litres": "3"}
    assert b.post("/records/milk/new", form).status_code == 503
    monkeypatch.undo()
    assert b.post("/records/milk/new", form).status_code == 302  # saved on a fresh connection
    check(a)


def test_after_neon_drops_every_connection_the_app_carries_on(fresh_db, farm):
    """Neon's compute slept or restarted: every idle connection in the pool is dead. The next pages still work, on
    new connections the pool makes by itself."""
    a = fresh_db
    b = login(a, "staff", "staff123")
    taken = [a.pool.getconn(timeout=5) for _ in range(a.pool.get_stats()["pool_available"])]
    for c in taken:
        _drop(c)
        a.pool.putconn(c)
    for _ in range(3):
        assert b.get("/cattle").status_code == 200
    check(a)


# ------------------------------------------------------------------ the connection and the translation service

def test_the_connection_is_given_back_while_the_translation_service_is_called(fresh_db, farm, monkeypatch):
    a = fresh_db
    seen = {}

    def fake_translate(texts, lang, email=None):
        seen["out_of_pool"] = out_of_pool(a)  # while the slow call is made, this request holds no connection
        return {t: "अनुवाद" for t in texts}
    monkeypatch.setattr(a, "DATA_TRANSLATION", True)
    monkeypatch.setattr(a.i18n, "machine_translate", fake_translate)
    with a.app.test_request_context("/"):
        a.get_db()
        assert a._translate_new({"Some typed note"}) is True
        assert seen["out_of_pool"] == 0
    with a.app.app_context():
        a.ex("DELETE FROM text_translations WHERE source='Some typed note'")


def test_inside_a_transaction_the_connection_is_kept_and_the_translation_waits(fresh_db, farm, monkeypatch):
    """Unsaved changes and locks must never be lost to a translation call: the call is skipped for that request."""
    a = fresh_db
    called = []
    monkeypatch.setattr(a, "DATA_TRANSLATION", True)
    monkeypatch.setattr(a.i18n, "machine_translate", lambda *x, **k: called.append(x) or {})
    with a.app.test_request_context("/"):
        db = a.get_db()
        with db.transaction():
            a.ex("UPDATE cattle SET name='In a transaction' WHERE id=%s", (farm["cow"],))
            assert a._translate_new({"Another typed note"}) is False
            assert a.get_db() is db and not called  # same connection, no call made
        assert a.q("SELECT name FROM cattle WHERE id=%s", (farm["cow"],), one=True)["name"] == "In a transaction"
        a.ex("UPDATE cattle SET name='Gauri' WHERE id=%s", (farm["cow"],))


def test_a_text_already_being_translated_is_not_sent_again(fresh_db, farm, monkeypatch):
    """Many pages showing the same new text at once: one call to the service; the others show the text as typed
    at once (no wait, no connection held) and the next page shows it in Marathi."""
    import threading
    a = fresh_db
    calls, started, release, answers = [], threading.Event(), threading.Event(), {}

    def slow_translate(texts, lang, email=None):
        calls.append(sorted(texts))
        if len(calls) == 1:  # the first page's call stays open until the other page has been drawn
            started.set()
            release.wait(10)
        return {t: "अनुवाद" for t in texts}
    monkeypatch.setattr(a, "DATA_TRANSLATION", True)
    monkeypatch.setattr(a, "_translation_paused_until", 0.0)
    monkeypatch.setattr(a.i18n, "machine_translate", slow_translate)

    def first_page():
        with a.app.test_request_context("/"):
            a.get_db()
            answers["first"] = a._translate_new({"A note on many pages"})
    t = threading.Thread(target=first_page)
    t.start()
    try:
        assert started.wait(10)
        with a.app.test_request_context("/"):
            a.get_db()
            assert a._translate_new({"A note on many pages"}) is False  # in flight: not sent again
            assert a._translate_new({"A note on many pages", "One more note"}) is True  # only the new one is sent
    finally:
        release.set()
        t.join(10)
    assert answers["first"] is True
    assert calls == [["A note on many pages"], ["One more note"]]
    assert a._translating == set()
    check(a)
    with a.app.app_context():
        a.ex("DELETE FROM text_translations WHERE source IN ('A note on many pages', 'One more note')")


def test_a_failed_translation_is_not_left_marked_as_in_flight(fresh_db, farm, monkeypatch):
    a = fresh_db
    monkeypatch.setattr(a, "DATA_TRANSLATION", True)
    monkeypatch.setattr(a, "_translation_paused_until", 0.0)

    def broken(texts, lang, email=None):
        raise RuntimeError("the service broke")
    monkeypatch.setattr(a.i18n, "machine_translate", broken)
    with a.app.test_request_context("/"):
        a.get_db()
        with pytest.raises(RuntimeError):
            a._translate_new({"A note the service failed on"})
    assert a._translating == set()
    monkeypatch.setattr(a.i18n, "machine_translate", lambda texts, lang, email=None: {})  # no answer: paused
    with a.app.test_request_context("/"):
        a.get_db()
        assert a._translate_new({"A note the service failed on"}) is False
    assert a._translating == set()
    check(a)


def test_the_busy_log_names_the_page_and_the_first_error(fresh_db, farm, monkeypatch, caplog):
    """When a dropped connection ends in a PoolTimeout, the log says what happened first, not only the timeout."""
    a = fresh_db
    b = login(a, "staff", "staff123")
    real, calls = a.pool.getconn, []

    def dropped_then_no_replacement(*args, **kw):
        calls.append(1)
        if len(calls) == 1:
            try:
                raise a.psycopg.OperationalError("consuming input failed: server closed the connection unexpectedly")
            except a.psycopg.OperationalError as lost:
                raise a.psycopg_pool.PoolTimeout("couldn't get a connection after 5.00 sec") from lost
        return real(*args, **kw)
    monkeypatch.setattr(a.pool, "getconn", dropped_then_no_replacement)
    with caplog.at_level("WARNING"):
        assert b.get("/cattle").status_code == 503
    line = next(r.getMessage() for r in caplog.records if "busy or unreachable" in r.getMessage())
    assert "GET /cattle after " in line
    assert ("PoolTimeout: couldn't get a connection after 5.00 sec <- OperationalError: consuming input failed:"
            " server closed the connection unexpectedly") in line
    assert b.get("/cattle").status_code == 200
    check(a)


# ------------------------------------------------------------------ giving up on a dead or slow connection sooner

def test_connections_give_up_on_a_dead_or_slow_server_quickly(fresh_db):
    """connect_timeout, TCP keepalive and tcp_user_timeout reach every connection the pool opens, so a dropped
    connection fails within seconds instead of the operating system's own TCP give-up (about 21 s on Windows)."""
    a = fresh_db
    c = a.pool.getconn(timeout=5)
    try:
        params = c.info.get_parameters()
    finally:
        a.pool.putconn(c)
    assert params["connect_timeout"] == str(a.DB_CONNECT_TIMEOUT) == "5"
    assert params["tcp_user_timeout"] == str(a.DB_TCP_USER_TIMEOUT_MS) == "5000"
    assert (params["keepalives"], params["keepalives_idle"], params["keepalives_interval"]) == ("1", "10", "3")
    assert a.POOL_WAIT_SECONDS == 5  # unchanged


def _count_statements(monkeypatch, a, word, drop_first=False):
    """Count the statements starting with `word` the app sends; optionally cut the connection under the first."""
    import psycopg as pg
    seen, real = [], pg.Connection.execute

    def execute(self, query, *args, **kw):
        if str(query).lstrip().upper().startswith(word):
            seen.append(query)
            if drop_first and len(seen) == 1:
                _drop(self)
        return real(self, query, *args, **kw)
    monkeypatch.setattr(pg.Connection, "execute", execute)
    return seen


def test_a_payment_whose_connection_drops_is_sent_once_and_not_saved(fresh_db, farm, monkeypatch):
    """A save is never sent again by itself: the INSERT goes once, the user gets the busy page, nothing is saved."""
    a = fresh_db
    with a.app.app_context():
        uid = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('pay1', 'x', 'Pay One',"
                   " 'customer')")
    admin = login(a, "admin", "admin123")
    inserts = _count_statements(monkeypatch, a, "INSERT INTO MILK_PAYMENTS", drop_first=True)
    r = admin.post("/admin/milk/payments", {"customer_id": uid, "amount": "250", "mode": "Cash",
                                            "date": str(a.farm_today()), "request_id": "drop-test-1"},
                   headers={"Accept": "application/json"})
    monkeypatch.undo()
    assert r.status_code == 503 and len(inserts) == 1
    with a.app.app_context():
        assert a.q("SELECT count(*) AS n FROM milk_payments WHERE customer_id=%s", (uid,), one=True)["n"] == 0
    check(a)


def test_a_read_is_tried_at_most_twice_then_the_busy_page_takes_no_connection(fresh_db, farm, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    real, given = a.pool.getconn, []

    def dead_ones(*args, **kw):
        c = real(*args, **kw)
        given.append(c)
        _drop(c)  # every connection handed out is already dead
        return c
    monkeypatch.setattr(a.pool, "getconn", dead_ones)
    r = b.get("/cattle")
    monkeypatch.undo()
    assert r.status_code == 503 and len(given) == 2  # the read and its one repeat; the busy page itself: none
    assert b.get("/cattle").status_code == 200
    check(a)


# ------------------------------------------------------------------ the time limit on each statement and page

def _slow_trigger(a, table, seconds):
    """Every row written to `table` takes `seconds` on the server (a test-only trigger), as a stuck database would."""
    with a.app.app_context():
        a.get_db().execute(f"CREATE OR REPLACE FUNCTION test_slow() RETURNS trigger AS $$ BEGIN PERFORM pg_sleep({seconds});"
                           " RETURN NEW; END $$ LANGUAGE plpgsql")
        a.get_db().execute(f"CREATE TRIGGER test_slow BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION test_slow()")


def _drop_slow_trigger(a, table):
    with a.app.app_context():
        a.get_db().execute(f"DROP TRIGGER IF EXISTS test_slow ON {table}")
        a.get_db().execute("DROP FUNCTION IF EXISTS test_slow()")


@pytest.fixture
def short_limits(fresh_db, monkeypatch):
    monkeypatch.setattr(fresh_db, "DB_STATEMENT_LIMIT", 1.0)
    monkeypatch.setattr(fresh_db, "DB_PAGE_LIMIT", 4.0)
    return fresh_db


def test_a_slow_read_is_cut_and_the_busy_page_comes_quickly(fresh_db, farm, short_limits, monkeypatch, caplog):
    import time
    a = fresh_db
    b = login(a, "staff", "staff123")
    real = a._stage_counts

    def stuck(*args, **kw):
        a.q("SELECT pg_sleep(3)")  # the database takes 3 s to answer this read
        return real(*args, **kw)
    monkeypatch.setattr(a, "_stage_counts", stuck)
    began = time.perf_counter()
    with caplog.at_level("WARNING"):
        r = b.get("/cattle")
    took = time.perf_counter() - began
    monkeypatch.setattr(a, "_stage_counts", real)
    assert r.status_code == 503 and "The farm app is busy, please try again in a moment." in r.get_data(as_text=True)
    assert took < 3.5, took  # cut at 1 s, repeated once, cut again: not the 3 s + 3 s it would have waited
    assert any("time limit reached 2x" in rec.getMessage() for rec in caplog.records)
    assert b.get("/cattle").status_code == 200
    check(a)


def test_after_a_cut_the_bad_connection_is_never_handed_out_again(fresh_db, farm, short_limits, monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    real_counts, real_getconn, handed = a._stage_counts, a.pool.getconn, []
    monkeypatch.setattr(a, "_stage_counts", lambda *x, **k: a.q("SELECT pg_sleep(3)") or real_counts(*x, **k))

    def getconn(*args, **kw):
        c = real_getconn(*args, **kw)
        handed.append(c)
        return c
    monkeypatch.setattr(a.pool, "getconn", getconn)
    assert b.get("/cattle").status_code == 503
    cut = list(handed)
    assert cut and all(c.closed for c in cut)  # closed when given back: the pool can't reuse them
    monkeypatch.setattr(a, "_stage_counts", real_counts)
    handed.clear()
    assert b.get("/cattle").status_code == 200
    assert handed and not any(c is old for c in handed for old in cut)
    check(a)


def test_a_slow_save_is_sent_once_and_the_page_says_it_may_have_been_saved(fresh_db, farm, short_limits, monkeypatch):
    import time
    a = fresh_db
    with a.app.app_context():
        uid = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('slow1', 'x', 'Slow One',"
                   " 'customer')")
    admin = login(a, "admin", "admin123")
    _slow_trigger(a, "milk_payments", 2)
    real_execute = psycopg.Connection.execute
    try:
        inserts = _count_statements(monkeypatch, a, "INSERT INTO MILK_PAYMENTS")
        r = admin.post("/admin/milk/payments", {"customer_id": uid, "amount": "75", "mode": "Cash",
                                                "date": str(a.farm_today()), "request_id": "slow-save-1"},
                       headers={"Accept": "application/json"})
        monkeypatch.setattr(psycopg.Connection, "execute", real_execute)  # the short limits stay
        assert r.status_code == 503 and len(inserts) == 1  # never sent again by itself
        assert r.get_json()["message"] == "We could not confirm that this was saved. Please check before trying again."
        time.sleep(2.5)  # the database finishes the INSERT it had: that is why the page can't say "not saved"
        with a.app.app_context():
            assert a.q("SELECT count(*) AS n FROM milk_payments WHERE customer_id=%s", (uid,), one=True)["n"] <= 1
    finally:
        _drop_slow_trigger(a, "milk_payments")
    admin.get("/lang/mr")
    _slow_trigger(a, "milk_payments", 2)
    try:
        r = admin.post("/admin/milk/payments", {"customer_id": uid, "amount": "76", "mode": "Cash",
                                                "date": str(a.farm_today()), "request_id": "slow-save-2"})
        assert r.status_code == 503 and "हे जतन झाले की नाही याची खात्री करता आली नाही" in r.get_data(as_text=True)
    finally:
        time.sleep(2.5)
        _drop_slow_trigger(a, "milk_payments")
        admin.get("/lang/en")
    check(a)


def test_scripts_and_work_outside_a_page_have_no_time_limit(fresh_db, short_limits):
    """seed_demo.py and other scripts use q/ex in an app context, not a web request: no limit applies."""
    a = fresh_db
    with a.app.app_context():
        assert a._db_time_left() is None
        assert a.q("SELECT 1 AS done FROM pg_sleep(1.5)", one=True)["done"] == 1  # longer than the 1 s limit
    check(a)


def test_only_the_measured_heavy_routes_have_longer_limits(fresh_db):
    a = fresh_db
    longer = {name: fn.db_limits for name, fn in a.app.view_functions.items() if getattr(fn, "db_limits", None)}
    assert longer == {"records_export": (60, 120), "import_confirm": (60, 120), "client_confirm": (60, 120),
                      "admin_analytics_json": (a.DB_STATEMENT_LIMIT, 30)}


def test_a_heavy_route_has_time_for_a_statement_an_ordinary_page_would_be_cut_for(fresh_db, farm, short_limits,
                                                                                   monkeypatch):
    a = fresh_db
    b = login(a, "staff", "staff123")
    real_q = a.q

    def slow_inside_the_page(sql, *args, **kw):
        if a.g.get("db_limits") or a.request.endpoint == "records":  # the page's own reads, after the login check
            real_q("SELECT 1 FROM pg_sleep(1.5)")  # longer than the 1 s default limit
        return real_q(sql, *args, **kw)
    monkeypatch.setattr(a, "q", slow_inside_the_page)
    assert b.get("/records/milk/export.xlsx").status_code == 200  # its own limit: 60 s a statement
    assert b.get("/records/milk").status_code == 503  # an ordinary page: cut
    monkeypatch.setattr(a, "q", real_q)
    assert b.get("/records/milk").status_code == 200
    check(a)
