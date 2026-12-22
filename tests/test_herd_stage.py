"""Quick filters of the cattle register: All, Pregnant, Milking, Pregnant + Milking, Dry, Heifers, Calves (?stage=)."""
import io
import re
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

import i18n
from conftest import login
from services import breeding as br


@pytest.fixture(scope="module")
def herd(fresh_db):
    """Active females in every stage, plus animals the filters must leave out. Dates count back from today."""
    a, T, ids = fresh_db, fresh_db.farm_today(), {}
    day = lambda n: T - timedelta(days=n)  # noqa: E731
    with a.app.app_context():
        def animal(tag, sex="Female", status="Active", breed="Sahiwal", dam=None):
            ids[tag] = a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, status, dam_id)"
                            " VALUES (%s, 'Gauri', 'Cow', %s, %s, %s, %s)", (tag, breed, sex, status, dam))
            return ids[tag]

        def serve(cid, served, pregnancy="Confirmed", **kw):
            row = {"cattle_id": cid, "date": served, "method": "Artificial insemination", "pregnancy": pregnancy, **kw}
            a.ex(f"INSERT INTO breedings ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))

        def milk(cid, *days_ago):
            for n in days_ago:
                a.ex("INSERT INTO milk_records (cattle_id, date, session, litres) VALUES (%s, %s, 'Morning', 6)",
                     (cid, day(n)))

        serve(animal("PREG-H"), day(100))                               # heifer: pregnant, never calved
        pm = animal("PM")
        animal("CALF-PM", sex="Male", dam=pm)                           # her calf: she has calved
        serve(pm, day(90))
        milk(pm, 2)
        cid = animal("MILK")
        serve(cid, day(400), actual_calving=day(120))                   # calved: not pregnant any more
        milk(cid, 0)
        cid = animal("EDGE-6")
        serve(cid, day(480), actual_calving=day(200))
        milk(cid, 6)                                                    # 6 days ago is still in the window ...
        cid = animal("OLD-7", breed="Gir")
        serve(cid, day(480), actual_calving=day(200))
        milk(cid, 7, 30)                                                # ... 7 days ago is not
        cid = animal("DRYP", breed="Gir")
        serve(cid, day(700), actual_calving=day(420))
        serve(cid, day(220), dried_off_on=day(10))                      # pregnant and completely dry
        milk(cid, 3)
        cid = animal("CALVED-AGAIN")
        serve(cid, day(300), dried_off_on=day(90), actual_calving=day(20))  # calving ends the dry period
        milk(cid, 1)
        milk(animal("HEIFER-MILK"), 1)                                  # never calved: neither milking nor dry
        cid = animal("SOLD-P", status="Sold")
        serve(cid, day(500), actual_calving=day(200))
        serve(cid, day(60))
        milk(cid, 0)
        milk(animal("BULL", sex="Male"), 0)
        # a calf: born within breeding.CALF_MONTHS; a heifer is a female who is neither a calf nor has calved
        ids["CALF-NEW"] = a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, dob)"
                               " VALUES ('CALF-NEW', 'Nandini', 'Calf', 'Sahiwal', 'Female', %s)", (day(30),))
        a.ex("INSERT INTO cattle (tag_no, name, species, breed, sex, dob)"
             " VALUES ('TYPED-CALF', 'Tara', 'Calf', 'Sahiwal', 'Female', %s)", (day(800),))  # typed Calf, but 2 years old
    return ids


ACTIVE = {"PREG-H", "PM", "CALF-PM", "MILK", "EDGE-6", "OLD-7", "DRYP", "CALVED-AGAIN", "HEIFER-MILK", "BULL",
          "CALF-NEW", "TYPED-CALF"}
EXPECTED = {"pregnant": {"PREG-H", "PM", "DRYP"},
            "milking": {"PM", "MILK", "EDGE-6", "CALVED-AGAIN"},
            "pregnant_milking": {"PM"},
            "dry": {"OLD-7", "DRYP"},
            "heifer": {"PREG-H", "HEIFER-MILK", "TYPED-CALF"},
            "calf": {"CALF-NEW"}}


def page(b, url):
    r = b.get(url)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def tags(html):
    return set(re.findall(r'<a href="/cattle/\d+"><b>([^<]+)</b></a>', html))


def english(label):
    return i18n.translate(label, "en")


def row(html, tag):
    return re.search(rf"<b>{tag}</b>.*?</tr>", html, re.S).group(0)


def test_milking_window():
    assert br.MILKING_RECENT_DAYS == 7
    assert br.milking_since(date(2026, 12, 18)) == date(2026, 12, 12)  # today and the 6 days before


@pytest.mark.parametrize("stage", list(EXPECTED))
def test_each_filter(fresh_db, herd, stage):
    html = page(login(fresh_db, "admin", "admin123"), f"/cattle?stage={stage}")
    assert tags(html) == EXPECTED[stage]
    assert f'class="on" aria-current="page">{english(br.STAGES[stage])} ({len(EXPECTED[stage])})</a>' in html


def test_counts_on_the_chips(fresh_db, herd):
    html = page(login(fresh_db, "admin", "admin123"), "/cattle")
    assert tags(html) == ACTIVE
    assert f'aria-current="page">All ({len(ACTIVE)})</a>' in html
    for stage, label in br.STAGES.items():
        assert f">{english(label)} ({len(EXPECTED[stage])})</a>" in html


def test_search_combines_with_a_stage(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    html = page(b, "/cattle?stage=dry&q=gir")
    assert tags(html) == {"OLD-7", "DRYP"}
    # the chips count within the search: Gir cows are OLD-7 (dry) and DRYP (pregnant and dry)
    assert ">Pregnant (1)</a>" in html and ">Milking (0)</a>" in html and ">Pregnant + Milking (0)</a>" in html
    assert ">Dry (2)</a>" in html and ">All (2)</a>" in html
    assert tags(page(b, "/cattle?stage=dry&q=old")) == {"OLD-7"}
    assert tags(page(b, "/cattle?stage=pregnant&q=gir")) == {"DRYP"}


def test_stage_is_kept_in_links_and_forms(fresh_db, herd):
    html = page(login(fresh_db, "admin", "admin123"), "/cattle?stage=dry&q=gir")
    assert '<input type="hidden" name="stage" value="dry">' in html             # search keeps it
    assert 'href="/cattle/export.xlsx?status=Active&amp;q=gir&amp;stage=dry"' in html
    assert 'href="/cattle?stage=milking&amp;q=gir"' in html                     # chips keep the search
    assert 'href="/cattle?status=Active&amp;q=gir"' in html                     # All keeps status and search
    assert 'name="back" value="/cattle?stage=dry&amp;q=gir"' in html            # Back after a removal
    with fresh_db.app.test_request_context("/cattle?stage=dry&q=gir&page=1"):
        assert fresh_db.page_url(2) == "/cattle?stage=dry&q=gir&page=2"         # paging keeps it


def test_badges_in_the_list(fresh_db, herd):
    html = page(login(fresh_db, "admin", "admin123"), "/cattle")
    badges = lambda tag: re.findall(r'<span class="badge[^"]*">([^<]+)</span>', row(html, tag))  # noqa: E731
    assert badges("PM") == ["Active", "Pregnant", "Milking"]
    assert badges("DRYP") == ["Active", "Pregnant", "Dry"]
    assert badges("OLD-7") == ["Active", "Dry"]
    assert badges("PREG-H") == ["Active", "Pregnant"]
    assert badges("HEIFER-MILK") == ["Active"] and badges("BULL") == ["Active"]
    sold = page(login(fresh_db, "admin", "admin123"), "/cattle?status=Sold")
    assert tags(sold) == {"SOLD-P"} and "Pregnant</span>" not in sold  # only active females get a stage


def test_unknown_stage_shows_the_whole_register(fresh_db, herd):
    html = page(login(fresh_db, "admin", "admin123"), "/cattle?stage=xyz")
    assert tags(html) == ACTIVE and 'name="stage"' not in html


def test_export_follows_the_filter(fresh_db, herd):
    r = login(fresh_db, "admin", "admin123").get("/cattle/export.xlsx?stage=milking")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.get_data())).active
    assert [x[0] for x in ws.iter_rows(min_row=2, values_only=True)] == sorted(EXPECTED["milking"])


def test_marathi_chips(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    b.get("/lang/mr")
    html = page(b, "/cattle")
    assert ">गाभण (3)</a>" in html and ">दुभती (4)</a>" in html and ">गाभण + दुभती (1)</a>" in html
    assert ">आटलेली (2)</a>" in html and '<span class="badge ok">दुभती</span>' in html
    assert ">कालवडी (3)</a>" in html and ">वासरे (1)</a>" in html


def test_milking_cow_and_milking_task_differ():
    assert i18n.translate("Milking|cow", "en") == "Milking" and i18n.translate("Milking|cow", "mr") == "दुभती"
    assert i18n.translate("Milking", "mr") == "दोहन"  # the task kind keeps its word
    assert i18n.translate("Feed a|b", "en") == "Feed a|b"  # text that is not ours is left whole
