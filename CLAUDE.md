# VrushaA2 Dairy Tech: cattle and dairy app

For details, search PROJECT_LOG.md. Do not read it completely.

## What it is
Company website, farm management and dairy shop for one farm in Sangli, in English and Marathi.

| Role | Can do |
|---|---|
| visitor | website, product list, nakshatra wheel, register, log in |
| customer | shop, cart, own orders, own milk subscriptions and bill (My milk) |
| staff | cattle, records, Excel exports (no import), products, orders, own tasks, Milk > Today (no prices or bills) |
| admin | everything: users, tasks, removing animals, Milk Customers/Bills/Settings, Analytics, the one import (/import) |

## Tech
Flask, server-made Jinja pages, plain JavaScript, one CSS file. psycopg 3 with a pool (no ORM). PostgreSQL on Neon.
Alembic migrations with plain SQL. Vercel deploys every push to `main` to the live site at once.

## Run and test (Git Bash, project folder)
- **`python app.py` and `alembic upgrade head` use `DATABASE_URL` from `.env`, which is the MAIN database.**
  Do not run them for testing.
- To look at pages use the guarded test app on port 5055 (Neon test branch, demo users):
  `cd /c/Users/niran/cattle-app-ui-tools`, then
  `/c/Users/niran/OneDrive/Desktop/cattle-app/.venv/Scripts/python.exe -B run_test_app.py > server.log 2>&1` in the background.
  Stop only that process (its id is in `server.pid`). More: grep "port 5055" in UI_PART2_PLAN.md.
- Related tests: `.venv/Scripts/python.exe -m pytest -q tests/test_milk.py`
- Full suite: `.venv/Scripts/python.exe -m pytest -q` (local database `cattle_test`, about 2 minutes)
- `pytest --neon` runs on the Neon test branch and WIPES it, also the UITEST rows. Ask first.
- Every test run wipes its database and applies all files in `migrations/versions/`. Only one run at a time.
- Do not edit `app.py` or templates while tests run.

## Code map (grep the names; lines move)
| File | Holds |
|---|---|
| `app.py` | all routes and most logic |
| `services/milk.py` | milk rules: delivery days, cutoff, prices by date, bill totals |
| `services/checks.py` | checks before saving: `cattle_problems`, `record_problems`, `product_problems` |
| `services/breeding.py` | reminder days, `reminders_for`, `status_of` |
| `services/tasks.py` | `can_submit`, `can_review`, `can_edit`, `first_tab_with_work` |
| `services/nakshatra.py` | the 27 nakshatras, `from_birth_date`, `person` (Know your nakshatra), `ring`, `wheel` |
| `services/places.py` | built-in Indian towns (`places_in.csv`, GeoNames): `find`, `label` |
| `services/bulk_io.py` | CSV/Excel import and export: `make_specs`, `validate`, `save`, `workbook` |
| `services/client_io.py` | the farm's own Excel files: `read_file`, `read_milk`, `read_cows`, `Herd.match`, `plan_milk`, `plan_cows`, `milk_workbook`, `cows_workbook` |
| `services/analytics.py` | Analytics numbers: `sales`, `production`, `herd`, `report` |
| `services/animal_export.py` | Export with filters: `parse`, `query`, `services_query`, `COLUMNS` |
| `panchang.py` | Hindu calendar: `day_info`, `lunar_months`, `agnivas` |
| `i18n.py` | `MR` = English to Marathi; `translate`, `plural`, `transliterate` |
| `static/app.js`, `static/analytics.js`, `static/style.css` | page scripts and styling |
| `templates/_*.html` | shared pieces |
| `schema.sql` | readable copy of the schema; must match the migrations |
| `tests/conftest.py` | test database guard, `login`, `farm_today`, `beside` |

| Module | Search in `app.py` for |
|---|---|
| Database | `q`, `q_many`, `ex`, `get_db`, `db_limits`, `db_busy` |
| Login, language | `login_required`, `csrf_protect`, `tr`, `data_text` (filter `dv`), `data_name` (filter `dn`) |
| Website | `site_nakshatra` (Know your nakshatra, `_birth_check`), `site_about`, `site_products`, `website` |
| Users | `register`, `profile`, `users`, `user_form`, `user_delete` |
| Cattle | `cattle_list`, `_cattle_query`, `cattle_form`, `_cattle_check`, `cattle_profile` |
| Records | `RECORDS`, `records`, `record_form`, `_save_records` |
| Breeding | `breeding_reminders`, `breeding_heat`, `breeding_pregnancy`, `breeding_dry` |
| Import, export | `import_page`, `import_confirm`, `cattle_export`, `records_export` |
| Farm's own files (admin) | `client_upload`, `_client_state`, `client_step`, `client_animals`, `client_confirm`, `_cows_plan`, `client_milk_export`, `client_cows_export` |
| Tasks | `tasks`, `task_form`, `submit_task`, `approve_task`, `task_rework` |
| Shop, orders | `shop`, `cart`, `_cart_lines`, `manage_orders`, `order_status`, `products`, `product_form` |
| Milk, customer | `milk_my`, `create_subscription`, `milk_change`, `_set_day`, `milk_pause`, `milk_stop`, `customer_bill` |
| Milk, farm | `farm_milk`, `_mark_one`, `farm_milk_customers`, `farm_milk_bills`, `farm_milk_settings`, `milk_payment_add` |
| Milk, shared | `_subs`, `milk_plan`, `settle_deliveries`, `_bill_summary`, `_delivery_sheet` |
| Calendar, dashboard | `calendar`, `nakshatras`, `dashboard`, `admin_analytics` |

## My rules
1. No commit and no push without my yes. A push to `main` goes live.
2. Never touch the main database. Never open, print or change `.env`. Test on `cattle_test` or the Neon test branch only.
3. Never print or write down passwords or connection strings.
4. Ask before any new migration. Show it to me before it runs on any database.
5. Every text in English and Marathi: `_('...')` or `tr("...")`, plus the Marathi in `MR` in `i18n.py`.
6. Forms use `templates/_fields.html` (`fx.field`), filters `_filters.html` (`fl.bar`), lists `table.cards`.
   Fix shared CSS and templates first, not single pages.
7. Every page must work at 390 px without sideways scrolling, and without JavaScript.
8. No full test run between 23:00 and 00:30 India time.
9. Every change in behaviour gets a test. Never weaken a check on saved data.
10. Stop only programs you started, by their process id. Never close all Chrome or Python.

## Save tokens
- Read this file first, then grep, then read only the lines you need.
- Never open `app.py`, `i18n.py`, `static/style.css` or the big reports (UI_AUDIT.md, UI_CONSISTENCY.md) completely.
- Run related tests while building, and the full suite once at the end.
- Short replies.

## After every finished job
Add a short entry at the top of "Changes" in PROJECT_LOG.md and update "Current state" below.
Keep this file under 120 lines.

## Current state (1 Jan 2027)
- Live: `main` = `512f306` (audit fixes 2, faster bills, name VrushaA2), pushed 1 Jan 2027; deploy checked on vrushaa2.vercel.app.
- Database version: main is at 0013 (29 Dec 2026; backup branch `backup-before-0013`). Test branch: 0014 (1 Jan 2027,
  `cattle-app-ui-tools/migrate_test.py`).
- Audit fixes 2 (BACKEND_AUDIT.md, UI_AUDIT_2.md; FIX_PLAN.md stays on this PC) are live. No migration.
- Next job: client import (CLIENT_IMPORT_PLAN.md, stays on this PC). On branch `client-import`, not committed:
  step 1 (migration 0014, run on `cattle_test` only), step 2 (milk file), 3A (Cow Details file), 3B (Sold/Dead in the app),
  3C (birth nakshatra from the birth time; sunrise without one), 4A (heat, semen and calving file import),
  4B (heats and calvings on the app's screens), 4C (births in Cow Details, heat file export, Rathi/Hariana).
  Then the one simple import (/import: format, file, summary, result with Left out; list import kept at /import/lists).
  4D (a file imported again: results of app services, days in a row, "Different from the app" ticks on the summary,
  "In the app, not in this file" on the result), 4E (exports with rows and formulas to fill, a milk file per year,
  4.4 MB limit, guide), and Export with filters (/cattle/export, CUSTOM_EXPORT_PLAN.md).
  Home page: a turning nakshatra ring round the logo (links, names always upright), and /nakshatra/<key> as a simple page.
  "Know your nakshatra" at /nakshatra (birth details never saved; places from GeoNames).
  No "How to order" page and no home-delivery switch: milk always delivered, products alone collected at the farm.
  Next: step 5 (go live, only after my yes).
- Client files only in `C:\Users\niran\cattle-client-data\`; never their names or rows in the repo, tests or logs.
- Project name VrushaA2; GitHub remote `NiranjanPT/VrushaA2`, site vrushaa2.vercel.app.
- Last full suite: 1002 passed (1 Jan 2027), before the delivery/collection change: run it again next (only related tests ran).
- Before handover to a farm owner: login attempt limit, and a Secure-cookie setting for their own HTTPS server (FIX_PLAN.md).
