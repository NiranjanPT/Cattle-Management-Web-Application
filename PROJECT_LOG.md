# Project log

Details, read only when needed. Search this file; do not read it completely.
Sections: Changes (newest first), Decisions, Known problems, Later ideas, Where to find more.
Dates are commit dates. New entries go at the top of "Changes": date, what, why, main files, migration, commit.

# Changes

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
