# UI consistency report

Checked on 28 Dec 2026. **Both parts of the fixes are done. All 45 problems and the three new ones (N1 to N3) are fixed.** Part 1 is commit `2675ef2` on branch `ui-fixes`. Part 2 is the commit after it, on the same branch. The final result is in section 8; section 7 is the result after Part 1.

Sections 1 to 6 show the app as it was before the fixes. Line numbers there are the old ones.

- **Database:** Neon test branch, with made-up UITEST rows. They are still there, so fixes can be checked on the same pages. `pytest --neon` wipes them.
- **What was checked:** 61 page addresses in 124 states (normal, empty, long text, error, open menu or popup), in English and Marathi, at 1920, 1366, 768 and 390 px. The main forms were also checked at 125% zoom.
- **Pictures:** `C:\Users\niran\cattle-app-ui-pictures`. The folder `high-problems-before` has the pictures named below, and `part1` has the before/after pictures.

## 1. Summary

### Shared causes

Six causes explain most of the problems. "Pages" means different page addresses.

| Cause | Pages | Problems | The fix |
|---|---|---|---|
| **A. The Save bar sticks to the bottom, with no space kept for it** (`static/style.css:178`) | 25 | 1, 3 | Add `scroll-padding-bottom`. Let the bar stick only on long forms. |
| **B. The top menu and the table heading row stick, with no space kept for them** (`static/style.css:33` and `:158`) | 38 | 2 | Add `scroll-padding-top` for the page and for scrolling tables. |
| **C. Links in tables never wrap, and wide tables have no phone layout** (`static/style.css:161`) | 22 | 4, 6, 7, 16, 17, 18 | Let links wrap. Use the phone cards from the Milk pages for the other lists. |
| **D. Forms stop at 1100 px inside a 1712 px card** (`static/style.css:175`) | 24 | 11 | One rule: 2 columns on the full width, 3 columns on wide screens. |
| **E. Each form writes its own labels, hints, `*` and errors** (only five forms fully use `_fields.html`) | 16 without `*`, 9 with errors only at the top | 12, 13, 14, 15, 32 | One shared field piece in `_fields.html`, used by every form. |
| **F. Buttons, filters and headings have no fixed standard** | most pages | 21 to 28, 34 to 36 | Use the standard in section 5. |

I tried two of these fixes in the test browser only:

- **A and B:** with `scroll-padding`, no field was hidden any more on Add animal (1920, 1366 and 390 px) and New task (1366 px).
- **C:** with wrapping links, Milk bills and the dashboard no longer ran sideways. The Tasks table went from 273 px too wide to 3 px.

### Count

| Severity | Problems | Meaning |
|---|---|---|
| High | 10 | Something is hidden, cut off or cannot be used |
| Medium | 20 | Clearly out of line or confusing |
| Low | 15 | Small visual difference |

### High problems and their pictures

| No. | Problem | Picture |
|---|---|---|
| 1 | The Save bar hides the field you are in | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-key-cattlenew-1920-down.png` |
| 2 | Going back with Shift+Tab, the field is under the top menu | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-key-cattlenew-1366-up.png` |
| 3 | Cart on a phone: the Place order bar hides the address box | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-cart-en-390.png` |
| 4 | Milk bills on a tablet: the payment button and form run off the screen | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-pay-en-768.png` |
| 5 | Import check: the "Problems" column is out of view | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\admin-en-import-preview-1366.png` |
| 6 | Dashboard: a very long task title makes "Tasks this week" look empty | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-d-Tasks-long-1366.png` |
| 7 | Dashboard on a phone: "✓ Given" is cut off | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-d-Coming-nolong-390.png` |
| 8 | Order page on a phone: the date box runs out of its card | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-order-en-390.png` |
| 9 | Calendar on a tablet: Agni times run out of their day box | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-cal-mr-768.png` |
| 10 | Analytics on a tablet in Marathi: the date popup runs off the screen | `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\admin-mr-analytics-custom-768.png` |

### Your three examples on New task, measured at 1920 px

| Example | Measured |
|---|---|
| "Item" box lower than "What" | 29.6 px lower |
| Empty space on the right | 574 px |
| Save bar over "Assigned to" | 29 of 46 px covered when the window is 700 px high. Picture: `C:\Users\niran\cattle-app-ui-pictures\high-problems-before\proof-task-assigned-1920.png` |

## 2. All problems

"All" under Screen means all four widths. EN is English, MR is Marathi. CSS line numbers are in `static/style.css`. Template names are in `templates/`.

| No. | Page | Screen | Language | Role | Problem | Severity | Cause | Suggested fix |
|---|---|---|---|---|---|---|---|---|
| 1 | 25 pages with a Save bar: animal, record, task, product, user, profile, register, milk and cart forms | All | Both | All | The Save bar covers fields. With the Tab key, the field you are in can be fully hidden. Add animal at 1920×950: Status 46 of 46 px, Photo 44 of 44 px. | High | style.css:178 | Add `scroll-padding-bottom: 90px`. Stick the bar only on long forms. |
| 2 | 38 pages | 768 to 1920 | Both | All | Going back with Shift+Tab, the field is hidden under the top menu (109 px high at 1920). In long lists, Edit and Delete hide under the heading row. On the website, the name of the chosen nakshatra is hidden under the menu at 1366. | High | style.css:33, :158 | Add `scroll-padding-top`: 130 px for the page, 80 px for scrolling tables |
| 3 | Cart | 390 | Both | Customer | The bar is 134 px high because it also holds a long sentence. It can hide the whole Delivery address box. | High | cart.html:27, style.css:178 | Move the sentence above the bar. Do not stick the bar here. |
| 4 | Milk bills | 768 and 390 | Both | Admin | A name of 25 letters or more pushes the table out of its card. With a 30-letter name in English, the page is 37 px too wide at 768, and the payment button and form are cut. At 390 it starts at about 40 letters. | High | style.css:161, milk_farm_bills.html:17 | Let the name wrap |
| 5 | Import, check step | All | Both | Admin, staff | The red rows say something is wrong, but the "Problems" column with the reason is the last one and out of view. The table is 244 px too wide at 1920 and 638 px at 1366. | High | import_preview.html:17-25 | Put "Problems" right after "Row", and leave out empty columns |
| 6 | Dashboard, Tasks, animal page | All | Both | Admin, staff | Long task titles do not wrap. On the dashboard at 1366, the buttons start to go out of view from about 45 letters. With my very long test title and 12 animals, one row is 594 px high and the card looks empty. | High | style.css:161, :163, _task_table.html:14, :18 | Let the title wrap, align rows to the top, show "12 animals" in place of 12 tags |
| 7 | Dashboard, "Coming up" | 390, and 1366 with a long tag | Both | Admin, staff | "✓ Given" is cut off at the right edge, 24 px at 390 with normal data | High | dashboard.html:71-76, style.css:161 | On phones, put the button on its own line |
| 8 | Order page, status form | 390 | Both | Admin, staff | The date box runs about 20 px out of its card, and the page scrolls sideways by 3 px (EN) or 5 px (MR) | High | _order_date.html:5-9, style.css:201-208 | Add `flex-wrap: wrap` to `.delivery-date` |
| 9 | Calendar | 768 | Both, worse in MR | Admin, staff, customer | Agni times are wider than the day box. They are cut off or run over the next day. In MR the page also scrolls sideways by 6 px. | High | style.css:309 (no wrap), :286 (7 columns down to 701 px) | Let the times wrap, and use the one-column layout below 900 px |
| 10 | Analytics, date popup | 768 | MR | Admin | The popup runs 52 px off the screen, so the "To" date is cut | High | style.css:708 (`left: 0`) | Open it to the left when it is near the right edge |
| 11 | 24 pages with forms | 1920, 1366 | Both | Admin, staff, customer | Fields stop at 1100 px and leave 574 px empty at 1920 and 180 px at 1366. Register uses 640 px and login 440 px. | Medium | style.css:175, register.html:3 | See section 5 |
| 12 | New task, Edit task | All | Both | Admin | Hints sit on their own line between label and box, so boxes in one row are 29.6 px apart | Medium | style.css:180, task_form.html:9, :12, :22 | Put every hint below its box |
| 13 | New task, Edit task | All | Both | Admin | The "Whole herd" tick box sits above its text. Everywhere else it is beside the text. | Medium | task_form.html:21 has no `check` class | Add `check` |
| 14 | 16 pages, for example users, profile, login, import and milk forms | All | Both | All | Required fields have no `*`, but animal, record, product, task and register forms do | Medium | user_form.html:6, :7, :14, login.html, profile.html, _milk.html:14, milk_subscription_form.html:11-15 | Shared field piece adds the `*` |
| 15 | Staff, task, register, login, cart and milk subscription forms (9 pages) | All | Both | All | The error is only at the top and the field is not marked. Animal, record, product and profile forms mark the field. | Medium | app.py:1015-1051 and :2017-2084 use `flash` only | Use `field_errors` everywhere |
| 16 | Animals, records, orders, products, users, tasks (lists) | 390 and 768 | Both | Admin, staff | Lists scroll sideways and hide Edit, Remove and Save. Milk pages show one card per row instead. | Medium | style.css:155-157; cards only for `.farm-list` (:636-653) | Use the same phone cards for all lists |
| 17 | All tables with links or buttons | 768 to 1920 | Both | All | Text in one row is not on one line: cells with links are centred, the others start at the top. Milk bills: 7 px. Tall rows: much more. | Medium | style.css:149, :163 | Align all cells the same way |
| 18 | Milk bill, Users | 390 | Both | Admin, customer | A narrow column wraps "A2 Gir cow milk" onto 4 lines, and the table still scrolls sideways | Medium | milk_bill.html:36 and below, users.html | Phone cards, as in no. 16 |
| 19 | 12 pages with "Back to top" | 390 | Both | Admin, staff | The "Back to top" button covers buttons in the list | Medium | style.css:269 | On phones, show only a small round arrow, and keep space at the end of the page |
| 20 | Add staff member, New task | All | Both | Admin | After an error, everything you typed is gone. For example, when the username is taken. | Medium | user_form.html:6-17, task_form.html:8-26 read only the saved values | Fill the form again from what was sent |
| 21 | Every page with the full menu | 1920 (farm), 1366 (customer) | EN | Admin, customer | The menu breaks into two uneven, centred lines. For a customer, only "Calendar" is on line 2. | Medium | style.css:40; the long menu gets its own row only from 1101 to 1700 px (:377) | Raise the limit to 1950 px, and give the customer menu less space |
| 22 | Milk settings | 768 to 1920 | Both | Admin | The price box is 56 px high and the date box beside it 46 px, so the labels are 10 px apart | Medium | style.css:680 | Same height for both |
| 23 | Milk settings, after an error | 1366 | Both | Admin | The Save button drops beside the error text, not beside the box | Medium | style.css:188 | Put errors below the row |
| 24 | Milk bills, top row | 768 to 1920 | Both | Admin | The Excel button is 12 to 14 px lower than Show | Medium | style.css:610 and :519 (12 px margin below the month row) | Remove the margin inside `.farm-tools` |
| 25 | Filters | All | Both | Admin, staff | Milk customers has no card around its filter and no count. The button is called Filter, Search or Show. Only Users and Orders have Clear. | Medium | milk_farm_customers.html:8-11, products.html:6, users.html:13-14, orders.html:21-22 | One filter bar for all lists |
| 26 | Milk customers, customer sheet | 768 to 1920 | Both | Admin | The status words in the calendar are cut ("Deliver…", "Under …") | Medium | style.css:549-550 | Show only the icon here. The key below explains it. |
| 27 | Milk pages and other pages | All | Both | Admin, staff, customer | Different words for the same thing: "Excel" and "Export to Excel", "Accept" and "Approve", "Remove" and "Delete" for an animal | Medium | milk_farm_today.html:25, :37, milk_farm_bills.html:14, cattle_list.html:43, cattle_profile.html:11 | One word for each action |
| 28 | Profile, milk subscription, Start a subscription | All | Both | All | There is no Cancel button. Animal, record, task, product and user forms have one. | Medium | profile.html:17, milk_subscription_form.html:18, _milk_subscribe.html:35 | Add Cancel |
| 29 | Analytics, Herd box | 768 to 1920 | Both | Admin | "Milking 1 · Pregnant 15 · Dry 0 · …" is cut, so Heifers and Calves are missing. The chart below does show them. | Medium | style.css:726 | Allow two lines |
| 30 | Order page, status form | All | Both | Admin, staff | "Status" is beside its box, "Expected delivery" is above its box | Medium | order_detail.html:15-17 | Put all labels above |
| 31 | Shop and website products | All | Both | All | Category and "Out of stock" badges stretch over the whole card. Everywhere else a badge is as wide as its text. | Low | style.css:277 | `align-self: flex-start` for badges |
| 32 | Add animal, Edit animal, Import | 768 to 1920 | Both | Admin, staff | The file box is 43.6 px high, the others 46 px. The Nakshatra hint is below its box, but other hints are inside the label or above the box. | Low | style.css:186, cattle_form.html:22 | See section 5 |
| 33 | Milk bills, payment form | All | Both | Admin | The Amount box is 130 px wide, the other boxes fill the row | Low | style.css:669 | Full width |
| 34 | All | All | Both | All | Main headings are 28 px, but 22 px on the dashboard and Analytics. Section headings use 14, 16, 17, 20, 21 and 22 px. | Low | style.css:74-75, :112, :278, :659 | See section 5 |
| 35 | All pages with a heading | All | Both | All | The page title jumps up or down by up to 12 px (183 to 195 px from the top) between pages | Low | style.css:74, :76-77; some pages have no `page-head` | Use `page-head` on every page |
| 36 | All | All | Both | All | Buttons in the same place have different heights: 46 px, 44 px (`sm`), 34 px on the dashboard and Analytics with a mouse | Low | style.css:225, :110 | Two sizes only |
| 37 | Milk today, Users | 768 to 1920 | EN | Admin | The grey help text is cut: "Remark for the customer" and the Users search box | Low | style.css:623, users.html:10 | Wider box or shorter text |
| 38 | Shop | All | Both | Customer | The title and the Cart button are not on one line, and the two messages below have different shapes | Low | shop.html:3-5, style.css:204, :533 | Use `page-head` and one message style |
| 39 | Cart | 390 | Both | Customer | "Update quantities" and Remove are inside the box that scrolls sideways | Low | cart.html:8-18 | Move the button out of the scrolling box |
| 40 | Milk subscription forms | All | Both | Admin, customer | Framed groups have a darker label than the other fields. The round option buttons are blue, not brown. The litres − and + buttons are 48 px high beside 46 px boxes. | Low | style.css:517, :187, :574 | Same label colour, `accent-color` for round buttons too, 46 px |
| 41 | Start a subscription | All | Both | Customer | The title says "Add another kind of milk", the path above says "Start a milk subscription" | Low | milk_subscribe.html:4, app.py:656 | One name |
| 42 | Calendar | 390 and 768 | Both | Admin, staff, customer | No space between the year buttons and the month buttons | Low | calendar.html:12 and below | Add the normal 14 px |
| 43 | Pages with a long path | 390 | Both | All | The path drops below Back and can start with "›" | Low | _pagebar.html | Shorten the last part on phones |
| 44 | Edit user | 390 | EN | Admin | A very long name in the title runs 5 px off the page | Low | user_form.html:3 | `overflow-wrap: anywhere` for headings |
| 45 | Add product, Edit product | All | MR | Admin, staff | The grey help text in Unit stays in English | Low | product_form.html:10 | Mark it for translation |

## 3. Problems by shared cause

**A. Sticky Save bar.** Problems 1 and 3. The bar is drawn over the form, and the browser does not know that the space under it is hidden.

**B. Sticky top menu and heading rows.** Problem 2. The same thing happens at the top. On phones the top menu does not stick, so it is fine there.

**C. Tables.** Problems 4, 6, 7, 16, 17, 18 and 39. One rule stops every link in a table from wrapping, and another centres only the cells with links. The Milk pages already have good phone cards that the other lists do not use.

**D. Form width.** Problem 11.

**E. Fields written by hand.** Problems 12, 13, 14, 15, 20, 23, 30, 32 and 45. Only the animal, record, product, profile and milk cutoff forms use `_fields.html`.

**F. No fixed standard for buttons, filters, headings and words.** Problems 22, 24, 25, 27, 28, 33 to 38, 40 and 41.

**Single problems, each with its own fix.** Problems 5, 8, 9, 10, 19, 21, 26, 29, 31, 42, 43 and 44.

## 4. Pages checked

Every page below was checked in English and Marathi at all four widths, unless it says otherwise.

### Visitor

- Home, About us, Nakshatra cattle, one nakshatra, Our products, How to order, Contact
- Login and login error, Register and register error
- Phone menu (768 and 390), page not found

### Customer

- Shop and one category, cart (empty, filled, error), My orders, one order
- My milk, popup for a past and a future day, Milk settings with all four parts open, Start a subscription and its error, My bill
- Calendar, 27 Nakshatras, profile and its error, phone menu, "no access" page, home

### Admin and staff

- Dashboard and its two menus, Records menu, Shop menu, phone menu
- Animals: list, page 2, empty search, one stage, add, add with errors, edit, profile, profile with long text
- Health, Vaccinations, Feeding, Breeding, Milk production: list, add, add with errors, edit. Also an empty list, and Add vaccination opened for one animal.
- Import: start, wrong file, check step, result
- Tasks: every tab, task page in every status, a havan task
- Orders: list, page 2, empty search, one status, long order, confirmed order
- Products: list, empty search, add, add with errors, edit
- Milk today, with "Not delivered?" open
- Shop, empty cart, calendar, 27 Nakshatras, profile and its error, page not found, home

### Admin only

- Analytics and its date popup
- New task, task error, edit task
- Users: list, empty search, add, error, edit (customer, staff, removable), reset password error
- Milk: Customers, empty search, customer sheet, sheet with forms open, Bills, last month, payment form, Settings, price history, error
- New milk subscription and its error, one customer's bill

### 125% zoom

Add animal and its errors, Add health record, Add breeding record, New task, Add product, Add staff member, Profile, New milk subscription, Start a subscription, Cart, Login, Register. The same problems showed as at 100%, and no new ones.

### Not checked

| What | Why |
|---|---|
| Phones and tablets with real touch | Measured in desktop Chrome at those widths. Dashboard buttons are 44 px on touch screens, not 34 px (`static/style.css:110`). |
| Firefox, Safari and Edge | Only Chrome was used |
| Print and PDF views | Not part of this check |
| Excel downloads, language switch, log out | They have no page of their own |
| Old addresses under `/admin/milk/` that only send you to the new Milk pages | They show the pages checked above |
| A customer with no milk subscription, no orders, or an empty shop | The test customer already has these |
| The "Are you sure?" boxes | The browser draws them, not the app |
| Uploading a photo | It would write a file into `static/uploads` |
| The server error page (500) | It needs a real crash |

### Not checked in Marathi

- "Test product" (the description of the UITEST products) stayed in English. It is test text, so it is not counted as a problem.
- Addresses and notes inside form boxes show what was typed, as they should.

## 5. Proposed standard

| Item | Standard |
|---|---|
| Form width | Forms fill their card. One column up to 899 px, two up to 1499 px, three from 1500 px. Long text boxes use the full row. Login stays 440 px and Register 640 px, set in the CSS file. |
| Space in forms | 14 px between rows, 20 px between columns |
| Label | Always above the box, 16 px, grey. `*` right after the text when the field is required. |
| Hint | Always below the box, small and grey |
| Error | Message at the top, and red text below the box in place of the hint. What was typed stays. |
| Tick boxes | Always beside their text (`check` class) |
| Boxes | 46 px high, also for files, dates, prices and litres |
| Buttons | 46 px, and 44 px inside tables and toolbars. 34 px only on the dashboard and Analytics with a mouse. |
| Order of buttons | Main action first, then Cancel. Delete or Remove at the far right, in red. |
| Words | Save, Cancel, Filter, Clear, Export to Excel, Approve, Reject. "Delete" when data is lost, "Remove" when it is only taken off a list. |
| Save bar | Normal bar at the end of the form. It sticks only on the animal form. Only buttons in it, no sentences. |
| Sticky parts | Space is always kept for them with `scroll-padding` |
| Headings | Page 28 px, section 21 px, card 18 px. Dashboard and Analytics may keep their smaller sizes. |
| Page title | Always in `page-head`, with buttons on the right |
| Filter | Always in a card: fields, Filter, Clear, then the count |
| Tables | All cells start at the top, text and links wrap, numbers on the right. Wide lists show one card per row up to 1100 px, the others when their own box is narrow (phones). |

## 6. Fix plan

Each step is small and can be checked and committed alone.

| Step | What | Solves | Files |
|---|---|---|---|
| 1 | Shared CSS for sticky parts: `scroll-padding`, and the bar sticks only on the animal form | 1, 2, 3 | style.css, cart.html |
| 2 | Shared CSS for tables: links wrap, cells start at the top | 4, 6, 17, 44 | style.css, _task_table.html |
| 3 | Single High problems: import check, "✓ Given", order date, calendar, Analytics popup | 5, 7, 8, 9, 10 | import_preview.html, dashboard.html, style.css |
| 4 | Form width and box heights | 11, 22, 24, 32, 33, 36, 40 | style.css, register.html, cart.html |
| 5 | Shared field piece, used first in the task and user forms, then in the others. Typed values stay. | 12, 13, 14, 15, 20, 23, 28, 30, 45 | _fields.html, form templates, app.py |
| 6 | Phone cards for all lists | 16, 18, 19, 39 | style.css, list templates |
| 7 | Menu, filters, words, headings and the small rest | 21, 25, 26, 27, 29, 31, 34, 35, 37, 38, 41, 42, 43 | style.css, templates |

Steps 1 to 3 solve all ten High problems.

**Decided:** the Save bar sticks only on the animal form. On all other forms it sits at the end.

## 7. Result of Part 1

**19 of the 45 problems are fixed**, with all 10 High ones among them. The staff form part of problem 20 is also done. The rest is for Part 2.

Before/after pictures: `C:\Users\niran\cattle-app-ui-pictures\part1` (42 pictures, English and Marathi).

### How it was checked

- The same measuring script ran on the same 124 states as before: English and Marathi, at 1920, 1366, 768 and 390 px, and the main forms at 125% zoom.
- The internet line kept dropping, so the last run used a copy of the test branch rows on this PC. I measured 26 pages both ways. 24 gave the same numbers. The other 2 were Analytics in Marathi, which had been measured online before its data was loaded.
- Real Tab and Shift+Tab keys were used on every form and the main lists, in windows from 1920×950 down to 390×600.
- Print view: 7 kinds of pages in both languages. All print on the same number of pages, except one animal with very long test texts in Marathi (5 pages, was 4). Its task table is now printed in full. Before, the right side was cut off.

| Measured on all pages | Before | After |
|---|---|---|
| Forms with more than 100 px of empty space on the right | 316 | 0 |
| Parts that run out of their card or off the page | 127 | 1 (N3) |
| Pages that scroll sideways as a whole | 19 | 1 (N3) |
| Hints that are not below their box | 84 | 0 |
| Tick boxes above their text | 28 | 0 |
| Fields, links and buttons under the Save bar | 752 | 0 |
| The same under a table heading row | 463 | 0 |
| The same under the top menu | 1503 | 97 by the script. With real keys on those pages: 0, except when the tablet menu is open (N2) |
| The same under "Back to top" (problem 19, Part 2) | 300 | 174 |

The numbers count every place at every width, in both languages and for every role, so one problem is counted many times.

### The 45 problems, before and after

| No. | Problem | Before | After | Status |
|---|---|---|---|---|
| 1 | Save bar covers fields | Add animal at 1920: 3 fields covered. New task: Assigned to, 29 of 46 px | 0 fields covered with the real Tab and Shift+Tab keys, on every form. The bar sticks only on the animal form | Fixed |
| 2 | Field under the top menu with Shift+Tab | Add animal: 4 fields at 1920, 6 at 1366. Tasks: 7 at 1920 | 0 with the real Tab and Shift+Tab keys | Fixed |
| 3 | Phone cart: bar hides the address box | Whole address box could be covered | 0 covered. The bar does not stick, and the sentence is above the button | Fixed |
| 4 | Milk bills on a tablet | Page 287 px too wide at 768 px and 187 px at 390 px (longest test name) | 0 px. Names wrap, payment button and form fully visible | Fixed |
| 5 | Import check: Problems out of view | Table too wide by 244 px at 1920, 638 px at 1366 | 0 px at 1920 and 1366. Row and Problems come first, readable at 390 px without scrolling sideways | Fixed |
| 6 | Long task titles | Dashboard: list 429 px too wide at 1920, 626 px at 1366 | 0 px at 1920, 1366 and 768. Titles wrap, more than 3 animals show as "12 animals" | Fixed (phone: see 16) |
| 7 | Coming up: Given is cut off | 100 px out of view at 390 px, 27 px at 1366 (long tag) | 0 px. The button has its own line on phones | Fixed |
| 8 | Order page: date box out of its card | Page 3 px (EN) and 5 px (MR) too wide at 390 px | 0 px, inside the card | Fixed |
| 9 | Calendar on a tablet | Times over the next day, page 6 px too wide in MR | One day per row up to 900 px, nothing cut | Fixed |
| 10 | Analytics date popup on a tablet | 52 px off the screen in MR | Fully on the screen in EN and MR | Fixed |
| 11 | Forms stop at 1100 px | 574 px empty at 1920, 180 px at 1366 | 0 px. Three columns from 1500 px, two from 900 px, one below | Fixed |
| 12 | Task form: Item lower than What | 29.6 px | 0 px. Hints are below the boxes | Fixed |
| 13 | Whole herd tick box above its text | Above | Beside its text | Fixed |
| 14 | Required fields without * | 16 pages | Not changed | Part 2 |
| 15 | Error only at the top | 9 pages | Add and Edit user now mark the field. The others are not changed | Part 2 (rest) |
| 16 | Lists scroll sideways on phones | Tasks at 390 px: 1486 px too wide | Tasks: 723 px, because titles wrap. The other lists are not changed | Part 2 |
| 17 | Text in one row not on one line | 7 px on Milk bills, much more in tall rows | 0 px, all cells start at the same height | Fixed |
| 18 | Milk bill and Users on a phone | Narrow column, 4 lines | Phone numbers and payment dates stay on one line. Phone cards are not made yet | Part 2 |
| 19 | Back to top covers buttons | 12 pages at 390 px | Not changed. Now also seen at other widths, see N1 | Part 2 |
| 20 | Typed values lost after an error | Add staff member and New task | Add and Edit user keep everything except the password. New task is not changed | Staff form fixed, task form in Part 2 |
| 21 | Menu on two uneven lines | 1920 (farm), 1366 (customer) | Not changed | Part 2 |
| 22 | Milk price box higher than the date box | 56 and 46 px | 46 and 46 px | Fixed |
| 23 | Milk settings: Save drops after an error | Save beside the error text | Save stays beside its box, the error is below the row | Fixed |
| 24 | Milk bills: Excel button lower than Show | 12 to 14 px | 0 px | Fixed |
| 25 | Filters differ from page to page | - | Not changed | Part 2 |
| 26 | Customer sheet: status words cut | - | Not changed | Part 2 |
| 27 | Different words for the same action | - | Not changed | Part 2 |
| 28 | Forms without Cancel | - | Not changed | Part 2 |
| 29 | Analytics, Herd box text cut | - | Not changed | Part 2 |
| 30 | Order page: Status beside, date above | Mixed | Both labels above their boxes | Fixed |
| 31 | Badges as wide as the card | - | Not changed | Part 2 |
| 32 | File box height and hints | 43.6 px, hints in three places | File box 46 px. Hints below the box on the animal, task and record forms. Other forms not changed | Part 2 (rest) |
| 33 | Amount box narrow in the payment form | 130 px | Not changed | Part 2 |
| 34 | Heading sizes | - | Not changed | Part 2 |
| 35 | Title jumps up or down between pages | - | Not changed | Part 2 |
| 36 | Button heights | - | Not changed | Part 2 |
| 37 | Grey help text cut | - | Not changed | Part 2 |
| 38 | Shop: title and Cart button | - | Not changed | Part 2 |
| 39 | Phone cart: buttons inside the scrolling box | 130 px sideways | 100 px sideways, otherwise not changed | Part 2 |
| 40 | Milk forms: label colour, round buttons, 48 px | - | Not changed | Part 2 |
| 41 | Start a subscription: two names | - | Not changed | Part 2 |
| 42 | Calendar: no space between button rows | - | Not changed | Part 2 |
| 43 | Path drops below Back on phones | - | Not changed | Part 2 |
| 44 | Very long name in a title | 5 px off the page | 0 px, the name wraps | Fixed |
| 45 | Unit hint not in Marathi | - | Not changed | Part 2 |

### New problems

| No. | Page | Screen | Problem | Cause | For |
|---|---|---|---|---|---|
| N1 | Tasks, animal page, Shop, Milk bills, customer Milk settings | 390 to 1366 | "Back to top" now also covers other buttons, and one date box on the customer's Milk settings at 390 px in Marathi | Pages are shorter, so other things are now under the button. Same cause as problem 19. | Part 2, with 19 |
| N2 | Any page, with the menu open | 768 | With the menu open, the Tab key also goes to fields behind it | Not new, but not found the first time | Part 2 |
| N3 | Dashboard, Reports menu open | 1366, Marathi | The menu makes the page 2 px too wide | Not new, but not listed the first time | Part 2 |

### Pages with two columns on wide screens

Three columns looked worse on short forms, so these keep two:

- Add and Edit user, Reset password, My profile
- Import
- Feeding record
- New milk subscription, Start a subscription, and the four forms in the customer's Milk settings
- Record a payment on one customer's milk bill
- Delivery details in the cart

Three columns from 1500 px: Add and Edit animal, New and Edit task, Add and Edit product, and the Health, Vaccination, Breeding and Milk records.

### Places that use `hidden`

The new CSS line hides these parts only inside forms. I checked all places in the browser, and each one shows and hides when it should.

| Place | What shows or hides |
|---|---|
| New task | Animals list (hidden with "Whole herd") |
| Start a subscription | Weekday boxes (hidden for Daily and Every 2 days) |
| Add and Edit animal | "Calculated from birth date" note |
| Order page and orders list | Delivery box, and its date |
| My milk, day popup | Locked note, request, complaint, withdraw, change, pause, resume, report, "Back to regular" |
| My milk and customer sheet | Month arrows, loading error |
| Milk today | "As planned", Print |
| Milk customers | Rows that do not match, "Nothing matches." |
| Milk bill | Download PDF |
| Animal page | The tabs |
| Analytics | Error, "All clear", clear filter, note about missing prices, "No sales yet" and the other empty charts |
| All pages | Message at the bottom, "Back to top" |

The Animals list and the weekday boxes were always visible before, because the CSS did not hide them. What is saved did not change: I compared 8 saved cases before and after, and all rows were the same.

### Good to know

- On the animal form, a field can still pass behind the Save bar while you scroll with the mouse or finger. With Tab and Shift+Tab, the field you are in is always fully visible.
- In pictures of a whole page, the sticky Save bar shows in the middle of the animal form. On a real screen it is at the bottom of the window.
- If "Choose at least one weekday" comes back as an error, the form now opens on "chosen weekdays", so the boxes are in view.

## 8. Result of Part 2

**All 45 problems are fixed, and so are N1, N2 and N3.** Things left as they are on purpose are listed below with the reason.

Before/after pictures: `C:\Users\niran\cattle-app-ui-pictures\part2`. "Before" is Part 1.

No database change was needed, and `.env` was not touched.

### What works differently now

- **Lists are cards** on phones and tablets (wide lists up to 1100 px).
- **After an error, the form keeps what you typed**, with the message beside the field. Passwords and chosen files are never kept.
- **"Back to top" no longer floats.** It is a link at the end of long pages.
- **Words:** "Approved" and "Rejected" in place of "Accepted" and "Declined" on milk requests, "Delete" where data is lost. The saved values are the same as before.
- **Cart:** pressing Enter in a box updates the quantities. Before, it removed the first product.

### How it was checked

| Check | Result |
|---|---|
| Full test suite on the local database | 552 passed (started 22:45 on the final code). Before Part 2: 521 |
| Same task and milk forms saved with the old and the new code | 8 of 8 cases: the saved rows are the same |
| A wrong value in every form inside a page, in a real browser | 45 of 45: typed values there, message beside the field, nothing saved |
| Payments: double click, lost reply, an error and then the corrected payment | 18 of 18: exactly one payment saved each time |
| Remembered values: other record, other user, other tab, after success, after log out, after 10 minutes, busy page | 16 of 16: nothing is filled in where it should not be, passwords never |
| JavaScript off | Every form tried saves and shows its message |
| Cards against tables, row by row | 35 lists: every link, button, box and choice of the table is on the card |
| Open menu with real Tab, Shift+Tab and Esc | 16 of 16, at 1024, 768, 390 and 844×390 px, for all roles |
| Real Tab and Shift+Tab on every form and the main lists | 508 runs: no field covered. One animal panel is higher than the window itself, so its top edge passes under the menu |
| Parts that show and hide | 26 of 26 |
| Print, 18 pages in both languages | 34 of 36 have the same number of pages, see "What got worse" |
| Lists at 1024 px, customer menu at 1101 and 1280 px | Nothing cut, nothing out of its card, nothing scrolls sideways |

All 406 page results of Part 1 (each page, role and language, at up to 6 sizes) were measured again:

| Measured on all pages | After Part 1 | After Part 2 |
|---|---|---|
| Required fields without `*` | 720 | 0 |
| Lists and tables that scroll sideways | 208 | 8 (import check) |
| Parts under "Back to top" | 49 | 0 |
| Parts that run out of their card | 1 | 0 |
| Pages that scroll sideways as a whole | 1 | 0 |
| Fields covered by a sticky part, by the script | 136 | 52. With real keys: 0 |
| Status words, help texts and boxes with cut text | 73 | 0 |

### The 45 problems, final

"Before" is the state before Part 2.

| No. | Problem | Before | After | Status |
|---|---|---|---|---|
| 1 | Save bar covers fields | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 2 | Field under the top menu with Shift+Tab | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 3 | Phone cart: bar hides the address box | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 4 | Milk bills on a tablet | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 5 | Import check: Problems out of view | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 6 | Long task titles | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 7 | Coming up: Given is cut off | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 8 | Order page: date box out of its card | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 9 | Calendar on a tablet | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 10 | Analytics date popup on a tablet | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 11 | Forms stop at 1100 px | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 12 | Task form: Item lower than What | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 13 | Whole herd tick box above its text | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 14 | Required fields without * | 720 places | 0. Also the dates in the Analytics popup and the delivery date of an order | Fixed in Part 2 |
| 15 | Error only at the top | 9 pages, after Part 1 still 8 | Every form shows each message beside its field. With JavaScript off, forms inside a page show it at the top | Fixed in Part 2 |
| 16 | Lists scroll sideways on phones and tablets | 208 places | 8, all on the import check, see "Not changed". Every action of the table is on the card too | Fixed in Part 2 |
| 17 | Text in one row not on one line | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 18 | Milk bill and Users on a phone | Narrow column, scrolls sideways | Cards, nothing scrolls sideways | Fixed in Part 2 |
| 19 | Back to top covers buttons | 49 places after Part 1 | 0. It is now a normal link at the end of long pages | Fixed in Part 2 |
| 20 | Typed values lost after an error | Task form empty after an error | Every form keeps what was typed, except passwords and chosen files | Fixed in Part 2 |
| 21 | Menu on two uneven lines | 1920 (farm), 1366 (customer) | The farm menu always has its own row. The customer menu has its own row up to 1365 px, and fits beside the logo from 1366 px | Fixed in Part 2 |
| 22 | Milk price box higher than the date box | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 23 | Milk settings: Save drops after an error | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 24 | Milk bills: Excel button lower than Show | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 25 | Filters differ from page to page | Three button names, no card on Milk customers | One filter bar on 7 lists: card, Filter, Clear, count | Fixed in Part 2 |
| 26 | Customer sheet: status words cut | 48 places cut | 0. Only the icon, explained in the key below | Fixed in Part 2 |
| 27 | Different words for the same action | Excel, Accept, Remove and others | Export to Excel, Approve, Reject, Delete. Remove stays for the cart and a pause | Fixed in Part 2 |
| 28 | Forms without Cancel | Profile and both subscription forms | All have Cancel | Fixed in Part 2 |
| 29 | Analytics, Herd box text cut | 10 places cut | 0, on two lines | Fixed in Part 2 |
| 30 | Order page: Status beside, date above | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 31 | Badges as wide as the card | Shop and website products | As wide as their text | Fixed in Part 2 |
| 32 | File box height and hints | Hints in three places on other forms | All hints below the box, file box 46 px | Fixed in Part 2 |
| 33 | Amount box narrow in the payment form | 130 px | The boxes fill the row | Fixed in Part 2 |
| 34 | Heading sizes | 14 to 22 px mixed | Page 28, section 21, card 18 px | Fixed in Part 2 |
| 35 | Title jumps up or down between pages | 183 to 195 px from the top at 1366 px | 195 px on all farm pages, 148 px on all customer pages (their menu is one row). Analytics (185 px) and the error page (213 px) have their own layout | Fixed in Part 2 |
| 36 | Button heights | 46, 44 and 34 px mixed | 46 px beside titles and boxes, 44 px in tables. 34 px only on the dashboard and Analytics with a mouse | Fixed in Part 2 |
| 37 | Grey help text cut | 15 places | 0 | Fixed in Part 2 |
| 38 | Shop: title and Cart button | Not on one line, two message shapes | One line, one shape | Fixed in Part 2 |
| 39 | Phone cart: buttons inside the scrolling box | 100 px sideways | 0. Remove is on the card of its product | Fixed in Part 2 |
| 40 | Milk forms: label colour, round buttons, 48 px | Mixed | Same grey labels, brown round buttons, 46 px | Fixed in Part 2 |
| 41 | Start a subscription: two names | Two names | One name in title and path | Fixed in Part 2 |
| 42 | Calendar: no space between button rows | 0 px | 14 px | Fixed in Part 2 |
| 43 | Path drops below Back on phones | 2 lines | One line: the page above and this page. A long name ends with "…" | Fixed in Part 2 |
| 44 | Very long name in a title | See section 7 | Still fixed, measured again | Fixed in Part 1 |
| 45 | Unit hint not in Marathi | English | Marathi | Fixed in Part 2 |

### The new problems from Part 1

| No. | Problem | After | Status |
|---|---|---|---|
| N1 | Back to top covers other buttons | 0 places, see 19 | Fixed |
| N2 | Tab goes behind the open menu | Tab stays inside the menu. Esc closes it. A long menu scrolls, so Log out can always be reached | Fixed |
| N3 | Reports menu makes the page 2 px too wide | 0 px, it opens to the left | Fixed |

### Found and fixed during Part 2

| Where | Problem |
|---|---|
| Cart | Enter in the phone or quantity box removed the first product |
| Analytics | The page was 52 px higher than the window at 1366 and 1920 px. Now it fits |
| Task lists at 768 px | Still scrolled sideways by up to 243 px. They are cards now |
| Customer orders on a phone | The delivery date box ran out of its card |
| Payment form | My own change had removed the space between its boxes. It is back |

### What got worse

| What | Why it stays |
|---|---|
| The 27 Nakshatras in Marathi print on 4 pages, before 3 | The heading row is now repeated on every page, and that pushes the last note to a new page |
| Lists are longer on phones and tablets | One card per row needs more height than a table row |
| Going back to the top of a long page takes more scrolling | The link is only at the end of the page |
| The path on phones shows only the page above and this page | So it stays on one line |

One animal page in Marathi changed too, but for the better: 4 printed pages, before 5.

### Not changed, with the reason

| What | Reason |
|---|---|
| Import check scrolls sideways on phones and tablets | Up to 23 columns, like a spreadsheet. Row and Problems are always first and readable |
| A chosen photo or file is lost after an error | Browsers do not allow keeping it. The form says so |
| Website, login, sign-up and error pages keep their own title style | They have another layout than the app pages |
| Changing the language after an error empties the form | The language link opens the page again |
| Animal tabs, Analytics charts and Top 5 can be swiped on phones | Made that way on purpose |
| The short message at the bottom of the Milk page covers things for 5 seconds | It goes away by itself |
| A photo of a wrong type does not stop the save | Your decision. The message now says that the animal is saved and the photo is not |
| On the animal form, a field can pass behind the Save bar while scrolling | The bar sticks there on purpose. With Tab, the field in use is always visible |
| Very long texts inside one-line boxes run out of view | Normal for a text box. The whole text is still there |
| Two people saving the same new username or tag number in the same second: one of them can get the error page | Not a layout problem and very rare. It was like this before. Nothing wrong is saved |

Not checked: real phones, and browsers other than Chrome.

### Changed tests, old and new lines

These tests checked the old look or words. No check on what is saved was made weaker. `-` is the old line, `+` the new one. `tests/test_forms.py` is new and has 31 tests.

```diff
# tests/conftest.py
@ line 7
+import html
@ line 8
+import re
@ line 209
+
+
+def beside(page, name):
+    """The problem drawn beside the field `name` ('' if there is none): in the page right after that field, with no
+    other field in between, and tied to it for screen readers (a group of boxes: its message is in the group)."""
+    m = re.search(rf'<span class="field-error" id="err-{re.escape(name)}" role="alert">(.*?)</span>', page, re.S)
+    if m is None:
+        return ""
+    before = page[:m.start()]
+    field = before.rindex(f'name="{name}"')
+    assert set(re.findall(r'(?<![-\w])name="([^"]*)"', before[field:])) == {name}, f"{name}: the message is beside another field"
+    tag = before[before.rindex("<", 0, field):]
+    if not re.match(r'<input[^>]*type="(checkbox|radio)"', tag):
+        assert f'aria-invalid="true" aria-describedby="err-{name}' in tag[:tag.index(">")], f"{name}: not tied to its message"
+    return html.unescape(m[1])

# tests/test_app.py
@ line 13
-from conftest import Browser, farm_today, login
+from conftest import Browser, beside, farm_today, login
@ line 167
-    assert f"<td>{datetime.now(ZoneInfo('Asia/Kolkata')).date():%d %b %Y}</td>" in users  # Joined, as other dates
+    assert f'<td data-label="Joined">{datetime.now(ZoneInfo("Asia/Kolkata")).date():%d %b %Y}</td>' in users  # Joined, as other dates
@ line 169
-    assert f"<td>{T - timedelta(days=1):%d %b %Y}, 8:15 AM</td>" in orders  # farm time, 12-hour clock
+    assert re.search(rf'<td[^>]*data-label="Date"[^>]*>{T - timedelta(days=1):%d %b %Y}, 8:15 AM</td>', orders)  # farm time, 12-hour clock
@ line 189
-    assert "Temp Worker removed." in page
+    assert "Account of Temp Worker deleted." in page
@ line 422
-    assert r.status_code == 200 and "Please enter a phone number" in html
+    phone_bad, address_bad = phone != "98220 00000", not address.strip()  # each problem beside its own field
+    assert r.status_code == 200 and phone_bad == ("Please enter a phone number of 10 to 13 digits." in beside(html, "phone"))
+    assert address_bad == ("Please enter the delivery address." in beside(html, "address"))
@ line 442
-    assert "Remove" not in staff.get("/cattle").get_data(as_text=True)  # only admins may delete
+    assert "Delete" not in staff.get("/cattle").get_data(as_text=True)  # only admins may delete
@ line 447
-    assert f'action="/cattle/{cid}/delete"' in html and 'aria-label="Remove DEL-1"' in html
-    assert "Remove DEL-1 (Shyama) and delete all its" in html.replace("&#34;", '"')
+    assert f'action="/cattle/{cid}/delete"' in html and 'aria-label="Delete DEL-1"' in html
+    assert "Delete DEL-1 (Shyama) and all its" in html.replace("&#34;", '"')

# tests/test_customers.py
@ line 8
-from conftest import Browser, farm_today, login
+from conftest import Browser, beside, farm_today, login
@ line 34
-    return re.findall(r"<tr><td>([A-Z][a-z]+ [A-Z][a-z]+)</td>", page)
+    return re.findall(r'<tr><td class="title">([A-Z][a-z]+ [A-Z][a-z]+)</td>', page)
@ line 63
-    ({"city": ""}, "Please enter your address, city and pincode."),
-    ({"pincode": ""}, "Please enter your address, city and pincode."),
-    ({"address": "  "}, "Please enter your address, city and pincode."),
+    ({"city": ""}, "Please enter your city."),
+    ({"pincode": ""}, "Please enter your pincode."),
+    ({"address": "  "}, "Please enter your address."),
@ line 74
-    assert message in page and user(fresh_db, "wrong") is None
+    assert message in beside(page, *fields) and user(fresh_db, "wrong") is None
@ line 83
-    assert "Please enter your address, city and pincode." in text(r) and user(fresh_db, "esha")["city"] is None
+    assert "Please enter your city." in beside(text(r), "city") and "Please enter your pincode." in beside(text(r), "pincode")
+    assert user(fresh_db, "esha")["city"] is None
@ line 206
-    assert '<td class="nw">Delivery unavailable</td>' in text(customer.get("/orders"))
+    assert re.search(r'<td class="nw" data-label="[^"]+">Delivery unavailable</td>', text(customer.get("/orders")))

# tests/test_flows.py
@ line 10
-from conftest import Browser, farm_today, login
+from conftest import Browser, beside, farm_today, login
@ line 199
-    assert "Wrong username or password, or the account is disabled." in page
+    assert "Wrong username or password, or the account is disabled." in beside(page, "password")
@ line 201
-    assert re.search(r'<input name="password" type="password" required autofocus>', page)  # straight to the password
+    assert re.search(r'<input name="password" type="password" required autofocus[^>]*>', page)  # straight to the password

# tests/test_milk.py
@ line 22
-from conftest import login
+from conftest import beside, login
@ line 201
-    assert "Price not set yet for Buffalo milk" in text(bala.get(r.headers["Location"]))
+    assert r.status_code == 200 and "Price not set yet for Buffalo milk" in beside(text(r), "product_id")
@ line 205
-    r = bala.post("/milk/new", {**form, "start_date": "2026-12-11", "frequency": "weekdays", "back": "/milk/new"})
-    assert r.headers["Location"] == "/milk/new?frequency=weekdays"  # no weekday chosen: the boxes are in view again
-    page = text(bala.get(r.headers["Location"]))
-    assert "Choose at least one weekday." in page and '<option value="weekdays" selected>' in page
+    r = bala.post("/milk/new", {**form, "start_date": "2026-12-11", "frequency": "weekdays"})
+    assert r.status_code == 200  # no weekday chosen: the form comes back as it was filled in
+    page = text(r)
+    assert "Choose at least one weekday." in beside(page, "weekdays") and "Gaonbhag, Sangli</textarea>" in page and '<option value="weekdays" selected>' in page
@ line 329
-    assert "Complaint accepted" in page and "Delivered at 6:10, photo taken" in page
+    assert "Complaint approved" in page and "Delivered at 6:10, photo taken" in page
@ line 850
-    assert 'data-confirm="Remove the payment of ₹500.00 on 13 Jan 2027? The balance due goes up by ₹500.00."' in bill
+    assert 'data-confirm="Delete the payment of ₹500.00 on 13 Jan 2027? The balance due goes up by ₹500.00."' in bill
@ line 852
-    assert re.search(r'data-confirm="Remove the price of ₹[\d,.]+ per litre from \d\d \w{3} \d{4}\? Deliveries from that'
+    assert re.search(r'data-confirm="Delete the price of ₹[\d,.]+ per litre from \d\d \w{3} \d{4}\? Deliveries from that'
@ line 868
-    assert "चा ₹500.00 भरणा काढायचा? भरायची बाकी ₹500.00 ने वाढेल." in bill
+    assert "चा ₹500.00 भरणा हटवायचा? भरायची बाकी ₹500.00 ने वाढेल." in bill
@ line 1041
-        return re.search(r'<td class="where">(.*?)</td>', page, re.S)[1]
+        return re.search(r'<td class="where" data-label="Area">(.*?)</td>', page, re.S)[1]

# tests/test_ui.py
@ line 254
+    assert re.search(r'<span class="field-error" id="err-password" role="alert">Wrong username', page)
+    b.get("/register")
+    page = text(b.post("/register", {"username": "nobody", "password": "abc", "full_name": "Nobody"}))
@ line 363
-    assert three.startswith('<td title="A-000, B-001, B-002">') and re.sub(r"<[^>]+>", "", three).strip() == "A-000, B-001, B-002"
-    assert cell("Five animals") == '<td title="A-000, B-001, B-002, B-003, B-004">5 animals</td>'
+    assert three.startswith('<td title="A-000, B-001, B-002" data-label="Animals">') and re.sub(r"<[^>]+>", "", three).strip() == "A-000, B-001, B-002"
+    assert cell("Five animals") == '<td title="A-000, B-001, B-002, B-003, B-004" data-label="Animals">5 animals</td>'
```
