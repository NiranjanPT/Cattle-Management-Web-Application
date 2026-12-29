# VrushaA2 Dairy Tech (वृषाA2 डेरीटेक प्रा. लि.)

*संस्कारातून समृद्धीकडे: from sanskar to prosperity.*

The company website and a web application for running the farm: herd records, health
and breeding, scheduled tasks, a dairy shop for customers, a Hindu calendar with nakshatras and a dashboard,
in English and Marathi.

## Run it on your computer

You need Python 3.10 or newer and a free [Neon](https://neon.tech) account (hosted PostgreSQL).

### 1. Create the database on Neon
1. Sign up at neon.tech and create a project (pick the region nearest you; for India, Singapore).
2. On the project dashboard click **Connect** and copy the connection string. It looks like
   `postgresql://USER:PASSWORD@ep-...-pooler.REGION.aws.neon.tech/neondb?sslmode=require`.
3. For running the tests, create a second **branch** (Branches > New branch) and copy its
   connection string too. The tests wipe that branch, so never give them your main one.

### 2. Install and configure
```bash
cd cattle-app
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
Copy `.env.example` to `.env` and fill in `DATABASE_URL`, `DATABASE_URL_TEST_LOCAL` (for the
tests, see Tests below), `DATABASE_URL_TEST` (optional: the Neon test branch) and `SECRET_KEY` (make one with
`python -c "import secrets; print(secrets.token_hex(32))"`). `.env` holds your database
password: it is listed in `.gitignore`, so never commit or share it.

### 3. Create the tables
```bash
alembic upgrade head
```
This also sets the database's time zone to Asia/Kolkata (order times and monthly totals
are counted in farm time).

### 4. Optional: demo data (test branch only)
`seed_demo.py` fills an empty database with sample animals, records, products, orders and
the demo logins `staff` / `staff123` and `customer` / `customer123`. It runs **only on the
test branch**: it refuses (and adds nothing) unless `DATABASE_URL` is the same database as
`DATABASE_URL_TEST`, so demo data can never reach the main database or the live site.
Nothing in the app runs it. To look around with demo data, point `DATABASE_URL` at the
test branch, run it before the first start of the app, and remember that `pytest` wipes
that branch:
```bash
python seed_demo.py
```

### 5. Run
```bash
python app.py
```

Open http://127.0.0.1:5000: the company website, with **Log in** at the top right.

On a database with no users, the app's first start creates `admin` / `admin123`, which can
do everything, including managing users. Change that password on the **My profile** page
straight away. The admin adds staff accounts on **Users**; customers create their own
accounts from the login page.

The data lives in your Neon database. Neon keeps a restore history (point-in-time
restore) and you can make a backup copy any time by creating a branch, or with
`pg_dump "$DATABASE_URL" > backup.sql`. Animal photos are still saved on this computer,
in `static/uploads/`; back that folder up too.

### Changing the database later
Schema changes go in a new Alembic migration: `alembic revision -m "what changed"`, write
the SQL in its `upgrade()` and `downgrade()`, then `alembic upgrade head`. Update
`schema.sql` (a readable copy of the full schema) to match.

### Tests
The tests **wipe their database** and build it again with the migrations for every test file. They run on
PostgreSQL on this PC:

1. Install PostgreSQL 18 and create an empty database `cattle_test`, owned by the user the tests log in as (the
   first migration sets the database's time zone, which needs the owner).
2. In `.env`: `DATABASE_URL_TEST_LOCAL=postgresql://USER:PASSWORD@127.0.0.1:5432/cattle_test`
3. Run:
```bash
pytest                # the local cattle_test database
pytest --neon         # the Neon test branch (DATABASE_URL_TEST) instead: one last run before going live
```
`pytest` uses only `DATABASE_URL_TEST_LOCAL`, and stops before touching anything unless its host is `127.0.0.1` or
`localhost` and the database is `cattle_test`. It never falls back to another database. `pytest --neon` uses only
`DATABASE_URL_TEST` and refuses a host that is the main database's (`DATABASE_URL`). Only one run at a time: a
second run on the same database stops at once. The tests log in as admin, staff and customer, open every page, add
animals and records, place and cancel orders, run the milk subscriptions and bills, and check the migrations,
`schema.sql` and the demo seed.

## Plan

### Stack
- **Python + Flask** for the server: small, widely taught, easy to read.
- **PostgreSQL on Neon** for the database: hosted, backed up, nothing to install. The app
  talks to it with psycopg 3 through a small connection pool; Alembic manages the schema.
- **Server-rendered HTML pages** (Jinja templates) with one CSS file: no JavaScript
  build step. Works on phones and prints cleanly. White theme in the logo's brown, with
  the Mukta font (Google Fonts) for English and Devanagari.

### Modules
| Module | What it does |
|---|---|
| Website | The home page fits one laptop screen: the logo and tagline, **Order fresh dairy** (the shop, or log in first) and **See our products**, a short **Nakshatra cattle** band (our speciality, linking to the wheel), and a strip with the herd size and number of products. Each menu item has its own page: **About us** (`/about`: our values and today's panchang), **Nakshatra cattle** (`/nakshatra`: the nakshatra wheel), **Products** (`/products`: the live list with prices), **How to order** (`/how-to-order`) and **Contact** (`/contact`; set `BRAND_ADDRESS`, `BRAND_PHONE`, `BRAND_EMAIL` in `.env` and on Vercel). Logged-in users reach it from **Website** in the menu. |
| Finding your way | Every page except the home page, the login page and the dashboard has **← Back** at the top left (to the page above it: an animal to the register, a record form to its list, an order to the orders) and breadcrumbs. The menu shows only what your role can use, marks the current page, and folds into a **☰ Menu** button on phones. Lists show 25 rows a page with search and filters at the top and the column headings kept in view; forms are two columns on wide screens with Save and Cancel always in view; long pages have **Back to top**. The dashboard has quick actions (Add cattle, Add record, Import CSV, Reports: the Excel downloads) and compact cards with **View all** links; an animal's page has tabs (Overview, Health, Vaccinations, Feeding, Breeding, Milk). Built for WCAG 2.1 AA: text 16px or larger, 4.5:1 contrast, 44px tap targets, visible keyboard focus, a **Skip to content** link, labels on every field and messages read out by screen readers. |
| English and Marathi | **English / मराठी** at the top right of every page switches the whole site, website and app, including messages, dates and calendar names; the choice is remembered in the browser. Data is stored as typed and translated for display: words from the app's own lists (types, breeds, vaccines, statuses...) from `i18n.py`; text people type (animal and people names, colours, notes, product names and descriptions, task titles) by the free MyMemory service through the `deep-translator` library. Each text is translated once, the first time a Marathi page shows it (that page takes a few seconds longer), and kept in the `text_translations` table. Machine translation can get a sentence wrong; names come out well. The text sent is names, notes and product details, never phone numbers, emails or addresses. Text typed in Marathi is shown as typed. If the service can't be reached, the text stays as typed and it tries again ten minutes later. |
| Admin and user management | Admin adds staff members (choosing their first password), changes roles, disables accounts and removes accounts (not their own; a customer with orders is kept for the order history and can be disabled instead). Customers create their own accounts, giving their address, city and pincode (6 digits); the **Users** list filters accounts by city (with how many live in each) and by pincode (a whole pincode, or its first digits for an area: 416 is all of Sangli district), and sorts them by name, city, pincode or date joined. **Customer orders** filters by the customer's city and pincode the same way, for planning deliveries. After an account is created its owner changes the password on My profile; an admin can reset a staff member's forgotten password (never a customer's or an admin's). Nobody can see a password. |
| Cattle records and profiles | Register of every animal: tag, name, type, breed, sex, birth date, colour, weight, source and purchase price, mother and father, status (active, sold, dead), photo, notes, and a **Genetics** box: breed purity (pure, or cross with its %), A2 status (A2A2, A1A2, A1A1, not tested) with test date and lab, INAPH / Pashu Aadhaar number (12 digits) and registration number. Quick filters above the register, each with its count: **All**, **Pregnant** (latest breeding record confirmed, not calved yet), **Milking** (milk recorded in the last 7 days and not marked completely dry), **Pregnant + Milking** and **Dry** (not milking). They count active females only, and only cows that have calved can be Milking or Dry. A badge on each row shows the same status. The filter (`?stage=`) is kept through search, paging and the Excel export; the 7 days is `MILKING_RECENT_DAYS` in `services/breeding.py`. Each animal has a profile page with its age, calves, 30-day milk yield and its latest records of every kind. Printable. |
| Nakshatra cattle | Our speciality: every animal, cow or bull, has its birth **nakshatra** (one of the 27, stored as a fixed English key such as `purva_phalguni`, shown in Marathi or English; the list is in `services/nakshatra.py`). On the cattle form, entering a birth date picks the nakshatra of the moon at **6:00 AM IST** that day ("calculated from birth date, change if needed"); a choice made by hand stays, and a blank one is worked out on Save. The animal's profile shows it, the register filters by it (`?nakshatra=rohini`, or `none` for animals without one; it works together with `?status=`, `?stage=` and the search), and the Excel template, import (English or Marathi names; blank = from the birth date) and export have a Nakshatra column. The **nakshatra wheel** (`templates/_nakshatra_wheel.html`) shows the 27 in order, Ashwini at the top, clockwise, with the logo in the centre and the number of active cows and bulls in each; it turns into 27 cards on a phone. On the dashboard each segment opens the register filtered to it; on the website (**Nakshatra cattle**, `/nakshatra`, also a band on the home page) it lists that nakshatra's active animals with photo, name, breed and sex only. Migration 0009 filled in the nakshatra of animals already in the register from their birth dates. The Hindu calendar's day nakshatra is read at sunrise instead, so on a day the nakshatra changes between 6:00 AM and sunrise the two can differ. |
| Health | Check-ups, illnesses, treatments, deworming, with vet and cost. |
| Vaccination | Vaccine given, dose, next due date. Overdue and upcoming doses show on the dashboard and calendar. |
| Feeding | Feed type, quantity and cost. |
| Breeding | AI or natural service, bull or semen ID, pregnancy status, expected calving (filled automatically: 283 days for cows, 310 for buffaloes), actual calving and calf tag. **Breeding reminders** follow each animal's latest service on the dashboard and its page: watch for heat every day from day 18 to 23 (day 21 the main day), with **Heat observed? Yes / No**. Yes marks the service failed and adds a **Re-inseminate** task, which waits in the admin's To assign tab; recording the new service starts again. No waits for the **pregnancy check** on day 28: **Pregnant** schedules **Start drying off** at 6 months and **Completely dry, stop milking** at 7 months and shows the expected calving on the animal's page; **Not pregnant** watches for her next heat, day 39 to 44, then every 21 days. All day and month counts are in `services/breeding.py`; "today" is India time. |
| Milk production | Morning and evening litres per animal. |
| Dairy shop | Product catalogue (milk, ghee, curd, paneer, manure...) with stock. Customers add to cart and place pay-on-delivery orders; stock is reduced, and returned if staff cancel the order. Staff manage products and order status; confirming an order needs an expected delivery date, which the customer sees on My orders and on the order page. It can instead be marked **Delivery unavailable**. The owner switches home delivery on or off at the top of **Customer orders** (admin only; off to start with), and customers see which it is on the website, the shop, the cart and their orders. New (Pending) orders show as a green count on **Customer orders** in the menu. |
| Milk subscriptions | Regular customers get Cow A2 or Buffalo milk (products in the **Milk** category) every day, every 2 or 3 days, or on chosen weekdays, morning or evening, and pay **one bill a month** for what was delivered. On **My milk** a customer sets up a subscription, changes the litres or how often from a chosen date (the days before keep the old terms), pauses it while away or stops it, and changes **tomorrow's milk** until **8:30 PM India time** (checked on the server): less or skip is accepted at once; more milk, or milk on a day without delivery, waits for the owner on **Milk requests**, which also shows how many litres accepting them all would need. A request still unanswered at delivery time counts as declined. Every planned delivery is **billed by default**, even if nobody marks it; staff only mark exceptions on **Mark deliveries** (not delivered, or a different quantity), from the **Delivery list** (by slot and area, changes highlighted, totals per milk and slot, print and Excel). A customer can report a day from the last 3 days as **not received** (or less); the owner accepts (the day is billed at what was received) or rejects it with a remark on **Milk complaints**; meanwhile the day is billed and shown as Under review. **Milk prices** keep their history and each day is billed at the price valid that day (a price added for a past date bills those days again). **My bill** / **Monthly bills**: day by day with rate and amount, shop orders the customer chose to add to the bill, payments (cash, UPI, bank), and the balance due, with unpaid months carried forward; **Download PDF** (the browser's print to PDF) and Excel. Staff see the delivery list and mark deliveries, never prices, bills, requests or complaints; customers see only their own. The rules are in `services/milk.py`. |
| Hindu calendar | Chaitra to Phalguna for any year (1900 to 2100), including adhika months. Each day shows tithi, paksha, nakshatra with pada, the moon's rashi, sunrise time and Agnivas (whether Agni is on earth, the time for havan) with every place Agni stays that day and the exact time it moves, as it changes with the tithi; Purnima, Amavasya and Ekadashi are marked, and the Agni Nakshatra (Kathiri) period in May is outlined, with the time it begins and ends. All times are farm time on a 12-hour clock (6:31 AM; in Marathi सकाळी 6:31), and a time after midnight shows its date. A year overview lists each month's start, Purnima and end, and a reference page lists all 27 nakshatras with their span, ruling planet, deity and symbol. Farm events (vaccines due, expected calvings, scheduled tasks) appear on the calendar days, and **+** on a day schedules a task. |
| Tasks | **The admin plans and assigns, staff do, the admin approves.** The admin schedules farm work (vaccination, health or deworming, feeding, breeding/AI, milking, havan/puja or anything else; one animal, several or the whole herd; on a date, optionally repeating) and assigns each task to one staff member, or leaves it in **To assign**. Staff see only their own tasks (Tasks page, dashboard, animal pages, calendar, menu count) and **Submit** them with an optional note; **Submit →** on a record-type task opens that record form already filled in, and saving it submits the task. The admin **Approves** (the task is Done, and a repeating task schedules its next date for the same person) or sends it back as **Needs rework** with a remark the staff member sees; they put it right and submit again. Overdue means the date has passed and the task is not approved. Every step is kept in the task's **history**. The admin's Tasks page has tabs (To assign, Assigned, Submitted for review, Needs rework, Done, All), a staff filter and an Excel export; the dashboard shows the admin what waits for review and staff their own tasks and rework. Staff who leave (removed, disabled or no longer staff) have their open tasks put back in To assign. A havan on a day when Agni is not on earth gets a warning with the next good day. |
| Import and Excel export | **Import CSV** on the cattle register and on each record page (admin and staff only) takes a .csv or .xlsx file of up to 5 MB and 5,000 rows. Rows are matched to animals by tag number. Every row is checked first (required columns, dates written YYYY-MM-DD, numbers, choices, known tags, no repeated or existing tags for new animals, a mother that is a female in the register or in the same file) and shown in a preview, green or red with the reason; nothing is saved until **Confirm import**, and then all valid rows are saved in one transaction (if the database refuses one, none are). Afterwards the skipped rows can be downloaded as a CSV with their reasons. **Download template** on the import page gives an Excel file per record type with the columns, an example row and an Instructions sheet. **Export to Excel** on the cattle register and each record page downloads what the page's filters show (all rows, not just the 500 on screen), with bold headings, a frozen top row and fitted columns. Cells that start with = + - @ are never run as formulas: refused on import, kept as text in Excel exports and prefixed with ' in CSV files. The code is in `services/bulk_io.py`. |
| Milk orders and approval | Milk is added and changed in **Milk > Settings** (admin only: name, price per litre, short description, available; no stock). It has **one price** (the price history), used by subscriptions, bills, the shop, the website, the cart and Products & stock; a new price applies from today. In the shop a customer orders milk **once** (0.5 to 50 L in half litres, no stock) or **subscribes**; a visitor logs in or signs up first and comes back to the same milk with the litres. The cart has one milk day and Morning/Evening for all its milk (from tomorrow until the cutoff, at most 90 days ahead), checks every price again at **Place order**, and makes one order on a double click. With home delivery off the customer ticks collecting the order from the farm. **Nothing counts before the admin's approval**: orders wait on **Customer orders** (Approve with a day, Morning/Evening and, for farm pickup, a collection time and message; or Reject with a reason, which returns the stock once); a customer's new subscription and a request for **more milk** wait on the Milk page's **Needs your answer** (less milk, pause and stop are done at once and withdraw a waiting request; a plan changed after its request can only be rejected). Approved one-time milk is on **Milk > Today** (One time or Farm pickup) and in its totals, and is paid on delivery, never on the monthly bill. Only the admin adds products, changes prices and confirms or rejects; staff change stock and mark approved orders delivered. Migration 0013 adds the columns. |
| Dashboard | Herd size, today's and this month's milk, tomorrow's milk for subscribers (the admin also sees requests and complaints to answer and unpaid bills), pregnancies, vaccines due, pending orders, monthly sales, a 14-day milk chart with each day's litres, upcoming calvings and recent health events. |

Any record form can be filled for several animals at once (for example a herd-wide
vaccination or feeding) by selecting more than one animal.

### Data model
`users` (with `city` and `pincode`), `cattle` (with `dam_id` pointing to the mother), `health_records`,
`vaccinations`, `feedings`, `breedings`, `milk_records`, `products`, `orders`,
`order_items`, `tasks`, `task_animals` (which animals a task is for), `task_events` (each task's history),
`text_translations` (remembered Marathi for typed text), and for milk subscriptions `milk_subscriptions`,
`milk_subscription_terms` (litres and frequency, one row per change), `milk_pauses`, `milk_prices`,
`milk_day_requests`, `milk_deliveries`, `milk_complaints`, `milk_payments` and `milk_plan_requests` (requests for
more milk). See
`schema.sql`. Deleting an animal deletes its records and takes it off its tasks.

### About the calendar
Months are amanta (new moon to new moon), as used in Maharashtra, Gujarat and
Karnataka. `panchang.py` gets the sun and moon positions, new moons, precession and
sunrise from the PyEphem (`ephem`) astronomy library, and uses the Lahiri ayanamsa
from its official definition (23°15′00.658″ on 21 March 1956, plus precession).
Each day is read at sunrise in Sangli; to use another town set `FARM_LOCATION`,
`FARM_LAT`, `FARM_LON` and `FARM_ELEVATION` in `.env` (and on Vercel). The tests
check it against known dates: adhika Shravana 2023, adhika Jyeshtha 2026, Pausha
Shukla Dwadashi with Mrigashira on 22 Jan 2024, Phalguna Purnima on 25 Mar 2024,
Ashvin Amavasya on 21 Oct 2025 and Mauni Amavasya on 21 Jan 2023. On days when a
tithi or nakshatra changes close to sunrise, check a local panchang for muhurta timing.

**Agnivas** follows the rule सैका तिथिर्वारयुता कृताप्ता…: (tithi counted from Shukla
Pratipada + 1 + weekday counted from Sunday) divided by 4; a remainder of 3 or 0 puts
Agni on earth (Prithvi, good for havan), 1 in the sky (Akasha) and 2 in the
underworld (Patala). **Agni Nakshatra** (Kathiri) is the period when the sun moves
from Bharani pada 3 to the end of Rohini pada 1, about 4 to 28 May.

## Files
- `app.py`: all pages and logic
- `i18n.py`: the Marathi text for every English text in the pages and messages
- `panchang.py`: Hindu calendar calculations
- `services/breeding.py`: breeding reminder settings (day and month counts) and schedule
- `services/nakshatra.py`: the 27 nakshatras (English and Marathi), an animal's birth nakshatra, the wheel's shapes
- `services/bulk_io.py`: reading, checking and saving imported CSV / Excel files, and writing Excel files
- `services/milk.py`: milk subscription rules: delivery days, the 8:30 PM cutoff, requests, prices and bill totals
- `static/brand/`: the logo, from the company's PDF (full logo and the round mark, SVG and PNG)
- `migrations/`, `alembic.ini`: database schema, managed by Alembic
- `schema.sql`: readable copy of the full schema
- `seed_demo.py`: sample data
- `tests/`: automated tests
- `.env.example`: settings to copy into `.env`
- `templates/`: HTML pages (`base.html` the frame of every page, `site.html` the website's inner pages),
  `static/style.css`: styling, `static/app.js`: the menu button, tabs, Back to top (each page also works without it)

## Ideas for a next version
SMS or WhatsApp reminders for tasks and vaccines;
online payment (UPI) in the shop; a Hindi interface; daily milk
collection entry for the whole herd on one screen.
