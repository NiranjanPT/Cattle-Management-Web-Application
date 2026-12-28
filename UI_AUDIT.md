# UI audit: VrushaA2 Dairy Tech (manual browser test)

- **Date:** 2026-12-27 (farm time IST).
- **Tester:** Claude, in Chrome ("NIRANJAN" browser) through Claude in Chrome.
- **App:** local `python app.py` on http://127.0.0.1:5055, with DATABASE_URL set for that process only to **DATABASE_URL_TEST** (Neon test branch `ep-fancy-truth`). Never main, never Vercel.
- **Test data:** the test branch was reset once (drop schema, `alembic upgrade head` to 0010), then `seed_demo.py` ran. Logins: admin/admin123, staff/staff123, customer/customer123. Records made during the test start with `AUDIT-`.
- **Statuses:** Working · Working (pop-up simulated) · Broken · No functionality · Partly working · Not tested (reason).
- **Rule:** "Working" means it was used in the browser and the result checked (after a reload where data was saved).

Rows start as "Not tested" and are updated as testing goes. If the session stops, continue from the "Not tested" rows. Don't reset the test database again.

## Checklist

### Shared frame (all roles): `templates/base.html`, `templates/_pagebar.html`, `static/app.js`
| ID | Element | Role | Source | Status | Notes |
|---|---|---|---|---|---|
| F-01 | Brand logo link (→ index) | all | base.html:25 | Working | Logo → / (200) |
| F-02 | Skip to content link | all | base.html:23 | Working | 'Skip to content' → #content, focus moves to <main id=content> |
| F-03 | Language switch English / मराठी (remembers choice, keeps page) | all | base.html:85 | Working | EN↔MR switch keeps the current page (/contact) and is remembered. Note: it is a GET with a side effect, so a prefetch or a link checker flips the language |
| F-04 | ☰ Menu button (phone width) | all | base.html:87, app.js | Working | 390px: ☰ Menu button shows, opens the menu with all customer items, Website, cart, name, Log out |
| F-05 | Back to top link | all | base.html:96, app.js | Working | Calendar: hidden at top, appears after scrolling a screen (scrollY 2296), click → back to top (scrollY 0) and focus to the skip link |
| F-06 | ← Back button | all | _pagebar.html:4 | Working | ← Back points to the parent on 31 pages checked (animal → register, record form → its list, edit → profile, order → orders, milk tabs → Milk, customer bill → Bills, nakshatras → calendar, user edit → Users …). None on Analytics: deliberate in code (TOP_PAGES, app.py:290) but the README says only home, login and dashboard have no Back (doc mismatch) |
| F-07 | Breadcrumbs | all | _pagebar.html:6 | Working | Breadcrumbs present and correct on the same 31 pages (e.g. Dashboard > Milk > Bills > Milk bill · Dec 2026). None on Analytics |
| F-08 | Log in button (top right) | visitor | base.html:80 | Working | Log in button (visitor) → /login; hidden on the login page itself |
| F-09 | 🌐 Website link | logged in | base.html:75 | Working | 🌐 Website (logged in) → /home, the company site |
| F-10 | 🛒 Cart link with count | logged in | base.html:76 | Working | Cart count in header updates (2 → 12 → 0 after order) |
| F-11 | Avatar / name → My profile | logged in | base.html:77 | Working | Avatar/name → /profile |
| F-12 | Log out | logged in | base.html:78 | Working | Log out → /login, cart cleared |
| F-13 | Farm menu: Dashboard, Analytics (admin), Cattle, Records ▾ (5), Shop ▾ (Storefront, Products and stock), Customer orders (+green count), Milk (+red count), Tasks (+count), Calendar, Users (admin) | admin/staff | base.html:28-55 | Working | Staff menu: Dashboard, Cattle, Records ▾ (Health, Vaccinations, Feeding, Breeding, Milk production), Shop ▾ (Storefront, Products and stock), Customer orders (green 5), Milk, Tasks, Calendar; no Analytics / Users for staff |
| F-14 | Customer menu: Shop, My orders, My milk, My bill, Calendar | customer | base.html:56-61 | Working | Customer menu: Shop, My orders, My milk, My bill, Calendar; current page highlighted |
| F-15 | Visitor menu: Home, About us, Nakshatra cattle, Products, How to order, Contact | visitor | base.html:62-69 | Working | All 6 visitor menu links load (200); current page highlighted |
| F-16 | Current page marked in menu | all | base.html:20 | Working | Current item highlighted (Shop, My milk, Contact…) |

### Visitor pages
| ID | Element | Role | Source | Status | Notes |
|---|---|---|---|---|---|
| V-01 | Home: Order fresh dairy (→ login?next=shop) | visitor | home.html:23 | Working | Visitor → /login?next=/shop; after login goes to /shop |
| V-02 | Home: See our products | visitor | home.html:24 | Working | → /products |
| V-03 | Home: home-delivery note | visitor | home.html | Working | Shows 'No home delivery available for now' while home delivery is off |
| V-04 | Home: Nakshatra band → See the nakshatra wheel | visitor | home.html:39 | Working | → /nakshatra |
| V-05 | Home: stats strip (herd count, products count, A2, pay on delivery) correct | visitor | home.html | Working | 8 cattle / 8 products = seed (8 active, 8 active products); '7 of 27 nakshatras' matches the wheel |
| V-06 | About us page and panchang today; links Products, How to order | visitor | site_about.html:31-32 | Working | Values, today's panchang (Margashirsha Krishna Chaturthi, Ashlesha, Agni in sky); Products / How to order links 200 |
| V-07 | Nakshatra cattle: wheel, segment links, per-nakshatra list (photo, name, breed, sex), back to all | visitor | site_nakshatra.html, _nakshatra_wheel.html | Partly working | Wheel 27 segments, counts sum to 8; segment → /nakshatra/krittika lists Gauri, Kali; 'Show the whole wheel' works. BUT Kali (Murrah BUFFALO) is labelled 'Cow' and counted in '2 cows': every female is 'Cow' (site_nakshatra.html:20, services/nakshatra.py:71) |
| V-08 | Products page: live list with prices; Order button | visitor | site_products.html:16 | Working | Live list of 8 with prices and units; Order → /login?next=/shop |
| V-09 | How to order: Shop / Register / Log in links | visitor | site_order.html:14-16 | Working | Create account / Log in links (visitor sees no Shop link) |
| V-10 | Contact: phone (tel:) and email (mailto:) links | visitor | site_contact.html:10-11 | Not tested | BRAND_PHONE and BRAND_EMAIL are not set in .env, so the tel:/mailto: links are not rendered; only the Address (Sangli) shows. Contact page is nearly empty locally |
| V-11 | Site page "Log in" link | visitor | site.html:11 | Working | Footer 'Staff and customer login' → /login |
| V-12 | Login form: valid, wrong password, empty | visitor | login.html:6-10 | Working | Empty: browser 'Please fill in this field'. Wrong password: 'Wrong username or password, or the account is disabled.' (username not kept). customer/customer123 → /shop |
| V-13 | Login: Create account link, Back to website link | visitor | login.html:12-13 | Working | Create an account → /register; ← Back to the website → / |
| V-14 | Register form: valid, duplicate username, short password, bad pincode, empty | visitor | register.html, _address_fields.html | Working | Duplicate 'customer' → 'That username is taken.' (input kept); password abc → 'at least 6 characters'; pincode 04164 → 'must be 6 digits' (browser pattern [1-9][0-9]{5} too); valid → 'Welcome! Your account is ready.', logged in as AUDIT Cust Two on /shop; city 'sangli' tidied to 'Sangli' |
| V-15 | Register: email and phone fields saved | visitor | register.html:11-12 | Partly working | Phone and email are saved (seen in profile); phone is optional at sign-up but required at checkout. Email is stored and shown, but nothing in the app uses it (no mail is ever sent): a collected-but-unused field |

### Customer pages
| ID | Element | Role | Source | Status | Notes |
|---|---|---|---|---|---|
| C-01 | Shop: category filter chips | customer | shop.html:7-8 | Working | All / Milk / Ghee / Butter chips filter correctly (Ghee → 1 product, Milk → 2), filter kept after Add to cart |
| C-02 | Shop: qty + Add to cart (valid, 0, > stock) | customer | shop.html:18-20 | Partly working | Add 2 ghee → 'Added … to your cart', count 2. Server does not check stock on add (10 butter with stock 4 accepted into cart, app.py:1856); stock is checked only at checkout ('Not enough stock for: White butter (loni)'). qty 0 or less is turned into 1 (max(qty,1)) |
| C-03 | Shop: Cart link; milk subscription tomorrow link | customer | shop.html:3-4 | Working | 'Tomorrow: 1 L · A2 Gir cow milk ›' shows for the subscriber; Cart button |
| C-04 | Cart: change qty + Update; qty 0 removes | customer | cart.html:11,18 | Working | Update quantities: ghee 2→1, butter 10→0 removed; totals recomputed (4,500 → 1,450) |
| C-05 | Cart: address, notes, "add to milk bill" checkbox, Place order; empty address | customer | cart.html:23-27 | Working | Phone and address prefilled from profile. Phone 12345 → 'Please enter a phone number (at least 10 digits)…' with input kept. Valid → Order #3 placed, Pending, notes saved; bill_with_milk ticked → 'It comes with your milk and is added to your monthly milk bill' (order #4) |
| C-06 | Cart: Continue shopping | customer | cart.html:30 | Working | Empty cart → 'Browse products' → /shop (there is no separate 'Continue shopping' link) |
| C-07 | My orders list, status, expected delivery | customer | orders.html | Working | Lists #1–#6 with date, total, status, expected delivery; pager text 'Showing 1–6 of 6' |
| C-08 | Order detail page | customer | order_detail.html | Working | Order #3 detail: placed time, customer, phone, address, notes, items, total |
| C-09 | My milk: subscribe form (product, qty ± buttons, frequency, weekdays, slot, start date, address) | customer | _milk_subscribe.html | Working | Only products not yet subscribed are offered (Buffalo). Weekdays with none ticked → 'Choose at least one weekday.'; blank address → 'Please enter the delivery address.'; ± buttons, weekdays Mon+Thu, Evening, 2 L → 'Subscription saved. Your milk starts on 28 Dec 2026.' Live estimate ₹150 per delivery, about ₹1,285.71 per month (right) |
| C-10 | My milk: calendar prev/next month | customer | milk_my.html:37-39 | Partly working | Calendar draws; every load of month.json takes about 4.3 s ('Loading…' after every save) |
| C-11 | My milk: day sheet: change qty ±, Set, Back to regular | customer | milk_my.html:71-81 | Working | 28 Dec + to 2 L → 'Asked for 2 L… farm will accept or decline', day shows Waiting; 29 Dec − to 0.5 L → 'Done: 0.5 L', day Changed. Live amount '2 L × ₹90.00 = ₹180.00' |
| C-12 | My milk: day sheet: Skip / pause from this day to date | customer | milk_my.html:85-94 | Working | Pause this day (30 Dec) → 'Paused from 30 Dec 2026 to 30 Dec 2026', day Paused |
| C-13 | My milk: day sheet: Resume | customer | milk_my.html:98-102 | Working | Resume from this day (30 Dec) → 'Milk again from 30 Dec 2026' |
| C-14 | My milk: report not received (qty got, note); withdraw report | customer | milk_my.html:66-68,105-115 | Working | 26 Dec: got 0 L + note → 'Under review' on the calendar; 25 Dec reported then 'Withdraw report' → 'Report withdrawn.' |
| C-15 | My milk: 8:30 PM cutoff for tomorrow | customer | services/milk.py | Not tested | Skipped at the user's request (the test ran 18:00–19:45 IST, before the 8:30 PM cutoff) |
| C-16 | My milk: subscription tabs; Settings link; My bill link | customer | milk_my.html:8,22,30 | Working | Subscription tabs A2 Gir / Buffalo switch the calendar; Settings, My bill links; month arrows (Dec→Jan 2027, prev hidden before the start month) |
| C-17 | Milk settings: change plan from date | customer | _milk_sub_card.html:19-25 | Working | 1.5 L every 2 days from 05 Jan 2027 → 'From 05 Jan 2027: 1.5 L, Every 2 days.', shown as a coming change after reload |
| C-18 | Milk settings: change slot/address | customer | _milk_sub_card.html:27-32 | Working | Slot Evening + AUDIT address saved and shown after reload |
| C-19 | Milk settings: pause from–to; end pause | customer | _milk_sub_card.html:14,34-39 | Working | Pause 10–12 Jan 2027 → shown; Remove pause → 'Milk again from 10 Jan 2027' |
| C-20 | Milk settings: stop subscription | customer | _milk_sub_card.html:41-46 | Working | Buffalo sub stop from 15 Jan → 'Last delivery day: Thu 14 Jan 2027'. No confirmation step before stopping (UX) |
| C-21 | Milk settings: add another subscription link | customer | milk_settings.html:13 | Working | → /milk/new |
| C-22 | My bill: day rows, rate × litres = amount, orders on bill, payments, balance | customer | milk_bill.html | Working | Dec: 20 L, ₹1,750 = 10×85 + 10×90 (price history used per day); Under review shown on 26 Dec; Pending milk-bill order not counted (Delivered only); balance due 1,750 |
| C-23 | My bill: month prev/next and month picker Go | customer | milk_bill.html:14-16 | Working | ← Nov 2026 (balance 0; links Oct / Dec →); month picker Show → Dec; no next link on the current month |
| C-24 | My bill: Download PDF (print) | customer | milk_bill.html:10 | Working (pop-up simulated) | window.print() called (stubbed). @media print hides header, Back, buttons (.no-print) and shows the brand line (.print-only) |
| C-25 | My bill: Excel | customer | milk_bill.html:11 | Working | milk-bill-customer-2026-12.xlsx: sheet 'Milk bill 2026-12', header frozen, 20 day rows with rate and status, totals 20 L / 1,750 / balance 1,750 = page |
| C-26 | My bill: day link → My milk day | customer | milk_bill.html:47 | Working | 'Report a problem' → /milk?day=2026-12-24 and the day sheet opens by itself after load; × closes it |
| C-27 | Profile: name, phone, email, address/city/pincode save; disabled username/role | all | profile.html | Working | Username/role disabled. Pincode 41103 blocked by the browser (pattern) and by the server ('The pincode must be 6 digits'); phone and email saved and shown after reload. Note: when the password part fails, the other fields are still saved (app.py:634 UPDATE runs first) |
| C-28 | Profile: change password (wrong old, short, valid) | all | profile.html:14-16 | Working | Wrong current → 'Current password is wrong; password not changed.'; 3 chars → 'New password must be at least 6 characters.'; valid change → logged out and in with the new one, then set back to customer123 |
| C-29 | Calendar (customer view, no + task) | customer | calendar.html | Working | No + task links for the customer; ← 2025 / Today / 2027 → / month chips / 27 Nakshatras all work; tithi, nakshatra+pada, rashi, Agnivas times, sunrise per day; year overview of 13 months incl. Adhika Jyeshtha. Month chip tooltip shows raw ISO dates ending one day later (2026-12-09 – 2027-01-08) than the page (07 Jan) |

### Farm pages (staff and admin)
| ID | Element | Role | Source | Status | Notes |
|---|---|---|---|---|---|
| D-01 | Dashboard: stat cards with links (herd, milk today/month, pregnancies, vaccines due, orders, sales) | admin/staff | dashboard.html:3-4 | Working | (staff) Active 8 / 7 female, Pregnant 2, Milking 1, Dry 0, Milk today 41.8 L / 1,156.1 L this month, Milk for tomorrow 3 L (Gir 1 + Buffalo 2), Pending orders 5: all match the data. No ₹ for staff. Note: 'Milking 1' although 5 cows give milk daily, because only GIR-001 has a recorded calving (by design, README) |
| D-02 | Dashboard: calendar chip (panchang today) | admin/staff | dashboard.html:11 | Working | Panchang chip 'Sun 27 Dec · Krishna Chaturthi · Ashlesha · 🔥 Akasha' → /calendar |
| D-03 | Dashboard: quick actions: Add cattle, Add record ▾, Import CSV, Reports ▾ (cattle/records/tasks xlsx), Analytics | admin/staff | dashboard.html:13-22 | Working | Add cattle, Add record ▾ (5 kinds), Import CSV, Reports ▾ (cattle + 5 record xlsx) all answer 200; tasks export hidden for staff |
| D-04 | Dashboard: tasks to review / my tasks links; Schedule task | admin/staff | dashboard.html:35-57 | Working | Admin tile 'Waiting for review 0 · 1 to assign' → /tasks?tab=submitted (not to the To assign tab even when only 'to assign' has items); '+ Task' → New task; staff tile 'My tasks' → /tasks |
| D-05 | Dashboard: milk tomorrow card → Milk; Pending orders → Customer orders | admin/staff | dashboard.html:40-41 | Working | 'Milk for tomorrow 4 L … 2 to answer ₹1,890 unpaid' → /farm/milk; 'Pending orders' → Customer orders filtered to Pending |
| D-06 | Dashboard: vaccines due list → animal; Mark as given | admin/staff | dashboard.html:74-76 | Working | '✓ Given' on a due dose → vaccination form pre-filled ('Recording the HS dose for AUDIT-C-OPEN, due on 30 Dec…'); save → the dose leaves the due list. Edge: a dose whose next due is before its own date given (allowed, see R-06) stays 'Overdue' even after '✓ Given' on the same day |
| D-07 | Dashboard: recent health → animal | admin/staff | dashboard.html:83 | Working | Recent events (health, vaccinations, AI, calving) link to the animal; shows typed values as stored (my '=1+1: =HYPERLINK' test record appears as text) |
| D-08 | Dashboard: 14-day milk chart | admin/staff | dashboard.html | Working | 14-day milk chart 14–27 Dec with litres per day; 'Highest day: 45.9 L' |
| D-09 | Dashboard: breeding reminders with Yes/No/Pregnant buttons | admin/staff | _breeding_reminders.html | Partly working | All Yes/No/Pregnant/Not pregnant/Done buttons work. Layout: at 1536px desktop the reminder list is wider than its card, so 'No' and 'Not pregnant' are cut off at the right edge (only 'N' / 'Not pregna' visible) and the list scrolls sideways |
| D-10 | Dashboard: nakshatra wheel segments → register filtered; "no nakshatra" link; website link | admin/staff | dashboard.html:101-102 | Working | Dashboard wheel segments → /cattle?nakshatra=…; '4 active animals without a nakshatra →' → ?nakshatra=none; '🌐 See it on the website' → /nakshatra. All 85 admin dashboard links answer 200 |
| K-01 | Cattle list: Import, Export, Add | admin/staff | cattle_list.html:5-7 | Working | Import CSV → /import (cattle), Export to Excel → cattle-register xlsx (filters kept), + Add animal → /cattle/new — all used in the tests |
| K-02 | Cattle list: stage chips All / Pregnant / Milking / Pregnant+Milking / Dry / Heifers / Calves with counts | admin/staff | cattle_list.html:10-11, app.py:844 | Working | Chips with counts: All, Pregnant, Milking, Pregnant+Milking, Dry, Heifers, Calves. Seed: All 8, Pregnant 2, Milking 1, Heifers 5, Calves 1. With AUDIT animals: Heifers 21 and Calves 3 (AUDIT-CALF-NODOB = type Calf without birth date; AUDIT-BAD3 born 2030) — both lists equal to a read-only SQL of the README rules. Count text says '1 animals' (cattle_list.html:25) |
| K-03 | Cattle list: search, status select, nakshatra select, Filter button | admin/staff | cattle_list.html:13-24 | Working | Search gir → 3, Kamdhenu → GIR-001, Murrah → MUR-005; status Sold/Dead/All; nakshatra krittika → 2, none → 0; combined stage+nakshatra and stage+q work; SQL-like input returns nothing (no error) |
| K-04 | Cattle list: row → profile; status badges | admin/staff | cattle_list.html:32 | Working | Tag links open the profile; status badges Active / Pregnant / Milking shown per row |
| K-05 | Cattle list: Remove (confirm) | admin | cattle_list.html:41-43 | Working (pop-up simulated) | Admin, register list: confirm('Remove AUDIT-BAD1 and delete all its health, vaccination, feeding, breeding and milk records? This cannot be undone.') Cancel keeps, OK → 'Animal and all its records deleted.', gone from the list |
| K-06 | Cattle list: pager | admin/staff | _pager.html | Working | 26 animals → pager '1 2 Next →' with 25 per page |
| K-07 | Cattle form: all fields; valid save, duplicate tag, empty tag, bad weight | admin/staff | cattle_form.html | Partly working | Required tag and duplicate tag (exact) refused. NOT checked by the server: 'gir-001 ' (case/space variant of GIR-001) accepted as a new animal; weight -5 saved; birth date 2030-01-01 saved (age '0 m', nakshatra computed); a bull (id 4) accepted as mother when posted. 'abc' weight / '2024-13-45' date give a bare 400 page and the form is lost (browser normally blocks these) |
| K-08 | Cattle form: nakshatra auto from birth date | admin/staff | cattle_form.html:16, app.js | Working | Typing 15-03-2022 → nakshatra Ashlesha with '✓ Calculated from birth date, change if needed.' |
| K-09 | Cattle form: photo upload | admin/staff | cattle_form.html:31 | Working | PNG uploaded (scratchpad file), shown on profile; file saved in static/uploads/ |
| K-10 | Cattle form: Genetics box (purity, cross %, A2 status/date/lab, INAPH 12 digits, reg no) | admin/staff | cattle_form.html:34-40 | Working | Cross 75%, A2A2, test date 01 Jun 2025, AUDIT Lab Pune, INAPH '1234 5678 9012' stored as 123456789012, reg AUDIT-REG-1. Server refuses an 11-digit INAPH and cross 150% with clear messages |
| K-11 | Cattle form: status Sold / Dead → leaves active counts | admin/staff | cattle_form.html:30 | Working | AUDIT-SOLD (Revati) → Sold: leaves the public /nakshatra/revati list ('No animals'), the dashboard wheel, Active cattle 26→25 (24 female), All 26→25, Heifers 21→20; shown under Status=Sold. → Dead: under Status=Dead, not under Sold. No date / buyer / price fields for a sale or death |
| K-12 | Cattle form: Cancel | admin/staff | cattle_form.html:41 | Working | Cancel on add → /cattle, on edit → profile; a typed change is not saved (no unsaved-changes warning) |
| K-13 | Profile: Edit, Print, Delete (confirm) | admin/staff | cattle_profile.html:7-11 | Working (pop-up simulated) | Edit; Print → window.print() (stubbed); admin Delete on profile (gir-001): confirm('Delete this animal and all its records?') OK → deleted, back to /cattle. Staff do not see Delete |
| K-14 | Profile: tabs Overview / Health / Vaccinations / Feeding / Breeding / Milk | admin/staff | cattle_profile.html:17-19 | Working | Tabs Overview/Health/Vaccinations/Feeding/Breeding/Milk with counts; click and ArrowRight move between tabs; the address keeps the tab (#vaccinations, #milk). Dates inside tabs are raw ISO (2026-07-10) |
| K-15 | Profile: nakshatra link, mother link, calves links | admin/staff | cattle_profile.html:31-37 | Working | Nakshatra link → /cattle?nakshatra=…; calf GIR-008 link; Edit → (genetics) → edit form |
| K-16 | Profile: breeding reminders, breeding link, Schedule task, Tasks link | admin/staff | cattle_profile.html:53-71 | Working | Profile shows breeding status ('Inseminated · Day 24 after service') and the reminder with buttons (Not pregnant used from AUDIT-C-NOTPREG profile) |
| K-17 | Profile: per-tab Add record, View all | admin/staff | cattle_profile.html:81-88 | Working | Each tab: '+ Add' → record form with cattle_id and back=profile#tab; 'View all' → records filtered to the animal (all 200) |
| K-18 | Profile: Genetics box shown | admin/staff | cattle_profile.html | Working | Genetics box on profile shows all fields with 'Edit →'. 'Born' shown as raw ISO 2022-03-15 while other dates are '01 Jun 2025' |
| R-01 | Records: kind tabs (health, vaccinations, feeding, breeding, milk) | admin/staff | records.html:9 | Working | Kind tabs switch between the 5 record lists |
| R-02 | Records: filter animal, from, to, Filter | admin/staff | records.html:11-16 | Working | Animal GIR-001 + 20–26 Dec → 14 rows, 54.7 L = SQL (14, 54.70) |
| R-03 | Records: Import, Export (respects filters), Add | admin/staff | records.html:4-6 | Working | Export respects filters: milk-production xlsx 14 rows, 54.7 L, GIR-001 only; health xlsx 6 rows; '=1+1' / '=HYPERLINK("x")' saved as plain text, not formulas; bold frozen header |
| R-04 | Records: Edit, Delete (confirm), vaccination Mark as given | admin/staff | records.html:31-33 | Working (pop-up simulated) | Delete: confirm('Delete this record?') → Cancel keeps it, OK deletes it (gone after reload). Edit 999 → 4.5 saved, but after Save the list loses its filter (back to /records/milk unfiltered) |
| R-05 | Record form: several animals at once | admin/staff | record_form.html:13 | Working | One health form for AUDIT-C-HEAT + AUDIT-C-PREG → 'Saved 2 health records.', both listed |
| R-06 | Record form per kind: valid, empty, wrong data; reload | admin/staff | record_form.html | Partly working | Required fields enforced (no animal / no date / no litres → 'Please choose an animal and fill the required fields.'). NOT checked: milk −2 L, 999 L, date 2030-01-01 all saved; a second Morning record for the same cow and day accepted (double counting); feeding quantity 0 accepted; vaccination next_due before date_given accepted; health type '=1+1' (not one of the choices) accepted. A breeding POST without 'pregnancy' gives a 500 (NotNullViolation, app.py:1163) instead of a message |
| R-07 | Breeding form: expected calving auto 283 cow / 310 buffalo | admin/staff | app.py | Working | Expected calving blank = auto (283 cow / 310 buffalo); animal list offers females only (24, no bulls) |
| R-08 | Record form: Cancel | admin/staff | record_form.html:27 | Working | Cancel → the record list, or back to the profile tab when opened from it (/cattle/1#health) |
| B-01 | Breeding reminder: heat watch day 18–23 (main 21) | admin/staff | services/breeding.py | Working | Service 06 Dec (day 21): 'Watch for heat · Main day · Watch 24 Dec to 29 Dec; main day 27 Dec · Today'. Day 18 (09 Dec): window 27 Dec – 01 Jan, main 30 Dec. Buffalo (AUDIT-B-HEAT) same. Day 24 (03 Dec): stays as 'Overdue · Thu 24 Dec' with Yes/No until answered (it does not disappear by itself) |
| B-02 | Heat observed? Yes → failed + Re-inseminate task in To assign | admin/staff | app.py:1737 | Working | Yes on AUDIT-C-HEAT → 'heat observed, so the service of 06 Dec 2026 has not taken. A Re-inseminate task for today is waiting for the admin to assign.' Reminder gone (17→16) |
| B-03 | Heat observed? No → waits for pregnancy check | admin/staff | app.py:1737 | Working | No on AUDIT-B-HEAT → 'Pregnancy check due on 03 Jan 2027' (day 28); AUDIT-C-HEAT24 → 31 Dec 2026. Reminder gone; the check appears from day 28 (not before) |
| B-04 | Pregnancy check day 28: Pregnant / Not pregnant | admin/staff | app.py:1773 | Working | Day 28 (AUDIT-C-PREG): 'Pregnancy check due · Today'. Pregnant → 'Start drying off on 29 May 2027; expected calving 08 Sep 2027' (+6 m, +283 d). AUDIT-C-NOTPREG Not pregnant → 'Watch for heat from 07 Jan 2027' (day 39); reminder removed from profile |
| B-05 | Not pregnant → repeat heat 39–44, then every 21 days | admin/staff | services/breeding.py | Working | AUDIT-C-OPEN (service 15 Nov, Not pregnant): 'Day 42 · Main day · Watch 24 Dec to 29 Dec' = days 39–44 |
| B-06 | Start drying off (6 months), Completely dry (7 months) → Dry button | admin/staff | app.py:1802 | Working | AUDIT-C-DRY6 (27 Jun): 'Start drying off · Today' → Done → 'drying off started'. AUDIT-C-DRY7 (27 May): start drying overdue 27 Nov + 'Completely dry, stop milking · Today' → Done → 'completely dry. Milking stopped until calving.' Note: the Dry count stays 0 because these cows never calved (by definition) |
| B-07 | Expected calving shown (cow 283, buffalo 310) | admin/staff | services/breeding.py | Working | Blank expected calving auto-filled: cow 01 Apr 2026 → 09 Jan 2027 (+283), buffalo 01 Mar 2026 → 05 Jan 2027 (+310); calving listed under Coming up (05 Jan AUDIT-B-CALVE) |
| I-01 | Import page: kind select, file, Check file, Cancel, Download template ×N | admin/staff | import.html | Working | Kind select, file input (CSV and XLSX from scratchpad), Check the file, Cancel; template cattle-register-template.xlsx has the 16 columns, an example row and an Instructions sheet (no Genetics columns) |
| I-02 | Import preview: green/red rows with reasons; Confirm import; Back | admin/staff | import_preview.html | Working | CSV 9 rows → '1 ready, 8 with problems': repeated tag in file, existing tag GIR-001, date 2024/01/01, '=1+1' formula, missing sex, male mother KHL-004 all caught with reasons; 'Nothing has been saved yet.' Confirm import (1) → AUDIT-IMP-3 saved with Marathi 'रोहिणी' → rohini, price 45000. XLSX milk: 1 OK, unknown tag refused, 1 imported |
| I-03 | Import done: Download skipped rows CSV; Import another; Go to list | admin/staff | import_done.html | Working | Download skipped rows → cattle-register-skipped-2026-12-27.csv with Row, all columns and Problems; '=1+1' written as "'=1+1"; Open register / Import another links |
| I-04 | Formula cells (= + - @) refused on import | admin/staff | services/bulk_io.py | Working | Name '=1+1' refused on import ('starts with =, which a spreadsheet would run as a formula'); exports keep such text as plain strings |
| X-01 | Exports: cattle xlsx, records xlsx ×5, tasks xlsx: content and filters | admin/staff | app.py:1338,1353,1685 | Partly working | Cattle register (stage=heifer) → 20 rows = screen; milk/health exports match filters. The cattle export has no Genetics columns (purity, A2 status/test, INAPH, registration no.) although the form collects them |
| T-01 | Tasks: tabs (To assign, Assigned, Submitted, Needs rework, Done, All) | admin | tasks.html:9 | Working | Tabs To assign / Assigned / Submitted for review / Needs rework / Done / All with counts that follow each action. The page opens on 'Submitted for review' even when it is empty and 1 task waits in To assign |
| T-02 | Tasks: staff filter + Filter; Export; New task | admin | tasks.html:6-15 | Working | Staff filter (Ramesh) → 5 tasks; Export → tasks-all-2026-12-27.xlsx with the same 5 rows (Due, Task, What, Animals, Assigned to, Status, Submitted, Approved, Approved by, Last remark); New task |
| T-03 | Task form: kind, item, title, due date, repeat, assigned to, all animals, animals, notes; valid/empty | admin | task_form.html | Working | No date → 'Please choose a date for the task.'; empty title → title made from the kind/item; weekly vaccination for AUDIT-C-PREG, whole-herd havan, plain 'other' tasks saved; Edit assigns the Re-inseminate task to Ramesh ('Task saved') |
| T-04 | Task row: Submit (staff), Submit → record form | staff | _task_table.html:24-26 | Working | (staff) 'Submit →' opens Add vaccination pre-filled (AUDIT-C-PREG, today, FMD) with 'Doing task …'; Save → 'Saved 1 vaccination. Submitted for approval' |
| T-05 | Task row: Approve (admin), Edit, Delete (confirm) | admin | _task_table.html:32-37 | Working (pop-up simulated) | Approve (list) → 'Approved … Next one scheduled for 03 Jan 2027'; Edit; Delete: confirm('Delete this task?') Cancel keeps, OK → 'Task deleted.' |
| T-06 | Task detail: submit with note; approve with note; rework with remark; history | admin/staff | task_detail.html | Working | Staff Submit with note 'AUDIT first try'; admin rework with empty remark → 'Write a remark: it tells the staff member what to put right.'; with remark → 'Sent back for rework', status Needs rework, remark shown in the list; History lists Created / Assigned / Submitted + note / Sent back + remark |
| T-07 | Repeating task: approve schedules next date | admin | services/tasks.py | Working | Approving the weekly task created the next one on Sun 03 Jan 2027 for Ramesh Patil |
| T-08 | Havan on a non-Agni day warning | admin | app.py | Working | Havan on 27 Dec → 'Agni in the sky: havan not advised (prana-nasha). Next day with Agni on earth: Mon 28 Dec.' (matches the calendar); warning also on the task row |
| T-09 | Staff sees only own tasks | staff | app.py | Working | Staff Tasks page shows only own tasks (To do / Waiting for approval); /tasks/new → 403 for staff |
| CAL-01 | Calendar: prev year / this year / next year, month chips, nakshatra list link | all | calendar.html:14-21 | Working | (customer) ← 2025, Today, 2027 → (Shaka 1949 / VS 2084, Chaitra), month chip → ?year=2026&m=10 Pausha 08 Jan – 06 Feb 2027 |
| CAL-02 | Calendar: day cells (tithi, nakshatra, sunrise, Agnivas), farm events | all | calendar.html | Working | Each day: tithi, paksha, nakshatra + pada, rashi, Agnivas with exact change times, sunrise; Purnima 🌕 24 Dec, Amavasya 🌑 07 Jan, Ekadashi ✦. Farm events on days: 27 Dec 4 tasks, 28 Dec task, 03 Jan repeat vaccination, 05 Jan 'Calving expected: AUDIT-B-CALVE', 06 Jan '8 farm events' (FMD due) |
| CAL-03 | Calendar: + on a day → task form with date | admin | calendar.html:35 | Working | Admin: 30 '+' links ('Schedule a task on 28 Dec') → New task with due date 2026-12-28 and back=/calendar. Staff and customers get no '+' |
| CAL-04 | Calendar: year overview month links; Agnivas details | all | calendar.html:51-65 | Working | Year overview table: 13 months (incl. Adhika Jyeshtha) with start / Purnima / end; month chips open each month |
| CAL-05 | Nakshatras reference page | all | nakshatras.html | Working | 27 rows: span, rashi, lord, deity, symbol |
| S-01 | Storefront (farm view) | admin/staff | shop.html | Working | Storefront for staff = shop list; hidden products not shown |
| S-02 | Products and stock: search, Add, Edit | admin/staff | products.html | Working | Products and stock list with Shown/Hidden, Edit links; Add product. No delete for products (hide only) |
| S-03 | Product form: name, category, price, unit, stock, active, description; valid/empty/negative | admin/staff | product_form.html | Partly working | Valid 'AUDIT Ghee Test' (Ghee, ₹500, 250 g, stock 5) saved; edit price 550 + untick 'Show in shop' → Hidden, gone from shop. NOT checked on the server: empty name saved (blank row), price −10 and stock −5 saved, category 'Not a category' saved. (These three test products were then hidden.) |
| O-01 | Customer orders: home delivery on/off toggle | admin | orders.html:7-9 | Working | 'Start accepting home delivery' → 'Customers now see that you are accepting home delivery.'; shop, products, how-to-order and cart then say 'We are accepting home delivery'; 'Stop home delivery' → back to 'no home delivery for now'. Hidden from staff |
| O-02 | Customer orders: status chips, search, city/pincode filters, Clear | admin/staff | orders.html:15-22, _place_filters.html | Working | Status chips Pending (#6,#2) / Confirmed (#3) / Delivered (#4,#1) / Cancelled (#5); search '3' → #3, 'Sunita' → all; city Pune → 6 (city list 'Pune (6)'), Sangli → none; pincode prefix 411 → 6, 416 → none; combined status+city works |
| O-03 | Customer orders: per-row status select + delivery date / unavailable + Save | admin/staff | orders.html:31-33, _order_date.html | Working | Row select → Confirmed shows 'Delivery unavailable' (ticked while home delivery is off) + date + Save; unticked and no date → browser requires it, server also refuses ('Please enter the expected delivery date to confirm this order.'); with 29 Dec → 'Order #3 confirmed: expected delivery 29 Dec 2026.'; #5 → Cancelled saved |
| O-04 | Order detail: status change | admin/staff | order_detail.html:15-17 | Working | Order #4 page: status Delivered + Save → 'Order #4 marked Delivered.' |
| O-05 | Cancel returns stock | admin/staff | app.py:1973 | Working | Placing orders lowered stock (curd 30→29, chhaas 50→48, ghee 18→17, paneer 12→11); cancelling #5 returned paneer 11→12. Menu green count fell 5→4→3 as Pending orders were handled |
| M-01 | Milk tabs (Today, Customers, Bills, Settings; staff only Today) | admin/staff | _milk_farm_tabs.html | Working | Admin sees Today / Customers / Bills / Settings tabs; staff only Today (others 403) |
| M-02 | Today: requests accept/decline with remark | admin | milk_farm_today.html:23-28 | Working | Request 'Wants 2 L (regular 1 L) · Extra milk' with remark → Approve: row removed inline, red badge 2→1; after reload tomorrow = 4 L (Gir 2 + Buffalo 2), row 'Extra milk'. The 'Tomorrow: 3 L' summary is not refreshed inline; the badge's screen-reader text stays 'Waiting for an answer: 2' after the visible count changes (app.js setWaiting updates only [aria-hidden]) |
| M-03 | Today: complaints accept/reject with remark | admin | milk_farm_today.html:35-40 | Working | Complaint 'Says 0 L came, of 1 L · AUDIT complaint' Accept with remark → removed, badge gone; 26 Dec becomes 'Not delivered · Complaint accepted', billed ₹0; balance 1,890 → 1,800 |
| M-04 | Today: Morning / Evening / Today chips, date picker Go | admin/staff | milk_farm_today.html:51-55 | Working | Tomorrow morning (empty, both subs moved to evening), Tomorrow evening (2 rows: 'Request pending: regular for now', 'New customer'), Today; per-milk totals by slot |
| M-05 | Today: Print, Excel delivery list | admin/staff | milk_farm_today.html:48-49 | Working (pop-up simulated) | Print → window.print() called (stubbed). Excel milk-delivery-2026-12-27.xlsx: Slot, Customer, Phone, Address, City, Pincode, Milk, Litres, Change, Also bring + Total row; no prices. Area column on screen repeats the pincode ('…Pune - 411038 411038') when the address already holds it |
| M-06 | Today: mark Not delivered / different qty / Undo | admin/staff | milk_farm_today.html:77-84 | Working | Not delivered → saved (stays after reload); Gave 0.5 L → 'Gave 0.5 L'; ↺ As planned → back to normal after reload (inline JSON forms) |
| M-07 | Today: shop order Delivered button | admin/staff | milk_farm_today.html:72,97 | Working | Customer order #7 (curd, 'Deliver with my milk') confirmed for today → Today list 'Also bring: Fresh curd (dahi) × 1' with '✓ #7'; click → '✓ Delivered', toast 'Order #7 delivered: it goes on the milk bill.' |
| M-08 | Staff sees no ₹ amounts on Milk | staff | milk_farm_today.html | Working | Staff /farm/milk and /dashboard contain no ₹ amounts; delivery Excel has no prices |
| M-09 | Customers: search (live filter), status, Go, New subscription | admin | milk_farm_customers.html | Working | Live search by name / phone / area (sunita 2, 11111 2, Pune 2, zzz 0 with 'Nothing matches.'); milk name is not searched (placeholder says Name, area or phone). Status Active → 1 row. + New subscription |
| M-10 | Customers: row → side panel (calendar prev/next, bill link, payment form, close) | admin | _milk_farm_panel.html | Working | Row opens the side sheet: plan, phone, address, balance, Bill link, month calendar (26 Dec Not delivered, 28 Dec 2 L Changed), payment form; amount 0 → 'Enter the amount received, like 1500 or 1499.50.'; ₹500 cash → 'Payment of ₹500.00 recorded.' (the balance inside the open sheet is not refreshed) |
| M-11 | New subscription form (admin) | admin | milk_subscription_form.html | Working | Admin creates AUDIT Cust Two: Gir 1.5 L every 2 days, morning, from 29 Dec → 'Subscription saved.', listed 'Starts 29 Dec ₹0'. Blank address accepted |
| M-12 | Bills: month prev/next/picker, Excel, row → customer bill, inline payment | admin | milk_farm_bills.html | Working | Dec: 20 L, ₹1,800, paid ₹500, balance ₹1,300, total row; ← Nov / month picker; Excel (read in page, as Chrome stopped saving more automatic downloads): Customer, Phone, City, Previous balance 0, Milk 1750, Products 50, Paid 500, Balance due 1300 = page |
| M-13 | Customer bill (admin): add payment, delete payment, Excel | admin | milk_bill.html:68-77 | Partly working | Customer bill (admin): day rows with rates, 26 Dec ₹0 'Complaint accepted', delivered milk-bill order #4 ₹50, payments; Remove payment → 'Payment removed.' (balance 1,300 → 1,800) with NO confirmation step; Record payment (UPI ₹500) → balance 1,300 |
| M-14 | Settings: price per litre from date; history; delete price; Add milk product link | admin | milk_farm_settings.html | Partly working | Price −5 → 'Enter the price per litre, like 90 or 92.50.'; Buffalo ₹80 from 01 Jan 2027 → 'Price saved'; History lists all prices with who set them; Remove → 'Price removed. Deliveries from 01 Jan 2027 use the price before it.' with NO confirmation (a past-dated removal re-bills days). Hidden test milk products are listed as 'Not for sale' |
| A-01 | Analytics: period chips Today / 7d / 30d / Month / FY / Year | admin | analytics.html:38, services/analytics.py:18 | Working | Chips Today (27–27 Dec, ₹140, 49.3 L) / 7 days (21–27, ₹2,220, 311.8 L) / 30 days (28 Nov–27 Dec, ₹3,430, 1,299.1 L) / This month (01–27 Dec, 1,167.8 L) / FY (01 Apr 2026 →, 2,577 L) / Year (01 Jan 2026 →, 2,577 L). Every litres figure = read-only SQL; the 2030 milk record is correctly left out |
| A-02 | Analytics: custom range from/to Apply | admin | analytics.html:40-45 | Working | Custom 20–26 Dec → ₹2,170 (milk 6 L ₹540 + order #1 ₹1,630), 302.7 L = SQL, balance as of 26 Dec ₹1,660; a reversed range (26 → 20) is swapped silently |
| A-03 | Analytics: KPI tiles (href="#" until JS fills) | admin | analytics.html:4 | Working | href='#' in the template is replaced by JS with real links: sales/milk sold/outstanding → milk Bills, customers → Milk customers, produced → milk records with dates, herd → cattle. 'Total sales' (milk + shop) links to the milk Bills only. Without JS the tiles go to '#' |
| A-04 | Analytics: shop sales count Delivered orders only | admin | services/analytics.py:172,177 | Working | Shop ₹1,680 in 30 days = Delivered orders only (#1 1,630 + #4 50); Pending 290, Confirmed 1,450, Cancelled 110 left out (SQL). Live: order #6 (₹60) Pending → Confirmed: today's sales stay ₹140; → Delivered: ₹200 |
| A-05 | Analytics: herd by stage / breed toggle; clear filter | admin | analytics.html:70,83 | Partly working | By stage / By breed switch works; a product legend click → '✕ Showing only: Ghee' filters the trend and top customers, ✕ clears it. In By breed the row labels (Milking/Pregnant/Dry/Heifers/Calves) overlap each other; tiles show '+0 new · −0 stopped' (odd '−0') |
| A-06 | Analytics: charts (trend, gap) | admin | static/analytics.js | Working | Sales trend, Sales by product donut (Ghee 1,450 / A2 milk 540 / Milk 180 for 20–26 Dec), Milk produced vs sold, Top 5 customers / cows, Needs attention (3 heat watches, 10 vaccinations, 1 sick) render with no console errors |
| U-01 | Users: role chips, search, city/pincode, sort, Filter, Clear | admin | users.html:6-14 | Working | Role chips (admin 1, staff 2, customer 2), search by name / phone / email, city (Sangli 2, Pune 2, with counts), pincode prefix (416 → 2, 41 → 4, 411038 → 2), sort name / city / pincode / newest / oldest all correct; 'Filter' and 'Clear'. Count text '1 accounts' (no singular) |
| U-02 | Users: city link "Everyone in city" | admin | users.html:22 | Working | City name in a row links to everyone in that city |
| U-03 | Users: New user (staff) valid/duplicate/short password | admin | user_form.html | Working | Add staff: username 'staff' → 'That username is taken.'; 'abc' → 'Password must be at least 6 characters.'; valid AUDIT Staff → 'User saved.' (city 'sangli' → Sangli). The add form has no role choice (always staff) |
| U-04 | Users: Edit role / active (disable) | admin | user_form.html:9,19 | Working | Edit: untick Account active → 'Disabled' in the list, and its login is refused ('Wrong username or password, or the account is disabled.'); role customer → staff → customer saved |
| U-05 | Users: reset staff password (match / mismatch) | admin | user_form.html:25-31 | Working | Reset staff password: mismatch → 'The two passwords do not match.'; match → 'Password reset for AUDIT Staff…'. No reset form for customers or the admin's own account; POST reset for a customer → 403 |
| U-06 | Users: Remove (confirm) from list and form | admin | users.html:29, user_form.html:21 | Partly working | confirm('Remove the account of AUDIT Staff? This cannot be undone.') Cancel keeps, OK → 'AUDIT Staff removed.' Own account: no Remove, POST refused ('You cannot remove your own account.'). Sunita (orders + milk) is refused with a clear message, but her Remove button is still shown although it can never succeed |

### Permissions (URL typed by hand)
| ID | Check | Role | Status | Notes |
|---|---|---|---|---|
| P-01 | Visitor → /dashboard, /cattle, /admin/users, /admin/analytics, /milk, /farm/milk | visitor | Working | Visitor: 17 protected URLs (dashboard, cattle, shop, cart, orders, milk, bill, calendar, profile, admin users/analytics(.json), farm milk, tasks, records, exports) → 302 to /login?next=…; no 'please log in' message is shown |
| P-02 | Customer → /dashboard, /cattle, /records/health, /tasks, /admin/*, /farm/milk, /admin/analytics.json | customer | Working | Customer gets 403 on 31 farm/admin URLs (dashboard, cattle, records, import, exports, tasks, users, orders admin, products, analytics(.json), farm milk tabs, admin milk, legacy milk routes, nakshatra-for). 403 page breadcrumb offers 'Dashboard', which the customer can't open |
| P-03 | Customer → another customer's /orders/<id>, /milk/<sid>/settings | customer | Working | audit_cust2 → Sunita's /orders/3 and /orders/1 → 403; /milk/1/settings and /milk/1/month.json → 404; /milk?sub=1 shows only own (empty) page, no data leaked |
| P-04 | Staff → /admin/users, /admin/analytics(.json), /admin/milk/*, /farm/milk/customers, /farm/milk/bills, /farm/milk/settings | staff | Working | Staff → 403 on /admin/users(/new,/2/edit), /admin/analytics(.json), /admin/milk/* (prices, requests, complaints, subscriptions(/new), bills(.xlsx), bills/3), /farm/milk/customers(+panel), /farm/milk/bills, /farm/milk/settings, /milk, /milk/bill, /tasks/new, /tasks/export.xlsx |
| P-05 | Staff → POST-only delete routes by GET | staff | Working | GET /cattle/1/delete → 405 (POST only) |
| P-07 | POST as staff to admin-only actions (delete animal/user, prices, approve, home delivery, payments, new task, stop a sub) | staff | Working | All 8 → 403 |
| P-08 | POST as a second customer to another customer's milk / admin / farm actions | customer | Working | orders status, records, farm marks → 403; other customer's /milk/1/day, /pause, complaint delete → 404; own cart works |
| P-09 | POST without / with a wrong CSRF token | admin | Working | /profile and /admin/home-delivery → 400, nothing changed |
| P-06 | Staff Milk page shows no ₹ | staff | Working | No ₹ on staff Milk page (0 matches) |

### Marathi and phone width
| ID | Check | Status | Notes |
|---|---|---|---|
| L-01 | Visitor pages in Marathi | Partly working | All visitor pages in Marathi, no English left except typed text. Machine-translated product text is sometimes odd: 'Set overnight in clay pots' → 'मातीच्या भांड्यांमध्ये रात्रभर ठेवा' (imperative 'keep…'), 'Masala chhaas' → 'मसाला छास' (should be ताक), '500 g jar' → '500 ग्रॅमचे बरणी' |
| L-02 | Customer pages in Marathi | Working | All 11 customer pages in Marathi: menu, labels, messages, dates, calendar (Shaka/VS, tithi, Agni), bill. Only typed addresses stay in Latin (by design). Product descriptions machine-translated, with some odd wording (see L-01) |
| L-03 | Farm pages in Marathi | Working | 18 farm pages in Marathi (dashboard, cattle list/form/profile, records, breeding form, import, tasks, Milk today, orders, products, calendar, shop, profile): every label translated; only tags, names and typed data stay as typed. Calendar year table shows 'Chaitra चैत्र' (both scripts) in Marathi. First Marathi load of a page with new typed text takes several seconds (MyMemory) |
| W-01 | Visitor pages at 390px | Working | 390px: home, about, nakshatra (wheel becomes 27 cards in a grid), nakshatra/krittika, products, how-to-order, contact, login, register all fit (no sideways scroll); form buttons sticky at bottom |
| W-02 | Customer pages at 390px | Partly working | At 390px: shop, cart, orders, order, My milk calendar, settings, subscribe, profile, calendar, nakshatras fit; ☰ Menu opens and lists every item. My bill (/milk/bill) scrolls sideways: page 516px in a 372px view, caused by the absolutely-positioned .sr-only 'Actions' header (milk_bill.html:38) escaping .table-wrap (style.css:27,153 — wrap is not position:relative) |
| W-03 | Farm pages at 390px | Partly working | 390px: dashboard, cattle list/new/profile, records list/form, import, tasks, Milk (today), products, product form, calendar fit. Customer orders (/admin/orders) scrolls sideways (page 958px in 374px) and order page (/orders/3) 392px: absolutely-positioned .sr-only / .when-text inside .table-wrap escape it (same cause as My bill). ☰ menu works |

## Findings

### How the test was run (read before judging a row)
- Pages, links, buttons and forms were used in Chrome on the test branch only. Proof of the branch: the launcher checked `ep-fancy-truth` and that it differs from main, and the demo login `customer` worked (main has no such user).
- Pop-ups: `confirm()` and `window.print()` were replaced in the test tab only, as planned. Rows that depend on this say "Working (pop-up simulated)".
- About a third of the way in, Chrome stopped taking the tool's mouse clicks and typing now and then. A click arrived with no request on the server, and typing landed in no field. When that happened, the same real button or link was pressed from page JS (`button.click()` / `form.requestSubmit()`), and fields were filled from JS. These run the app's own handlers. A link with a query string sometimes needed this too. This is a limit of the tool, not an app bug.
- Server-side validation was tested by posting the same form with the browser's own checks removed, to see what the app accepts when the browser doesn't stop it.
- Phone width: Chrome would not resize the window, so each page was loaded in a 390 × 844 same-origin iframe, which gives it a real 390 px viewport for CSS.
- Exports were downloaded into Downloads and read with openpyxl. After several downloads Chrome stopped saving automatic downloads. The monthly-bills Excel was then read inside the page (unzipped there) instead.
- Totals were checked against read-only SQL on the test branch.

### UI with no functionality
None confirmed in both the browser and the code. Near misses:
| Page | Element | Role | What happens | file:line |
|---|---|---|---|---|
| Analytics | KPI tiles `href="#"` | admin | JS replaces `#` with a real link once the data loads, so they work in the browser; only without JS do they go nowhere | templates/analytics.html:4, static/analytics.js:130 |
| Users | "Remove" on a customer with orders / milk records | admin | Always refused ("…the account is kept. Untick 'Account active'") but the button is still shown | templates/users.html:28-29 |
| Website, Contact | Phone (tel:) / Email (mailto:) | visitor | Not shown at all because BRAND_PHONE / BRAND_EMAIL are not set in this .env; the page shows only the address | templates/site_contact.html:10-11 |
| Website, Products | "Our product list is coming soon." | visitor | Empty-state text when no product is active; not seen in the browser (8 products are active), so not reported as fake content | templates/site_products.html:21 |
| (no UI) | Old routes that only redirect: /milk/delivery, /milk/deliveries (GET), /admin/milk/requests, /admin/milk/complaints, /admin/milk/subscriptions(/<id>), /admin/milk/bills, /admin/milk/prices (GET); POST /milk/deliveries (bulk mark) has no form any more | – | Not visible UI; leftover routes | app.py:2848-3075 |

### Broken or partly working (details in the rows above)
| # | Page | Element | Steps | Expected | Actual | file:line | Severity |
|---|---|---|---|---|---|---|---|
| 1 | Cattle form | Tag / weight / birth date / mother checks | Post tag `gir-001 ` while GIR-001 exists; weight −5; birth 2030-01-01; mother = a bull | Refused | All saved: duplicate tag by case/space, negative weight, future birth (age "0 m", nakshatra computed, counted as a calf), bull as mother | app.py:942-978 | Medium |
| 2 | Record forms | Value checks | Milk −2 L, 999 L, date 2030; second Morning record for the same cow and day; feeding 0 kg; vaccination next due before date given; health type `=1+1` | Refused | All saved. Duplicate milk sessions double-count the dashboard and analytics; a dose due before its own date stays "Overdue" even after "✓ Given" | app.py:1125-1206 | Medium |
| 3 | Record form | Breeding without "pregnancy" | POST a breeding record without the pregnancy field | A message | 500 Internal Server Error (NotNullViolation) | app.py:1163 | Low (the form always sends it) |
| 4 | Product form | Value checks | Empty name; price −10, stock −5; category not in the list | Refused | All saved; an empty-named "Milk" product and a negative-price product appear in Milk settings / shop until hidden | app.py:2040-2060 | Medium |
| 5 | Shop | Add to cart | Qty 10 of butter with stock 4 | Refused at add | Accepted into the cart; refused only at checkout ("Not enough stock") | app.py:1856 | Low |
| 6 | My bill, Customer orders, Order page (390 px) | Page width | Open at phone width | No sideways scroll | Page scrolls sideways (bill 516 px, orders 958 px, order 392 px in 372 px): absolutely-positioned `.sr-only` "Actions" / `.when-text` escape `.table-wrap` | templates/milk_bill.html:38, templates/orders.html:26, templates/_order_date.html:7, static/style.css:27,153,198 | Medium |
| 7 | Dashboard (desktop 1536 px) | Breeding reminders | Look at a heat / pregnancy reminder | All buttons visible | "No" and "Not pregnant" are cut off at the card's right edge; the list scrolls sideways | templates/_breeding_reminders.html, static/style.css | Medium |
| 8 | Milk Today / Settings / Bills | Remove payment, Remove price, Stop milk | Click Remove / Stop | Ask first | Done at once with no confirmation, although it changes money or re-bills days | templates/milk_bill.html:68, templates/milk_farm_settings.html:26, templates/_milk_sub_card.html:42 | Low |
| 9 | Milk Today | Answering requests | Approve a request | Summary and screen-reader count update | Badge number updates but its screen-reader text stays "Waiting for an answer: 2"; "Tomorrow: 3 L" changes only after reload | static/app.js setWaiting (~line 296) | Low |
| 10 | My milk calendar | Month data | Open My milk / save a day | Fast | Each month.json takes about 4.3 s (dev server to Neon Singapore), "Loading…" after every save | app.py:2470 | Low |
| 11 | Whole app | Load | About 10 overlapping requests (my phone-width checks) | Slower pages | Pool of 5 connections exhausted: requests wait 30 s and fail with a bare 500 (PoolTimeout) on /orders, /cart, /orders/3 | app.py:74 | Medium |
| 12 | Website Nakshatra | Animal labels | /nakshatra/krittika | Buffalo shown as buffalo | Kali (Murrah buffalo) shown as "Cow", counted in "2 cows" | templates/site_nakshatra.html:20, services/nakshatra.py:71 | Low |
| 13 | Analytics | By breed chart; tile text | Click "By breed" | Readable labels | Row labels overlap; tiles show "+0 new · −0 stopped" | static/analytics.js | Low |
| 14 | Cattle export / template | Genetics | Export the register; download the template | Genetics columns | No breed purity / A2 / INAPH / registration columns in export, template or import | services/bulk_io.py | Low |
| 15 | Cattle list, Users | Count text | One result | "1 animal" / "1 account" | "1 animals", "1 accounts" | templates/cattle_list.html:25, templates/users.html | Low |
| 16 | Profile | Save with a wrong current password | Change phone + wrong current password | Nothing saved, or a clear note | Phone/address saved, password refused ("password not changed") | app.py:634-646 | Low |
| 17 | Tasks | Default tab | Open Tasks with 1 task in To assign only | Shows the waiting task | Opens on an empty "Submitted for review" tab | app.py:1508 | Low |
| 18 | Calendar | Month chip tooltip | Hover a month chip | Same dates as the page | Raw ISO "2026-12-09 – 2027-01-08" (page says ends 07 Jan) | templates/calendar.html:21 | Low |
| 19 | Records edit | Back to the list | Edit a record from a filtered list and Save | Back to the filtered list | Unfiltered list | app.py:1125 | Low |
| 20 | Dates | Formatting | Profile "Born", record tabs, users "Joined" | Same as elsewhere (01 Jun 2025) | Raw ISO 2022-03-15 | templates/cattle_profile.html, templates/records.html, templates/users.html | Low |

### Marathi, phone width, permissions
- **Marathi:** visitor, customer and farm pages (about 40) are fully translated. Only typed data (names, addresses, tags) stays as typed. Machine translation of product text is sometimes odd: "Set overnight in clay pots" → "…रात्रभर ठेवा" ("keep…"), "Masala chhaas" → "मसाला छास" (should be ताक), "500 g jar" → "500 ग्रॅमचे बरणी". The first Marathi view of new typed text takes several seconds. The calendar year table shows "Chaitra चैत्र" in both scripts. Delete confirmations are all in Marathi (e.g. 'ही नोंद हटवायची?'). Typed names are machine-translated as words when they look like words: the user name 'AUDIT Cust Two' is shown as 'ऑडिट ग्राहक दोन' in the remove-account confirm.
- **Phone (390 px):** everything fits except My bill, Customer orders and the order page (finding 6). The ☰ menu works and the nakshatra wheel becomes 27 cards.
- **Permissions:** visitors are sent to login with `next` (but no "please log in" message). Customers and staff get 403/404 on everything outside their role, by GET and by POST. Staff see no ₹ on Milk or the dashboard. CSRF is enforced. Analytics has no ← Back by design (app.py:290), unlike what the README says.

### Not tested
- V-10 phone/email links: BRAND_PHONE / BRAND_EMAIL not set in .env, so the links are not rendered.
- C-15 8:30 PM cutoff: skipped at the user's request (testing ended before 8:30 PM IST).
- Print output itself: only that `window.print()` is called and the @media print rules; nothing was sent to a printer.
- Machine translation quality beyond the samples above.

### Side effects of this test (all on the test branch or this PC)
- Test branch `ep-fancy-truth` was reset once and seeded; it now also holds the AUDIT-… animals, records, orders #3–#7, tasks, users `audit_cust2`, a removed `audit_staff`, milk changes, a payment, and hidden test products (AUDIT Ghee Test, AUDIT-NEG, AUDIT-CAT, AUDIT-EMPTYNAME).
- One photo was uploaded: `static/uploads/59b68ae7245ae439_audit-cow.png` (the folder `static/uploads/` was created by it; it is not tracked by git).
- Files saved in Downloads: milk-bill-customer-2026-12.xlsx, milk-delivery-2026-12-27.xlsx, milk-production-2026-12-27.xlsx, health-records-2026-12-27.xlsx, cattle-register-2026-12-27.xlsx, cattle-register-template (3).xlsx, cattle-register-skipped-2026-12-27.csv, tasks-all-2026-12-27.xlsx.
- No app code, .env or git state was changed; nothing was committed or pushed.

## Fixes after the audit (2026-12-27, not committed)
Status after the fix; "Browser" is filled in by the final Chrome re-test.

### Step 0: migration 0011 (test branch only, through pytest)
- Unique index `milk_records_one_per_session (cattle_id, date, session)`. upgrade() stops with a message if
  duplicates exist and deletes nothing.
- `text_translations`: + manual, updated_by, updated_at. The primary key stays (source, lang); names go under
  lang 'mr-name', which the live code never reads. Checked: the live code (7f5898d) keeps working.

### Part 1: wrong data (audit rows K-07, R-06, S-03, C-02, D-06, findings 1, 2, 3, 5, 7)
| Item | What changed | Files | Tests |
|---|---|---|---|
| K-07 cattle | Tag unique ignoring case and spaces (form, edit, import); weight > 0; birth, purchase and A2 test dates not after today (India date); mother a female and not itself; father a male when his text is a tag in the register or the file, and not itself; blank values allowed. Message beside the field, typed values kept | services/checks.py (new), app.py cattle_form, services/bulk_io.py, templates/cattle_form.html, templates/_fields.html (new) | test_checks.py, test_validation.py |
| R-06 records | Choices from the list (a task's free-text vaccine kept); milk > 0 and ≤ MAX_MILK_LITRES_PER_SESSION (50); no future dates for things done; next due not before the date given; feed > 0; costs ≥ 0; a missing pregnancy gives "Choose the pregnancy status." (no 500) | services/checks.py, app.py record_form, templates/record_form.html | test_checks.py, test_validation.py |
| Milk duplicates | One record per animal + day + session: form (with a link to the saved record; an edit doesn't clash with itself), group entries (none saved), import (in the file and against the register). Two saves at once: the index refuses one, it rolls back and shows the message (409). An import refused by the index saves nothing | app.py _milk_taken, _save_records, import_confirm; services/bulk_io.py | test_validation.py |
| S-03 products | Name required, price > 0, stock ≥ 0, category from the list; message beside the field | app.py product_form, templates/product_form.html | test_checks.py, test_validation.py |
| C-02 cart | The whole cart for a product can't exceed its stock, on Add and on Update ("Only 3 of Ghee in stock; 2 already in your cart."); the checkout check stays | app.py cart_add, cart | test_validation.py |
| D-06 | A dose of the same vaccine for the same animal recorded on the same day (later id) counts as given; another vaccine or another animal doesn't | app.py _VACC_GIVEN_LATER | test_validation.py |
| Return addresses | New safe_local_url(): only addresses inside this app (also used by Add to cart's Referer) | app.py | Part 3 tests |
| Checkout, too little stock | Place order with too little stock (sold after it was added, or in the same instant): no order, no stock taken; back to the cart, which is cut to what is in stock (or the product taken out) with "Ghee: only 1 in stock, so your cart now has 1." and "Nothing was ordered yet. Check your cart and press Place order again." | app.py cart, _cart_cut_to_stock | test_validation.py (2 tests, 3 cases) |
| Unreadable values | Text in a number or date field: status 400 "Some values are not valid…" (as before) with the field marked; rule problems: 200 "Please correct the fields marked below." | app.py form_problem_status | test_app.py::test_bad_values_do_not_crash (unchanged) |

Existing tests changed (assertions unchanged, only how they set up data the new rules now refuse):
- tests/test_bulk_io.py::test_the_database_refusing_a_row_saves_none: three Morning milk rows for one cow on one
  day → three days no other test uses.
- tests/test_app.py::test_checkout_refuses_more_than_stock: the cart can no longer hold 99 (Add to cart refuses it),
  so the jars are added within the stock and the stock drops before Place order.

**Part 1 result: full suite 447 passed, 0 failed (43 min, test branch). The code tested also has Part 2's pool and
busy-page changes in app.py.**

### PoolTimeout during the Part 1 test runs (investigated)
- One full run failed with PoolTimeout at the setup of every module, starting with the first, before any Part 1 code
  ran. The next full runs with the same code had none.
- Test branch, pg_stat_activity / pg_locks while tests ran: no idle-in-transaction, no blocked sessions, no locks
  held; max_connections 901.
- tests/test_pool.py: every new path (form problems 200/400, the 409 race, an import refused by the index, an error
  inside a transaction, a connection dropped mid-save) gives its connection back clean (no open transaction).
- A stopped test run (piped or not) leaves no python.exe and frees its lock.
- Most likely cause: the pool could not get a working connection through Neon's pooler for a while (nothing was
  checked out). It can't be proven afterwards, so the suite now says so itself instead of failing slowly.
- Added to tests/conftest.py:
  - one run at a time: a session advisory lock on a direct (non-pooler) connection. A second run stops with
    "Another test run is using the test database (running for …)", tried for real;
  - the pool must connect within 20 s at the start, or the run stops with the last connection error;
  - the app's pool is closed at the end of the run.

Existing test changed: tests/test_bulk_io.py::test_the_database_refusing_a_row_saves_none imported three Morning
records for one cow on one day, which the new rule refuses. Its rows now use three different days; its assertions
are unchanged.

### Part 2: layout, stability, speed (audit rows W-02, W-03, D-09, C-10, findings 6, 7, 10, 11)
| Item | What changed | Files | Tests |
|---|---|---|---|
| W-02 / W-03, finding 6: sideways scroll at 390 px | `.table-wrap` is `position: relative`, and `.sr-only` and `.when-text` get `top:0; left:0`, so the hidden labels stay inside the table's own scroll box | static/style.css | test_ui.py::test_a_wide_table_never_makes_the_page_scroll_sideways |
| D-09, finding 7: reminder buttons cut off | Each reminder is a small grid: the text on top, then the buttons on their own line, wrapping when narrow. A reminder for one animal only (on its profile) is one column | templates/_breeding_reminders.html, static/style.css | test_ui.py::test_breeding_reminder_buttons_wrap_inside_their_card |
| Finding 11: pool runs out, bare 500 | See "Connection pool" below | app.py | test_pool.py |
| C-10, finding 10: calendar 4.3 s | My milk brings its first month inside the page (no second request); one query for "anything to settle?"; one round trip for the month's terms, pauses, requests, complaints, bill days and prices | app.py settle_deliveries, sub_month, calendar_month, milk_my; templates/milk_my.html; static/app.js | test_milk.py::test_my_milk_carries_its_first_month_with_fewer_queries (also the existing calendar = bill test) |
| Dashboard | Its own 10 reads go in one round trip (three count queries merged into one) | app.py dashboard, _task_rows_sql, _stage_counts_sql | test_dashboard.py::test_the_dashboard_sends_its_own_reads_together (the other dashboard tests unchanged) |

**Connection pool.** Cause and fix:
1. **Old code: a connection held during the translation call.** A Marathi page with new typed text kept its
   connection while it waited for the translation service (up to 12 s). The pool waited 30 s, then gave a bare 500.
2. **Fix: the connection is given back before the call, only when that is safe.** No transaction may be open, so
   nothing is unsaved and no lock is held. Otherwise the call is skipped and the next page translates the text.
3. **Load test found a second cause.** Many pages showing the same new text all called the service at the same
   moment, then all wanted a connection back together: 5 busy pages out of 20.
4. **Fix: a text already being translated is not sent again.** That page shows it as typed, and the next page
   shows it in Marathi.
5. **The pool waits 5 s (was 30 s), then shows a friendly page.** "The farm app is busy, please try again in a
   moment." (Marathi too), status 503 with Retry-After. Inline buttons get JSON.
6. **The pool size is unchanged (5).**
7. **Every request gives its connection back**, also after an error, clean (no open transaction). Reads that hit a
   dropped connection are repeated once, also the grouped reads.
8. **A temporary Neon problem needs no restart.**
   - No connection: the busy page in EN and MR, and the next request works.
   - A connection dropped in the middle of a save: busy page, nothing half-saved, and the next save works.
   - Every connection dropped at once: the app carries on.

Measured on this PC against the Neon test branch (dev server, Flask test client for the statement counts):

| Page | Before (7f5898d): statements, median | After |
|---|---|---|
| My milk (page + its month.json) | 10 + 11 in 2 requests, 879 + 934 ms | 11 in 1 request, 532–588 ms |
| month.json (next month) | 11, 934 ms | 10, 429–437 ms |
| My bill | 9, 773 ms | 8, 692–750 ms |
| Dashboard | 24, 2088 ms | 20, 951 ms |
| Milk Today | 17, 1456 ms | 16, 1430 ms |

Requests at the same moment (load script, logged-in, pool of 5):

| Case | Before (7f5898d) | After |
|---|---|---|
| Translations already saved, half EN/half MR: 10 | all OK, slowest 3.3–4.9 s | all OK, slowest 2.2–2.7 s |
| … 20 | all OK, slowest 4.8–5.4 s | all OK, slowest 3.9–4.4 s |
| … 30 | all OK, slowest 8.0 s | all OK, slowest 5.6–5.8 s |
| New Marathi text, translation service taking 12 s (stand-in, nothing sent): 10 | all OK, slowest 27.4 s | all OK, slowest 14.0–15.3 s (3 runs); one more run gave 5 busy pages (see note) |
| … 20 | all OK, slowest 28.7 s | all OK, slowest 13.4–14.2 s |
| … 30 | all OK, slowest 33.1 s | 28–29 OK, 1–2 busy pages, slowest 13.4–16.6 s |

- The longest any request held a connection in the traced runs: 1.7 s (Milk Today). Before, a Marathi page held it
  for the whole translation call.
- Note: one 10-request run (before the trace was added) had 5 requests time out together after 5 s. Four later runs
  with 10, two of them traced, had none. Most likely a slow moment of the Neon test branch; not proven.
- With 30 at once and a slow service the last pages wait more than 5 s and get the busy page. Before, they waited up
  to 33 s.
- The audit's bare 500 could not be reproduced with the old code in these runs: it needs translation calls slower
  than this stand-in. The cause above is the one the code shows.

New tests (tests/test_pool.py):
- the busy page in EN and MR, and the next request works;
- the JSON busy answer;
- a connection dropped during a save gives the busy page, and the next save works;
- the app carries on after every connection is dropped;
- the connection is given back during the translation call;
- inside a transaction the connection is kept and no call is made;
- a text already being translated is not sent again (one call, only the new text sent);
- a failed call leaves nothing marked as in flight.

**Part 2 result: full suite 447 passed, 6 failed (35 min, test branch, started 27 Dec about 23:53 IST). Not
committed, not pushed.**

The run crossed midnight in India (00:00 IST on 28 Dec). All 6 failures come from that:
- tests/test_app.py and tests/test_bulk_io.py set `T = date.today()` once, when the file loads (27 Dec).
- The app and the database (session time zone Asia/Kolkata) were already on 28 Dec.

| Test | Why it failed |
|---|---|
| test_app.py::test_dates_and_numbers_render | expects the badge "2026-12-27"; the page showed 28 Dec |
| test_app.py::test_order_then_cancel_returns_stock | confirms the order with delivery on `T` (27 Dec), which after midnight is in the past, so it is refused and the stock is not taken again |
| test_bulk_io.py::test_file_with_bad_rows | expects "health-records-skipped-2026-12-27.csv"; the file was named 2026-12-28 |
| test_bulk_io.py::test_cattle_export_opens_with_filters | the same, "cattle-register-2026-12-27.xlsx" |
| test_bulk_io.py::test_records_export_applies_filters | the same, "milk-production-2026-12-27.xlsx" |
| test_bulk_io.py::test_big_herd_totals_show_on_the_dashboard_and_record_pages | adds 600 days of milk from CURRENT_DATE − 1. After midnight that is 27 Dec, the day an earlier test in the file saved a Morning record for the same cow. Before 0011 this silently made a second record; the new unique index refuses it |

Rerun of tests/test_app.py and tests/test_bulk_io.py the same night, all on 28 Dec: **52 passed, 0 failed** (8 min), with the 6 tests above among them. The full suite has not yet had one green run with the Part 2 code.

### 28 Dec: the tests read today's date when they use it (the user's decision)
- tests/conftest.py: new `farm_today()`, the app's own India date, read when called.
- tests/test_app.py, tests/test_bulk_io.py, tests/test_tasks.py: the load-time `T = date.today()` is gone; each
  function that uses `T` sets it from `farm_today()` first. tests/test_customers.py and tests/test_ui.py:
  `date.today()` (the PC's date) → `farm_today()`. No assertion changed.
- test_big_herd_totals_show_on_the_dashboard_and_record_pages: its 600 days of milk and the 120.4 L day go to two
  animals of its own (BIG-1, BIG-2), so no other test's milk record can share a day and session. Same assertions.
- tests/test_pool.py::test_a_text_already_being_translated_is_not_sent_again: only the first page's call to the
  fake service waits; the second page's call (a new text) answered at once instead of sitting 10 s. Same assertions.

### 28 Dec full runs (test branch)
| Start (IST) | Result | Cause |
|---|---|---|
| 09:44 | 178 passed, 275 errors | The first schema reset lost its connection in the middle of the migrations ("server closed the connection unexpectedly"); app_module is session-wide, so every later test reported the same error |
| 09:47 | 178 passed, 275 errors | The same. A guarded reset just before (09:47:18) and six after it worked, also while holding the run lock |
| 09:53 | 451 passed, 2 failed | test_bulk_io: test_unknown_tag, test_new_animals_need_new_unique_tags got the busy page (503). Log: "discarding closed connection", then PoolTimeout with connections_lost 2, returns_bad 3, pool_size 4, pool_available 0: Neon had closed connections and the replacements took more than 5 s. The next tests worked without a restart |
| 10:29 | 451 passed, 2 failed | test_pool: the two new translation tests, right after the tests that drop every connection: PoolTimeout while the pool reopened connections (nothing held by the app: check() passed just before). A connection test at 11:00 took 17.9 s for the first connection, then 0.6–1 s each. test_pool.py alone then passed twice |
| **11:03** | **453 passed, 0 failed (30 min)** | |

**Part 2 result: full suite green, 453 passed, 0 failed (28 Dec, 11:03–11:33 IST, test branch).**

Neon test branch: connections were dropped or slow to open several times between 09:44 and 11:00 IST. Each time
the app showed the busy page (or a setup error) and the next request worked, without a restart. The "5 busy pages
out of 10" load result was not seen again: no load test ran today.

### Part 3: safety and small flows (on branch audit-fixes, not committed)
| Item | What changed | Files | Tests | Browser (test branch, desktop EN) |
|---|---|---|---|---|
| M-13, M-14, C-20: ask first | Remove payment, Remove price and Stop the milk say what will happen and wait for OK. The stop question names the date chosen in the form and the day before it, written like the page's dates (month names from the server, Marathi too). Cancel sends nothing, also on the inline sheet | static/app.js (form[data-confirm]), templates/milk_bill.html, milk_farm_settings.html, _milk_sub_card.html, app.py short_months, i18n.py | test_milk.py::test_remove_payment_remove_price_and_stop_ask_first | Stop on 20 Jan 2027: "Stop the milk from 20 Jan 2027? The last delivery day is 19 Jan 2027. Bills and payments are kept."; Cancel sent nothing |
| M-02: Today after an answer | Approve / Reject sends back the "Tomorrow" line, drawn by the same macro as the page (page_html), and the menu badge's screen-reader text with its number (waiting_text) | app.py milk_request_decide, _milk_top, _reply; templates/_milk_top.html (new), milk_farm_today.html; static/app.js | test_milk.py::test_an_answer_redraws_tomorrows_line_and_the_waiting_count (the existing exact-HTML check of the line unchanged) | Approve 3 L: "Tomorrow: 1 L" → "Tomorrow: 3 L" at once; badge "2, Waiting for an answer: 2" → "1, … 1" |
| M-10: balance after a payment | **Found: on a sheet the server draws on the page (?open=, where a sheet form comes back to), one Record payment was sent twice and saved two payments.** Each inline form is now bound once. The reply also refreshes the customer's balance in the Customers table beside the sheet | static/app.js inline(), app.py milk_payment_add, templates/milk_farm_customers.html | test_milk.py::test_a_payment_is_recorded_inline (now also checks the table cell), test_the_customers_table_has_each_balance_as_a_cell, test_ui.py::test_inline_forms_are_bound_once_and_a_confirm_runs_before_them | Before: ₹1,650 → ₹1,450 for one ₹100 payment (2 requests). After: 1 request, sheet and table ₹1,450 → ₹1,350 |
| C-27: profile | Everything is checked first; with a wrong current password, a short new password or a bad address nothing is saved, and the form comes back with what was typed and the problem beside its field. The details and the password are saved together | app.py profile, templates/profile.html, _address_fields.html, i18n.py | test_flows.py (3 tests) | (final Chrome check) |
| T-01, D-04: tasks | With no ?tab=, Tasks opens on the first tab with work: Submitted for review, To assign, Needs rework, Assigned; none: Submitted for review as before. The export follows the open tab. The dashboard tile links to /tasks | services/tasks.py first_tab_with_work, app.py _admin_task_filter, _task_counts, templates/dashboard.html | test_flows.py::test_tasks_open_on_the_first_tab_with_work | (final Chrome check) |
| R-04: record edit | The Edit link carries the list's own address; Save returns to the filtered list | templates/records.html | test_flows.py::test_a_record_edit_returns_to_the_filtered_list | (final Chrome check) |
| Return addresses | safe_local_url() also for login `next`, the language switch, cattle and record delete and the order status pages (Referer) | app.py | test_flows.py::test_safe_local_url (7 cases), test_login_language_and_deletes_never_send_you_to_another_site | |
| U-06: users | An account the server would refuse to remove (milk bills, orders) shows "Kept: milk bills" / "Kept: orders" with the reason in a tooltip, in place of Remove, on the list and the form. The server check stays | app.py _USER_KEPT_SQL, users, user_form; templates/users.html, user_form.html | test_flows.py::test_a_kept_account_says_why_instead_of_offering_remove | (final Chrome check) |
| P-01, V-12: login | A visitor sent to the login page sees "Please log in to continue." (not for inline buttons). After a wrong password the username stays and the cursor goes to the password | app.py login_required, login; templates/login.html | test_flows.py (2 tests) | (final Chrome check) |
| Busy log | The busy-page log line names the page, how long the request had run and the whole error chain (e.g. PoolTimeout <- OperationalError: server closed the connection unexpectedly), so the first error is recorded, not only the timeout | app.py db_busy, _error_chain | test_pool.py::test_the_busy_log_names_the_page_and_the_first_error | |

Existing test changed (stricter, not weaker): tests/test_milk.py::test_a_payment_is_recorded_inline checked the exact
set of the payment reply's page_cells; it now also expects the new `due-<customer>` key and checks its value.

**Busy page again, 28 Dec 11:38:38 IST, one user (me, in Chrome), GET /farm/milk/customers?open=1:** 503 after
about 25 s. Log: PoolTimeout, pool stats connections_lost 1, pool_size 2, pool_available 1, requests_waiting 0.
The first attempt most likely hung on a connection Neon had closed; the one retry then waited 5 s for a
replacement. The first error itself was not in the log, hence the new busy log line above. A probe right after
(requests after 0 to 120 s idle) answered 200 in 1.1–2.2 s every time, so it did not come back on demand. The next
request worked without a restart.

### Part 3 test runs (28 Dec)
On the Neon test branch, before the move:
| Start (IST) | Result | Real first error |
|---|---|---|
| 11:59 | 463 passed, 1 failed, 10 errors | test_analytics setup: the first schema reset lost its connection during the migrations. The failure was a bug in my new test (how it read data-months), fixed |
| 12:33 | 473 passed, 1 failed | the same test (it read the customer's /milk page; the stop form is on /milk/<id>/settings), fixed |
| 13:15 | 473 passed, 1 failed | test_scripts::test_alembic_downgrade_and_upgrade: "server closed the connection unexpectedly" during the migrations, through the pooler. PostgreSQL had not restarted (start time 11:54). The tests' resets and migrations now use the direct endpoint |
| 13:58 | 425 passed, 24 failed, 25 errors | All connection. 14:16:24 and 14:28:32: an open connection closed by the server ("server closed the connection unexpectedly"), page busy after 25–26 s. 14:17–14:19: new connections took about 68 s each to open (6 connections, 406.7 s, from the pool's counters; normal is about 0.3 s), so 39 setups and tests got PoolTimeout. 14:28:37–14:28:58: no new connection opened at all. 4 KeyError 'meera' only because the test that adds Meera had failed. No lock, deadlock or assertion about app behaviour |
| 14:34 (only the 5 failed files) | 107 passed, 1 failed | The earlier failures passed. The one failure: 14:50:40, an open connection closed by the server, page busy after 28 s |

- Windows: Modern Standby only at 09:35:02–09:35:40 (Wi-Fi back at 09:35:40). No sleep, wake, Wi-Fi, DNS or DHCP
  event after that, so nothing at the times of the failures.
- The tests use the app's 5 s pool wait. A 30 s wait would not have saved the 14:17–14:19 block (about 68 s per
  new connection), so the wait was not changed for the tests either.

### Tests moved to PostgreSQL on this PC (28 Dec)
- `pytest` now uses only DATABASE_URL_TEST_LOCAL. Before anything is dropped it checks that the host is 127.0.0.1
  or localhost and the database is cattle_test; otherwise, or when it is not set, it stops ("Nothing was touched").
  It never falls back to another database.
- `pytest --neon` runs on the Neon test branch (DATABASE_URL_TEST), refusing main's host. Kept for one last run
  before going live.
- The one-run-at-a-time lock works on the local database (tried: a second run stops at once).
- `seed_demo.py` (run by test_scripts) is pointed at the chosen test database for the run only; .env not changed.
- The local database built with the migrations matches schema.sql: 212 columns, 222 constraints, 54 indexes, nothing
  only on one side (scratch check: migrations into `public`, schema.sql into a scratch schema, compared, dropped).
- Local vs Neon settings: the same encoding (UTF8), sorting (C vs C.UTF-8, the same byte order) and extensions
  (plpgsql only). Different: version 18.4 vs 18.7; server time zone Asia/Calcutta vs Asia/Kolkata (the first
  migration sets Asia/Kolkata on the database, checked); DateStyle ISO, DMY vs ISO, MDY (dates are written ISO
  everywhere); lc_messages English_India.1252 vs C.UTF-8; max_connections 100 vs 901;
  idle_in_transaction_session_timeout 0 vs 5 min; default_text_search_config english vs simple (unused).
- README: how to set up and run the tests locally, and `--neon`.

**Part 3 result: full suite on the local database 474 passed, 0 failed, in 71 s (28 Dec 14:53–14:55 IST).
Not committed.**

### Part 4 and the extra items (28 Dec, on branch audit-fixes, not committed)
**Waits when Neon drops a connection.** Where the 25–26 s went: the pool checks each connection it hands out,
and no TCP time limits were set. A connection Neon had dropped silently waited for the operating system's own
TCP give-up (about 21 s on Windows, minutes on Linux), then the one repeated read waited up to 5 s more.
- New connection settings: `connect_timeout` 5 s, TCP keepalive (idle 10 s, probes 3 s apart), `tcp_user_timeout`
  5 s (Linux, as on Vercel).
- Measured with a proxy that keeps the connection open and passes nothing on: a page waited **90 s** (until the
  proxy answered again). TCP settings can't catch a server that stays connected but silent, so (user's decision)
  every database wait while a web request runs now has a limit: **8 s per statement, 15 s per page** (its one
  repeated read included). Then: 503 in **8.0 s**, and the next page works.
- How the limit works: `_LimitedConnection.wait()` (psycopg's own `timeout`) for every statement, pipeline, BEGIN,
  COMMIT and the pool's check. The connection is closed when the limit runs out, so it is never reused.
- Reads are repeated once only while the page has time left; saves never.
- A POST that had begun to change data and then lost the database says: "We could not confirm that this was saved.
  Please check before trying again." (EN + MR), never "nothing was saved".
- Scripts, migrations and the seed have no limit (no web request).
- Measured on two years of a large farm (Neon test branch: 292,000 milk records, 109,500 deliveries, 3,000 orders):

| Page | Total | Longest single wait |
|---|---|---|
| Milk records export, all | 41.5 s | 23.6 s |
| Import 5,000 animals (Excel), confirm | 48.8 s | 47.3 s |
| Import 5,000 milk rows (CSV), confirm | 15.4 s | 9.7 s |
| Analytics, custom 2 years / FY / year | 10.9–11.9 s | 4.6 s |
| Dashboard, Bills tab, Bills export | 4.7–6.2 s | 4.3 s |
| All other exports and pages measured | ≤ 3.1 s | ≤ 1.7 s |

  Only these routes get longer limits: record exports and import confirm 60 s a statement / 120 s a page;
  Analytics data 8 s / 30 s. A cut import saves nothing (one transaction; tested).
- **Longest a user can now wait:** an ordinary page about 15 s, then the busy page; Analytics 30 s; record exports
  and import confirm 120 s (Vercel's own function time limit may end those sooner).

**A payment is saved once (migration 0012, user's decision).**
- The column: `milk_payments.request_id`, nullable, with a unique index. The old code's insert still works after
  0012 (tested, also on the Neon test branch).
- Each payment form carries a one-time id.
- The same form sent again (double click, retry after a busy page, Back): one payment, "This payment was already
  recorded."
- The same id with changed details: nothing saved, and "A payment of ₹400.00 on 13 Jan 2027 was already saved from
  this form. The new values were not saved…" (EN + MR).
- Every inline answer brings a fresh id; a payment refused for a mistake is saved once when corrected.
- Two presses at the same moment: one payment.
- `form[data-once]` on POST forms that save: a second press while sending is ignored. The form works again after a
  cancelled confirm, Back (pageshow), or an inline answer, failure or 20 s timeout. Never on GET (search, filter,
  export) forms.

| Item | What changed | Files | Tests |
|---|---|---|---|
| V-07 Buffalo shown as Cow | Website nakshatra: Buffalo label (म्हैस) and 🐃; counts "1 cow · 1 buffalo"; dashboard wheel too | services/nakshatra.py, app.py, templates/site_nakshatra.html | test_nakshatra.py::test_a_buffalo_is_counted_and_named_as_a_buffalo |
| X-01 Genetics columns | Cattle export, template and import have Breed purity, Cross %, A2 status, A2 test date, A2 test lab, INAPH / Pashu Aadhaar no., Registration no.; checked as on the form; a blank stays blank; old files still import, animals already there untouched | services/bulk_io.py | test_bulk_io.py (2 tests) |
| Plurals | "1 animal", "1 account", "1 record", "1 row", "1 farm event", "1 day to go", in EN and MR (i18n.plural) | i18n.py, app.py, templates | test_ui.py, test_i18n.py |
| K-18, K-14, C-29 dates | Born, purchase date, record lists and tabs, Mark as given badges, users Joined: 05 Jan 2027; calendar chip tooltip with the real last day | templates, app.py | test_ui.py::test_no_raw_iso_date_in_the_text_of_the_main_pages |
| A-05 Analytics | "0 stopped" (no −0); By breed box grows with its legend | static/analytics.js, templates/analytics.html | test_analytics.py |
| F-06 Analytics Back | ← Back to the dashboard; tile links drawn by the server (_kpi_links) | app.py, templates/analytics.html | test_analytics.py |
| M-05 pincode | Shown once in the delivery list | templates/milk_farm_today.html | test_milk.py |
| Clean-up | Bulk POST /milk/deliveries removed (GET kept for bookmarks; its test now uses the per-row route, same assertions); static/uploads/59b68ae7245ae439_audit-cow.png deleted | app.py, tests/test_milk.py | test_milk.py |
| Marathi names | People, animals, cities and addresses written by sound (`|dn`, lang 'mr-name'): Google Input Tools, then local rules for that page only (not saved); 10-minute pause per service; Devanagari, phones, emails, links, pincodes, tags, numbers and short capitals kept as typed and never sent | i18n.py, app.py, templates | test_i18n.py (7 new or rewritten tests) |
| Marathi words page | /admin/translations (menu under Users): search, kind, correct or add; a correction is manual and never overwritten; "Clear automatic ones" keeps corrections | app.py, templates/translations.html, base.html | test_i18n.py::test_a_correction_is_kept_and_never_overwritten |
| Fixed meanings | Masala chhaas → मसाला ताक; Set overnight in clay pots. → मातीच्या भांड्यांत रात्रभर लावलेले दही. | i18n.py | test_i18n.py |
| Exports | Bill and delivery exports keep the text as typed | app.py | test_i18n.py::test_exports_keep_the_text_as_typed |
| C-15 cutoff | Milk Settings "Cutoff for tomorrow's changes" (12:00–23:30, 5-minute steps, error beside the field); every text, the calendar and the server use it | services/milk.py, app.py, templates | test_milk.py: 20:30 and 18:00 × before / at / after; 23:59 / 00:00 / 00:01; the form |

Existing tests changed for the new behaviour (no check removed):
- test_app.py: the vaccine badges and users Joined expect "05 Jan 2027" dates.
- test_vaccine_given.py: the ✓ badge date.
- test_bulk_io.py: "1 record" when there is one.
- test_nakshatra.py: "1 active animal without a nakshatra".
- test_analytics.py: Analytics has ← Back, and the tile links are in the page.
- test_i18n.py: the two translation tests now check names by sound (asked once, saved, never sent for meaning; Google
  down → local rules, not saved, paused).
- test_milk.py: the bulk-mark test uses the per-row route; the payment cells test expects the customer's table cell.
- test_bulk_io.py: the cut import test shortens the route's own limit.

### 28 Dec final runs (Part 4 code)
- Local `pytest`: **510 passed, 0 failed** (95 s); again after the browser fixes: **510 passed** (96 s).
- `pytest --neon`: 501 passed, 9 errors (16:12–16:48 IST). All 9 were test_analytics.py setup at 16:14:14: Neon
  closed the connection while the fixture saved its rows ("server closed the connection unexpectedly"). That file
  alone again on Neon: **20 passed**. So all 510 passed on the Neon test branch, one file rerun for the connection.
- Busy page seen once during the browser check: 17:00:18 IST, GET /farm/milk/customers. Neon gave no answer to a
  statement for 8 s (cut), the repeat had 0.5 s left after a slow new connection (cut): the friendly page after
  15.5 s, the same page worked when loaded again.

### Final browser check (Neon test branch, demo seed, Chrome; EN and MR; 390 px in an iframe and desktop)
Found and fixed during the check (tests rerun, 510 passed):
- the duplicate milk message said "a Evening": now "already has the Evening milk record";
- By breed on the desktop: the taller chart ran over the next card. It now puts its legend at the right on a wide
  chart, and its card grows on a narrow one.

## Final results: every audit item
| Item | Result | How checked |
|---|---|---|
| K-07, finding 1: cattle checks | Fixed | tests; Chrome: future birth date and weight 0 refused beside the fields, values kept, EN + MR |
| R-06, findings 2–3: record checks, breeding 500 | Fixed | tests; Chrome: 60 L refused; duplicate Evening record with link to the saved one |
| S-03, finding 4: product checks | Fixed | tests; Chrome: empty name, price −1, stock −5 refused beside the fields |
| C-02, finding 5: cart beyond stock | Fixed | tests; Chrome: "Only 4 of White butter (loni) in stock." |
| Checkout with too little stock | Fixed | tests (no order, stock unchanged, cart cut, Place order again) |
| D-06 same-day dose | Fixed | tests; Chrome: a same-day dose of the same vaccine ends the due (1 → 0) |
| W-02, W-03, finding 6: 390 px | Fixed | test; Chrome: 24 pages at 390 px, EN + MR, none wider than the screen |
| D-09, finding 7: reminder buttons | Fixed | test; Chrome: 5 buttons inside the card at 390, 768, 1024, 1366 px, EN + MR |
| Finding 11: pool runs out, bare 500 | Fixed | tests (busy page EN/MR/JSON, recovery, limits); load test; real busy pages recorded and recovered by themselves |
| Waits after a dropped connection (25–26 s) | Fixed | tests; proxy measurement 90 s → 8.0 s; longest wait about 15 s (Analytics 30 s, exports and import 120 s) |
| C-10, finding 10: calendar speed | Fixed | test; Chrome: My milk draws its month with no month.json request, page 0.83 s from the server |
| M-13, M-14, C-20, finding 8: ask first | Fixed | tests; Chrome: the three questions in EN + MR; Cancel sends nothing |
| M-02, finding 9: Milk Today after an answer | Fixed | tests; Chrome: "Tomorrow: 1 L" → "3 L" at once; badge text follows |
| M-10: balance after a payment | Fixed (also a double payment found) | tests; Chrome: one request, sheet and table balance updated |
| Payments saved once (0012) | Fixed | tests; Chrome: two presses and a resend → one payment; changed details refused; Back → works; a failed request → works again, saved once |
| C-27, finding 16: profile | Fixed | tests; Chrome: wrong password, nothing saved, error beside the field, typed values kept |
| T-01, D-04, finding 17: tasks tab | Fixed | tests; Chrome: opens on "To assign (1)"; dashboard tile → /tasks |
| R-04, finding 19: record edit back | Fixed | tests; Chrome: Save returns to /records/milk?session=Morning |
| Return addresses | Fixed | tests; Chrome: login next=//evil.example lands on this app |
| U-06: Remove for kept accounts | Fixed | tests; Chrome: "Kept: milk bills" in place of Remove |
| P-01, V-12: login | Fixed | tests; Chrome: "Please log in to continue." EN + MR; username kept, cursor on the password |
| V-07, finding 12: Buffalo as Cow | Fixed | test; Chrome: "1 cow · 1 buffalo", Kali "Buffalo" / "म्हैस", 🐃 |
| X-01, finding 14: genetics columns | Fixed | tests; the app's export and template have the 7 columns (read from the files) |
| Finding 15: "1 animals" | Fixed | tests; Chrome: "1 animal" |
| K-18, K-14, C-29, findings 18, 20: dates | Fixed | tests; Chrome: Born "07 Jun 2023"; no raw dates on the main pages |
| A-05, finding 13: Analytics | Fixed | tests; Chrome: "0 new · 0 stopped"; By breed readable (desktop and 390 px) |
| F-06: Analytics Back, tile links | Fixed | tests; Chrome: ← Back to the dashboard; 6 tiles with real links |
| M-05: pincode twice | Fixed | test; Chrome: "Kothrud, Pune - 411038" |
| L-01 and Marathi typed text | Fixed | tests; Chrome: names by sound (सुनीता देशमुख, रमेश पाटील, पुणे, गौरी, काली); phones, usernames, pincodes as typed; search keeps the English; exports keep the text as typed |
| Marathi words page | Added, then removed on 28 Dec (user's request) | tests; Chrome: a correction is saved, kept after "Clear automatic ones" (38 removed), shown in the menu |
| C-15: cutoff | Fixed (a setting) | tests at 20:30 and 18:00 incl. midnight; Chrome with the real clock: 17:00 → tomorrow locked and refused, 18:00 → open, texts EN + MR, bad time refused |
| Clean-up: bulk POST /milk/deliveries, audit photo | Done | test (POST gone, GET redirect kept); the photo deleted |
| V-10: contact links | Not a code bug | needs BRAND_PHONE and BRAND_EMAIL in .env / Vercel |
| V-15: email at sign-up | No change (user's decision) | email kept and searchable, nothing sends mail |
| K-11: sale/death details | No change | would need a migration; ask if wanted |
| S-02: products can't be deleted | No change, on purpose | keeps the order history |
| M-09: customer search and milk names | No change | the box says "Name, area or phone" |
| B-01, D-01, A-03 | No change, by design | as in the plan |
| Not tested in the browser | — | the busy page was not forced on purpose (tests cover it; it appeared for real at 17:00:18 and recovered); print output only through @media print; Google Input Tools quality beyond the samples |

**28 Dec, after going live:** the Marathi words page (/admin/translations) was removed at the user's request: its
menu item, route, template, texts and its own test. Its address now gives the normal 404 page (tested for admin and
staff). Everything else stays: the language switch, automatic Marathi for pages and names, and the text_translations
table with all its columns. A row marked `manual = TRUE` in the database is still never overwritten (tested).

## Continue here tomorrow
**Finished (Parts 1 and 2 committed to branch `audit-fixes` on 28 Dec; not on main):**
- Step 0: migration 0011 (unique milk index, text_translations manual/updated_by/updated_at). Run only on the test
  branch, through pytest. **Main is not migrated.**
- Part 1: wrong data (table above).
- Part 2: layout, stability, speed (table above).
- UI_AUDIT.md: the Part 1 and Part 2 results above.

**Part 3 (safety and small flows): done on `audit-fixes`, not committed** (table above).

**Part 4 (wording, export, clean-up, Marathi, cutoff), connection limits, payments once: done on `audit-fixes`, not
committed** (tables above). The final browser check is done. Waiting for the user's word to commit.

**Main, when the user decides (not done by Claude):**
1. A Neon backup branch of main.
2. Read-only duplicate milk check (must return no rows; fix by hand if it does):
   `SELECT c.tag_no, m.date, m.session, COUNT(*) FROM milk_records m JOIN cattle c ON c.id = m.cattle_id
   GROUP BY 1, 2, 3 HAVING COUNT(*) > 1;`
3. `alembic upgrade head` on main: 0011, then 0012 (run against the direct endpoint, not the -pooler one).
4. Push the new code straight after (it needs both migrations).
5. The Marathi name clean-up on main (old automatic meaning rows of names, cities and addresses; corrections kept):
   `DELETE FROM text_translations t WHERE t.lang = 'mr' AND NOT t.manual AND (t.source IN (SELECT full_name FROM
   users) OR t.source IN (SELECT name FROM cattle WHERE name IS NOT NULL) OR t.source IN (SELECT city FROM users WHERE
   city IS NOT NULL) OR t.source IN (SELECT address FROM users WHERE address IS NOT NULL) OR t.source IN (SELECT
   address FROM milk_subscriptions) OR t.source IN (SELECT address FROM orders WHERE address IS NOT NULL));`
6. A live check of the site (login, My milk, a payment, a Marathi page).

**The user's decisions:**
- Milk duplicates: app checks plus the DB unique index.
- Marathi:
  - show everything in Marathi; names by sound, meaning for notes, products and descriptions;
  - identifiers never sent;
  - display only: DB, forms, exports and search keep the original;
  - lang 'mr' / 'mr-name', primary key unchanged.
- Cutoff from Milk Settings, tested with two times.
- D-06: same animal and same vaccine only.
- Not code bugs, no change: V-10, V-15, K-11, S-02, M-09, B-01, D-01, A-03.
- Main, later, in this order (not done by Claude):
  1. read-only duplicate milk check;
  2. migration 0011 on main;
  3. push the new code straight after;
  4. the Marathi name clean-up SQL.
- 28 Dec:
  - tests read today's date (India time) when they use it, not once at file load;
  - keep the 5 s pool wait;
  - Vercel checked by the user: DATABASE_URL has no Preview value;
  - one commit and one push of Parts 1 and 2 to a new branch `audit-fixes` (not main) after a green full suite;
  - Part 3 on `audit-fixes`, not committed or pushed.
  - keep the 5 s pool wait in the tests too (30 s would not have helped);
  - the tests run on PostgreSQL 18 on this PC (cattle_test); Neon only with `pytest --neon`.
- 28 Dec, Part 4:
  - payments saved once with migration 0012 (request_id, nullable, unique);
  - an 8 s statement and 15 s page time limit (longer only for record exports, import confirm and Analytics,
    as measured);
  - a save that loses the database says "could not confirm", never "nothing saved".

**Open problems:**
- The Neon test branch dropped connections or opened them slowly many times on 28 Dec (09:44 to 14:50, above).
  The app then shows the busy page and recovers by itself, but users on the live site would see it too if main
  behaves the same; worth watching after going live (the busy log line now names the first error).
- One 10-request load run had 5 busy pages, not seen again in 4 runs (Part 2 note).
- With 30 requests at once and a slow translation service, 1–2 pages get the busy page after the 5 s wait. By
  design; the user keeps 5 s.
- The audit's original bare 500 was not reproduced with the old code (its cause is fixed in code and tested).
- Vercel builds a preview of any pushed branch; the user confirmed DATABASE_URL has no Preview value, so a preview
  can't reach a database.
- The page code itself runs no migration: no vercel.json, no workflow, no build script, and start-up only reads.

**Test rules:**
- Only the test branch (DATABASE_URL_TEST, host ep-fancy-truth). The guard checks that the target equals
  DATABASE_URL_TEST, its host differs from main, and it contains ep-fancy-truth.
- Never main (ep-cold-salad, real data) or Vercel. Never edit .env. Never print connection strings.
- pytest wipes the test branch. One run at a time (advisory lock in conftest). Never pytest and browser testing at
  the same time.
- `pytest` runs on the local cattle_test database (DATABASE_URL_TEST_LOCAL, 127.0.0.1/localhost only);
  `pytest --neon` on the Neon test branch, for one last run before going live. Never main.
- Don't edit app.py strings or templates during a run (test_i18n reads app.py from disk; templates load late).
- The tests read the date when they use it, so a run may cross midnight; check India time with Python (Git Bash
  `TZ=Asia/Kolkata date` prints UTC).
- No real emails, SMS or payments.
- Every behaviour change gets a test; never weaken an existing test.
- New text in English and Marathi; same design.
- Ask before any new migration.
- No commit or push without the user's word.
