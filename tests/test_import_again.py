"""Step 4D: a grown or corrected farm file imported again. Services in the app get their result and their calving,
services on days in a row are both kept, empty fields are filled, every other difference is saved only with its tick
(and only while the app still has the value the summary showed), and the result page lists what the app has that the
file doesn't. Nothing is deleted. Made-up animals only; each case is a first file, then a second one."""
import hashlib
import html
import io
import re
from datetime import date, datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import farm_today, login
from i18n import MR
from test_client_cows import cow_book
from test_client_heats import heat_book
from test_simple_import import milk_file

D = datetime
NAMES = {11: "Asha", 12: "Bela", 13: "Chanda", 14: "Damini", 15: "Ganga", 16: "Hira", 17: "Indu", 18: "Jui",
         19: "Kamal", 20: "Lata", 21: "Mohini", 22: "Nanda", 23: "Padma", 24: "Radha", 25: "Sarita", 26: "Tulsi",
         27: "Usha", 28: "Vasu"}


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
             ("staff", generate_password_hash("staff123"), "Staff", "staff"))
        for n, name in NAMES.items():
            ids[n] = a.ex("INSERT INTO cattle (tag_no, name, sex, species, dob) VALUES (%s, %s, 'Female', 'Cow',"
                          " '2019-01-01')", (f"Cw {n}", name))
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def ex(a, sql, args=()):
    with a.app.app_context():
        return a.ex(sql, args)


def summary(b, data, fmt, **args):
    r = b.post("/import/farm", {"format": fmt, "client_file": (io.BytesIO(data), "file.xlsx")},
               content_type="multipart/form-data")
    assert r.status_code == 302, text(r)
    nonce = re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)
    return nonce, text(b.get(f"/import/farm/{nonce}", query_string=args))


def diff_rows(page):
    """[(the row's text, its tick)] of "Different from the app"."""
    if 'id="different"' not in page:
        return []
    part = page.split('id="different"')[1].split("</details>")[0]
    rows = re.findall(r"<tr>(.*?)</tr>", part, re.S)[1:]
    return [(re.sub(r"<[^>]+>", " ", r), re.search(r'name="use" value="([\w.]+)"', r).group(1)) for r in rows]


def tick_of(page, *words):
    return next(t for row, t in diff_rows(page) if all(w in row for w in words))


def confirm(b, nonce, use=()):
    return text(b.post(f"/import/farm/{nonce}/confirm", data={"use": list(use)}))


TABLES = ("cattle", "breedings", "calvings", "heats", "milk_records", "health_records", "vaccinations")


def snapshot(a):
    """Every row of the farm's tables: the same file again changes none of them."""
    out = {}
    for t in TABLES:
        rows = q(a, f"SELECT * FROM {t} ORDER BY id")
        out[t] = (len(rows), hashlib.sha1(repr([sorted(r.items()) for r in rows]).encode()).hexdigest())
    return out


def services(a, cid):
    return q(a, "SELECT id, date, pregnancy, actual_calving, bull_or_semen, notes FROM breedings WHERE cattle_id=%s"
                " ORDER BY date, id", (cid,))


def calvings(a, cid):
    return q(a, "SELECT id, date, kind, calf_sex, breeding_id FROM calvings WHERE cattle_id=%s ORDER BY date, id",
             (cid,))


# ---------------------------------------------------------------- the heat file again

def test_a_pending_service_gets_its_result_from_a_later_file(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    # a calving typed in the app, without its service: the file's service links it
    typed = ex(a, "INSERT INTO calvings (cattle_id, date, kind) VALUES (%s, '2026-12-06', 'Delivery')", (farm[14],))
    first = heat_book(semens=[[11, D(2026, 3, 1), "AI-N"], [12, D(2026, 3, 1), "AI-N"], [13, D(2026, 3, 1), "AI-N"],
                              [14, D(2026, 3, 1), "AI-N"]])
    nonce, _ = summary(b, first, "heats")
    confirm(b, nonce)
    assert [s["pregnancy"] for c in (11, 12, 13) for s in services(a, farm[c])] == ["Pending"] * 3
    s14 = services(a, farm[14])[0]
    assert (s14["pregnancy"], s14["actual_calving"]) == ("Confirmed", date(2026, 12, 6))
    assert calvings(a, farm[14])[0]["breeding_id"] == s14["id"] and calvings(a, farm[14])[0]["id"] == typed

    second = heat_book(semens=[[11, D(2026, 3, 1), "AI-N", "Delivery (6-Dec-26)"],
                               [12, D(2026, 3, 1), "AI-N", "Abortion (1-Jun-26)"],
                               [13, D(2026, 3, 1), "AI-N", D(2026, 3, 22), "AI-R"], [14, D(2026, 3, 1), "AI-N"]])
    nonce, page = summary(b, second, "heats")
    assert "3 services in the app get their result from the file" in page and "2 new records" not in page
    assert "Different from the app" not in page  # nothing to tick
    done = confirm(b, nonce)
    assert "3 services in the app got their result from the file" in done
    s11 = services(a, farm[11])[0]
    assert (s11["pregnancy"], s11["actual_calving"]) == ("Confirmed", date(2026, 12, 6))
    assert [(c["date"], c["kind"], c["breeding_id"]) for c in calvings(a, farm[11])] == [
        (date(2026, 12, 6), "Delivery", s11["id"])]
    assert [s["pregnancy"] for s in services(a, farm[12])] == ["Not pregnant"]
    assert [c["kind"] for c in calvings(a, farm[12])] == ["Abortion"]
    assert [(s["date"], s["pregnancy"]) for s in services(a, farm[13])] == [
        (date(2026, 3, 1), "Not pregnant"), (date(2026, 3, 22), "Pending")]

    before = snapshot(a)  # the same second file again adds and changes nothing
    nonce, page = summary(b, second, "heats")
    assert "0 new records" in page and "get their result" not in page and "Different from the app" not in page
    confirm(b, nonce)
    assert snapshot(a) == before


def test_a_result_changed_by_hand_is_kept_and_listed(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    nonce, _ = summary(b, heat_book(semens=[[15, D(2026, 3, 1), "AI-N"]]), "heats")
    confirm(b, nonce)
    sid = services(a, farm[15])[0]["id"]
    ex(a, "UPDATE breedings SET pregnancy='Not pregnant' WHERE id=%s", (sid,))  # by hand in the app
    second = heat_book(semens=[[15, D(2026, 3, 1), "AI-N", "Delivery (6-Dec-26)"]])
    nonce, page = summary(b, second, "heats")
    rows = diff_rows(page)
    assert len(rows) == 1 and all(w in rows[0][0] for w in ("Cw 15", "Pregnancy", "Not pregnant", "Confirmed (06 Dec 2026)"))
    assert 'checked' not in page.split('id="different"')[1].split("</details>")[0]
    done = confirm(b, nonce)  # no tick: the app keeps its result
    assert services(a, farm[15])[0]["pregnancy"] == "Not pregnant"
    assert ("Cw 15, 2026-03-01: Pregnancy is Not pregnant in the app and Confirmed (06 Dec 2026) in the file; the app "
            "keeps its value.") in done.split('id="left-out"')[1]
    nonce, page = summary(b, second, "heats")  # the tick
    done = confirm(b, nonce, [tick_of(page, "Cw 15", "Pregnancy")])
    s = services(a, farm[15])[0]
    assert (s["pregnancy"], s["actual_calving"]) == ("Confirmed", date(2026, 12, 6))
    assert calvings(a, farm[15])[0]["breeding_id"] == sid
    assert "Cw 15, 01 Mar 2026: Pregnancy: Not pregnant → Confirmed (06 Dec 2026)" in done.split('id="changed"')[1]


def test_services_on_two_days_in_a_row_are_both_kept(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    nonce, _ = summary(b, heat_book(semens=[[16, D(2026, 2, 1), "AI-N"]], obs=[[1, 17, "AI-B", D(2026, 5, 8)]]),
                       "heats")
    confirm(b, nonce)
    second = heat_book(semens=[[16, D(2026, 2, 1), "AI-N", D(2026, 2, 2), "AI-N"], [17, D(2026, 5, 7), "AI-B"]],
                       obs=[[1, 17, "AI-B", D(2026, 5, 8)]])
    nonce, page = summary(b, second, "heats")
    assert "1 new record" in page
    confirm(b, nonce)
    assert [s["date"] for s in services(a, farm[16])] == [date(2026, 2, 1), date(2026, 2, 2)]
    # Semens 7 May and Under Observation 8 May are one service, the app's 8 May: no second one
    assert [s["date"] for s in services(a, farm[17])] == [date(2026, 5, 8)]


def test_a_calfs_sex_is_filled_then_a_correction_needs_the_tick(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    for sex in (None, "Female"):
        nonce, _ = summary(b, heat_book(dd=[[1, D(2026, 10, 1), "Cw 18", sex]]), "heats")
        confirm(b, nonce)
    assert [(c["date"], c["calf_sex"]) for c in calvings(a, farm[18])] == [(date(2026, 10, 1), "Female")]
    nonce, page = summary(b, heat_book(dd=[[1, D(2026, 10, 1), "Cw 18", "Male"]]), "heats")
    row = diff_rows(page)[0][0]
    assert "Calf's sex" in row and "Female" in row and "Male" in row
    confirm(b, nonce)
    assert calvings(a, farm[18])[0]["calf_sex"] == "Female"
    nonce, page = summary(b, heat_book(dd=[[1, D(2026, 10, 1), "Cw 18", "Male"]]), "heats")
    confirm(b, nonce, [tick_of(page, "Calf's sex")])
    assert [c["calf_sex"] for c in calvings(a, farm[18])] == ["Male"]


def test_a_calving_date_moved_by_the_tick_and_its_service_follows(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    first = heat_book(semens=[[23, D(2025, 8, 1), "AI-N"]], dd=[[1, D(2026, 5, 10), "Cw 23", "Male"]])
    nonce, _ = summary(b, first, "heats")
    confirm(b, nonce)
    assert services(a, farm[23])[0]["actual_calving"] == date(2026, 5, 10)
    second = heat_book(semens=[[23, D(2025, 8, 1), "AI-N"]], dd=[[1, D(2026, 5, 14), "Cw 23", "Male"]])
    nonce, page = summary(b, second, "heats")
    assert "row not saved" not in page
    confirm(b, nonce, [tick_of(page, "Cw 23", "Calving date", "10 May 2026", "14 May 2026")])
    assert [c["date"] for c in calvings(a, farm[23])] == [date(2026, 5, 14)]
    assert services(a, farm[23])[0]["actual_calving"] == date(2026, 5, 14)
    nonce, page = summary(b, second, "heats")
    assert "Different from the app" not in page and "0 new records" in page


def test_an_old_pending_service_gets_a_tick_to_not_pregnant(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    sid = ex(a, "INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
                " (%s, '2025-06-01', 'Artificial insemination', 'AI-N', 'Pending')", (farm[24],))
    nonce, page = summary(b, heat_book(semens=[[24, D(2025, 6, 1), "AI-N"]]), "heats")
    confirm(b, nonce)
    assert services(a, farm[24])[0]["pregnancy"] == "Pending"  # without the tick
    nonce, page = summary(b, heat_book(semens=[[24, D(2025, 6, 1), "AI-N"]]), "heats")
    confirm(b, nonce, [tick_of(page, "Cw 24", "Pregnancy", "Pending", "Not pregnant")])
    s = services(a, farm[24])[0]
    assert (s["id"], s["pregnancy"], s["notes"]) == (sid, "Not pregnant", "Result not in the client's file")


def test_in_the_app_not_in_this_file_lists_a_typed_heat_and_deletes_nothing(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    data = heat_book(cycle=[[25, D(2026, 4, 1), D(2026, 5, 1)]])
    nonce, _ = summary(b, data, "heats")
    confirm(b, nonce)
    typed = ex(a, "INSERT INTO heats (cattle_id, date) VALUES (%s, '2026-04-20')", (farm[25],))
    outside = ex(a, "INSERT INTO heats (cattle_id, date) VALUES (%s, '2026-06-20')", (farm[25],))  # after the file
    nonce, _ = summary(b, data, "heats")
    done = confirm(b, nonce)
    part = done.split('<details class="card" id="not-in-file">')[1].split("</details>")[0]
    assert "In the app, not in this file (1)" in part and "Records typed in the app are listed too." in part
    assert "Cw 25" in part and "20 Apr 2026" in part and f'href="/records/heats/{typed}/edit"' in part
    assert f"/records/heats/{outside}/edit" not in part
    assert len(q(a, "SELECT id FROM heats WHERE cattle_id=%s", (farm[25],))) == 4  # nothing deleted


# ---------------------------------------------------------------- the milk file again

def test_litres_corrected_with_and_without_the_tick(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    label = "Cw 19 (Kamal)"
    nonce, _ = summary(b, milk_file([(label, [(8, 8), (8, 8), (8, 8)])]), "milk")
    confirm(b, nonce)
    day = farm_today() - timedelta(days=4)
    litres = lambda: q(a, "SELECT litres FROM milk_records WHERE cattle_id=%s AND date=%s AND session='Morning'",  # noqa: E731
                       (farm[19], day), one=True)["litres"]
    second = milk_file([(label, [(8, 8), (9, 8), (8, 8)])])
    nonce, page = summary(b, second, "milk")
    assert "Different from the app (1)" in page
    done = confirm(b, nonce)
    assert litres() == 8 and f"{label}, {day.isoformat()}, Morning: 9 in the file, 8 in the app; the app keeps its " \
        "value." in done
    nonce, page = summary(b, second, "milk", all="1")  # Tick all: this page's one line
    assert '<details class="diffs" id="different" open>' in page and 'checked' in page
    assert '"Tick all" ticks every line of this list.' in page
    done = confirm(b, nonce, [tick_of(page, label)])
    assert litres() == 9 and "Litres, Morning: 8 → 9" in done.split('id="changed"')[1]
    before = snapshot(a)
    nonce, page = summary(b, second, "milk")
    assert "Different from the app" not in page
    confirm(b, nonce)
    assert snapshot(a) == before


def test_a_value_changed_in_the_app_after_the_summary_is_not_overwritten(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    label = "Cw 20 (Lata)"
    nonce, _ = summary(b, milk_file([(label, [(8, 8), (8, 8)])]), "milk")
    confirm(b, nonce)
    day = farm_today() - timedelta(days=3)
    nonce, page = summary(b, milk_file([(label, [(8, 8), (9, 8)])]), "milk")
    tick = tick_of(page, label)
    ex(a, "UPDATE milk_records SET litres=7 WHERE cattle_id=%s AND date=%s AND session='Morning'", (farm[20], day))
    done = confirm(b, nonce, [tick])
    assert q(a, "SELECT litres FROM milk_records WHERE cattle_id=%s AND date=%s AND session='Morning'",
             (farm[20], day), one=True)["litres"] == 7
    assert (f"{label}: Litres, Morning changed in the app after the summary, so the file's value was not used."
            in done.split('id="left-out"')[1]) and 'id="changed"' not in done


def test_an_emptied_milk_cell_is_listed_not_deleted(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    label = "Cw 26 (Tulsi)"
    nonce, _ = summary(b, milk_file([(label, [(8, 8), (8, 8), (8, 8)])]), "milk")
    confirm(b, nonce)
    day = farm_today() - timedelta(days=4)
    rid = q(a, "SELECT id FROM milk_records WHERE cattle_id=%s AND date=%s AND session='Morning'", (farm[26], day),
            one=True)["id"]
    nonce, _ = summary(b, milk_file([(label, [(8, 8), (None, 8), (8, 8)])]), "milk")
    done = confirm(b, nonce)
    part = done.split('id="not-in-file"')[1].split("</details>")[0]
    assert "In the app, not in this file (1)" in part and f'href="/records/milk/{rid}/edit"' in part
    assert q(a, "SELECT count(*) AS n FROM milk_records WHERE cattle_id=%s", (farm[26],), one=True)["n"] == 6


def test_more_than_300_differences_come_in_pages_newest_first(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    label = "Cw 27 (Usha)"
    nonce, _ = summary(b, milk_file([(label, [(8, None)] * 302)]), "milk")
    confirm(b, nonce)
    second = milk_file([(label, [(9, None)] * 302)])
    newest, oldest = farm_today() - timedelta(days=3), farm_today() - timedelta(days=304)
    nonce, page = summary(b, second, "milk")
    rows = diff_rows(page)
    assert "Different from the app (302)" in page and len(rows) == 300
    assert newest.strftime("%d %b %Y") in rows[0][0] and "Lines 1–300 of 302." in page
    assert f"/import/farm/{nonce}?page=2#different" in page and "Previous" not in page
    page = text(b.get(f"/import/farm/{nonce}", query_string={"page": "2", "all": "1"}))
    rows = diff_rows(page)
    assert len(rows) == 2 and oldest.strftime("%d %b %Y") in rows[-1][0] and "Lines 301–302 of 302." in page
    assert "Previous" in page and f"?page=1#different" in page
    assert page.count('name="use"') == 2 and page.count(" checked>") == 2
    assert '"Tick all" ticks only the lines on this page.' in page
    done = confirm(b, nonce, [t for _, t in rows])
    got = {r["date"]: r["litres"] for r in q(a, "SELECT date, litres FROM milk_records WHERE cattle_id=%s",
                                               (farm[27],))}
    assert sorted(d for d, v in got.items() if v == 9) == [oldest, oldest + timedelta(days=1)]
    assert sum(1 for v in got.values() if v == 8) == 300 and "2 values changed to the file's" in done


# ---------------------------------------------------------------- Cow Details again

def test_a_corrected_medicine_line_is_a_difference_not_a_second_record(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    book = lambda med: cow_book(("21 (Mohini)", [["NAME", "Mohini"], ["MEDICINE", D(2025, 1, 5), None, None, med]]))  # noqa: E731
    nonce, _ = summary(b, book("Digestol 10 ml"), "cows")
    confirm(b, nonce)
    nonce, page = summary(b, book("Digestol 15 ml"), "cows")
    assert "0 new records" in page
    row = diff_rows(page)[0][0]
    assert "Treatment / medicine" in row and "Digestol 10 ml" in row and "Digestol 15 ml" in row
    confirm(b, nonce)
    health = lambda: [h["treatment"] for h in q(a, "SELECT treatment FROM health_records WHERE cattle_id=%s",  # noqa: E731
                                                  (farm[21],))]
    assert health() == ["Digestol 10 ml"]
    nonce, page = summary(b, book("Digestol 15 ml"), "cows")
    confirm(b, nonce, [tick_of(page, "Digestol 15 ml")])
    assert health() == ["Digestol 15 ml"]
    before = snapshot(a)
    nonce, page = summary(b, book("Digestol 15 ml"), "cows")
    assert "Different from the app" not in page and "0 new records" in page
    confirm(b, nonce)
    assert snapshot(a) == before


def test_a_changed_pregnancy_line_replaces_the_old_one_only_with_the_tick(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    book = lambda t: cow_book(("22 (Nanda)", [["NAME", "Nanda"], ["PREGNANCY", t],  # noqa: E731
                                              ["MEDICINE", D(2025, 2, 1), None, None, "Tonic"]]))
    nonce, _ = summary(b, book("2 times"), "cows")
    confirm(b, nonce)
    notes = lambda: q(a, "SELECT notes FROM cattle WHERE id=%s", (farm[22],), one=True)["notes"]  # noqa: E731
    assert notes() == "Client's file: PREGNANCY 2 times"
    nonce, page = summary(b, book("3 times"), "cows")
    confirm(b, nonce)
    assert notes() == "Client's file: PREGNANCY 2 times"  # no second line
    nonce, page = summary(b, book("3 times"), "cows")
    confirm(b, nonce, [tick_of(page, "Notes", "PREGNANCY 3 times")])
    assert notes() == "Client's file: PREGNANCY 3 times"


def test_health_records_not_in_the_file_are_listed(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    book = cow_book(("28 (Vasu)", [["NAME", "Vasu"], ["MEDICINE", D(2025, 1, 1), None, None, "Tonic"],
                                   [None, D(2025, 3, 1), None, None, "Calcium"]]))
    nonce, _ = summary(b, book, "cows")
    confirm(b, nonce)
    typed = ex(a, "INSERT INTO health_records (cattle_id, date, kind, treatment) VALUES (%s, '2025-02-01',"
                  " 'Treatment', 'Mastitis tube')", (farm[28],))
    nonce, _ = summary(b, book, "cows")
    done = confirm(b, nonce)
    part = done.split('id="not-in-file"')[1].split("</details>")[0]
    assert "Mastitis tube" in part and f'href="/records/health/{typed}/edit"' in part and "Tonic" not in part


# ---------------------------------------------------------------- pages

def test_the_pages_in_marathi_and_staff_are_refused(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    s = login(a, "staff", "staff123")
    label = "Cw 19 (Kamal)"
    nonce, _ = summary(b, milk_file([(label, [(8, 8), (10, 8), (8, 8)])]), "milk")
    assert s.get(f"/import/farm/{nonce}").status_code == 403
    assert s.post(f"/import/farm/{nonce}/confirm", data={"use": "x.y"}).status_code == 403
    b.get("/lang/mr")
    page = text(b.get(f"/import/farm/{nonce}"))
    assert MR["Different from the app"] in page and MR["Use the file's value"] in page and MR["Tick all"] in page
    assert "Different from the app" not in page and "Use the file's value" not in page
    b.post(f"/import/farm/{nonce}/cancel")
    b.get("/lang/en")


def test_a_confirmed_service_is_contradicted_only_by_an_abortion(farm):
    a, b = farm["a"], login(farm["a"], "admin", "admin123")
    sid = ex(a, "INSERT INTO breedings (cattle_id, date, method, bull_or_semen, pregnancy) VALUES"
                " (%s, '2026-03-01', 'Artificial insemination', 'AI-N', 'Confirmed')", (farm[26],))
    nonce, page = summary(b, heat_book(semens=[[26, D(2026, 3, 1), "AI-N"]], cycle=[[26, D(2026, 4, 10)]]), "heats")
    assert not diff_rows(page)  # a heat written after a confirmation is a note, not a result
    confirm(b, nonce)
    nonce, page = summary(b, heat_book(semens=[[26, D(2026, 3, 1), "AI-N", "Abortion (1-Jul-26)"]]), "heats")
    row = diff_rows(page)[0][0]
    assert "Pregnancy" in row and "Confirmed" in row and "Not pregnant" in row
    confirm(b, nonce)
    assert services(a, farm[26])[0]["pregnancy"] == "Confirmed" and services(a, farm[26])[0]["id"] == sid
