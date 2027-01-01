"""Nakshatra cattle: the list of 27, the birth nakshatra, the cattle form, register filter, Excel, the wheel on the
dashboard and the public /nakshatra page. (Migration 0009 is tested in test_scripts.py.)"""
import io
import os
import re
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from werkzeug.security import generate_password_hash

import panchang
from conftest import ROOT, Browser, login
from services import nakshatra as nak

ENGLISH = ["Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya", "Ashlesha",
           "Magha", "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
           "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishta", "Shatabhisha",
           "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"]
MARATHI = ["अश्विनी", "भरणी", "कृत्तिका", "रोहिणी", "मृगशिरा", "आर्द्रा", "पुनर्वसु", "पुष्य", "आश्लेषा", "मघा",
           "पूर्वा फाल्गुनी", "उत्तरा फाल्गुनी", "हस्त", "चित्रा", "स्वाती", "विशाखा", "अनुराधा", "ज्येष्ठा", "मूळ",
           "पूर्वाषाढा", "उत्तराषाढा", "श्रवण", "धनिष्ठा", "शततारका", "पूर्वा भाद्रपदा", "उत्तरा भाद्रपदा", "रेवती"]
BORN = date(2022, 6, 15)  # at sunrise (and at 6:00 AM) the moon is well into Mula; Purva Ashadha from 3:34 PM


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


def test_birth_nakshatra_without_a_time_is_the_moon_at_sunrise():
    assert nak.from_birth_date(BORN) == "mula"
    assert nak.from_birth_date("2022-06-15") == "mula"
    _, moon, _ = panchang.positions(panchang.sunrise(BORN))
    assert nak.KEYS[int(moon // (360 / 27))] == "mula"
    assert nak.old_six_am(BORN) == "mula"  # the rule before step 3C, kept only to find old values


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
    # the /nakshatra wheel keeps its shape (radius 350 in to 130) now that the home page's ring shares the code
    assert g[0]["path"] == "M319.37 12.37 A350 350 0 0 1 400.63 12.37 L375.09 230.88 A130 130 0 0 0 344.91 230.88 Z"


def test_home_ring_segments():
    link = lambda k: f"/nakshatra/{k}"  # noqa: E731
    for lang, names in (("en", ENGLISH), ("mr", MARATHI)):
        r = nak.ring(lang, link)
        assert [s["name"] for s in r] == names and [s["key"] for s in r] == nak.KEYS
        assert [s["href"] for s in r] == [f"/nakshatra/{k}" for k in nak.KEYS]
        assert r[0]["lx"] == 360 and r[0]["ly"] == 360 - nak.RING_LABEL  # Ashwini at the top, in the thinner ring
        assert "A350 350" in r[0]["path"] and f"A{nak.RING_IN} {nak.RING_IN}" in r[0]["path"]
    en = {s["name"]: s["lines"] for s in nak.ring("en", link)}
    assert en["Uttara Bhadrapada"] == ["Uttara", "Bhadrapada"] and en["Mula"] == ["Mula"]  # two words, two lines
    assert {s["name"]: s["lines"] for s in nak.ring("mr", link)}["पूर्वा फाल्गुनी"] == ["पूर्वा", "फाल्गुनी"]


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
    assert 'id="nak-auto"' in html and 'name="use_calc"' in html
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
    assert re.search(r'id="nak-auto"[^>]*role="status"><span>Approximate: no birth time. Mula until 3:34 PM', html)


def test_birth_date_suggestion(fresh_db, herd):
    b = login(fresh_db, "staff", "staff123")
    got = b.get("/cattle/nakshatra-for?dob=2022-06-15").get_json()
    assert (got["key"], got["name"], got["keys"], got["mismatch"]) == ("mula", "Mula", ["mula", "purva_ashadha"], False)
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
    page = text(b.post("/import/lists", {"kind": "cattle", "file": (io.BytesIO(_xlsx(rows)), "n.xlsx")},
                       content_type="multipart/form-data"))
    assert page.count('class="row-ok"') == 4 and "Nakshatra: Pluto is not one of the 27 nakshatras." in page
    token = re.search(r'name="payload" value="([^"]+)"', page).group(1)
    assert "4 imported, 1 skipped" in text(b.post("/import/confirm", {"payload": token}))
    got = {t: _nakshatra_of(fresh_db, t) for t in ("X-EN", "X-MR", "X-AUTO", "X-NONE", "X-BAD")}
    assert got == {"X-EN": "rohini", "X-MR": "rohini", "X-AUTO": "mula", "X-NONE": None, "X-BAD": "missing"}
    with fresh_db.app.app_context():  # not in the wheel's counts of the other tests: tidy up
        fresh_db.ex("DELETE FROM cattle WHERE tag_no LIKE 'X-%%'")


# ------------------------------------------------------------------ the website

def test_public_page_is_know_your_nakshatra(fresh_db, herd):
    """/nakshatra is Know your nakshatra now (tests/test_know_nakshatra.py): no big wheel; the 27 to choose from."""
    html = text(Browser(fresh_db.app.test_client()).get("/nakshatra"))
    assert "<h1" in html and "Know your nakshatra</h1>" in html and 'class="nak-svg"' not in html
    assert 'href="/nakshatra/mula"' in html and "Or choose a nakshatra" in html
    assert 'href="/nakshatra" class="on" aria-current="page"' in html  # in the website menu, under its new name
    assert "Show the whole wheel" not in html and "Choose a nakshatra on the wheel" not in html


def test_public_animal_list_hides_private_fields(fresh_db, herd):
    html = text(Browser(fresh_db.app.test_client()).get("/nakshatra/mula"))
    for shown in ("Gauri", "Kamdhenu", "Nandi", "Gir", "Sahiwal", "Khillar", "uploads/gauri.jpg", "2 cows · 1 bull"):
        assert shown in html, shown
    # a simple page of its own: the nakshatra's name, its animals and the way back; not the wheel page
    assert re.search(r'<h1 id="nak-title" class="page-title">Mula</h1>', html) and "2 cows · 1 bull" in html
    assert 'href="/home">Back to home</a>' in html and 'href="/nakshatra" class="on" aria-current="page"' in html
    for old in ('class="nak-svg"', "nak-cards", "Choose a nakshatra", "Our speciality", "Show the whole wheel"):
        assert old not in html, old
    for hidden in ("Soldiya", "Gelela", "98765", "98,765", "SECRET-NOTE", "SECRET-DIAG", "Radha", "Anamika"):
        assert hidden not in html, hidden


def test_public_page_unknown_nakshatra(fresh_db, herd):
    v = Browser(fresh_db.app.test_client())
    assert v.get("/nakshatra/pluto").status_code == 404
    html = text(v.get("/nakshatra/revati"))
    assert re.search(r'<h1 id="nak-title" class="page-title">Revati</h1>', html)
    assert "No animals in this nakshatra yet." in html and 'class="nak-animals"' not in html
    assert 'href="/home">Back to home</a>' in html and 'href="/products">See our products</a>' in html
    assert "Show the whole wheel" not in html and 'class="nak-svg"' not in html


def test_home_page_band(fresh_db, herd):
    html = text(Browser(fresh_db.app.test_client()).get("/"))
    assert 'class="nak-band"' in html and 'href="/nakshatra"' in html
    assert "Animals in 2 of 27 nakshatras." in html
    assert html.index('class="hero"') < html.index('class="nak-band"') < html.index('class="facts-band"')
    # the band's button, the menu and the still logo in the middle of the ring lead to Know your nakshatra
    assert '<a class="btn" href="/nakshatra">Know your nakshatra' in html and "See the nakshatra wheel" not in html
    assert re.search(r'<a href="/nakshatra"[^>]*>Know your nakshatra</a>', html)
    wheel = html[html.index('<div class="hero-wheel">'):html.index('<img class="hero-name"')]
    assert '<a class="hero-mark" href="/nakshatra" aria-label="Know your nakshatra"><img' in wheel  # inside: hover stops it


def _ring(html):
    return re.search(r'<svg class="hero-ring"(.*?)</svg>', html, re.S)


def test_home_page_ring(fresh_db, herd):
    """The turning ring round the logo: 27 links, one to each nakshatra's cattle, named in the page's language."""
    for lang, names in (("en", ENGLISH), ("mr", MARATHI)):
        v = Browser(fresh_db.app.test_client())
        if lang == "mr":
            v.get("/lang/mr")
        html = text(v.get("/"))
        ring = _ring(html)
        assert ring, lang
        assert 'role="group" aria-label="' in ring[1] and "aria-hidden" not in ring[1].split(">", 1)[0]
        links = re.findall(r'<a href="([^"]+)" class="ring-seg" aria-label="([^"]+)">', ring[1])
        assert links == [(f"/nakshatra/{k}", n) for k, n in zip(nak.KEYS, names)], lang
        assert "#animals" not in ring[1] and "<title>" not in ring[1]
        # the mark stays outside the turning svg; the name and tagline are below the wheel
        after = html[ring.end():]
        assert after.index("brand/logo-mark.svg") < after.index("brand/logo-name.svg")
        assert "brand/logo-mark.svg" not in ring[1] and "brand/logo-full.svg" not in ring[0]
    assert "<tspan" in _ring(text(Browser(fresh_db.app.test_client()).get("/")))[1]  # Uttara / Bhadrapada


def test_ring_link_opens_the_nakshatra(fresh_db, herd):
    """A ring link (and an old one with #animals) opens the nakshatra's own page: its cattle, or a kind message."""
    v = Browser(fresh_db.app.test_client())
    ring = _ring(text(v.get("/")))[1]
    mula = re.search(r'<a href="(/nakshatra/mula)"', ring)[1]
    assert "Gauri" in text(v.get(mula)) and "Gauri" in text(v.get(mula + "#animals"))
    revati = re.search(r'<a href="(/nakshatra/revati)"', ring)[1]
    assert "No animals in this nakshatra yet." in text(v.get(revati))


def _css():
    return open(os.path.join(ROOT, "static", "style.css"), encoding="utf-8").read()


def test_home_ring_css():
    """CSS only: 60-90 s a turn, the names on the same clock; ring and names still for reduced motion, and paused
    together on hover (mouse only) and for keyboard focus, so a tap or a click and Back leaves them turning; clipped
    to its circle, so the corners never stick out."""
    css = _css()
    turn = re.search(r"\.hero-wheel \{ --ring-turn: (\d+)s;", css)
    assert turn and 60 <= int(turn[1]) <= 90
    assert re.search(r"\.hero-ring \{[^}]*animation: hero-turn var\(--ring-turn\) linear infinite", css)
    assert re.search(r"\.ring-label \{[^}]*animation: ring-upright var\(--ring-turn\) linear infinite;\s*"
                     r"animation-delay: calc\(var\(--ring-turn\) \* var\(--angle\) / -360\); \}", css)
    assert re.search(r"@keyframes hero-turn \{ to \{ transform: rotate\(1turn\); \} \}", css)
    assert re.search(r"\.hero-wheel \{[^}]*overflow: hidden;[^}]*border-radius: 50%", css)
    assert "@media (prefers-reduced-motion: reduce) { .hero-ring, .ring-label { animation: none; } }" in css
    assert ".hero-wheel:has(a:focus-visible) :is(.hero-ring, .ring-label) { animation-play-state: paused; }" in css
    assert "@media (hover: hover) { .hero-wheel:hover :is(.hero-ring, .ring-label) { animation-play-state: paused; } }" in css
    assert not re.search(r"hero-wheel:focus-within", css)
    assert len(re.findall(r"\.hero-wheel:hover", css)) == 1  # only in @media (hover: hover): a tap doesn't stop it


def _upright_keyframes():
    body = re.search(r"@keyframes ring-upright \{(.*?)\n\}", _css(), re.S)[1]
    return [(float(p) / 100, float(d)) for p, d in re.findall(r"([\d.]+)% \{ transform: rotate\((-?\d+)deg\)", body)]


def _turned(frames, p):
    """The label's extra turn at the point p (0-1) of its animation (straight between key frames; the easing of
    the real page only changes how fast it gets from one to the next)."""
    for (p0, d0), (p1, d1) in zip(frames, frames[1:]):
        if p0 <= p <= p1:
            return d0 + (d1 - d0) * (p - p0) / (p1 - p0)
    raise AssertionError(p)


def test_home_ring_names_never_upside_down(fresh_db, herd):
    """Bug: after half a turn the names were upside down. Each label's delay comes from its angle on the page, and
    its animation turns it over at the top and the bottom: at every point of the turn, no name is upside down."""
    frames = _upright_keyframes()
    assert frames[0][0] == 0 and frames[-1][0] == 1 and (frames[-1][1] - frames[0][1]) % 360 == 0  # loops smoothly
    flips = [(round(p1 - p0, 6), d1 - d0) for (p0, d0), (p1, d1) in zip(frames, frames[1:]) if d1 != d0]
    assert [w * 80 for w, _ in flips] == pytest.approx([0.5, 0.5])  # half a second before the bottom and the top
    assert [p1 for (p0, d0), (p1, d1) in zip(frames, frames[1:]) if d1 != d0] == [0.5, 1]  # done when it gets there
    assert [d for _, d in flips] == [-180, -180]  # the same way round every time: through level, not upside down
    for lang in ("en", "mr"):
        v = Browser(fresh_db.app.test_client())
        if lang == "mr":
            v.get("/lang/mr")
        ring = _ring(text(v.get("/")))[1]
        labels = re.findall(r'<g class="ring-label( flip)?" style="--angle: ([\d.]+); transform-origin: ([\d.]+)px ([\d.]+)px">'
                            r'\s*<text x="([\d.]+)" y="([\d.]+)" transform="rotate\(([\d.]+) ', ring)
        assert len(labels) == 27, lang
        for i, (flip, angle, ox, oy, x, y, rotate) in enumerate(labels):
            angle, rotate = float(angle), float(rotate)
            assert angle == pytest.approx(i * nak.SPAN, abs=0.01) and (ox, oy) == (x, y)  # its own centre
            assert bool(flip) == (angle > 180)
            for step in range(0, 360 * 4):  # the ring at every quarter degree
                ring_angle = step / 4
                p = ((angle + ring_angle) / 360) % 1  # the delay -angle/360 of a turn: the label's point in its animation
                on_screen = (ring_angle + rotate + _turned(frames, p) + 180) % 360 - 180
                assert abs(on_screen) <= 90 + 1e-9, (lang, i, ring_angle, on_screen)
            still = (rotate + (-180 if flip else 0) + 180) % 360 - 180  # reduced motion: as the wheel always was
            assert abs(still) <= 90


def test_marathi(fresh_db, herd):
    v = Browser(fresh_db.app.test_client())
    v.get("/lang/mr")
    html = text(v.get("/nakshatra"))
    assert "तुमचे नक्षत्र जाणून घ्या" in html and re.search(r'href="/nakshatra/rohini" class="has">\s*<span class="no" aria-hidden="true">4</span><b>रोहिणी</b><span class="c">1 गाय</span>', html)
    html = text(v.get("/nakshatra/mula"))
    assert '<h1 id="nak-title" class="page-title">मूळ</h1>' in html and "2 गाई · 1 वळू" in html
    assert "मुख्यपृष्ठावर परत जा</a>" in html and "<title>मूळ · नक्षत्र गोवंश" in html
    html = text(v.get("/nakshatra/revati"))
    assert "या नक्षत्रात अजून गोवंश नाही." in html and "आमची उत्पादने पाहा</a>" in html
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
