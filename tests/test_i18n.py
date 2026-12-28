"""English / Marathi: every interface text has a Marathi version, the switch works, and the website shows."""
import ast
import glob
import io
import os
import re
import string
from datetime import date
from xml.etree import ElementTree

import pytest

import i18n
import panchang
from conftest import ROOT, Browser, login
from werkzeug.security import generate_password_hash


def _template_texts():
    """Every literal passed to _() in the templates, plus the label lists the templates loop over."""
    found = set()
    for path in glob.glob(os.path.join(ROOT, "templates", "*.html")):
        s = open(path, encoding="utf-8").read()
        found |= set(re.findall(r"_\(\s*'([^']*)'", s)) | set(re.findall(r'_\(\s*"([^"]*)"', s))
        # {% for x in ['Active', ...] %}, [('health', 'Health'), ...] and the cattle form's opts([...])
        lists = re.findall(r"{%\s*for [\w, ]+ in (\[.*?\])\s*%}", s) + re.findall(r"opts\((\[.*?\])", s)
        for lst in lists:
            for item in ast.literal_eval(lst):
                found.add(item[-1] if isinstance(item, tuple) else item)
    return found - {""}


def _code_texts():
    """Texts passed to tr() in app.py and services/ (bulk_io, nakshatra, milk), and bulk_io's messages, msg()."""
    found = set()
    for name in ("app.py", os.path.join("services", "bulk_io.py"), os.path.join("services", "checks.py"),
                 os.path.join("services", "nakshatra.py"),
                 os.path.join("services", "milk.py")):
        s = open(os.path.join(ROOT, name), encoding="utf-8").read()
        found |= {"".join(re.findall(r'"([^"]*)"', m)) for m in re.findall(r'\b(?:tr|msg)\(((?:"[^"]*"\s*)+)', s)}
    return found


def _data_texts(app):
    """Values kept in English in the code or the database and translated for display."""
    out = {*app.SPECIES, *app.BREEDS, *app.PRODUCT_CATEGORIES, *app.ORDER_STATUSES,
           *app.TASK_KINDS.values(), *app.REPEATS.values(),
           "Admin", "Staff", "Customer", "Shukla", "Krishna", "Purnima", "Amavasya", "Sangli",
           i18n.BRAND, i18n.COMPANY, i18n.TAGLINE}
    for cfg in app.RECORDS.values():
        out |= {cfg["title"], cfg["one"], cfg["one"] + "s"}
        for _, label, _, options in cfg["fields"]:
            out |= {label, label.replace(" (blank = auto)", ""), *(options or [])}
    out |= {label for label, _ in app.USER_SORTS.values()}
    out |= {*app.breeding.TITLES.values(), *app.breeding.STATUS_LABELS.values(), *app.breeding.DRY_LABELS,
            app.breeding.REINSEMINATE, *app.breeding.STAGES.values(), *app.PURITY, *app.A2_STATUSES,
            *app.taskflow.STATUS_LABELS.values(), *app.taskflow.ACTIONS.values()}
    milk = app.msub  # milk subscriptions: frequencies, slots, statuses... are stored in English, shown translated
    out |= {*milk.FREQUENCIES.values(), *milk.WEEKDAY_LABELS, *milk.SLOTS, *milk.SUB_STATUSES, *milk.KINDS,
            *milk.KINDS.values(), *milk.REQUEST_STATUSES, *milk.DELIVERY_STATUSES, *milk.SOURCES.values(),
            *milk.COMPLAINT_STATUSES, *milk.PAY_MODES, *milk.REASONS.values(), milk.NOT_ANSWERED, milk.CUTOFF_TEXT,
            *(word for word, _ in milk.STATES.values()), *milk.LOCKED.values(), "Under review"}
    out |= {*panchang.TITHIS, *panchang.WEEKDAYS, *panchang.RASHIS}
    out |= {n[i] for n in panchang.NAKSHATRAS for i in (2, 3, 4)}
    out |= {a[3] for a in panchang.AGNIVAS.values()}
    return out


def test_every_text_has_marathi(app_module):
    texts = _template_texts() | _code_texts() | _data_texts(app_module)
    assert sorted(t for t in texts if t not in i18n.MR) == []


def test_placeholders_match():
    fields = lambda s: sorted(f for _, f, _, _ in string.Formatter().parse(s) if f)  # noqa: E731
    assert [k for k, v in i18n.MR.items() if fields(k) != fields(v)] == []


@pytest.mark.parametrize("hour, minute, en, mr", [
    (0, 5, "12:05 AM", "रात्री 12:05"), (4, 7, "4:07 AM", "पहाटे 4:07"), (6, 31, "6:31 AM", "सकाळी 6:31"),
    (11, 59, "11:59 AM", "सकाळी 11:59"), (12, 0, "12:00 PM", "दुपारी 12:00"), (14, 15, "2:15 PM", "दुपारी 2:15"),
    (18, 30, "6:30 PM", "सायंकाळी 6:30"), (22, 13, "10:13 PM", "रात्री 10:13"), (23, 59, "11:59 PM", "रात्री 11:59"),
])
def test_12_hour_clock(hour, minute, en, mr):
    from datetime import time
    assert i18n.clock_text(time(hour, minute), "en") == en
    assert i18n.clock_text(time(hour, minute), "mr") == mr


def test_marathi_dates():
    d = date(2026, 10, 23)  # a Friday
    assert i18n.date_text(d, "%a %d %b %Y", "mr") == "शुक्र 23 ऑक्टो 2026"
    assert i18n.date_text(d, "%a %d %b %Y", "en") == "Fri 23 Oct 2026"


def test_website_for_visitors(fresh_db):
    b = Browser(fresh_db.app.test_client())
    page = b.get("/").get_data(as_text=True)
    assert "VrushaA2 Dairy Tech" in page and "From sanskar to prosperity" in page
    assert "brand/logo-full.svg" in page and 'href="/login"' in page and 'href="/login?next=/shop"' in page
    assert 'href="/register"' in b.get("/how-to-order").get_data(as_text=True)  # signing up is explained there
    assert "Gaushala" not in page
    assert b.get("/static/brand/logo-mark.svg").status_code == 200


@pytest.mark.parametrize("name", ["logo-mark.svg", "logo-full.svg"])
def test_logo_is_valid_svg(name):
    # browsers show nothing for an SVG that is not well-formed XML (e.g. an undeclared namespace prefix)
    root = ElementTree.parse(os.path.join(ROOT, "static", "brand", name)).getroot()
    assert root.tag == "{http://www.w3.org/2000/svg}svg" and root.get("viewBox")


def test_switch_to_marathi_and_back(fresh_db):
    b = Browser(fresh_db.app.test_client())
    r = b.get("/lang/mr?next=/login")
    assert r.status_code == 302 and r.headers["Location"].endswith("/login")
    page = b.get("/login").get_data(as_text=True)
    assert '<html lang="mr">' in page and "वापरकर्ता नाव" in page and "वृषाA2 डेरीटेक" in page
    home = b.get("/").get_data(as_text=True)
    assert "संस्कारातून समृद्धीकडे" in home and "आमची मूल्ये" in b.get("/about").get_data(as_text=True)
    b.get("/lang/en")
    assert "Username" in b.get("/login").get_data(as_text=True)


@pytest.mark.parametrize("nxt", ["//evil.example", "https://evil.example", "/\\evil.example"])
def test_switch_only_returns_to_this_site(fresh_db, nxt):
    r = Browser(fresh_db.app.test_client()).get("/lang/mr", query_string={"next": nxt})
    assert r.headers["Location"] == "/"


def test_unknown_language_is_ignored(fresh_db):
    b = Browser(fresh_db.app.test_client())
    b.get("/lang/xx")
    assert '<html lang="en">' in b.get("/login").get_data(as_text=True)


# ------------------------------------------------------------------ text people type

class Asked(list):
    def __init__(self):
        super().__init__()
        self.names = []


@pytest.fixture
def fake_translator(fresh_db, monkeypatch):
    """Stands in for MyMemory (meaning: 'Brown' -> 'मरा:Brown') and for Google Input Tools (names by sound:
    'gauri' -> 'नाव:gauri'), and records what each was asked: the list itself (meaning), .names (by sound)."""
    asked = Asked()

    def translate(texts, lang, email=None):
        asked.append(sorted(texts))
        return {t: "मरा:" + t for t in texts}

    def by_sound(words, timeout=4):
        asked.names.append(sorted(words))
        return {w: "नाव:" + w for w in words}
    monkeypatch.setattr(fresh_db, "DATA_TRANSLATION", True)
    monkeypatch.setattr(fresh_db, "_translation_paused_until", 0.0)
    monkeypatch.setattr(fresh_db, "_names_paused_until", 0.0)
    monkeypatch.setattr(fresh_db.i18n, "machine_translate", translate)
    monkeypatch.setattr(fresh_db.i18n, "transliterate", by_sound)
    with fresh_db.app.app_context():
        fresh_db.ex("DELETE FROM text_translations")
    return asked


def test_typed_text_is_translated_and_names_written_by_sound_once_and_remembered(fresh_db, fake_translator):
    """Notes and colours are translated for their meaning (MyMemory); an animal's name is written by sound (Google
    Input Tools), never translated as a word. Each is asked once, saved, and read from the database afterwards."""
    with fresh_db.app.app_context():
        cid = fresh_db.ex("INSERT INTO cattle (tag_no, name, species, sex, breed, color, notes)"
                          " VALUES ('TR-1', 'Gauri', 'Cow', 'Female', 'Gir', 'Brown', 'Calm cow')")
    admin = login(fresh_db, "admin", "admin123")
    assert "Gauri" in admin.get("/cattle").get_data(as_text=True)  # English: nothing translated or asked
    assert fake_translator == [] and fake_translator.names == []
    admin.get("/lang/mr")
    page = admin.get(f"/cattle/{cid}").get_data(as_text=True)
    assert "नाव:gauri" in page and "मरा:Brown" in page and "मरा:Calm cow" in page
    assert "गीर" in page  # a breed from the list comes from i18n.MR, not the service
    assert not any("Gir" in batch for batch in fake_translator)
    assert not any("Gauri" in batch for batch in fake_translator)  # a name is never sent to be translated
    sent = {w for batch in fake_translator.names for w in batch}  # the menu's "Farm Administrator" too
    assert "gauri" in sent and not sent & {"tr", "tr-1", "1"}  # never the tag TR-1
    with fresh_db.app.app_context():
        saved = {(r["source"], r["lang"]): r["translated"] for r in fresh_db.q("SELECT * FROM text_translations")}
    assert saved[("gauri", "mr-name")] == "नाव:gauri" and saved[("Brown", "mr")] == "मरा:Brown"
    asked, named = len(fake_translator), len(fake_translator.names)
    assert "नाव:gauri" in admin.get("/cattle").get_data(as_text=True)
    assert (len(fake_translator), len(fake_translator.names)) == (asked, named)  # read from the database


def test_unreachable_services_leave_english_or_local_letters_and_pause(fresh_db, fake_translator, monkeypatch):
    """MyMemory down: the note stays in English. Google Input Tools down: the name is written by the local rules
    for that page only (not saved, so Google is asked again later). Each service is then left alone 10 minutes."""
    calls, named = [], []
    monkeypatch.setattr(fresh_db.i18n, "machine_translate", lambda texts, lang, email=None: calls.append(1) or {})
    monkeypatch.setattr(fresh_db.i18n, "transliterate", lambda words, timeout=4: named.append(1) or {})
    with fresh_db.app.app_context():
        fresh_db.ex("INSERT INTO cattle (tag_no, name, species, sex, notes) VALUES ('TR-2', 'Shyama', 'Cow', 'Female',"
                    " 'Very calm')")
    admin = login(fresh_db, "admin", "admin123")
    admin.get("/lang/mr")
    page = admin.get("/cattle").get_data(as_text=True)
    assert fresh_db.i18n.translit_local("shyama") in page and "Shyama" not in page.split("<main", 1)[1]
    with fresh_db.app.app_context():
        cid = fresh_db.q("SELECT id FROM cattle WHERE tag_no='TR-2'", one=True)["id"]
    assert "Very calm" in admin.get(f"/cattle/{cid}").get_data(as_text=True)  # the meaning: English
    admin.get("/cattle")
    assert len(calls) == 1 and len(named) == 1  # paused after the failure instead of slowing every page
    with fresh_db.app.app_context():
        assert fresh_db.q("SELECT count(*) AS n FROM text_translations", one=True)["n"] == 0  # nothing saved


def test_marathi_text_typed_by_people_is_left_alone(fresh_db, fake_translator):
    with fresh_db.app.app_context():
        fresh_db.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('TR-3', 'गंगा', 'Cow', 'Female')")
    admin = login(fresh_db, "admin", "admin123")
    admin.get("/lang/mr")
    admin.get("/cattle")
    assert not any("गंगा" in batch for batch in fake_translator)
    assert not any("गंगा" in batch for batch in fake_translator.names)  # Devanagari: shown as typed, never sent


def test_machine_translate_drops_the_limit_notice(monkeypatch):
    class Fake:
        def __init__(self, **kw):
            pass

        def translate(self, text):
            return "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY" if text == "b" else "&quot;क&quot;"
    monkeypatch.setattr(i18n, "MyMemoryTranslator", Fake)
    assert i18n.machine_translate(["a", "b", "x" * 600]) == {"a": '"क"'}  # notice dropped, too-long text not sent


def test_messages_follow_the_language(fresh_db):
    b = Browser(fresh_db.app.test_client())
    b.get("/lang/mr")
    b.get("/login")
    page = b.post("/login", {"username": "admin", "password": "wrong"}).get_data(as_text=True)
    assert "वापरकर्ता नाव किंवा पासवर्ड चुकीचा आहे" in page
    admin = login(fresh_db, "admin", "admin123")
    admin.get("/lang/mr")
    dash = admin.get("/dashboard").get_data(as_text=True)
    assert "गोठा डॅशबोर्ड" in dash and "बाहेर पडा" in dash


def test_every_plural_text_in_the_templates_has_marathi():
    """plural(n, '{n} animal', '{n} animals'): both forms are looked up in i18n.MR."""
    import glob
    found = set()
    for path in glob.glob(os.path.join(ROOT, "templates", "*.html")):
        for one, many in re.findall(r"plural\([^,]+,\s*'([^']+)',\s*'([^']+)'", open(path, encoding="utf-8").read()):
            found |= {one, many}
    assert found and not [t for t in found if t not in i18n.MR]
    assert i18n.plural(1, "{n} animal", "{n} animals", "mr") == "1 जनावर"
    assert i18n.plural(3, "{n} animal", "{n} animals", "mr") == "3 जनावरे"


# ------------------------------------------------------------------ names written by sound, the admin's Marathi words

def test_tokens_that_are_not_words_stay_as_typed_and_are_never_sent():
    for token in ("98220 12345".split()[0], "asha@example.com", "https://vrusha.example/x", "416416", "GIR-101",
                  "123456789012", "HF", "शुभम", "4B"):
        assert i18n.keep_as_typed(token), token
    words = i18n.name_words("Asha Patil, Plot 4B, 98220 12345, asha@example.com, Sangli - 416416, GIR-101")
    assert words == ["asha", "patil", "plot", "sangli"]  # no phone, email, pincode, house number or tag
    shown = i18n.by_sound("Plot 4B, Main road, Sangli - 416416", lambda w: w.upper())
    assert shown == "PLOT 4B, MAIN ROAD, SANGLI - 416416"


def test_local_rules_write_common_names():
    assert [i18n.translit_local(w) for w in ("Shruti", "Niranjan", "Kamdhenu", "Gauri")] == \
        ["श्रुती", "निरंजन", "कामधेनु", "गौरी"]
    assert i18n.translit_local("Zoë") == "Zoë"  # a letter the rules don't know: the word stays as typed


def test_google_down_and_a_word_the_rules_cant_write_stays_as_typed(fresh_db, fake_translator, monkeypatch):
    monkeypatch.setattr(fresh_db.i18n, "transliterate", lambda words, timeout=4: {})
    with fresh_db.app.app_context():
        fresh_db.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('TR-9', 'Zoë Patil', 'Cow', 'Female')")
    admin = login(fresh_db, "admin", "admin123")
    admin.get("/lang/mr")
    page = admin.get("/cattle").get_data(as_text=True)
    assert f"Zoë {i18n.translit_local('patil')}" in page  # Patil by the rules, Zoë as typed


def test_a_correction_is_kept_and_never_overwritten(fresh_db, fake_translator):
    a = fresh_db
    admin = login(a, "admin", "admin123")
    r = admin.post("/admin/translations", {"source": "Gauri", "lang": "mr-name", "translated": "गौरी"},
                   follow_redirects=True)
    assert "Saved: gauri is shown as गौरी." in r.get_data(as_text=True)
    with a.app.test_request_context():
        a._save_found("mr-name", {"gauri": "नाव:gauri", "patil": "नाव:patil"})  # an automatic save
        rows = {x["source"]: x for x in a.q("SELECT * FROM text_translations WHERE lang='mr-name'")}
    assert rows["gauri"]["translated"] == "गौरी" and rows["gauri"]["manual"] and rows["gauri"]["updated_by"]
    assert rows["patil"]["translated"] == "नाव:patil" and not rows["patil"]["manual"]
    page = admin.get("/admin/translations?kind=mr-name&q=ga").get_data(as_text=True)
    assert "गौरी" in page and "Corrected" in page and "नाव:patil" not in page
    admin.post("/admin/translations", {"action": "clear"})  # clear the automatic ones: the correction stays
    with a.app.app_context():
        left = {(x["source"], x["lang"]): x["translated"] for x in a.q("SELECT * FROM text_translations")}
    assert left == {("gauri", "mr-name"): "गौरी"}
    with a.app.app_context():
        a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES ('TR-10', 'Gauri', 'Cow', 'Female')")
    admin.get("/lang/mr")
    assert "गौरी" in admin.get("/cattle").get_data(as_text=True)
    admin.get("/lang/en")
    assert admin.post("/admin/translations", {"source": "two words", "lang": "mr-name", "translated": "x"},
                      follow_redirects=True).get_data(as_text=True).count("one word at a time") == 1
    with a.app.app_context():
        if not a.q("SELECT 1 FROM users WHERE username='staff9'"):
            a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('staff9', %s, 'Staff Nine',"
                 " 'staff')", (generate_password_hash("staff123"),))
    assert login(a, "staff9", "staff123").get("/admin/translations").status_code == 403  # the admin's page only


def test_fixed_meanings_come_before_the_service(fresh_db, fake_translator):
    with fresh_db.app.app_context():
        fresh_db.ex("INSERT INTO products (name, category, description, price, unit, stock) VALUES"
                    " ('Masala chhaas', 'Curd & Buttermilk', 'Set overnight in clay pots.', 25, 'bottle', 5)")
    b = login(fresh_db, "admin", "admin123")
    b.get("/lang/mr")
    page = b.get("/shop").get_data(as_text=True)
    assert "मसाला ताक" in page and "मातीच्या भांड्यांत रात्रभर लावलेले दही." in page
    assert not any("Masala chhaas" in batch or "Set overnight in clay pots." in batch for batch in fake_translator)


def test_names_never_go_through_the_meaning_filter():
    import glob
    for path in glob.glob(os.path.join(ROOT, "templates", "*.html")):
        text = open(path, encoding="utf-8").read()
        assert not re.search(r"\b(full_name|assignee|approver|by_name|marked_by|cname|city)\|dv\b", text), path


def test_exports_keep_the_text_as_typed(fresh_db, fake_translator):
    """The milk bill's Excel file has the products' names as typed, also when the page is in Marathi."""
    from openpyxl import load_workbook
    a = fresh_db
    with a.app.app_context():
        uid = a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES ('exp1', 'x', 'Exp One',"
                   " 'customer')")
        pid = a.ex("INSERT INTO products (name, category, price, unit, stock) VALUES ('Cow ghee', 'Ghee', 900, 'kg', 5)")
        oid = a.ex("INSERT INTO orders (user_id, status, total, expected_delivery, bill_with_milk) VALUES"
                   " (%s, 'Delivered', 900, %s, 1)", (uid, a.farm_today()))
        a.ex("INSERT INTO order_items (order_id, product_id, name, price, qty) VALUES (%s, %s, 'Cow ghee', 900, 1)",
             (oid, pid))
        a.get_db().execute("INSERT INTO text_translations (source, lang, translated) VALUES ('Cow ghee', 'mr', 'गायीचे तूप')")
    admin = login(a, "admin", "admin123")
    admin.get("/lang/mr")
    wb = load_workbook(io.BytesIO(admin.get(f"/admin/milk/bills/{uid}.xlsx").get_data()))
    cells = [c for row in wb.active.iter_rows(values_only=True) for c in row if isinstance(c, str)]
    assert any("Cow ghee" in c for c in cells) and not any("गायीचे तूप" in c for c in cells)
    admin.get("/lang/en")
