# Project log

Details, read only when needed. Search this file; do not read it completely.
Sections: Changes (newest first), Decisions, Known problems, Later ideas, Where to find more.
Dates are commit dates. New entries go at the top of "Changes": date, what, why, main files, migration, commit.

# Changes

## 2027-01-01: No "How to order" page, no home-delivery switch: milk delivered, products collected (`client-import`, not committed)
- **"How to order"** removed: page, menu item, About us button, breadcrumb name, its Marathi. `/how-to-order` → 301 to
  `/products`. Sign-up stays on Log in.
- **The switch** removed: `home_delivery()`, the route `/admin/home-delivery`, the button on Customer orders, every on/off
  branch. The column and the saved `settings.home_delivery` row stay, unused.
- **Fixed rules** (checkout, `pickup = not has_milk and not on_bill`):
  - one-time milk is always delivered home (address required, no tick), and products ordered with milk come with it;
  - products alone are collected at the farm (`farm_pickup` 1, no address needed);
  - a subscriber's "Deliver with my milk and add to my monthly bill" stays (delivered, address needed);
  - subscriptions unchanged (the switch never touched them).
- **Approval** (`_approval`, `_order_date.html`): a collection of products needs a "Collection day" (no "Delivery
  unavailable") plus the collection time and message. Old home-delivery product orders and old milk pickups keep their
  old fields and can still be approved and rejected. `app.js` copes with no "unavailable" box.
- **Texts:** the note "Milk is delivered to your home, morning or evening. Other products: collect them at the farm."
  (home, shop, cart, My orders); cart texts per case; products page lead; home meta description and "pay when you
  receive your order". Where to collect: `_collect_where.html` (`BRAND_ADDRESS` when set, always the Contact page).
  `status_word()`: a Delivered order collected at the farm shows "Collected" and "Mark collected" (saved value
  unchanged). 24 unused Marathi entries removed.
- **Tests:**
  - `test_customers.py`: no switch, in both languages and with the old setting on, off or gone; the cart address per case;
  - `test_milk_order_once.py`: milk alone, both, products alone, a missing address, a subscriber's "with my milk";
  - `test_order_answer.py`: old waiting orders approved and rejected with their own fields, a new collection to
    Collected; B saved as the old version did;
  - `test_ui.py` / `test_i18n.py`: the redirect, and no "How to order" anywhere.
  - Related tests: 220 passed. Full suite 1 Jan 22:55: 1003 passed, 1 failed (`test_app.py` expected products alone
    to need an address; updated, plus `test_products_alone_need_no_address`; those pass). **A second full run is still open.** **Migration:** none.

## 2027-01-01: "Know your nakshatra" replaces the public /nakshatra page (`client-import`, not committed)
- **Page `/nakshatra`** (`site_nakshatra`, GET and POST; visitors, customers, anyone). Form: birth date, time or
  "I don't know the time", and place. The place is a `<datalist>` search, or under "Place not in the list": latitude,
  longitude, time zone (IANA name or `+05:30`). Result: the nakshatra and its number; an approximate result gives sunrise
  at the place and that day's changes ("Mula until 3:34 PM, then Purva Ashadha"); a change within 15 minutes gets a note;
  then the Active cattle (`_nak_animals.html`, shared with `/nakshatra/<key>`), or the kind message and the products
  link. Below: "Or choose a nakshatra", the 27 with counts (`.nak-list` shares `.nak-cards` rules). Works without JavaScript.
- **Calculation:** `nak.person(day, time, lat, lon, tz)`: the same `_key_at` / `_changes` as the cattle. It uses the zone
  as it was on the date (zoneinfo; India +6:30 in 1942-45); without a time, `panchang.sunrise_at` (new; `sunrise()` wraps it).
- **Places:** `services/places_in.csv`, from GeoNames cities15000 (CC BY 4.0, credited on the page), India only: 3,750
  towns. Maharashtra names are in Marathi (written by hand), renamed towns carry their old names
  (Aurangabad → Chhatrapati Sambhajinagar, Osmanabad → Dharashiv, Sholapur → Solapur…). `services/places.py` (`find`,
  `label`). Villages: "Village not in the list? Choose the nearest town." With a time, it adds that within India it
  doesn't change the nakshatra. The page is about 165 KB, mostly the place list.
- **Privacy:** POST only. Nothing goes to the database, session, flash or logs; `Cache-Control: no-store`. The birth
  details never pass `|dv` / `|dn` (the translation service). The page says "We don't save your birth details".
- **Links:** menu "Know your nakshatra", home band button, and the still logo in the middle of the ring
  (`<a class="hero-mark">`; hover still stops ring and names). The old big wheel left the page, with `.nak-layout` / `.nak-panel` and
  three unused MR texts; the dashboard wheel stays.
- **Tests:** `tests/test_know_nakshatra.py` (13: known dates, near a change, no time, abroad, 1943 war time, no cattle,
  nothing saved, messages, villages, Marathi), updates in `test_nakshatra.py`. Full suite: 1002 passed. **Migration:** none.

## 2027-01-01: Home ring: names no longer upside down (`client-import`, not committed)
- **Bug:** after about half a turn the ring's names were upside down (each label was turned once for its half of the still circle).
- **Fix, CSS only:** every label is written reading outwards (`nak.ring`: `rotate = angle - 90`, plus `angle` and `flip`) in a
  `<g class="ring-label">` with `transform-origin` at its own centre. One animation for all, `ring-upright`, as long as the
  turn (`--ring-turn: 80s` on `.hero-wheel`). The delay is `calc(var(--ring-turn) * var(--angle) / -360)`, so the animation
  goes with the label's place on the circle. It turns the label over by 180 degrees (ease-in-out, 0.5 s = 0.625%) just
  before the top and the bottom, always through level. At the top and bottom it stands finished, so a label is never
  caught lying flat at 0 or 180. The hover, keyboard and reduced-motion rules hold ring and labels together. Still, it looks as before (`.flip`).
- **Checked in Chrome** (en, mr), with the ring held at 0-315 degrees in steps of 45 and then every 0.25 degrees: the names are
  at most 90 degrees from level. A real hover stop, then 3.5 turns: 0 degrees of drift. Screenshot `home-wheel-180.png`.
  Note: calling the Web Animations `play()`/`pause()` from a script takes a CSS animation out of CSS control until reload.
- **Tests:** `test_home_ring_names_never_upside_down` (delays from the page and the keyframes from style.css, every quarter
  degree, en and mr), `test_home_ring_css` (shared clock, pause rules). Full suite: 989 passed. **Migration:** none.

## 2027-01-01: Home page: turning nakshatra ring round the logo; one page per nakshatra (`client-import`, not committed)
- **Ring** (`templates/_nakshatra_ring.html`, in `home.html` instead of `logo-full.svg`): the 27 nakshatras round the
  still, upright mark (`logo-mark.svg`), with the name and tagline below (new `static/brand/logo-name.svg`, a viewBox
  crop of `logo-full.svg`). `nak.ring(lang, link)` reuses the wheel's shapes (`_segments`; `geometry()` unchanged):
  radius 350 in to 200, labels at 278, two-word names in two lines. Each segment is a link to `/nakshatra/<key>`.
- **CSS only:** 80 s a turn. It pauses on hover (only inside `@media (hover: hover)`) and for keyboard focus
  (`:has(a:focus-visible)`), so after a click or tap and then Back it turns again. It is still for reduced motion.
  `.hero-wheel` clips the turning square to its circle, so there is no sideways scroll and the name is not covered.
  Size `min(66vh, 40vw, 560px)`; phone `min(340px, 100%)`.
- **Measured:** 1366×657: ring, name, heading and buttons above the fold, labels 13.8 px. 1920×910: labels 17.9 px.
  390: 10.9 px. No sideways scroll with the ring at 45°, in both languages. Chrome: hover stops it, a click opens the segment clicked.
- **`/nakshatra/<key>`** is a simple page (`site_nakshatra_one.html`; same endpoint, same safe SELECT): the name as the
  heading, the counts and Active cattle, "Back to home" (`/home`). With no cattle: the message plus home and products links.
  Old `#animals` links still work. `/nakshatra` is unchanged, minus the dead chosen panel ("Show the whole wheel" removed).
- **Tests:** `test_nakshatra.py` (ring, home links in en/mr, the one-nakshatra page, CSS rules), `test_i18n.py` (logo files).
  Full suite: 988 passed. **Migration:** none. New text: "Back to home".

## 2027-01-01: Export with filters for animals (`client-import`, not committed)
- **Page `/cattle/export`** (`animal_export_page`; admin and staff), reached by "Export with filters" beside "Export to
  Excel" in the register (the register, its filters and exports are unchanged). Three ready links; open filters:
  birth date, age (years / months, hint "3 to 6 years: from the 3rd birthday up to the 6th birthday"), nakshatra,
  breed (each with "Not known"), insemination (dates, semen words, method, result incl. Calved, only the latest);
  "More filters": search (tag, name, other name, father), sex, status, stage, expected calving, last calving, milk in
  a period (admin only). Count, notes on unknown values with a link that adds them, the list (25 a page), "Columns".
- **`services/animal_export.py`:** `parse` (the address into checked filters; a wrong or reversed value is a message
  at its field and no list), `query` (one query over the register's `_CATTLE_SQL`, LATERAL joins for the fitting
  service, expected and last calving, last heat, milk), `services_query`, `COLUMNS`, `words`. All service conditions
  on one service. Age for sold / dead at `left_on` (none without it); 29 Feb reached on 1 Mar. Expected calving
  without a date: 283 / 310 days from `breeding.GESTATION_DAYS` (every form and import sets it; the column allows
  none). `%`, `_`, `\` in search and semen are plain characters.
- **File `/cattle/export/filtered.xlsx`:** Animals (chosen columns, frozen headings, Excel filter, real dates and
  numbers, text never a formula), Services (with an insemination filter), Filters (in words, date, count, "a report,
  not for importing"); page language. Over 4.4 MB: a message. `bulk_io.workbook_sheets`.
- **Times on cattle_test with the client's files (113 animals, 41,918 milk records; then wiped):** page 0.01-0.05 s,
  file 0.03-0.06 s (7-11 KB), also with every column and a year of milk.
- **Tests:** `tests/test_animal_export.py` (14); `test_i18n` also reads `animal_export.py`. Full suite: 983 passed.
  390 px checked (en/mr, with and without scripts). **Migration:** none.

## 2027-01-01: 4E, files the client can go on filling; a calf without a mother found again (`client-import`, not committed)
- **Fix:** the real Cow Details file a second time left out 3 names, not 2. A calf sheet naming a mother in neither
  the file nor the app is added with its name as the tag and no mother; the calf rule then found no mother and the
  calf was "close" to itself. `Herd._calf` now tries the calf's name as a tag (one animal, no mother or this one).
- **Exports to fill:** milk: every day of the period (default 1 Jan - 31 Dec), T and the day's totals as formulas;
  MT / ET reach `INDEX(..,COLUMN()-1)`, so a new cow's M / E / T inserted before MT count (Apple Numbers may not
  keep this form); animals: milk in the period and every Active female that has calved. Heat file: 50 empty rows
  with `IF(..="","",..)` formulas under Under Observation, Delivery Details I-R, After Delivery, Calfs. Cow Details:
  an empty "New animal" form at the end; a filled form (and its copies "New animal (2)") is the animal its NAME cell
  says; no NAME: listed, not saved. Downloads over 4.4 MB (`EXPORT_MAX_BYTES`) give a message, never a file.
- **Reading:** every milk-shaped sheet (a file per year; `MilkBlock.sheet_no`); the date column counts only filled
  cells (a sheet with three days). Formulas with or without stored values are never read.
- **Upload limit 4.4 MB** (`CLIENT_MAX_BYTES`) on the server and in the browser (`data-too-big`, app.js), with
  "Start a new milk file". On Vercel without JavaScript a file of 4.5-5 MB still gets Vercel's page.
- **Import page:** a closed guide "How to keep the files" (4 lines).
- **Changed in 4D:** a Confirmed service in the app is contradicted only by an abortion before its calving can come
  (heats and services after it were listed on every import of the app's own export).
- **Real files on cattle_test (counts only, then wiped):** the same files again: 0 new, Cow Details 2 names left
  out both times (heat file 49, was 50; +1 record). Exports: Cow Details 0.15 MB 0.5 s, heat file 0.04 MB 0.2 s,
  milk 2027 0.20 MB 0.2 s, milk 2021-2026 1.64 MB 1.4 s; each imported again: 0 new, 0 differences (the heat export
  the first time fills 2 empty actual-calving dates from the app's own calvings; 1 unclear nakshatra listed as in
  4C). Exports kept in `cattle-client-data\exports-4E\` for Excel.
- **Tests:** `tests/test_files_to_fill.py` (10), 2 in `test_simple_import.py`, 1 in `test_import_again.py`;
  `test_client_io` / `test_client_cows` to the new export. Full suite: 969 passed. 390 px checked (en/mr, with and
  without scripts, pages rendered on cattle_test). **Migration:** none.

## 2027-01-01: 4D, importing a grown or corrected farm file again (`client-import`, not committed)
- **Heat file, no tick needed:** a service in the app gets its result by 4A's rules (Pending, or Not pregnant with
  exactly "Result not in the client's file" -> the new result, the note goes; Confirmed without a date -> its
  actual calving). Calvings in the app get `breeding_id` (latest fitting service, app or new). Empty semen of a
  service and empty heat notes are filled. Days in a row: the same day first, one day apart only if the file doesn't
  hold the app's day (1 Feb in the app, 1 + 2 Feb in the file: both kept).
- **Differences (`client_io.Diff`):** milk litres, the animal's fields, sex, mother, birth date, calving fields (sex,
  semen, from, nakshatra), a calving's date (one in the app, one in the file, no calf date or notes date: the tick
  moves it and its service, as the Calving form), a service's semen, method or result typed in the app, a Pending
  service older than 320 days, heat notes, a corrected medicine line (difflib >= 0.8 to an app line of that day the
  file no longer has; not a second record), a changed PREGNANCY / AGE / TYPE / MOTHER notes line. Summary: closed
  "Different from the app (n)", newest first, 300 a page with Previous / Next, "Tick all" (`?all=1`, this page only,
  said on the page). Each tick carries the app's value: changed since the summary -> not overwritten, listed again.
  Cattle fields are checked with `checks.cattle_problems`. Result page: "Changed (n)" old -> new.
- **"In the app, not in this file"** (closed, result page, links to the record's edit form, newest 300): milk on
  days the file has empty or 0, heats / services / calvings (heat file), health records / vaccinations (Cow
  Details), only between the animal's first and last day in the file. Nothing is deleted.
- **Decided with Niranjan:** the calving-date tick; a changed notes line is a tick, not replaced; Cow Details lists
  only health records and vaccinations. **Decided myself:** a Confirmed service counts as contradicted only by a
  later service, heat, calving or abortion before its earliest fitting calving day; a moved calving adds no "Calving
  dates differ" note; the differences' own animal fields come first, then dates newest first; links say Edit
  (MR "Open" is a balance).
- **Real files on cattle_test (counts only, then wiped):** Cow Details 1,379 saved / again 0 new, 0 differences.
  Heat file 809 saved, 2 differences, 1 in the app only (both from Cow Details) / again 0 new, 0 results. Milk
  41,918 / again 0 new, 0 differences. Times: summary 0.3-2.9 s, Import 0.2-2.7 s. Known (not 4D): Cow Details
  again leaves out 3 names, not 2 (a calf added without a mother; fixed in 4E).
- **Tests:** `tests/test_import_again.py` (15); `test_client_heats` and `test_cow_births` moved to the calving-date
  tick; `test_client_cows` expects the differences list. Full suite: 956 passed. 390 px (en/mr, with and without
  scripts) checked on pages rendered on cattle_test. **Migration:** none.

## 2027-01-02: Simple import: "Add as new cow"; fewer sexes to check (`client-import`, not committed)
- **Add as new cow:** in the Left out list of the heat and milk files, a name that is not in the app (no look-alike,
  not maybe-K, not several, not neighbours) can be picked as "Add as new cow: {tag}": Female, Cow, Active, the file's
  tag and name; all its spellings are remembered, so the same file again adds its records. A tag already used is
  refused with a message. "Add all names not in the app as new cows" only fills the choices (a page of its own, no
  JavaScript, nothing saved); Save the choices saves, in one transaction. Shared `templates/_left_names.html`,
  new `client_names.html`.
- **Sex in Cow Details (`client_io.sex_signs`, `mother_mentions`):** no sex in the file but the sheet shows her own
  calving, heat, AI / insemination or pregnancy, or another sheet surely names her as a mother: Female, not listed.
  Whole words only; heat stress / stroke and lines about her own birth (born, delivered by, calf of) don't count; a
  male word (male, bull, ox, semen collected) or a mother name that fits two animals decides nothing (listed).
- **Real files on cattle_test (counts only, then wiped):** Cow Details sex to check 47 (was 57). Heat file: 50
  names left out, 27 offered and added as new cows, the same file again saved 147 more records, 22 names still left
  out (look-alikes, maybe K). Milk: 8 left out, 2 added, the same file again 245 more records, 6 still left out.
- **Tests:** 5 more in `tests/test_simple_import.py`. Full suite: 941 passed. 390 px checked (en/mr).

## 2027-01-02: One simple import (`client-import`, not committed)
- **/import (admin only):** format (Cow Details / Heat and semen / Milk), file, one Import button, "Import Cow
  Details first."; a small Export part (the three downloads). A file that is not the chosen format: said, nothing
  saved. The list import and its templates moved unchanged to `/import/lists` (not linked; staff have no import
  now, only the Excel exports). "Import CSV" buttons: admin only, as "Import".
- **No questions:** `_client_state` matches only by the sure rules (tag, a number one animal has, calf rule, names a
  person matched before). Unsure names are left out with a reason; the rest is imported. Cow Details: a clearly new
  animal (no look-alike, or a number no animal has; a free tag) is added; no sex in the file -> Female, "Please
  check". Heat / milk: a name not in the app is left out ("import Cow Details first"). Milk values marked unusually
  high are left out (no ticks).
- **Pages:** a short summary (new animals, new records, already saved, left out) and Import; the result with
  counts, Please check, a closed "Left out" list (reasons; for unsure names "Which animal is this?" with the
  look-alikes or a typed tag, and "New animal? Add it under Cattle first…"; milk too high: animal, date, litres and
  a link to add it by hand), and a closed "Names you matched" list with Remove (forgets the name, deletes no
  record). Routes `client_names`, `client_forget_name`; the "Which animal is this?" page and its route are gone.
- **Real files on cattle_test (counts only, then wiped):** Cow Details 113 new animals, 1,379 records saved,
  2 names left out (3 records, both a tag two sheets would get), 39 rows not saved, 57 sex to check. Heat file
  809 saved, 50 names left out (309 records: 27 not in the app, 20 look-alikes, 3 maybe K), 23 rows not saved.
  Milk 41,918 saved, 10 names left out (1,101 records), 60 rows not saved.
- **Tests:** `tests/test_simple_import.py` (7); the farm-file route tests rewritten to the new flow; list-import tests
  post to `/import/lists`. Full suite: 936 passed. 390 px checked (en/mr). **Migration:** none.

## 2027-01-01: A page view waits once more after stale connections are replaced (`client-import`, not committed)
- **Seen on the test app, 17:56 IST:** after a Cow Details confirm, `GET /import` gave 503: `PoolTimeout` after 5 s,
  pool `connections_lost: 4`, 5 available right after; the next page worked. Idle connections Neon had dropped were
  thrown away and replaced while the request waited. Not the internet, not a save.
- **Fix (`get_db`):** a GET / HEAD whose wait times out while the pool threw connections away waits once more, if
  the page has time; logged as "stale database connections replaced". Never a POST or a save; Neon unreachable
  (nothing thrown away) gives the busy page after 5 s as before.
- **Tests:** 4 in `tests/test_pool.py`. Full suite: 930 passed. Test app restarted on 5055.

## 2027-01-01: Client import, step 4C+: care lines under DELIVERY DETAILS; test branch at 0014 (`client-import`, not committed)
- **Care lines:** a line under DELIVERY DETAILS without birth words is read by the MEDICINE rules (`_delivery_line` ->
  `_medicine_row`): its date or the line above's (a birth line's too), grouped with MEDICINE, vaccines as
  vaccinations, lines already in the app skipped. What MEDICINE would list (no date, wrong date) is kept in the notes
  as written and counted in the preview and done page ("lines under DELIVERY DETAILS kept in the notes").
- **Nakshatra / time lines** directly under a birth belong to it: a clear nakshatra is saved on the calving if it has
  none; the words go into the calving's notes. Unclear, another one, or not under a birth: the cow's notes, counted.
  The same birth in two DELIVERY sections: empty sex / nakshatra taken from the other copy.
- **Real file (counts only, script deleted):** 128 care lines saved (73 more health records, 0 vaccinations), 6 kept
  in the notes, 7 calvings got their nakshatra from the line under them (22 of 65 births now have one).
- **Tests:** 2 more in `tests/test_cow_births.py`. Full suite: 926 passed.
- **Neon test branch:** upgraded 0013 -> 0014 with `cattle-app-ui-tools/migrate_test.py` (guard, host and branch
  checked first; version before must be 0013). Test app started on port 5055.

## 2027-01-01: Client import, step 4C: births in Cow Details, the heat file written back (branch `client-import`, not committed)
- **Births in Cow Details:** a line under DELIVERY DETAILS with male / female / calf / delivered / abortion (also
  `1male`) and a day is a calving (`CowBirth`; words in the calving's notes as `Client's file: DELIVERY DETAILS ...`,
  nakshatra from `Nak:`). No day, or a birth word with a medicine / care word ("Calf deworming 5 ml"): listed, kept in
  the notes. Twins = two lines of one section; the same day in a second DELIVERY section or sheet is one birth.
  Male animal, or less than a year after its own birth: listed. calf_id: the calf (app or new in the file) born that
  day; a new calving links the latest fitting service (`_link_calving`, as the form).
- **Two dates (both imports, `two_date_clusters`):** none saved, all listed, and the cow's notes get
  `Calving dates differ in the client's files: ...` (once, only when a file date not in the app is held). Those dates
  hold the next import until the app has a calving within 240 days. Same day as an app calving: that calving, empty
  fields filled (calf's sex, calf, nakshatra; heat file also semen, from); a different sex listed. A service's actual
  calving without a calvings row counts as one (`_app_calvings`).
- **Exports:** Cow Details gets DELIVERY DETAILS (the client's words, else Male / Female calf - tag, Abortion). New
  `/import/farm/heats.xlsx` (`heats_workbook`): the farm's 7 sheets and headings; 21-day cycles, 7/8/9 months, +9 days,
  Delivery Details I-R (270/240/210 days, 6 months, pointing at Under Observation) and calf age are formulas.
  Exported and imported again: nothing added (tested for both files).
- **Breeds:** Rathi, Hariana (राठी, हरियाणा); the file's "Hariyani" reads as Hariana.
- **Templates:** examples for Other name (Ganga), Birth time (6:30 AM, still Mula), health Until (date 3 days back).
  Tested: every template's example row imports without a problem; files without the new columns still import.
- **Real file (counts only, script deleted):** 65 births read, 6 only in Cow Details (2020-2022: 5), 57 the same day
  as the heat file, 2 with another date in the heat file, 1 calf's birth date different; 19 without a day; 0 with a
  medicine word. 13 sheets have a second DELIVERY section.
- **Tests:** `tests/test_cow_births.py` (17), template tests in `test_bulk_io.py` (6). 390 px checked (en/mr, pages
  rendered on cattle_test, measured in Chrome). **Migration:** none.
- **Files:** `services/client_io.py`, `services/bulk_io.py`, `app.py`, `i18n.py`, `templates/client_preview.html`,
  `client_done.html`, `import.html`.

## 2027-01-01: Client import, step 4B: heats and calvings on the app's screens (branch `client-import`, not committed)
- **Counts:** "calved" also from `calvings` kind Delivery (an abortion is not a calving), so heifer / milking / dry
  follow it; "pregnant", dashboard and calendar "calvings due" and analytics end with a calving after the service.
  Dashboard recent events: calvings (Calved, Abortion), heats, and a service's actual calving only when no calving
  row of that cow has that day (one birth shows once).
- **Breeding form "Actual calving" = calvings:** a new date links that day's calving or adds one; a changed date moves
  every linked calving (twins); emptied: a calving with its own details (calf, sex, semen, from, notes, a nakshatra
  other than the date's) is kept and unlinked (message), a bare one deleted. Deleting the service keeps its calvings.
- **Heat and Calving records** (RECORDS kinds, admin and staff): lists, forms, edit, delete, Records menu, profile
  tabs (females). Calving: date, Calving / Abortion ('Delivery' kept in the database), calf's sex, calf, semen, from,
  calf's nakshatra (a new calving's blank: the calf's own if born that day, else the date's, shown approximate; an
  edited one's blank stays blank), notes. Links the latest fitting service (sets its actual calving, Pending ->
  Confirmed); a date change moves the service and the twin; deleting the last one empties the service; another
  calving within 240 days: a warning. No CSV import / export for these two. Health records: "Until" (not before the date).
- **Fixed (also live on main):** editing any record selected the first animal of the list, so Save could move the
  record to another animal; now the record's own animal.
- **My mistake:** in 3B-4A I listed missing Marathi by importing app.py in a plain script, which reads `.env` and
  connected to the MAIN database (init_db: two reads; it writes an admin only if there are no users). Not again.
- **Tests:** `tests/test_calvings.py` (12); profile tabs test updated (Heats, Calvings before Milk). Full suite:
  901 passed. 390 px checked (en/mr).
- **Files:** `app.py`, `services/checks.py`, `services/analytics.py`, `templates/_record_cell.html` (new),
  `record_form.html`, `records.html`, `cattle_profile.html`, `dashboard.html`, `base.html`, `i18n.py`. **Migration:** none.

## 2027-01-01: Client import, step 4A: the heat, semen and calving file (branch `client-import`, not committed)
- **What:** a third kind in `read_file` (`read_heats`, found by sheet names; the "Obervation" typo too). Cycle sheet ->
  heats, calvings, Sell, Dead; Semens -> services (repeated blocks joined by day, both semen texts kept); Under
  Observation -> services (one day apart from Semens = one); Delivery Details A-G -> calving sex, semen, from,
  nakshatra; After Delivery -> typed heats (array formulas left out) and a calving date; Problems -> Illness; Calfs ->
  mother and birth date if empty. `find_dates` reads 16Aug.23, 20Feb26, 5-Oct–25, 16 0ct 2026; `_nakshatra` ignores
  Ahoratra, reads U./P. Bhadrapada; PurvaPadha joins the unclear list. Method Natural for natural / N- / B- / Bu- or a
  bull named after "Natural" in the file. One question per animal (`ask_key`), every spelling remembered; the same
  tag for two names = one new animal; a bare 8 between 107 and 109 suggests Cw 108.
- **Plan (`plan_heats`):** services Confirmed (calving 250-320 days later, buffalo 280-340), Not pregnant (later
  service, heat, calving, abortion), Pending, or old Pending -> Not pregnant + note, listed. Twins = two Delivery
  Details rows; two dates < 240 days (file, app, or an app calf) and one birth under two mothers (Delivery Details only
  vs cycle / Semens only): listed, none saved; a service whose calving is listed: Confirmed without a date, listed.
  Sell: one sold mark line, never Sold. Dead: only a new animal. Screens say Calving (वेत); old विणे / विणी texts too.
- **Real file (counts only):** 567 heats in the cycle sheet (+83 After Delivery); Semens 380 / 370; Under Observation
  208 (153 same day, 6 one day apart, 48 only there, 1 the 2022 slip); 100 Delivery Details rows; 5 abortions.
  After Cow Details on cattle_test: 50 questions; saved 572 heats, 415 services (62 Confirmed, 38 Pending, 315 Not
  pregnant), 97 calvings + 4 abortions, 7 illnesses, 2 mothers. Listed, not saved: two dates 5 cows (the 3 known, one
  with two births 122 days apart in the cycle sheet and Semens, one whose Cow Details calf is born 43 days later);
  check the mother 5 days (18 Mar 2026; the other 4 only because the script answered every unknown name New);
  10 services Confirmed without a date; 25 old Pending; 12 problems in cells + 6 calving problems without a date; 1 difference.
  Times (local): upload 0.33 s, preview 0.24 s, confirm 0.25 s; the same file again adds nothing; Confirm twice saves
  once. Client rows deleted afterwards (database checked as cattle_test first).
- **Tests:** `tests/test_client_heats.py` (17). Full suite: 889 passed. 390 px checked (en/mr).
- **Files:** `services/client_io.py`, `app.py` (`_item_key`, `_client_state`, `_heats_plan`, `_confirm_heats`),
  `templates/client_animals.html`, `client_preview.html`, `client_done.html`, `import.html`, `i18n.py`.
  **Migration:** none.

## 2027-01-01: Client import, step 3C: accurate birth nakshatra (branch `client-import`, not committed)
- **What:** `nakshatra.birth(dob, time_text)`: with a birth time the moon at that minute (IST, also before sunrise);
  a range gives every nakshatra in it (key at its start); no time or unreadable text: the moon at Sangli sunrise
  (`panchang.LAT/LON`, `sunrise`), marked approximate, all of the day's nakshatras possible. `read_time` reads 2:30am,
  2.30 PM, 07: 24 PM, 14:30, Marathi digits, ranges (to, -, ते; "11pm to 1am" ends next day; "10 to 1pm" = 10 AM).
  `from_birth_date` = sunrise now (0009 not edited); `old_six_am` only finds old values.
- **Checked:** the 8 published 2026 change times 0.4 to 1.6 min off; Sangli sunrise within 2 min.
- **Form:** Birth time (3B box) checked only when typed or changed ("write AM or PM", not a time, no birth date, later
  than now); old text that can't be read stays and never blocks. The nakshatra follows date and time (app.js, and on
  Save without JavaScript) only while it is the calculated one; by hand, the client's or an old 6 AM value stays until
  "Use calculated". Note: "Calculated for ...", "Approximate: no birth time. X until ..., then Y.", a range, "Close to a
  change", "At sunrise: ...", "Calculated: X. Saved: Y.". An unclear client nakshatra (3B) is not worked out by itself.
  Profile: "(approximate: no birth time)". Simple import and Cow Details import use the time for a blank nakshatra.
- **Difference list** `/cattle/nakshatra-check` (admin; from the register and the import's last page): groups "Not
  possible", "Nakshatra at sunrise that day", "Calculated earlier at 6:00 AM"; each animal once, checked sunrise, then
  6 AM, then not possible. Ticked rows only, and only if nakshatra, date and time are unchanged.
- **Also:** an invisible first Save button in the cattle form, so Enter never presses "Use calculated". Calvings: nothing
  writes them yet (step 4). 390 px checked (en/mr). Full suite: 872 passed.
- **Files:** `services/nakshatra.py`, `app.py` (`_birth_nakshatra`, `_birth_time_problem`, `_nakshatra_note`,
  `nakshatra_for`, `nakshatra_check`), `static/app.js`, `templates/cattle_form.html`, `cattle_profile.html`,
  `nakshatra_check.html`, `cattle_list.html`, `client_done.html`, `services/bulk_io.py`, `services/client_io.py`,
  `i18n.py`, `tests/test_birth_nakshatra.py`, `tests/test_nakshatra.py`. **Migration:** none.

## 2027-01-01: Client import, step 3B: Sold and Dead animals in the app (branch `client-import`, not committed)
- **What:** cattle form: Other name, Birth time (plain text), "Date sold or died" and "Note on sale or death" (emptied
  when Active; date not after today, not before birth; `checks.cattle_problems`, so also the simple import). Profile
  shows them and has "Change status" (`/cattle/<id>/status`, staff and admin, refused if the status changed meanwhile).
  "Change status of many animals" (`/cattle/status`, from the register): ticks, one status/date/note, a check page
  first (warning "Last milk: ..." etc. for records after the date, saving still allowed), all or nothing, refused
  when one status changed meanwhile; an empty date or note keeps the animal's own, only Active empties them.
  Filter "Marked sold in the client's file". Register export and simple import: the four new columns.
- **Delete:** refused (row locked, checked in the same transaction) for an animal with any record, calf, task, heat or
  calving (as mother or calf); the profile hides Delete then. Message: change the status instead.
- **Import fixes:** the import writes each sold mark as its own notes line `Sold mark in the client's file: ...`
  (`client_io.SOLD_NOTE`), and the filter looks for exactly that (real file: 47 = the 47 the preview lists, also the
  "Sale to" one). Nakshatra: a spelling table (Hast, Mul, Shattaraka, Mrugshirsh, ...) and an unclear list (month and
  half names: Chaitra, Bhadrapada, Ashvat, ...): unclear ones are listed as problems, kept in the notes, and no
  nakshatra is worked out from the date for them; fuzzy only at 0.85. Before: Shattaraka and Mrugshirsh not read,
  Chaitra -> Chitra and Bhadrapada -> Purva Bhadrapada guessed. "Which animal is this?": "Set all empty to Female /
  Male" (fills only empty New ones, re-shows the page, saves nothing); the preview shows each new animal's sex.
- **Checked:** new pages at 390 px (rendered on cattle_test, measured in Chrome), English and Marathi.
  Full suite: 825 passed.
- **Files:** `app.py` (`cattle_delete`, `_animal_in_use`, `cattle_status`, `cattle_status_many`, `_set_status`,
  `client_animals`), `services/checks.py`, `services/client_io.py`, `services/bulk_io.py`, `templates/cattle_*.html`,
  `templates/client_animals.html`, `templates/client_preview.html`, `i18n.py`, `tests/test_cattle_status.py`.
  **Migration:** none.

## 2027-01-01: Client import, step 3A: the Cow Details file (branch `client-import`, not committed)
- **What:** the same upload, "Which animal is this?", preview and confirm as the milk file (`read_file` tells the two
  apart by shape); export of the Cow Details layout (one sheet per animal). A name with no close match starts at
  "New animal"; a new animal's sex is asked when the file doesn't say it (Male/Female calf in the title, or something
  written under PREGNANCY, DELIVERY DETAILS or CALF: Female).
- **Rules:** only empty fields filled; differences listed; notes get only the file's lines not yet there; a medicine
  day already partly in the app adds only its missing lines. No animal becomes Sold (sold words only in the notes and
  the preview); a status in the app is never changed; a new animal with a DEAD mark is Dead (with the date), unless the
  file has records after it. Mother: MOTHER row, then the title's "Calf of ..."; unknown: in the notes. Joined by the
  same number only; the same name without a number is asked, with a note. Title number wins over the NAME cell.
  Vaccination only from the medicine text, not with "For"/"Due to"/"treat"; HS and BQ as words. The client's nakshatra
  also as a note; birth_time as written.
- **Real file (checked, not in the repo):** 122 sheets, 6 empty, 115 animals (Cwk 65 joined), 49 with a number the milk
  file has, 66 new; 1,803 medicine lines in 1,156 health records; 90 vaccinations (two
  texts, 45 each: lumpy skin and FMD); 48 sold words in 47 animals; 6 dead (1 with a date); 4 death words only listed; 17 rows not read
  (7 end before start, 9 no date at the top of MEDICINE, 1 "20days"). Timed on cattle_test: preview 0.4 s, confirm
  0.6 s, the same file again adds nothing, the export imported again adds nothing. Client data removed afterwards.
- **Also:** step-2 tests used real names (replaced); `p > .badge` wraps (390 px). Full suite: 788 passed.
- **Files:** `services/client_io.py`, `app.py` (client_*, `_cows_plan`, `_confirm_cows`, `client_cows_export`),
  `templates/client_*.html`, `templates/import.html`, `i18n.py`, `static/style.css`, `tests/test_client_cows.py`.
  **Migration:** none.

## 2027-01-01: Client import, step 2: the farm's milk file (branch `client-import`, not committed)
- **What:** admin only, on the Import page above the list import: upload the farm's milk workbook, "Which animal is
  this?" (animal, New animal or Leave out; remembered in animal_names), preview (totals per animal, problems,
  differences, ticks for values over 3 times their neighbours), Confirm import once, and the same layout as a download
  for a chosen period (default this year; refused over 4 MB). The file waits in import_files (one day, only its admin).
- **Reader:** the sheet is found by its shape; a block without M/E/T is M, E, T; a name over E has its morning before
  it; a column after E without "T" that always equals M + E is that block's total. 0, blank and words: no record;
  `1..45`: a problem; over 50 L: refused; later days and rows without a date: not read. Real file checked (numbers
  as in the plan): 62 blocks, 43,071 records, 2021-09-15 to 2026-12-29, 1,930 days, 119,827.061 L, 2 over 50 L,
  6 unreadable, 13,670 zeros; 53 values over 3 times their neighbours.
- **Matching:** main and K series (`Cw 5`, `CwK 5`); an app tag that is only a number never matches; a live tag
  written like the farm's (`Cow 5`, `CW 05`) also matches; `Name 63` is a name, not number 63; a main number with only a
  K animal is suggested. Milk only for females (a male found by number is listed, not saved).
- **Also:** milk keeps 3 decimals in the list import (Column.places) and the form; the milk records list and the
  animal profile show the exact litres (`plain`); `fieldset { min-width: 0 }` (390 px); only `client_confirm` has the
  longer time limits. Timed on cattle_test with the real file: preview 1.4 s, confirm 2.6 s, again 1.5 s / 1.4 s,
  export of every day 0.6 s (0.4 MB). Client data removed from cattle_test afterwards. Full suite: 754 passed.
- **Files:** `services/client_io.py`, `app.py` (client_*), `templates/client_*.html`, `templates/import.html`,
  `services/bulk_io.py`, `i18n.py`, `static/style.css`, tests `test_client_io.py`, `test_client_import.py`.
  **Migration:** none.

## 2027-01-01: Client import, step 1: migration 0014 (branch `client-import` from `512f306`, not committed)
- **What:** cattle other_name, birth_time, left_on, left_note; health_records.date_to (CHECK date_to >= date);
  milk_records.litres NUMERIC(10,3); new tables heats, calvings, animal_names, import_files. No import code yet.
  Record edit form: new filter `plain` shows saved numbers without trailing zeros (2.25, 5, not 2.250, 5.000).
  Pages, dashboard, analytics and Excel export already looked the same (`num`, `number()`, numeric cells).
  512f306 on a 0014 database works; only its edit form would show 2.250. Full suite: 702 passed.
- **Why:** CLIENT_IMPORT_PLAN.md (stays on this PC). Downgrade drops the new rows and rounds litres to 2 decimals.
- **Files:** `migrations/versions/0014_client_import.py`, `schema.sql`, `tests/test_scripts.py` (up/down/up, checks,
  cascade, calvings nakshatra list = cattle's = `nakshatra.KEYS`), `app.py` (`plain`), `templates/record_form.html`,
  `tests/test_forms.py`. **Migration:** 0014, run on the local `cattle_test` only.

## 2027-01-01: Audit fixes 2 live
- **What:** commit `512f306` ("Fix audit problems, faster bills, rename to VrushaA2") on `audit-fixes-2`; `main`
  fast-forwarded from `f2a9418` and pushed to github.com/NiranjanPT/VrushaA2; Vercel served the new stylesheet and
  the safety headers about 30 s later. **Migration:** none (main stays at 0013). **Going back:** roll back in Vercel.

## 2027-01-01: Name VrushaA2, Analytics test on the 1st (branch `audit-fixes-2`, not committed)
- **What:** GitHub remote is now `NiranjanPT/VrushaA2` (`git ls-remote` answers, HEAD `f2a9418`); line 1 of app.py and
  schema.sql say VrushaA2 instead of "cattle management". No old site address was in the project. Not changed: the
  SRS Word file (its cover title and a reference to the old repository). `test_totals_match_the_bills_tab` compares
  this month (can be empty on the 1st) and last month (always real amounts); first checked that the Bills tab and
  Analytics pages show the same totals today. **Migration:** none. **Tests:** 696 passed.

## 2027-01-01: Audit fixes 2 (branch `audit-fixes-2` from `f2a9418`, not committed)
- **What:** the problems of BACKEND_AUDIT.md and UI_AUDIT_2.md, all but the login limit (FIX_PLAN.md has each one,
  the bill timings and "before handover to a farm owner"). Milk card wraps in its card; stock edit refused if sales
  happened meanwhile; one import saved once (nonce in `settings`); bills in one pass (Bills tab 3.7 s → 0.04 s on
  70,800 deliveries, same amounts); no-store pages while logged in; empty quantity refused; Remove and Withdraw ask
  first; dashboard 44 px on phones; Marathi month names; answer row aligned; milk price below ₹1,000 and a question
  for a past date; register race; logout/password change ends every login (count in `settings`); safety headers;
  Milk > Today waiting days in one go; Analytics year 1; animal type checked; 500 page without the database.
- **Why:** the audits of 29 Dec 2026. **Main files:** app.py, services/analytics.py, static/style.css, static/app.js,
  i18n.py, templates (shop, cart, milk_my, calendar, product_form, import_preview, milk_farm_settings, milk_kind_form),
  tests/test_audit_fixes.py (new). **Migration:** none.
- **Tests:** 694 passed, 1 failed: `test_analytics.py::test_totals_match_the_bills_tab` fails on the 1st day of a month
  (no past delivery in the month yet), also with the old code.

## 2026-12-29: Milk orders live
- **What:** migration 0013 on main (after the backup `backup-before-0013`; every row count unchanged), then `main`
  fast-forwarded to `milk-orders` (steps 1 to 5 of MILK_PLAN.md) and pushed. **Migration:** 0013 on main.
- **Going back:** roll back in Vercel; keep 0013 (MILK_PLAN.md "Answer to addition 8").

## 2026-12-29: Milk orders, step 5: subscription approval, analytics (branch `milk-orders`)
- **What:** a customer's new subscription waits for the admin (saved as stopped before it starts: never delivered or
  billed); the admin's own is approved at once. More milk on a plan is a request (`milk_plan_requests`, `plan_before`);
  less, pause and stop are at once and withdraw it; a plan changed since can only be rejected. Answers on Milk > Today
  ("Needs your answer"), one answer only. Analytics counts delivered one-time milk under its milk. Customer orders
  shows how many wait under a filter. Un-cancelling checks stock. Subscribe in the shop and on the website; login and
  sign-up keep the chosen milk and litres. Full suite: 656 passed.
- **Why:** MILK_PLAN.md, the last step.
- **Files:** `app.py`, `services/milk.py` (`is_more`, `plan_text`), `services/analytics.py`, templates for Milk >
  Today, My milk, the subscription card and form, orders, shop, website products, login, register; `static/app.js`,
  `i18n.py`, `README.md`; tests `test_milk_approval.py`, `test_milk_finish.py` (new), `test_milk.py`,
  `test_forms.py`, `test_milk_order_once.py`. **Migration:** none new (0013).

## 2026-12-29: Milk orders, step 2c: the admin's answer to orders (branch `milk-orders`, not committed)
- **What:** Customer orders lists waiting orders first with a count and what each needs. The admin approves (day,
  Morning/Evening, collection time and message for farm pickup; prices unchanged) or rejects with a reason (Cancelled
  + rejected mark, stock back once). One answer only (row lock, "already answered" message). The customer sees Waiting
  for approval, Approved, Rejected with the reason, Delivered, and the pickup time. Approved one-time milk is on
  Milk > Today ("One time" / "Farm pickup"), in the totals, Excel and dashboard tile, never on a monthly bill. A
  subscriber's extra milk on a non-delivery day is now "Extra day". Full suite: 623 passed.
- **Why:** MILK_PLAN.md B "Approval" (orders) and "After approval".
- **Files:** `app.py` (`order_status`, `_approval`, `order_word`, `manage_orders`, `_one_time_orders`, `_delivery_sheet`,
  `milk_dashboard`, `dashboard`, `farm_milk_order_done`), `services/milk.py`, `templates/_order_answer.html` (new),
  `orders`, `order_detail`, `milk_farm_today`, `i18n.py`, `tests/test_order_answer.py` (new); messages in
  `test_app`, `test_customers`, `test_milk_order_once`. **Migration:** none (uses 0013's columns).

## 2026-12-29: Milk orders, step 2b: order milk once, staff limits (branch `milk-orders`, not committed)
- **What:** the shop sells milk by the half litre with "Order once", never with stock. The cart has one milk day and
  Morning/Evening for all its milk, priced on that day; hidden or unpriced milk is named and refused; old carts open.
  Place order checks every price shown and refuses a double click (advisory lock per customer); with home delivery off
  the customer ticks collecting from the farm. Orders wait as Pending. Only the admin adds products, changes prices and
  confirms or cancels orders; staff mark confirmed orders delivered. Full suite: 600 passed.
- **Why:** MILK_PLAN.md, additions 1 to 3 and 7, and the staff limits of B.
- **Files:** `app.py` (`_milk_cart`, `_milk_days`, `_cart_lines`, `_milk_add`, `_cart_update`, `_place_order`,
  `ORDER_LOCK`, `order_status`, `product_form`), `templates/cart.html`, `shop`, `site_products`, `orders`,
  `order_detail`, `products`, `product_form`, `static/app.js`, `static/style.css`, `i18n.py`,
  `tests/test_milk_order_once.py` (new); rule changes in `test_app`, `test_validation`, `test_customers`, `test_ui`,
  `test_milk_orders`. **Migration:** none (uses 0013's columns).

## 2026-12-29: Milk orders, step 2a: milk form and one milk price (branch `milk-orders`, not committed)
- **What:** Milk > Settings has its own milk form (name, price per litre, short description, available; no stock, no
  photo), admin only, saving stays in Milk. Milk has one price everywhere (shop, website, cart, Products & stock,
  subscriptions, bills) from `milk_prices`; a new price applies from today, old days keep theirs. Products & stock shows
  "Not needed" for milk stock, and its Edit opens the milk form and comes back. Milk left the general product form.
  Full suite: 580 passed.
- **Why:** MILK_PLAN.md B part 3, "Milk form" and "Products & stock" (milk only).
- **Files:** `app.py` (`farm_milk_kind`, `milk_price_today`, `with_milk_price`, `_save_milk_price`, `_copy_milk_price`,
  `OTHER_CATEGORIES`), `templates/milk_kind_form.html` (new), `milk_farm_settings`, `products`, `product_form`, `shop`,
  `site_products`, `milk_subscription_form`, `i18n.py`, `tests/test_milk_orders.py` (new), `test_app.py`,
  `test_forms.py` (page lists only). **Migration:** none.

## 2026-12-29: Milk orders, step 1: migration 0013 (branch `milk-orders`, not committed)
- **What:** database columns for approving subscriptions and orders, requests for more milk, rejected orders and farm
  pickup with a collection time. No app code yet. Full suite: 556 passed.
- **Why:** MILK_PLAN.md. Waiting and Rejected subscriptions are saved as Stopped, so the old version never bills them.
- **Files:** `migrations/versions/0013_milk_orders_approval.py`, `schema.sql`, `tests/test_scripts.py`.
  **Migration:** 0013, run on the local `cattle_test` only.

## 2026-12-28: UI fixes part 2 (`8c075b8`, live)
- **What:** all forms use one shared field piece; after an error the typed values stay (not passwords or files); lists
  are cards on phones and tablets; Tab stays inside the open menu and Esc closes it; "Back to top" is a normal link; one
  shared filter bar; "Approved/Rejected" in place of "Accepted/Declined" on screen (saved values unchanged); Enter in
  the cart updates quantities, before it removed the first product.
- **Why:** the remaining Medium and Low problems of UI_CONSISTENCY.md, plus N1 to N3.
- **Files:** `templates/_fields.html`, `_filters.html`, `_to_top.html`, most templates, `static/app.js`,
  `static/style.css`, `app.py`, `tests/test_forms.py` (new). **Migration:** none.

## 2026-12-28: UI fixes part 1 (`2675ef2`)
- **What:** form widths and columns, Save bar sticks only on the animal form, table layout, user form errors beside the
  field with typed values kept.
- **Why:** all 10 High problems (19 of 45 fixed) in UI_CONSISTENCY.md.
- **Files:** `static/style.css`, `templates/_fields.html`, form templates, `tests/test_ui.py`,
  `tests/test_validation.py`. **Migration:** none.

## 2026-12-28: Marathi words page removed (`0980816`)
- **What:** the admin page for correcting Marathi words, added in part 4, is gone. **Why:** not sure.
- **Files:** `app.py`, `i18n.py`, `templates/translations.html` (deleted), `templates/base.html`. **Migration:** none.

## 2026-12-28: Audit fixes part 4 (`7104409`)
- **What:** Marathi names written by sound, not by meaning; milk cutoff time set in Milk > Settings; Genetics columns in
  Excel; dates and plurals written properly; buffalo no longer shown as cow; a payment form saves only once; time limits
  on database waits (8 s a statement, 15 s a page, longer for exports, import and Analytics).
- **Why:** UI_AUDIT.md findings; Neon connections that hang.
- **Files:** `app.py`, `i18n.py`, `services/milk.py`, `services/bulk_io.py`, `services/nakshatra.py`, `static/app.js`.
- **Migration:** 0012 `payment_request_id` (`milk_payments.request_id`, unique).
- **Go-live:** 0011 and 0012 were run on main the same day, after a Neon backup branch made by the user.
  Main is at 0012, checked on 29 Dec 2026.

## 2026-12-28: Audit fixes part 3 and local test database (`3a14c3a`)
- **What:** questions before Remove payment, Remove price and Stop milk; an inline payment was sent twice, now once;
  profile saves all or nothing; Tasks open on the first tab with work; record edit returns to the filtered list; safe
  return addresses; clearer login messages. Tests run on local PostgreSQL; `--neon` for the Neon test branch.
- **Why:** UI_AUDIT.md findings; Neon dropped connections during tests and a run took 30 to 40 minutes.
- **Files:** `app.py`, `static/app.js`, `services/tasks.py`, `tests/conftest.py`, `tests/test_flows.py` (new).
  **Migration:** none.

## 2026-12-28: Audit fixes part 1 and 2 (`b62adbf`)
- **What:** checks before saving with messages beside the fields; one milk record per animal, day and session; no
  sideways scrolling at 390 px; connection given back during translation calls; "busy" page in place of a bare error;
  fewer queries on My milk and the dashboard.
- **Why:** wrong data could be saved, and the pool ran out (UI_AUDIT.md).
- **Files:** `services/checks.py` (new), `app.py`, `services/bulk_io.py`, `tests/test_validation.py`,
  `tests/test_checks.py`, `tests/test_pool.py` (new).
- **Migration:** 0011 `milk_unique_translation_fixes` (unique index on `milk_records`; `manual`, `updated_by`,
  `updated_at` on `text_translations`).

## 2026-12-22: Analytics (`7f5898d`)
- **What:** admin page for sales and cattle with periods, charts and an attention list; Heifers and Calves filters.
  **Why:** the user wanted it as a separate, admin-only module, not inside the dashboard.
- **Files:** `services/analytics.py`, `static/analytics.js`, `templates/analytics.html`, `app.py` (`admin_analytics`),
  `services/breeding.py`. **Migration:** none.

## 2026-12-21: Demo data only on the test branch (`a3f65b4`)
- **What:** `seed_demo.py` refuses to run unless the database is the test branch. **Why:** demo data must never reach
  the main database or the live site. The main database was emptied of demo data the same day.
- **Files:** `seed_demo.py`, `README.md`, `tests/test_scripts.py`. **Migration:** none.

## 2026-12-21: Test reset fix (`e0aab4a`)
- **What:** the tests drop the schema only if it exists. **Why:** a lost connection left the test branch without a
  schema, and every later run stopped. **Files:** `tests/conftest.py`. **Migration:** none.

## 2026-12-21: Milk subscriptions (`0d10d8a`)
- **What:** customers subscribe, change, pause or stop milk in a month calendar and report milk not received; the owner
  has one Milk page with Today, Customers, Bills and Settings; one monthly bill; prices by date.
- **Why:** regular customers need a standing order and one bill a month.
- **Files:** `services/milk.py`, `app.py`, `templates/milk_*.html`, `templates/_milk*.html`, `static/app.js`,
  `tests/test_milk.py`, `tests/test_milk_rules.py`.
- **Migration:** 0010 `milk_subscriptions` (8 new tables, `orders.bill_with_milk`).

## 2026-12-18: Nakshatra cattle (`a3a1863`)
- **What:** each animal has its birth nakshatra (the moon at 6:00 AM India time on the birth date); the 27-part wheel on
  the website and the dashboard. **Why:** it is the speciality of the company.
- **Files:** `services/nakshatra.py`, `templates/_nakshatra_wheel.html`, `panchang.py`, `app.py`, `services/bulk_io.py`.
- **Migration:** 0009 `cattle_nakshatra` (filled in from birth dates).

## 2026-12-18: Breeding reminders, genetics, task review, dashboard (`91c3edc`)
- **What:** heat, pregnancy check and dry-off reminders; Genetics box; herd quick filters; tasks go assign, submit,
  approve or rework, with history; new dashboard; "Mark as given" for vaccines. **Why:** not sure.
- **Files:** `services/breeding.py`, `services/tasks.py`, `app.py`, `templates/task_detail.html`,
  `templates/_breeding_reminders.html`.
- **Migration:** 0007 `breeding_reminders_genetics`, 0008 `task_review` (new task statuses, `task_events`).

## 2026-11-08: Expected delivery date and home delivery switch (`c726dbc`)
- **What:** confirming an order needs a date or "Delivery unavailable"; the owner switches home delivery on or off (off
  at the start). **Why:** customers see when to expect an order, and pages do not promise delivery while it is off.
- **Files:** `app.py` (`order_status`, `set_home_delivery`), `templates/orders.html`.
- **Migration:** 0005 `order_expected_delivery`, 0006 `home_delivery`.

## 2026-11-08: Customer orders in the menu (`a60af7d`)
- **What:** its own menu item with a green count of new orders. **Why:** not sure.
- **Files:** `app.py`, `templates/base.html`. **Migration:** none.

## 2026-11-07: Import and export, website pages, Agni times, city and pincode (`d1d952f`)
- **What:** CSV/Excel import with a check page, Excel export; one-screen home page and separate website pages; Back
  button, breadcrumbs, phone menu, 25 rows a page; exact Agnivas times; customers' city and pincode with filters.
- **Why:** faster entry of many animals; the rest not sure.
- **Files:** `services/bulk_io.py` (new), `app.py`, `panchang.py`, `templates/base.html`, `templates/site_*.html`.
- **Migration:** 0004 `user_city_pincode`.

## 2026-10-23: Finished SQLite move removed (`d31a963`)
- **What:** the script that copied the old data is deleted; one `requirements.txt`. **Why:** the move was done.
- **Files:** `requirements.txt`, `README.md`, tests. **Migration:** none.

## 2026-10-23: Website, English and Marathi, users (`69f875a`)
- **What:** company website with logo and brown/white look; language switch; typed text translated once by MyMemory and
  kept; admin removes users and resets staff passwords; Reports module removed. **Why:** not sure.
- **Files:** `i18n.py` (new), `app.py`, `templates/base.html`, `templates/home.html`, `static/style.css`.
- **Migration:** 0003 `text_translations`.

## 2026-10-21: Log out after an hour without activity (`e1c5dee`)
- **Why:** browsers that restore tabs kept people logged in. **Files:** `app.py`. **Migration:** none.

## 2026-10-21: Calendar from PyEphem, scheduled tasks (`28862c6`)
- **What:** exact sun and moon positions, Agnivas and Agni Nakshatra; new tasks module; warning for a havan on a day
  when Agni is not on earth. **Why:** not sure.
- **Files:** `panchang.py`, `app.py`, `tests/test_panchang.py`. **Migration:** 0002 `tasks`.

## 2026-10-20: Vercel preparation added and undone (`091b815`, undone in `667fc09`)
- **What:** photos in Vercel Blob, `public/static`, `vercel.json`, India date everywhere, start-up without a database.
  All of it was reverted. **Why undone:** the user deploys the plain code, set up in the Vercel dashboard.
- The site has been live since that day. **Migration:** none.

## 2026-10-20: Clean-up (`79c4270`), merge of GitHub's first commit (`1b343ba`)
- **What:** logs and backups ignored by git; old SQLite file moved to `backups/`. Its location is
  now unknown; the app does not need it.

## 2026-10-20: Move from SQLite to PostgreSQL on Neon (`618c213`)
- **What:** psycopg 3 with a pool, Alembic, `.env`; cart and cattle register fixes; first tests.
- **Why:** the app will be given to customers, so it must handle many users.
- **Files:** `app.py`, `migrations/`, `tests/test_app.py`, `seed_demo.py`. **Migration:** 0001 `initial_schema`.

## 2026-10-20: First version (`0b293a5`, `340e752`)
- Flask and SQLite app before the move.

# Decisions and reasons

## Working rules
- The user alone decides about commit, push, migrations on main and go-live. A push to `main` is live at once.
- **Order at go-live:** Neon backup branch, migration on main (direct endpoint, not the `-pooler` one), then push the
  code straight after. Reason: the push deploys at once, and the new code needs the new tables.
- Tests run on local PostgreSQL (about 2 minutes); Neon only for a last check. Reason: Neon dropped connections.
- Tests read the India date when they use it, not once at load. Reason: a run over midnight failed 6 date tests.
- `UI_PART2_PLAN.md` was kept out of git until 29 Dec 2026; it is in the branch `milk-orders` since then.
- The user decided not to change the secrets after `.env` was shared in November 2026. Do not keep asking.
- The main database holds real data only. Never seed it.

## Database
- Every database wait has a limit (8 s a statement, 15 s a page). Reason: a silent Neon connection blocked a page for 90 s.
- The pool waits 5 s, then the "busy" page. The user kept 5 s.
- Reads are repeated once, saves never. A save that lost the database says "We could not confirm that this was saved",
  never "nothing was saved".
- Milk duplicates are stopped by the app and by a unique index.

## Marathi
- Names, cities and addresses by sound; notes, products and descriptions by meaning.
- Translation is for display only. The database, forms, exports and search keep the text as typed.
- Phone numbers, emails, tags and other identifiers are never sent to a translation service.

## Milk
- Each planned delivery is billed unless staff mark an exception; an unanswered request counts as declined.
- Each day is billed at the price valid on that day.
- Payments are saved once, through a one-time id in the form.
- Staff see the delivery list, never prices or bills.
- For the next job (MILK_PLAN.md): one order has one milk date and one Morning/Evening; milk needs no stock; both ways
  to order wait for the admin's approval; new code always sets the approval itself; the final 0013 file is shown to the
  user before it runs on any database.

## Forms and pages
- The Save bar sticks only on the animal form; elsewhere it is at the end.
- One column on phones, two on medium screens, three only from 1500 px; short forms keep two. Hints below the boxes.
- "Back to top" never floats. Lists are cards on phones and tablets.
- A photo of a wrong type does not stop the save: the animal is saved, the photo is not, and the message says so.
- Remembered form values: never passwords, hidden fields or the payment id; only in the same browser tab.
- Full standard: "Proposed standard" in UI_CONSISTENCY.md.

# Known problems

- **Photo uploads on the live site:** photos are saved to `static/uploads/`, and Vercel's disk is read-only. Expected to
  fail there; not tested again since October.
- **Neon can drop or open connections slowly.** The app shows the busy page and recovers. Look for the "busy" line in
  the log; it names the first error.
- With 30 requests at once and a slow translation service, 1 or 2 pages get the busy page. Accepted.
- Long exports and imports may hit Vercel's own time limit before the app's 120 s. Not tested.
- Two people saving the same new username or tag number in the same second: one can get the error page. Nothing wrong is
  saved.
- Import check scrolls sideways on phones (up to 23 columns). Left on purpose.
- A chosen file is lost after a form error (browser rule). Changing the language after an error empties the form.
- Adding milk opens Products & stock and asks for stock. This is the next job (MILK_PLAN.md).
- Home delivery switched off blocks nothing; it is only a notice. Question open in MILK_PLAN.md (addition 7).
- Not checked: real phones, browsers other than Chrome, printing on paper.
- README.md does not describe Analytics, `services/checks.py` or `services/tasks.py`.

# Later ideas
From README.md, none planned:
- SMS or WhatsApp reminders for tasks and vaccines
- online payment (UPI) in the shop
- a Hindi interface
- daily milk entry for the whole herd on one screen

# Where to find more
| Need | Look in |
|---|---|
| What each module does | README.md, "Modules" |
| Next job, with the user's words | MILK_PLAN.md (not in git) |
| Audit of every button, fixes, measured times | UI_AUDIT.md |
| 45 UI problems, form and table standard | UI_CONSISTENCY.md |
| Guarded test app, UITEST rows, measuring tools | UI_PART2_PLAN.md (not in git), parts C and D |
| Before/after pictures | `C:\Users\niran\cattle-app-ui-pictures` |
| Measuring scripts | `C:\Users\niran\cattle-app-ui-tools` |
