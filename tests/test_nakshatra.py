"""Nakshatra cattle: the list of 27, the birth nakshatra, the cattle form, register filter, Excel, the wheel on the
dashboard and the public /nakshatra page. (Migration 0009 is tested in test_scripts.py.)"""
import io
import re
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from werkzeug.security import generate_password_hash

import panchang
from conftest import Browser, login
from services import nakshatra as nak

ENGLISH = ["Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya", "Ashlesha",
           "Magha", "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
           "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishta", "Shatabhisha",
           "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"]
MARATHI = ["अश्विनी", "भरणी", "कृत्तिका", "रोहिणी", "मृगशिरा", "आर्द्रा", "पुनर्वसु", "पुष्य", "आश्लेषा", "मघा",
           "पूर्वा फाल्गुनी", "उत्तरा फाल्गुनी", "हस्त", "चित्रा", "स्वाती", "विशाखा", "अनुराधा", "ज्येष्ठा", "मूळ",
           "पूर्वाषाढा", "उत्तराषाढा", "श्रवण", "धनिष्ठा", "शततारका", "पूर्वा भाद्रपदा", "उत्तरा भाद्रपदा", "रेवती"]
BORN = date(2022, 6, 15)  # 6:00 AM IST: the moon is 7.3 deg into Mula (of 13.3), far from either edge


# ------------------------------------------------------------------ the list and the birth nakshatra

def test_the_27_in_standard_order_with_marathi_names():
    assert [n.en for n in nak.NAKSHATRAS] == ENGLISH
    assert [n.mr for n in nak.NAKSHATRAS] == MARATHI
    assert nak.KEYS[:3] == ["ashwini", "bharani", "krittika"] and nak.KEYS[10] == "purva_phalguni"
    assert len(set(nak.KEYS)) == 27 and all(re.fullmatch(r"[a-z_]+", k) for k in nak.KEYS)
    # the calendar takes its names from the same list
    assert [(n[0], n[1]) for n in panchang.NAKSHATRAS] == list(zip(ENGLISH, MARATHI))
    assert nak.name("mula", "mr") == "मूळ" and nak.name("mula", "en") == "Mula" and nak.name(None) == ""


@pytest.mark.parametrize("text, key", [("rohini", "rohini"), ("Rohini", "rohini"), ("रोहिणी", "rohini"),
                                       ("purva phalguni", "purva_phalguni"), ("Purva-Phalguni", "purva_phalguni"),
                                       ("शततारका", "shatabhisha"), ("Pluto", None), ("", None)])
def test_lookup(text, key):
    assert nak.lookup(text) == key


def test_birth_nakshatra_is_the_moon_at_6_am_ist():
    assert nak.from_birth_date(BORN) == "mula"
    assert nak.from_birth_date("2022-06-15") == "mula"
    _, moon, _ = panchang.positions(datetime(2022, 6, 15, 6, tzinfo=panchang.IST))
    assert nak.KEYS[int(moon // (360 / 27))] == "mula"


def test_counts_text():
    tr = lambda text, **kw: text.format(**kw)  # noqa: E731
    assert nak.counts_text(5, 1, tr) == "5 cows · 1 bull"
    assert nak.counts_text(1, 2, tr) == "1 cow · 2 bulls"
    assert nak.counts_text(0, 3, tr) == "3 bulls"
    assert nak.counts_text(0, 0, tr) == "No animals"


def test_wheel_shape():
    g = nak.geometry()
    assert len(g) == 27
    assert g[0]["lx"] == 360 and g[0]["ly"] < 360  # Ashwini at the top
    assert g[7]["lx"] > 360 and g[20]["lx"] < 360  # clockwise: Pushya on the right, Uttara Ashadha on the left
    for s in g:  # no label is upside-down: turned less than 90 deg from level either way
        assert s["rotate"] <= 90 or s["rotate"] >= 270


# ------------------------------------------------------------------ the farm side

@pytest.fixture(scope="module")
def herd(fresh_db):
    a, ids = fresh_db, {}
    with a.app.app_context():
        for u, role in [("staff", "staff"), ("customer", "customer")]:
            a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
                 (u, generate_password_hash(u + "123"), u.title(), role))

        def animal(tag, name, sex, nakshatra, status="Active", breed="Gir", **kw):
            row = {"tag_no": tag, "name": name, "species": "Bull" if sex == "Male" else "Cow", "breed": breed,
                   "sex": sex, "status": status, "nakshatra": nakshatra, **kw}
            ids[tag] = a.ex(f"INSERT INTO cattle ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
                            list(row.values()))

        animal("MULA-1", "Gauri", "Female", "mula", purchase_price=98765, notes="SECRET-NOTE", photo="gauri.jpg")
        animal("MULA-2", "Kamdhenu", "Female", "mula", breed="Sahiwal")
        animal("MULA-B", "Nandi", "Male", "mula", breed="Khillar")
        animal("MULA-SOLD", "Soldiya", "Female", "mula", status="Sold")
        animal("MULA-DEAD", "Gelela", "Male", "mula", status="Dead")
        animal("ROH-1", "Radha", "Female", "rohini")
        animal("NONE-1", "Anamika", "Female", None)
        a.ex("INSERT INTO health_records (cattle_id, date, kind, diagnosis) VALUES (%s, %s, 'Illness', 'SECRET-DIAG')",
             (ids["MULA-1"], a.farm_today()))
        a.ex("INSERT INTO breedings (cattle_id, date, method, pregnancy) VALUES (%s, %s, 'Natural', 'Confirmed')",
             (ids["MULA-2"], a.farm_today() - timedelta(days=60)))  # pregnant: for ?stage=
    return ids


def text(r):
    return r.get_data(as_text=True)


def tags(html):
    return set(re.findall(r'<a href="/cattle/\d+"><b>([^<]+)</b></a>', html))


def test_wheel_counts_active_cows_and_bulls(fresh_db, herd):
    with fresh_db.app.app_context():
        assert fresh_db.nakshatra_counts() == {"mula": {"Female": 2, "Male": 1}, "rohini": {"Female": 1}}


def test_dashboard_wheel_links_to_the_register(fresh_db, herd):
    html = text(login(fresh_db, "admin", "admin123").get("/dashboard"))
    assert 'class="nak-svg"' in html and html.count('class="nak-seg') == 27
    assert 'href="/cattle?nakshatra=mula"' in html and 'aria-label="Mula: 2 cows · 1 bull"' in html
    assert 'aria-label="Rohini: 1 cow"' in html and 'aria-label="Ashwini: No animals"' in html
    assert re.search(r'class="nak-seg has"[^>]*aria-label="Mula', html)
    assert re.search(r'class="nak-seg"[^>]*aria-label="Ashwini', html)  # empty: not highlighted
    assert "Animals in 2 of 27 nakshatras." in html
    assert 'href="/cattle?nakshatra=none"' in html and "1 active animal without a nakshatra" in html  # one: singular


def test_register_filter_by_nakshatra(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    assert tags(text(b.get("/cattle?nakshatra=mula"))) == {"MULA-1", "MULA-2", "MULA-B"}  # active by default
    assert tags(text(b.get("/cattle?nakshatra=mula&status=Sold"))) == {"MULA-SOLD"}
    assert tags(text(b.get("/cattle?nakshatra=mula&status="))) == {"MULA-1", "MULA-2", "MULA-B", "MULA-SOLD",
                                                                   "MULA-DEAD"}
    html = text(b.get("/cattle?nakshatra=mula&stage=pregnant"))
    assert tags(html) == {"MULA-2"}
    assert "All (3)" in html  # the All tab keeps the nakshatra
    assert 'href="/cattle?stage=milking&amp;nakshatra=mula"' in html  # so do the other quick filters
    assert '<option value="mula" selected>Mula</option>' in html
    assert tags(text(b.get("/cattle?nakshatra=mula&q=Nandi"))) == {"MULA-B"}
    assert tags(text(b.get("/cattle?nakshatra=none"))) == {"NONE-1"}
    assert "MULA-1" in tags(text(b.get("/cattle?nakshatra=pluto")))  # unknown: ignored
    assert tags(text(b.get("/cattle?stage=pregnant"))) == {"MULA-2"}  # ?stage= alone still works


def test_profile_shows_the_nakshatra(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    html = text(b.get(f"/cattle/{herd['ROH-1']}"))
    assert '<a href="/cattle?nakshatra=rohini"' in html and ">Rohini</a>" in html
    b.get("/lang/mr")
    assert ">रोहिणी</a>" in text(b.get(f"/cattle/{herd['ROH-1']}"))


def _save(b, **form):
    """Add an animal through the form. Sold, so the wheel's counts (active animals) in the other tests stay put."""
    data = {"tag_no": "", "species": "Cow", "sex": "Female", "status": "Sold", "source": "Born on farm",
            "dob": "", "nakshatra": "", **form}
    return b.post("/cattle/new", data)


def _nakshatra_of(app_module, tag):
    with app_module.app.app_context():
        row = app_module.q("SELECT nakshatra FROM cattle WHERE tag_no=%s", (tag,), one=True)
    return row["nakshatra"] if row else "missing"


def test_form_saves_the_chosen_nakshatra(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    html = text(b.get("/cattle/new"))
    assert 'name="nakshatra"' in html and html.count("<option value=\"") >= 27
    assert 'data-nakshatra-url="/cattle/nakshatra-for"' in html
    assert "Calculated from birth date, change if needed." in html
    assert _save(b, tag_no="F-ROH", nakshatra="rohini").status_code == 302
    assert _nakshatra_of(fresh_db, "F-ROH") == "rohini"
    assert _save(b, tag_no="F-BULL", sex="Male", species="Bull", nakshatra="revati").status_code == 302  # bulls too
    assert _nakshatra_of(fresh_db, "F-BULL") == "revati"


def test_form_refuses_an_unknown_nakshatra(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    r = _save(b, tag_no="F-BAD", nakshatra="pluto")
    assert r.status_code == 200 and "Choose a nakshatra from the list." in text(r)
    assert _nakshatra_of(fresh_db, "F-BAD") == "missing"  # nothing saved


def test_form_fills_a_blank_nakshatra_from_the_birth_date(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    _save(b, tag_no="F-AUTO", dob=BORN.isoformat())
    assert _nakshatra_of(fresh_db, "F-AUTO") == "mula"
    _save(b, tag_no="F-OVER", dob=BORN.isoformat(), nakshatra="rohini")  # chosen by hand: kept
    assert _nakshatra_of(fresh_db, "F-OVER") == "rohini"
    _save(b, tag_no="F-BLANK")  # no birth date: stays blank
    assert _nakshatra_of(fresh_db, "F-BLANK") is None
    with fresh_db.app.app_context():
        cid = fresh_db.q("SELECT id FROM cattle WHERE tag_no='F-AUTO'", one=True)["id"]
    html = text(b.get(f"/cattle/{cid}/edit"))
    assert 'data-calc="mula"' in html and '<option value="mula" selected>' in html
    assert re.search(r'id="nak-auto"[^>]*role="status">', html)  # the note shows: it is the date's own


def test_birth_date_suggestion(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    assert b.get("/cattle/nakshatra-for?dob=2022-06-15").get_json() == {"key": "mula", "name": "Mula"}
    future = (fresh_db.farm_today() + timedelta(days=2)).isoformat()
    assert b.get(f"/cattle/nakshatra-for?dob={future}").get_json()["key"] is None
    assert b.get("/cattle/nakshatra-for?dob=nonsense").get_json()["key"] is None
    b.get("/lang/mr")
    assert b.get("/cattle/nakshatra-for?dob=2022-06-15").get_json()["name"] == "मूळ"
    visitor = Browser(fresh_db.app.test_client())
    assert "/login" in visitor.get("/cattle/nakshatra-for?dob=2022-06-15").headers["Location"]
    assert login(fresh_db, "customer", "customer123").get("/cattle/nakshatra-for?dob=2022-06-15").status_code == 403


# ------------------------------------------------------------------ Excel

def _xlsx(rows):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_excel_template_and_export_have_the_column(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    wb = load_workbook(io.BytesIO(b.get("/import/template/cattle.xlsx").get_data()))
    header = [c.value for c in wb.worksheets[0][1]]
    assert header.index("Nakshatra") == header.index("Date of birth") + 1
    assert wb.worksheets[0].cell(row=2, column=header.index("Nakshatra") + 1).value == "Mula"
    help_rows = {r[0]: r[2] for r in wb.worksheets[1].iter_rows(min_row=2, values_only=True) if r[0]}
    assert "One of the 27 nakshatras" in help_rows["Nakshatra"] and "date of birth" in help_rows["Nakshatra"]

    ws = load_workbook(io.BytesIO(b.get("/cattle/export.xlsx?nakshatra=mula").get_data())).active
    rows = list(ws.iter_rows(values_only=True))
    col = rows[0].index("Nakshatra")
    assert {r[0]: r[col] for r in rows[1:]} == {"MULA-1": "Mula", "MULA-2": "Mula", "MULA-B": "Mula"}  # the filter


def test_excel_import_reads_english_marathi_and_blank(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    rows = [["Tag number", "Sex", "Date of birth", "Nakshatra"],
            ["X-EN", "Female", "", "Rohini"],
            ["X-MR", "Male", "", "रोहिणी"],
            ["X-AUTO", "Female", BORN, ""],
            ["X-NONE", "Female", "", ""],
            ["X-BAD", "Female", "", "Pluto"]]
    page = text(b.post("/import", {"kind": "cattle", "file": (io.BytesIO(_xlsx(rows)), "n.xlsx")},
                       content_type="multipart/form-data"))
    assert page.count('class="row-ok"') == 4 and "Nakshatra: Pluto is not one of the 27 nakshatras." in page
    token = re.search(r'name="payload" value="([^"]+)"', page).group(1)
    assert "4 imported, 1 skipped" in text(b.post("/import/confirm", {"payload": token}))
    got = {t: _nakshatra_of(fresh_db, t) for t in ("X-EN", "X-MR", "X-AUTO", "X-NONE", "X-BAD")}
    assert got == {"X-EN": "rohini", "X-MR": "rohini", "X-AUTO": "mula", "X-NONE": None, "X-BAD": "missing"}
    with fresh_db.app.app_context():  # not in the wheel's counts of the other tests: tidy up
        fresh_db.ex("DELETE FROM cattle WHERE tag_no LIKE 'X-%%'")


# ------------------------------------------------------------------ the website

def test_public_page_shows_the_wheel_to_visitors(fresh_db, herd):
    html = text(Browser(fresh_db.app.test_client()).get("/nakshatra"))
    assert "Nakshatra cattle" in html and 'class="nak-svg"' in html and "brand/logo-mark.svg" in html
    assert 'href="/nakshatra/mula#animals"' in html and "Choose a nakshatra" in html
    assert 'href="/nakshatra" class="on" aria-current="page"' in html  # in the website menu


def test_public_animal_list_hides_private_fields(fresh_db, herd):
    html = text(Browser(fresh_db.app.test_client()).get("/nakshatra/mula"))
    for shown in ("Gauri", "Kamdhenu", "Nandi", "Gir", "Sahiwal", "Khillar", "uploads/gauri.jpg", "2 cows · 1 bull"):
        assert shown in html, shown
    assert re.search(r'class="nak-seg has on"[^>]*aria-current="true"', html)  # the chosen segment stays lit
    for hidden in ("Soldiya", "Gelela", "98765", "98,765", "SECRET-NOTE", "SECRET-DIAG", "Radha", "Anamika"):
        assert hidden not in html, hidden


def test_public_page_unknown_nakshatra(fresh_db, herd):
    v = Browser(fresh_db.app.test_client())
    assert v.get("/nakshatra/pluto").status_code == 404
    assert "No animals in this nakshatra yet." in text(v.get("/nakshatra/revati"))


def test_home_page_band(fresh_db, herd):
    html = text(Browser(fresh_db.app.test_client()).get("/"))
    assert 'class="nak-band"' in html and 'href="/nakshatra"' in html
    assert "Animals in 2 of 27 nakshatras." in html
    assert html.index('class="hero"') < html.index('class="nak-band"') < html.index('class="facts-band"')


def test_marathi(fresh_db, herd):
    v = Browser(fresh_db.app.test_client())
    v.get("/lang/mr")
    html = text(v.get("/nakshatra/mula"))
    assert "नक्षत्र गोवंश" in html and "रोहिणी" in html and "मूळ" in html and "2 गाई · 1 वळू" in html
    assert 'aria-label="रोहिणी: 1 गाय"' in html
    assert "नक्षत्र गोवंश" in text(v.get("/"))
    admin = login(fresh_db, "admin", "admin123")
    admin.get("/lang/mr")
    html = text(admin.get("/cattle"))
    assert re.search(r'<option value="rohini"\s*>रोहिणी</option>', html)  # the filter's names in Marathi


def test_a_buffalo_is_counted_and_named_as_a_buffalo(fresh_db, herd):
    """V-07: Kali, a Murrah buffalo, was shown as "Cow" and counted in "2 cows"."""
    a = fresh_db
    with a.app.app_context():
        kali = a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, status, nakshatra) VALUES"
                    " ('KRT-B1', 'Kali', 'Buffalo', 'Murrah', 'Female', 'Active', 'krittika')")
        a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, status, nakshatra) VALUES"
             " ('KRT-C1', 'Ganga', 'Cow', 'Gir', 'Female', 'Active', 'krittika')")
        assert a.nakshatra_counts()["krittika"] == {"Buffalo": 1, "Female": 1}
    try:
        tr = lambda s, **kw: s.format(**kw)  # noqa: E731
        assert nak.counts_text(1, 1, tr, 2) == "1 cow · 2 buffaloes · 1 bull"
        assert nak.counts_text(0, 0, tr, 1) == "1 buffalo"
        page = text(Browser(a.app.test_client()).get("/nakshatra/krittika"))
        assert "1 cow · 1 buffalo" in page
        kali_li = re.search(r"<li>(?:(?!</li>).)*Kali(?:(?!</li>).)*</li>", page, re.S)[0]
        assert "Buffalo</span>" in kali_li and "Cow</span>" not in kali_li and "🐃" in kali_li
        b = Browser(a.app.test_client())
        b.get("/lang/mr")
        page = text(b.get("/nakshatra/krittika"))
        assert "1 गाय · 1 म्हैस" in page and "म्हैस</span>" in page
    finally:
        with a.app.app_context():
            a.ex("DELETE FROM cattle WHERE tag_no IN ('KRT-B1', 'KRT-C1')")
