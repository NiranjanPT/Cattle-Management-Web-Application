"""The one import (2 Jan 2027): choose the format, upload, a short summary, Import, the result with a closed "Left out"
list. Animals are matched only by the sure rules and saved answers; an unsure name is left out, the rest imported.
A choice on the result page is remembered and can be forgotten again. Made-up animals only."""
import html
import io
import re
from datetime import datetime, timedelta

import pytest
from openpyxl import Workbook
from werkzeug.security import generate_password_hash

from conftest import farm_today, login
from services import client_io as ci
from test_client_cows import cow_book
from test_client_heats import heat_book

D = datetime


@pytest.fixture(scope="module")
def farm(fresh_db):
    a = fresh_db
    ids = {"a": a}
    with a.app.app_context():
        a.ex("INSERT INTO users (username, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
             ("staff", generate_password_hash("staff123"), "Staff", "staff"))
        add = "INSERT INTO cattle (tag_no, name, sex) VALUES (%s, %s, %s)"
        ids["cw1"] = a.ex(add, ("Cw 1", "Bakula", "Female"))
        ids["gir2"] = a.ex(add, ("GIR-2", "Gauri", "Female"))
        ids["bull"] = a.ex(add, ("Cw 8", "Nandi", "Male"))
    return ids


def text(r):
    return html.unescape(r.get_data(as_text=True))


def q(a, sql, args=(), one=False):
    with a.app.app_context():
        return a.q(sql, args, one=one)


def n(a, table, where="TRUE", args=()):
    return q(a, f"SELECT count(*) AS n FROM {table} WHERE {where}", args, one=True)["n"]


def upload(b, data, fmt, name="file.xlsx"):
    return b.post("/import/farm", {"format": fmt, "client_file": (io.BytesIO(data), name)},
                  content_type="multipart/form-data")


def summary(b, data, fmt):
    r = upload(b, data, fmt)
    assert r.status_code == 302, text(r)
    nonce = re.search(r"/import/farm/([\w-]+)$", r.headers["Location"]).group(1)
    return nonce, text(b.get(f"/import/farm/{nonce}"))


def cows_file():
    return cow_book(
        ("1 (Bakula)", [["NAME", "Bakula"], ["MEDICINE", D(2025, 1, 5), None, None, "Digestol"]]),
        ("3 (Champa)", [["NAME", "Champa"], ["PREGNANCY", "2 times"], ["MEDICINE", D(2025, 2, 1), None, None, "Tonic"]]),
        ("Ketaki", [["NAME", "Ketaki"], ["MEDICINE", D(2025, 3, 1), None, None, "Calcium"]]),   # no sex in the file
        ("Gouri", [["NAME", "Gouri"], ["MEDICINE", D(2025, 4, 1), None, None, "Mahavit"]]),     # close to Gauri: unsure
        ("Lotika", [["NAME", "Lotika"], ["MEDICINE", D(2025, 5, 1), None, None, "Arbocel"]]),
        ("Lotika ", [["NAME", "Lotika"], ["MEDICINE", D(2025, 5, 2), None, None, "Fenven"]]))   # two sheets, one name


def test_the_import_page_has_one_form_and_a_small_export_part(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    page = text(b.get("/import"))
    form = page.split('id="farm-files"')[1].split('id="export"')[0]
    assert re.findall(r'<option value="(\w+)"', form) == ["cows", "heats", "milk"]
    assert 'name="client_file"' in form and form.count("<button") == 1 and "Import Cow Details first." in form
    export = page.split('id="export"')[1]
    assert all(u in export for u in ("/import/farm/cows.xlsx", "/import/farm/heats.xlsx", "/import/farm/milk.xlsx"))
    assert 'name="kind"' not in page and "Download template" not in page  # the list import is not on the page
    assert "⬆ Import" in text(b.get("/cattle"))
    s = login(a, "staff", "staff123")
    assert s.get("/import").status_code == 403
    assert "⬆ Import" not in text(s.get("/cattle")) and "Import CSV" not in text(s.get("/records/health"))
    assert "Import CSV" not in text(s.get("/dashboard"))
    assert s.get("/import/lists").status_code == 200  # the list import's code is kept, not linked


def test_a_file_that_is_not_the_chosen_format_saves_nothing(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    page = text(upload(b, cows_file(), "milk"))
    assert "This is not a Milk file: it looks like the Cow Details file. Nothing was saved." in page
    assert n(a, "import_files") == 0


def test_cow_details_new_animals_unsure_names_and_a_remembered_choice(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    nonce, page = summary(b, cows_file(), "cows")
    assert "Check the import: Cow Details" in page and "<table" not in page and "Which animal is this?" not in page
    assert "2 new animals" in page and "3 new records" in page and "2 names left out (3 records)" in page
    assert "1 new animal has no sex in the file: it is saved as Female." in page
    assert n(a, "health_records") == 0  # nothing saved yet

    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "Import finished: Cow Details" in done and "3 records saved" in done
    rows = {r["tag_no"]: r for r in q(a, "SELECT id, tag_no, name, sex FROM cattle")}
    assert (rows["Cw 3"]["sex"], rows["Ketaki"]["sex"]) == ("Female", "Female") and "Gouri" not in rows
    assert "Lotika" not in rows
    check = done.split('id="please-check"')[1].split("</div>")[0]
    assert f'/cattle/{rows["Ketaki"]["id"]}' in check and "Cw 3" not in check
    left = done.split('<details class="card" id="left-out">')[1].split("</details>")[0]
    assert "<details class=\"card\" id=\"left-out\" open" not in done  # closed
    assert "Gouri" in left and "It is spelled close to another animal's name or tag, so it is not guessed." in left
    assert "Two sheets have this name, so it is not guessed." in left
    assert left.count("New animal? Add it under Cattle first, then import the same file again.") == 2
    assert re.search(rf'<option value="{farm["gir2"]}"\s*>GIR-2 \(Gauri\)</option>', left)  # the close one is offered
    i = re.findall(r'<legend><b>(.*?)</b></legend>', left).index("Gouri")

    # the choice: Gouri is GIR-2; the same file again adds only her rows, then nothing
    r = b.post("/import/farm/names", {"count": "2", f"pick_{i}": str(farm["gir2"]), f"names_{i}": "Gouri"})
    assert r.status_code == 302 and q(a, "SELECT cattle_id FROM animal_names WHERE name='Gouri'", one=True)[
        "cattle_id"] == farm["gir2"]
    nonce, page = summary(b, cows_file(), "cows")
    assert "0 new animals" in page and "1 new record" in page and "1 name left out (2 records)" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert [h["treatment"] for h in q(a, "SELECT treatment FROM health_records WHERE cattle_id=%s",
                                       (farm["gir2"],))] == ["Mahavit"]
    nonce, page = summary(b, cows_file(), "cows")
    assert "0 new records" in page
    b.post(f"/import/farm/{nonce}/confirm")

    # a wrong choice is fixable: Remove forgets the name and deletes no record
    matched = done.split('id="matched"')[1].split("</details>")[0]
    assert "Gouri" in matched and "Remove only forgets the name: no records are deleted." in matched
    before = [n(a, t) for t in ("cattle", "health_records", "vaccinations")]
    r = b.post("/import/farm/names/forget", {"name_key": "gouri"}, follow_redirects=True)
    assert "The name Gouri is forgotten. No records were deleted." in text(r)
    assert n(a, "animal_names") == 0 and [n(a, t) for t in ("cattle", "health_records", "vaccinations")] == before
    nonce, page = summary(b, cows_file(), "cows")
    assert "2 names left out (3 records)" in page  # Gouri is unsure again
    b.post(f"/import/farm/{nonce}/cancel")


def test_the_heat_file_leaves_out_a_name_not_in_the_app(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    nonce, page = summary(b, heat_book(cycle=[["Cw 1", D(2025, 6, 1)], ["Cw 99", D(2025, 6, 2)]]), "heats")
    assert "1 new record" in page and "1 name left out (1 records)" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert "Not in the app: import Cow Details first, or choose the animal below." in done
    assert [r["date"] for r in q(a, "SELECT date FROM heats WHERE cattle_id=%s", (farm["cw1"],))] == [
        D(2025, 6, 1).date()]
    assert n(a, "heats") == 1


def milk_file(blocks):
    """The farm's milk layout: [(name, [(morning, evening), ...])], one pair a day, ending 3 days ago."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Each Cow Vertical"
    days = max(len(v) for _, v in blocks)
    ws.append([None, "Date"] + [x for name, _ in blocks for x in (name, None, None)] + ["MT", "ET", "T Collection"])
    ws.append([None, None] + ["M", "E", "T"] * len(blocks))
    for i in range(days):
        row = [None, farm_today() - timedelta(days=days + 2 - i)]
        for _, vals in blocks:
            row += [*(vals[i] if i < len(vals) else (None, None)), None]
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_milk_of_unsure_or_male_animals_and_unusually_high_values_are_left_out(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    data = milk_file([("Cw 1 (Bakula)", [(8, 8), (8, 8), (30, 8), (8, 8), (8, 8)]),
                      ("Someone Else", [(5, 5)]), ("Cw 8 (Nandi)", [(4, 4)])])
    nonce, page = summary(b, data, "milk")
    assert "9 new records" in page and "2 names left out" in page and "1 row not saved" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    assert n(a, "milk_records", "cattle_id=%s", (farm["cw1"],)) == 9 and n(a, "milk_records") == 9
    left = done.split('id="left-out"')[1]
    high = farm_today() - timedelta(days=5)
    assert f"Cw 1 (Bakula), {high.isoformat()}, Morning: 30 litres is unusually high, so it is not saved." in left
    assert "Add it by hand under Milk if it is right." in left and 'href="/records/milk/new"' in left
    assert "Cw 8 is not a female, so its milk is not saved." in left
    assert "Not in the app: import Cow Details first, or choose the animal below." in left


def test_the_choice_page_needs_an_admin_and_takes_only_a_real_animal(farm):
    a = farm["a"]
    assert login(a, "staff", "staff123").post("/import/farm/names", {"count": "1"}).status_code == 403
    b = login(a, "admin", "admin123")
    r = b.post("/import/farm/names", {"count": "1", "pick_0": "99999", "names_0": "Nobody"}, follow_redirects=True)
    assert "No animal was chosen, so nothing was saved." in text(r) and n(a, "animal_names") == 0
    r = b.post("/import/farm/names", {"count": "1", "tag_0": "NO-SUCH", "names_0": "Nobody"}, follow_redirects=True)
    assert "No animal has the tag number NO-SUCH" in text(r) and n(a, "animal_names") == 0
    r = b.post("/import/farm/names", {"count": "1", "tag_0": "gir-2", "names_0": "Gowri"}, follow_redirects=True)
    assert q(a, "SELECT cattle_id FROM animal_names WHERE name='Gowri'", one=True)["cattle_id"] == farm["gir2"]
    b.post("/import/farm/names/forget", {"name_key": "gowri"})


def test_the_pages_in_marathi(farm):
    b = login(farm["a"], "admin", "admin123")
    b.get("/lang/mr")
    page = text(b.get("/import"))
    assert "आधी गाईंची माहिती (Cow Details) आयात करा." in page
    nonce, page = summary(b, cows_file(), "cows")
    assert "आयात तपासा" in page
    b.post(f"/import/farm/{nonce}/cancel")
    b.get("/lang/en")


# ---------------------------------------------------------------- "Add as new cow", and the sex of new animals

def form_of(page):
    """The left-out names form as a browser would send it: every hidden field, each select's chosen option."""
    form = page.split('<form method="post" action="/import/farm/names"')[1].split("</form>")[0]
    data = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', form):
        data.setdefault(name, []).append(value)
    for name, body in re.findall(r'<select name="(\w+)">(.*?)</select>', form, re.S):
        m = re.search(r'<option value="([^"]*)"\s*selected', body)
        data[name] = [m.group(1) if m else ""]
    data.pop("csrf", None)
    return data


def test_a_name_not_in_the_app_can_be_added_as_a_new_cow(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    with a.app.app_context():
        a.ex("INSERT INTO cattle (tag_no, sex) VALUES ('CwK 12', 'Female')")
    book = heat_book(cycle=[["Cw 99 - Moti", D(2025, 7, 1)], ["Gouri", D(2025, 7, 2)], ["Cw 12", D(2025, 7, 3)]])
    nonce, page = summary(b, book, "heats")
    assert "3 names left out" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    left = done.split('id="left-out"')[1].split("</details>")[0]
    blocks = dict(re.findall(r"<legend><b>(.*?)</b></legend>(.*?)</fieldset>", left, re.S))
    assert "Add as new cow: Cw 99" in blocks["Cw 99 - Moti"]
    assert 'value="new"' not in blocks["Gouri"] and 'value="new"' not in blocks["Cw 12"]  # close, maybe K: never
    assert "Add all names not in the app as new cows" in left

    # the fill button only fills the choices, on a page of its own; nothing is saved
    before = n(a, "cattle")
    page = text(b.post("/import/farm/names", {**form_of(done), "action": "fill"}))
    assert "Nothing has been saved yet." in page and n(a, "cattle") == before
    chosen = form_of(page)
    picks = {chosen[f"label_{i}"][0]: chosen[f"pick_{i}"][0] for i in range(3)}
    assert picks == {"Cw 99 - Moti": "new", "Gouri": "", "Cw 12": ""}

    r = b.post("/import/farm/names", chosen, follow_redirects=True)
    assert "1 new cow added." in text(r)
    cow = q(a, "SELECT id, tag_no, name, sex, species, status FROM cattle WHERE tag_no='Cw 99'", one=True)
    assert (cow["name"], cow["sex"], cow["species"], cow["status"]) == ("Moti", "Female", "Cow", "Active")
    assert q(a, "SELECT cattle_id FROM animal_names WHERE name='Cw 99 - Moti'", one=True)["cattle_id"] == cow["id"]
    nonce, page = summary(b, book, "heats")  # the same file again: its heat now, and then nothing
    assert "1 new record" in page and "2 names left out" in page
    b.post(f"/import/farm/{nonce}/confirm")
    assert [r["date"] for r in q(a, "SELECT date FROM heats WHERE cattle_id=%s", (cow["id"],))] == [D(2025, 7, 1).date()]
    nonce, page = summary(b, book, "heats")
    assert "0 new records" in page
    b.post(f"/import/farm/{nonce}/cancel")

    # the same choice again: its tag is used now, so it is refused; no second cow
    r = b.post("/import/farm/names", chosen, follow_redirects=True)
    assert "The tag Cw 99 is already used by another animal, so Cw 99 - Moti was not added." in text(r)
    assert n(a, "cattle", "tag_no='Cw 99'") == 1


def test_a_milk_block_not_in_the_app_can_be_added_as_a_new_cow(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    data = milk_file([("Cw 77 (Gomti)", [(6, 6), (6, 6)])])
    nonce, page = summary(b, data, "milk")
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    fields = form_of(done)
    assert fields["newtag_0"] == ["Cw 77"] and fields["newname_0"] == ["Gomti"]
    b.post("/import/farm/names", {**fields, "pick_0": "new"})
    cid = q(a, "SELECT id FROM cattle WHERE tag_no='Cw 77'", one=True)["id"]
    nonce, page = summary(b, data, "milk")
    assert "4 new records" in page
    b.post(f"/import/farm/{nonce}/confirm")
    assert n(a, "milk_records", "cattle_id=%s", (cid,)) == 4


def test_which_signs_say_a_new_animal_is_female():
    from test_client_cows import read
    cows = read(("Radha", [["NAME", "Radha"], ["MEDICINE", D(2025, 1, 5), None, None, "AI done, semen Gir-5"]]),
                ("Dhani", [["NAME", "Dhani"], ["MEDICINE", D(2025, 1, 5), None, None, "Dainik tonic"]]),
                ("Lata", [["NAME", "Lata"], ["HISTORY", D(2025, 5, 1), "Heat stress"],
                          ["MEDICINE", D(2025, 5, 2), None, None, "Heat stroke treatment"]]),
                ("Kamal", [["NAME", "Kamal"], ["MEDICINE", D(2025, 6, 1), None, None, "In heat, AI planned"]]),
                ("Rukmini", [["NAME", "Rukmini"], ["HISTORY", D(2020, 1, 5), "Born on farm, delivered by Cw 5"],
                             ["NOTES", "Calf of Cw 5"], ["MEDICINE"]]),
                ("Kusum", [["NAME", "Kusum"], ["MEDICINE", D(2025, 1, 5), None, None, "In heat"],
                           ["NOTES", "Bull calf of hers sold"]]),
                ("Sundar", [["NAME", "Sundar"], ["MEDICINE", D(2025, 1, 5), None, None, "Semen collected, AI done"]]))
    signs = {e.label: ci.sex_signs(e) for e in cows.entries}
    assert signs == {"Radha": "female", "Dhani": None, "Lata": None, "Kamal": "female", "Rukmini": None,
                     "Kusum": "male", "Sundar": "male"}


def test_a_mother_named_by_another_sheet_and_a_name_that_fits_two():
    from test_client_cows import read
    herd = ci.Herd([{"id": 1, "tag_no": "Cw 5", "name": "Bakula", "dam_id": None}], {})
    cows = read(("Mohini", [["NAME", "Mohini"], ["MEDICINE"]]),
                ("Chhaya", [["NAME", "Chhaya"], ["MOTHER'S DETAILS", "Mohini"], ["MEDICINE"]]),
                ("41 (Ganga)", [["NAME", "Ganga"], ["MEDICINE"]]),
                ("Female Calf of Cw 41 - Lakshmi", [["NAME", "Lakshmi"], ["MEDICINE"]]),
                ("Sita", [["NAME", "Sita"], ["MEDICINE"]]), ("Sita ", [["NAME", "Sita"], ["MEDICINE"]]),
                ("Mini", [["NAME", "Mini"], ["MOTHER'S DETAILS", "Sita"], ["MEDICINE"]]),
                ("5 (Bakula)", [["NAME", "Bakula"], ["MEDICINE"]]),
                ("Tara", [["NAME", "Tara"], ["MOTHER'S DETAILS", "Cw 5"], ["MEDICINE"]]))
    by = {e.label: e for e in cows.entries}
    got = ci.mother_mentions(cows, herd)
    assert got[id(by["Mohini"])] == got[id(by["41 (Ganga)"])] == "sure"  # a MOTHER row, a "Calf of Cw 41" title
    sitas = [e for e in cows.entries if e.name == "Sita"]
    assert len(sitas) == 2 and [got[id(e)] for e in sitas] == ["unsure", "unsure"]  # two sheets have the name
    assert got[id(by["5 (Bakula)"])] == "unsure"                      # the file's 5 and the app's Cw 5
    assert id(by["Chhaya"]) not in got


def test_cow_details_sex_signs_decide_who_is_listed_to_check(farm):
    a = farm["a"]
    b = login(a, "admin", "admin123")
    book = cow_book(("Radha", [["NAME", "Radha"], ["MEDICINE", D(2025, 1, 5), None, None, "AI done, semen Gir-5"]]),
                    ("Parvati", [["NAME", "Parvati"], ["MEDICINE"]]),
                    ("Tulsi", [["NAME", "Tulsi"], ["MOTHER'S DETAILS", "Parvati"], ["MEDICINE"]]),
                    ("Kusum", [["NAME", "Kusum"], ["MEDICINE", D(2025, 1, 5), None, None, "In heat"],
                               ["NOTES", "Bull calf of hers sold"]]),
                    ("Rukmini", [["NAME", "Rukmini"], ["HISTORY", D(2020, 1, 5), "Born on farm, calf of Cw 1"],
                                 ["MEDICINE"]]))
    nonce, page = summary(b, book, "cows")
    assert "5 new animals" in page and "3 new animals have no sex in the file" in page
    done = text(b.post(f"/import/farm/{nonce}/confirm"))
    check = done.split('id="please-check"')[1].split("</div>")[0]
    assert sorted(re.findall(r">(\w+)</a>", check)) == ["Kusum", "Rukmini", "Tulsi"]
    assert {r["tag_no"]: r["sex"] for r in q(a, "SELECT tag_no, sex FROM cattle WHERE tag_no IN ('Radha', 'Parvati',"
                                                 " 'Tulsi', 'Kusum', 'Rukmini')")} == dict.fromkeys(
        ["Radha", "Parvati", "Tulsi", "Kusum", "Rukmini"], "Female")


def test_a_calf_added_without_a_mother_is_found_again(farm):
    """Its mother (CwK 22) is in neither the file nor the app: the first import adds the calf with its name as the
    tag and no mother; the same file again finds it by that tag (1 Jan 2027: it was left out the second time)."""
    a = farm["a"]
    b = login(a, "admin", "admin123")
    data = cow_book(("Calf Cwk 22(Meera)", [["NAME", "Meera"], ["MEDICINE", D(2025, 7, 1), None, None, "Calcium"]]))
    nonce, page = summary(b, data, "cows")
    assert "1 new animal" in page and "name left out" not in page
    b.post(f"/import/farm/{nonce}/confirm")
    meera = q(a, "SELECT id, tag_no, dam_id FROM cattle WHERE tag_no='Meera'", one=True)
    assert meera["dam_id"] is None
    nonce, page = summary(b, data, "cows")
    assert "0 new animals" in page and "0 new records" in page and "name left out" not in page
    assert "1 already in the app, skipped" in page
    b.post(f"/import/farm/{nonce}/cancel")


def test_a_calf_tag_of_another_mothers_calf_is_not_taken():
    herd = ci.Herd([{"id": 1, "tag_no": "Cw 5", "name": "Bakula", "dam_id": None},
                    {"id": 2, "tag_no": "Cw 6", "name": "Kali", "dam_id": None},
                    {"id": 3, "tag_no": "Meera", "name": "Meera", "dam_id": 2}], {})
    assert herd.match("Calf of Cw 5 - Meera").cattle_id is None  # Meera is Cw 6's calf
    assert herd.match("Calf of Cw 6 - Meera").cattle_id == 3
    assert herd.match("Calf Cwk 22(Meera)").cattle_id is None   # no such mother, and Meera has one
    herd.animals[3]["dam_id"] = None
    assert herd.match("Calf Cwk 22(Meera)").cattle_id == 3      # no mother: the tag an import gave it
