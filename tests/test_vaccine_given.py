"""Mark as given: a vaccine that is due becomes a new dose, filled in from the due record, and is due no more."""
import re
from datetime import timedelta

import pytest

from conftest import login


@pytest.fixture(scope="module")
def herd(fresh_db):
    """GIR-V has an HS dose overdue since yesterday; SAH-V has an FMD dose due in 60 days (not soon yet)."""
    a, T, ids = fresh_db, fresh_db.farm_today(), {}
    with a.app.app_context():
        for tag in ("GIR-V", "SAH-V"):
            ids[tag] = a.ex("INSERT INTO cattle (tag_no, name, species, sex) VALUES (%s, 'Gauri', 'Cow', 'Female')", (tag,))
        ids["due"] = a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine, dose, next_due, given_by)"
                          " VALUES (%s, %s, 'HS (Haemorrhagic Septicaemia)', '2 ml', %s, 'Dr. Patil')",
                          (ids["GIR-V"], T - timedelta(days=181), T - timedelta(days=1)))
        ids["later"] = a.ex("INSERT INTO vaccinations (cattle_id, date_given, vaccine, next_due)"
                            " VALUES (%s, %s, 'FMD (Foot and Mouth)', %s)",
                            (ids["SAH-V"], T - timedelta(days=120), T + timedelta(days=60)))
    return ids


def page(b, url):
    r = b.get(url)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def test_due_doses_get_a_mark_as_given_button(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    listing = page(b, "/records/vaccinations")
    assert f"given={herd['due']}" in listing          # overdue: the button is there
    assert f"given={herd['later']}" not in listing    # due in 60 days: not yet
    dash = page(b, "/dashboard")
    assert f'/records/vaccinations/new?given={herd["due"]}&amp;back=/dashboard' in dash


def test_the_form_is_filled_in_from_the_due_dose(fresh_db, herd):
    T = fresh_db.farm_today()
    form = page(login(fresh_db, "admin", "admin123"), f"/records/vaccinations/new?given={herd['due']}")
    assert "Recording the HS (Haemorrhagic Septicaemia) dose for GIR-V" in form
    assert re.search(rf'<option value="{herd["GIR-V"]}" selected>GIR-V', form)
    assert '<option value="HS (Haemorrhagic Septicaemia)" selected>' in form
    assert 'name="dose" type="text"  value="2 ml"' in form and 'value="Dr. Patil"' in form
    assert f'name="date_given" type="date"  value="{T}"' in form                     # given today
    assert f'name="next_due" type="date"  value="{T + timedelta(days=180)}"' in form  # the same 180 days as before


def test_saving_it_ends_the_due_everywhere(fresh_db, herd):
    a, T = fresh_db, fresh_db.farm_today()
    b = login(a, "admin", "admin123")
    r = b.post("/records/vaccinations/new", {
        "cattle_id": herd["GIR-V"], "date_given": T.isoformat(), "vaccine": "HS (Haemorrhagic Septicaemia)",
        "dose": "2 ml", "next_due": (T + timedelta(days=180)).isoformat(), "given_by": "Dr. Patil",
        "back": "/dashboard"})
    assert r.status_code == 302 and r.headers["Location"] == "/dashboard"
    with a.app.app_context():
        assert a.q("SELECT COUNT(*) n FROM vaccinations WHERE cattle_id=%s", (herd["GIR-V"],), one=True)["n"] == 2
    dash = page(b, "/dashboard")
    coming = re.search(r'id="upcoming-title".*?</section>', dash, re.S).group(0)
    assert "GIR-V" not in coming
    listing = page(b, "/records/vaccinations")
    assert f"given={herd['due']}" not in listing and f'✓ {T - timedelta(days=1):%d %b %Y}' in listing  # the old due, done
    assert f"Vaccine due: GIR-V" not in page(b, "/calendar")
    # the old link (a second click, an old page) now gives a plain form, not a second copy of the due
    again = page(b, f"/records/vaccinations/new?given={herd['due']}")
    assert "Recording the" not in again


def test_unknown_or_other_ids_give_a_plain_form(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    assert "Recording the" not in page(b, "/records/vaccinations/new?given=999999")
    assert "Recording the" not in page(b, f"/records/health/new?given={herd['later']}")


def test_marathi(fresh_db, herd):
    b = login(fresh_db, "admin", "admin123")
    b.get("/lang/mr")
    form = page(b, f"/records/vaccinations/new?given={herd['later']}")
    assert "SAH-V साठी" in form and "मात्रेची नोंद" in form
