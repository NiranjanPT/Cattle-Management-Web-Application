# UI fixes, Part 2: plan and handover

Written on 28 Dec 2026 for a new chat. **Part 2 has not started. Start it only when the user asks for it in the new chat.**

- **A.** The user's rules and decisions, in the user's own words
- **B.** The approved plan, word for word
- **C.** What a new chat must know: git, databases, tests, test app, UITEST rows
- **D.** The tools and how to use them
- **E.** Notes for the builder

If two things differ, the user's words in A come first, then the plan in B. In A, "Run Part 2 to the end" was written before the user chose to do Part 2 in a new chat.

The problems themselves are in `UI_CONSISTENCY.md`. Section 7 there has the Part 1 result and the new problems N1, N2 and N3.

---

# A. The user's rules and decisions, word for word

## A1. The Part 2 request

```text
Part 1 accepted. Start Part 2: all remaining Medium and Low problems in UI_CONSISTENCY.md, plus the three new ones. Same rules as Part 1: shared CSS and templates first, no change to saving or permissions, no migration, nothing on main, no commit, no push.

Also:
1. "Back to top" must never cover a button, link or box, at any width, in English or Marathi.
2. Open menu on a tablet or phone: Tab stays inside the menu, Esc closes it, and focus returns to the menu button.
3. All forms use the same shared field piece: label, *, hint and error beside the field. After any error, keep everything typed except passwords. Test this on the task, user, register and milk forms.
4. If a problem is not worth fixing or needs a decision from me, list it with the reason. Do not skip it silently.
5. Run the full suite on the local database, not between 23:00 and 00:30.
6. Measure all pages again with the same scripts. Show the final table for all 45 problems plus the new ones, and anything Part 2 made worse compared with Part 1.
7. Put before/after pictures in C:\Users\niran\cattle-app-ui-pictures\part2, update UI_CONSISTENCY.md, stop the test server, and stop.
```

## A2. Approval of the Part 2 plan, with decision and additions

```text
Plan approved, including the changed test lines, "Back to top" as a normal link, cards on tablets, the Approved/Rejected words on screen, and the cart Enter fix.

Decision: photo of a wrong type: keep today's behaviour (save the animal without the photo and show the message). Make the message clear: the animal is saved, the photo is not.

Additions for the script that remembers typed values:
1. Never remember or refill passwords, hidden fields, or the one-time payment token. A refilled payment form uses the new token from the new page.
2. Refill only the same form for the same record and the same user. Forget the values after a success, after the refill, at logout, and after a few minutes. Keep them only in this browser tab.
3. Refill never sends a form by itself.
4. If the busy page or no reply comes back, do not say that nothing was saved. Keep the existing "We could not confirm that this was saved" message.
5. Payments: test double click, lost reply, and an error followed by a corrected payment. Exactly one payment must be saved.
6. With JavaScript off, every form must still save and show its error message.

Other:
7. On cards, every action from the table must still be there: edit, delete, status, tick boxes.
8. Changed tests: do not weaken any check on what is saved. Show each old and new line in the report.
9. If the full suite is not started before 23:00, wait until after 00:30.

Run Part 2 to the end, then stop. No commit, no push.
```

## A3. The Part 1 request. Its rules also apply to Part 2

```text
Yes. The Save bar sticks only on the long animal form; on other forms it sits at the end. I want all 7 steps done, in two parts, using the standard in UI_CONSISTENCY.md. No commit, no push, no migration, nothing on main.

PART 1: steps 1 to 3 (all High problems). Also include, if they are not already in these steps:
- labels, hints and boxes in the same row line up (the Item box on /tasks/new)
- forms use the full card width, with no large empty space on the right (cause D), including Add animal
- Add staff user: if the username is taken, keep everything typed except the password, and show the message beside the field

Rules:
1. Fix the shared CSS and shared templates first. Avoid one-off fixes on single pages.
2. Do not change how anything works: same fields, same saving, same permissions.
3. On the animal form and the phone cart, the sticky bar must never cover a field, also when moving with Tab and Shift+Tab.
4. Three columns only on wide screens, two on medium, one on phones. Long text such as notes and addresses uses the full row.
5. Add tests where possible. Run the full suite on the local database.
6. Run the same measuring script again on ALL pages, not only the changed ones: 1920, 1366, 768 and 390 px, English and Marathi, main forms at 125% zoom. Show a before/after table for the 45 problems, and list any NEW problem.
7. Put before/after pictures of New task, Add animal, Dashboard, Cart (phone), Milk bills (tablet) and Import in a folder outside the project, and give me the path.
8. Update UI_CONSISTENCY.md, stop the test server, and stop.

Then wait for my yes before PART 2 (the remaining steps, Medium and Low).
```

## A4. Additions to the Part 1 plan

```text
Plan approved, including the shared CSS line for the two hidden-box bugs. Small additions:

1. That line affects every element with the hidden attribute. List all places that use it, and check that each one still appears when it should (popups, menus, fold-outs, error messages).
2. Check the hidden boxes both ways: tick and untick "Whole herd", and change Daily to weekdays and back. The boxes must return, and what is saved must be the same as before.
3. If a form comes back with an error, a hidden box that contains the error must be visible.
4. Import check on a phone: "Row" and "Problems" must be readable without scrolling sideways.
5. If a page looks worse with 3 columns, for example a form with only 2 or 3 fields, use 2 columns there and tell me which pages.

Continue to the end of Part 1, then stop. No commit, no push.
```

## A5. Additions for testing (from the report)

```text
Plan approved, with these small additions:

1. When closing Chrome or Python, stop only the processes you started, by their process ID. Never close all chrome.exe or python.exe, because my own Chrome is open.
2. UITEST people must use made-up names, phone numbers and emails, and random passwords that you do not print.
3. Long Marathi test texts can use up the free translation limit. Reuse the same few texts. If a text stays in English because the translation service refused it, list it as "not checked in Marathi", not as a UI problem.
4. In the summary, show the shared causes first: for each one, how many pages it affects and which fix solves it. Include one screenshot path for each High problem.
5. If the full sweep takes too long, finish the main forms and lists first, save the report, then continue with the rest.
```

## A6. The latest message: stop, and write this file

```text
Do NOT start Part 2. I will continue in a new chat. Only write one file, UI_PART2_PLAN.md, in the project folder, with:
1. The full approved Part 2 plan, word for word, with all my rules and decisions.
2. What a new chat must know: the branch and last commit, the state of git, how to run the tests on the local database, how to start the guarded test app on port 5055, and the UITEST rows.
3. Copy the measuring, compare, guard and picture scripts and the Part 1 results to C:\Users\niran\cattle-app-ui-tools (outside the project), and write in the file how to use each one. No passwords or connection strings in any file.
Change nothing else. No commit, no push. Stop any server you started, then stop.
```

---

# B. The approved plan, word for word

In this plan "you" is the user and "I" is Claude.

<!-- plan starts -->
# Plan: UI fixes, Part 2 (all remaining Medium and Low problems, plus N1, N2, N3)

## Context
Part 1 is done and saved on branch `ui-fixes` (`2675ef2`). Still open in `UI_CONSISTENCY.md`: problems 14, 15, 16, 18, 19, 21, 25 to 29, 31, 33 to 43, 45, and the rest of 20 and 32. Part 1 also found three new ones (N1, N2, N3). This plan covers all of them and your 7 points. I checked it against the code and the tests (reading only).

## Limits
- No commit, no push, no migration, nothing on main. `.env` is not touched.
- Same fields, same checks, same saving, same permissions.
- Shared CSS and shared templates first.

## Five things to know (approved)
1. **"Back to top" stops floating.** A floating button always covers something on some page. It becomes a normal link at the end of long pages. That is the only way it can never cover anything.
2. **About 25 lines in the existing tests must change.** They check the old behaviour: an empty form after an error, "Remove", and the exact table code. The checks on what is saved do not change. The report lists every changed line.
3. **Lists become cards on tablets too.** Wide lists do not fit at 768 px, so they show cards up to 1100 px, the same width where the menu folds. Printing still gives normal tables.
4. **Milk status words change on the screen:** "Accepted" becomes "Approved" and "Declined" becomes "Rejected", for you and for customers. Otherwise the button and the status say different things. The saved values stay as they are.
5. **One bug I found in the cart:** pressing Enter in the phone or quantity box removes the first product. I fix it, so Enter only updates the quantities.

## What changes

### 1. Forms (14, 15, 20, 28, 32, 45)
**Shared field piece** in `templates/_fields.html`: a new macro `field` puts label, `*`, box, hint and error always in the same order. It uses the macros `err`, `inv`, `hint` and `val` that are already there. Every form with fields uses it. Forms that are only a button stay as they are.

**Forms with their own page** (task, register, login, cart, import, both "new milk subscription" forms): same pattern as `user_form()` in `app.py`. The page comes back with the typed values and each message beside its field.
- Task: keeps everything, also the chosen animals and "Whole herd".
- Register: shows all problems at once. `_address()` says which field is missing, also for profile and user.
- Login: the message is under the password and does not say which of the two is wrong.
- Cart: phone and address get their own messages.
- Milk: `_terms_from()` and `create_subscription()` also say which field is wrong.
- User form: "You cannot remove your own admin access" also keeps what was typed.
- Record form: keeps the note for the admin and the newly chosen animal.

**Forms inside a page** (milk settings, customer sheet, day window, bill payment, prices, password reset, order status, task remark, add to cart): the server answers as today, and the message now also names its field. A small shared script in `static/app.js` remembers the typed values while the form is sent. If an error comes back, it opens the same form again, fills it in and puts the message beside the field. The cart uses the same script, so "Update quantities", Remove and a stock problem no longer clear the delivery details.

**Rules for the script that remembers typed values (yours):**
1. It never remembers or fills in passwords, hidden fields or the one-time payment token. A filled-in payment form uses the new token from the new page.
2. It fills in only the same form, for the same record and the same user. It forgets the values after a success, after filling in, at logout and after 10 minutes. They stay only in this browser tab.
3. It never sends a form by itself.
4. If the busy page or no reply comes back, the page never says that nothing was saved. It keeps the message "We could not confirm that this was saved. Please check before trying again."
5. With JavaScript off, every form still saves and shows its error message at the top.

**Milk page buttons that already work without a reload** (payments in the list, "Gave litres", remarks): they get the message beside the field too.

**Rest:** Cancel on profile and both subscription forms. Unit hint in Marathi. A file over 5 MB is stopped before sending, with the message beside the box.

### 2. Lists as cards (16, 18, 39)
- The phone cards of the Milk pages (`.farm-list`) become the shared style: name first, then "Label: value", buttons last. Empty values are left out. Every action from the table is still there: edit, delete, status, tick boxes.
- Cards up to 1100 px: animals, records, orders, products, users, 27 Nakshatras.
- Cards up to 700 px: Milk pages (as now), milk bill, cart, products of an order, price history, records on the animal page, calendar year table.
- Task list: cards when its own box is narrow, because it is also on the dashboard and the animal page.
- Cart on a phone: Remove is in the card of its product, "Update quantities" is outside the scrolling box.
- All card rules are for the screen only, so print does not change.

### 3. Menu and "Back to top" (19, 21, N1, N2, N3)
- Farm menu: always its own row above 1100 px. Customer menu: own row up to about 1365 px, less space between items from 1366 px.
- Open menu on a tablet or phone: Tab and Shift+Tab go round inside the menu, with the ☰ button as the last stop so it can be closed. Esc closes it and the focus goes back to the button. A long open menu scrolls by itself, so Log out can always be reached. If the window gets wider, the menu closes.
- Dashboard: the Reports menu opens to the left.
- "Back to top" is not shown on the home page and Analytics, which fit one screen.

### 4. Filters and words (25, 27, 41)
- One filter bar (new `templates/_filters.html`): card, fields, Filter, Clear, count. Clear keeps the open tab. "Show" stays only where you choose a day or a month.
- "Export to Excel" everywhere. "Approve" and "Reject" for all milk answers, with their messages.
- "Delete" when data is lost: animal, account, payment, price. Button, question and message change together, in both languages. "Remove" stays for the cart and a pause.
- Subscription page: title and path always have the same name, "Start a milk subscription" for the first one, "Add another kind of milk" after that.

### 5. Look (26, 29, 31, 33 to 38, 40, 42, 43), mostly `static/style.css`
- Titles: all in `page-head` with one height, so they do not jump. Calendar gets its 14 px space.
- Headings: page 28, section 21, card 18 px.
- Buttons: 46 px beside titles and boxes, 44 px in tables. In the Analytics date window, box and button have the same height.
- The dashboard and Analytics keep their smaller headings and 34 px mouse buttons, as in the standard. Analytics fits one screen again (it is now about 50 px too tall).
- Customer sheet calendar: icon only. Herd box: two lines. Badges as wide as their text. Amount box full width.
- Longer boxes for "Remark for the customer" and the Users search.
- Shop: title and Cart button on one line, one message style.
- Milk forms: same label colour, brown round buttons, − and + at 46 px.
- Path on phones: one line beside Back, with only the page above and this page.

## Not changed, with the reason (also goes into the report)
| What | Reason |
|---|---|
| Import check scrolls sideways on phones | Up to 23 columns, like a spreadsheet. Row and Problems are always first and readable |
| A chosen photo or file is lost after an error | Browsers do not allow keeping it. The form says so |
| Website, login, sign-up and error pages keep their own title style | They have another layout than the app pages |
| Changing the language after an error empties the form | The language link opens the page again |
| Milk tabs, Analytics charts and Top 5 can be swiped on phones | Made that way on purpose |
| Short message at the bottom of the Milk page covers things for 5 seconds | It goes away by itself |
| A photo of a wrong type does not stop the save | Your decision. Only the message gets clearer: "The animal is saved. The photo is not: use a JPG, PNG or WebP picture." (with the file types the app really accepts) |

Anything else that is not worth fixing is added here, not skipped.

## Your 7 points
| Point | Where |
|---|---|
| 1. Back to top | Section 3, check 6 |
| 2. Open menu | Section 3, check 5 |
| 3. Shared field piece, typed values stay | Section 1, checks 2, 3 and 5 |
| 4. List what is not fixed | Table above and the report |
| 5. Full suite | Check 4 |
| 6. Measure again, final table | Checks 7 and 8 |
| 7. Pictures, report, stop | "What you get" |

## Critical files
`static/style.css`, `static/app.js`, `static/analytics.js` (height only), `templates/_fields.html`, `_address_fields.html`, `_flashes.html`, `_pagebar.html`, `base.html`, new `_filters.html`, the form and list templates, `app.py` (only error answers, messages and the counts), `services/milk.py` (shown status words), `i18n.py` (Marathi), tests.

## Verification
1. **First:** copy the Part 1 results to `out-part1` and `shots-part1` and never change them.
2. **New tests**, for task, user, register and milk forms: each message is beside the right field, every typed value is kept, the password never comes back, nothing is saved. Also: `*` on every required field, card labels on every list, Marathi for every new text (also for the counts).
3. **Saved rows:** save the same forms before and after the change. The rows must be the same.
4. **Full suite** on the local database. If it is not started before 23:00, it waits until after 00:30.
5. **Real browser:** Tab and Shift+Tab on every form. Tab and Esc in the open menu at 1024, 768 and 390 px. A real error in every form inside a page: typed values there, message beside the field, nothing saved twice. Enter in the cart.
   - Payments: double click, lost reply, and an error followed by a corrected payment. Exactly one payment is saved each time.
   - The remember script: other record, other user, after success, after logout, after 10 minutes: nothing is filled in.
   - JavaScript off: every form saves, and every error message shows.
   - Cards: count the actions in each row in table view and card view. They must be the same.
6. **Back to top:** on every page and width, in both languages, against every button, link and box. Must be 0.
7. **Measure all pages again** with the same scripts: 1920, 1366, 768, 390 px, English and Marathi, main forms at 125% zoom. Lists also at 1024 px, the customer menu at 1101 and 1280 px, and all print pages. At most 4 test browsers, stopped by their process ID.
8. **Compare with Part 1.** What got worse is fixed or listed.

## What you get
- In `UI_CONSISTENCY.md`: final table for all 45 problems, N1 to N3 and anything new, plus what Part 2 made worse. Every changed test line is shown, old and new. No check on what is saved gets weaker.
- Before/after pictures in `C:\Users\niran\cattle-app-ui-pictures\part2`.
- Test server stopped. Then I stop. No commit, no push.
<!-- plan ends -->

---

# C. What a new chat must know

## Git (28 Dec 2026)
- Branch: `ui-fixes`. Last commit: `2675ef2` ("UI fixes part 1: form layout, sticky bars, tables, user form errors"). `origin/ui-fixes` is the same commit.
- `origin/main` is `0980816` ("Remove Marathi words page"). Part 1 is not on main.
- No project file has a change that is not committed. Only new files are not in git: `UI_PART2_PLAN.md` (this file), and `.claude/`, `.vscode/`, `Netflix_SRS.docx`, `VrushaA2_Dairy_Tech_SRS.docx`. Leave those four alone.
- **Nothing of Part 2 has been done.** An older memory note may say that Part 1 is not committed. That is out of date.
- `static/style.css` and some other files have Windows line endings. `sed -i` in Git Bash changes them. Use the Edit tool, or `rep.py` (see D).

## Databases
| Name | What | Rule |
|---|---|---|
| main (Neon, host starts with `ep-cold-salad`) | Real data | Never touch |
| test branch (Neon, host starts with `ep-fancy-truth`) | Demo and UITEST rows | Only through `guard.py`. Never run `pytest --neon`: it wipes the UITEST rows |
| `cattle_test` on this PC (127.0.0.1) | Used by the tests | Every test run wipes it |

The connection strings are only in `.env`. Do not open, print or change it. The scripts read it themselves.

## Tests on the local database
In Git Bash, in the project folder:
```bash
PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider
```
- Last result: 521 passed, about 2 minutes (28 Dec 2026, 21:04, with the Part 1 code).
- Do not start it between 23:00 and 00:30. A run that crosses midnight fails 6 date tests.
- Only one run at a time. If the app is running on the local copy (below), stop it first, because both use `cattle_test`.

## The guarded test app on port 5055
All commands are for Git Bash in the tools folder. Start the app as a background task.
```bash
cd /c/Users/niran/cattle-app-ui-tools
PY=/c/Users/niran/OneDrive/Desktop/cattle-app/.venv/Scripts/python.exe
$PY -B run_test_app.py > server.log 2>&1
```
- `guard.py` stops the start if the test address is missing, is the same as main, or is not `ep-fancy-truth`.
- Wait for `Running on` in `server.log`. The address is http://127.0.0.1:5055.
- To stop it, stop only this process: `MSYS_NO_PATHCONV=1 taskkill /PID $(cat server.pid) /F`. Never close all Python or Chrome programs.
- Start it again after a change in Python code or templates.

**If the internet is slow or drops,** use a copy of the test branch on this PC. Bad internet gives wrong measurements. The last Part 1 measurements were made this way.
```bash
$PY -B localcopy.py make      # reads the test branch into testbranch.dump. It then stops with "no permission to create database". That is expected
$PY -B dump2sql.py            # makes testbranch.sql from it
$PY -B localload.py load      # WIPES cattle_test and loads the copy
$PY -B run_local_app.py > server-local.log 2>&1
```
The copy is not there now. The last test run wiped it, so make it again. Delete `testbranch.dump` and `testbranch.sql` when you are done.

## UITEST rows
- They are test rows with made-up people, on the Neon test branch only. `seed_uitest.py` made them: about 60 animals, 76 tasks, 62 orders, 63 people and 14 milk customers, with very long names and texts. They were there on 28 Dec 2026.
- Their passwords are random and were never shown. Log in only as the demo users `admin`, `staff` and `customer`.
- The measuring scripts find the rows with `ids.json`. If the rows are ever made again, run `ids.py` again too.
- Marathi: use the same few long texts again. The free translation service has a limit. A text it refused is "not checked in Marathi", not a problem.
- Import files `uitest-ok8.csv` to `uitest-ok11.csv` have been used. For a new import on the test branch, make a file with a new tag number.
- No photo uploads.
- The rows belong to 28 Dec 2026. On a later day, pages about "today", such as the dashboard, Milk today and My milk, show other rows. A difference there is not always caused by Part 2. If it matters, measure the Part 1 code again on the same day.

---

# D. The tools and how to use them

Folder: `C:\Users\niran\cattle-app-ui-tools`. **Run everything from inside this folder**, with the test app running. The scripts use Node (`node`), the project's Python (`$PY` above) and, for pictures, `/c/Users/niran/anaconda3/python.exe`.

## Demo passwords
The browser script `cdp.mjs` reads the demo passwords from three environment variables, one for each demo user. If one is missing, it stops and names it.

| Environment variable | Demo user | Where to find the value |
|---|---|---|
| `DEMO_PW_ADMIN` | `admin` | `README.md` in the project, part "5. Run" |
| `DEMO_PW_STAFF` | `staff` | `README.md` in the project, part "4. Optional: demo data" |
| `DEMO_PW_CUSTOMER` | `customer` | `README.md` in the project, part "4. Optional: demo data" |

Set them in the terminal before the first use, in the same command as the script if the terminal does not keep them. Never write the values in a script, in this file or in a report.
```bash
export DEMO_PW_ADMIN=...  DEMO_PW_STAFF=...  DEMO_PW_CUSTOMER=...
export PATH="/c/Users/niran/OneDrive/Desktop/cattle-app/.venv/Scripts:$PATH"
```
Not checked yet: the changed login has passed a syntax check only. Try one page with `look.mjs` first.

## Saved results. Never change these folders
| Folder | What |
|---|---|
| `out-part1`, `shots-part1` | After Part 1: 406 results and 1684 pictures. **This is the "before" of Part 2** |
| `out-before`, `shots-before` | Before Part 1 |
| `hb-before-*.json`, `hb-after-*.json` | Saved rows of the task and milk forms, before and after Part 1 |
| `plan-review.json` | Full notes from checking the plan against the code |

`out`, `shots`, `look` and `print` are empty. New results go there.

## Measure
| Script | How to use | What it does |
|---|---|---|
| `sweep.mjs` | `for i in 0 1 2 3; do (LIMIT_S=95 node sweep.mjs 1 admin,customer,visitor,staff en,mr $i 4 > sz$i.txt 2>&1) & done; wait; cat sz?.txt` | Measures the pages and takes pictures, with 4 browsers. First number: 1 = main forms and lists, 2 = the rest. It skips what is done, so repeat it until nothing is left. To measure a page again, delete its file in `out` first |
| `left.mjs` | `node left.mjs` | Shows what is not measured yet |
| `impdone2.mjs` | `node impdone2.mjs` | The 2 "import finished" pages. First change the file numbers in it to new import files. It adds animals |
| `tab.mjs` | `for i in 0 1 2 3; do (LIMIT_S=70 node tab.mjs $i 4 tabjobs.json > tab$i.txt 2>&1) & done; wait; grep -h -e "covered [1-9]" -e FAIL -e LEFT tab?.txt` | Presses real Tab and Shift+Tab keys and shows covered fields. **This decides**, because `sweep.mjs` gives false reports about fields under the header. More lists: `tj_long.json`, `tj_head.json`, `tj_rest.json`. `jobs.py` makes `tabjobs.json` |
| `hid.mjs` | `node hid.mjs admin`, then `node hid.mjs customer` | Checks that hidden parts appear and disappear when they should. Its "Back to top" check must change in Part 2 |
| `hb.mjs` | `node hb.mjs before task`, `node hb.mjs before milk`, then the same with `after` | Saves the same forms and writes the saved rows to `hb-*.json`. **It overwrites the Part 1 files, so use other words, such as `p2before` and `p2after`.** Works only with `run_test_app.py`. `hb_rows.py` reads the rows and removes only its own (`UITEST-HB`) |
| `print.mjs` | `node print.mjs` | Prints 7 kinds of pages with an old and the new CSS, and compares the number of A4 pages. For Part 2, first put the Part 1 CSS in `old-style.css` (`git show 2675ef2:static/style.css`). Then change `--row-gap` in the script to a text that is only in the new CSS |
| `mrtext.mjs` | `node mrtext.mjs admin 0 1` | Marathi pages: lists texts that are still in English |
| `look.mjs` | `node look.mjs admin 1366,390 en task-new,dashboard` | Pictures of single pages, into `look` |

Used by the scripts above: `cdp.mjs` (starts its own browser, logs in), `pages.mjs` (list of all pages and states; new states and widths go here), `measure.js` and `cover.js` (the measurements), `fonts` (fonts from disk; `getfonts.py` gets them again).

## Compare
| Script | How to use | What it does |
|---|---|---|
| `diff.py` | `$PY -B diff.py`, or `$PY -B diff.py new 12`, or `$PY -B diff.py all:overlap 12` | Compares `out-before` with `out`: gone, left and new. **For Part 2, first change `out-before` to `out-part1` in the script** |
| `counts.py` | `$PY -B counts.py` | How many pages each shared cause touches |
| `an.py` | `$PY -B an.py rows task-new` | Shows one kind of result. Kinds: status, rows, width, star, hints, errors, cover, restcover, overflow, clipped, wraps, overlap, actions, head, h1, cards |
| `cmp.py` | `$PY -B cmp.py` | Compares staff pages with the same admin pages |
| `rows45.py`, `mkreport.py` | Read them as an example | The Part 1 table for the 45 problems, and the script that wrote section 7 of `UI_CONSISTENCY.md`. `mkreport.py` stops if section 7 is already there |

## Pictures
| Script | How to use | What it does |
|---|---|---|
| `pics.py` | `/c/Users/niran/anaconda3/python.exe -B pics.py` | Before/after pictures side by side. **For Part 2, first change the output folder from `part1` to `part2`, and `shots-before` to `shots-part1`.** If not, it writes over the Part 1 pictures. Also choose the pages |
| `sheet.py`, `sheet.sh` | `bash sheet.sh out.png 900 admin-en-task-new-1366 admin-mr-task-new-1366` | Puts pictures from `shots` next to each other |

## Guard, server and data
| Script | How to use | What it does |
|---|---|---|
| `guard.py` | Used by the others | Gives the test address only if it is the test branch and not main. Never prints it |
| `run_test_app.py`, `run_local_app.py` | See C | The app on port 5055, on the test branch or on the local copy |
| `localcopy.py`, `dump2sql.py`, `localload.py` | See C. `localload.py look` shows what is in `cattle_test` | Copy of the test branch on this PC |
| `conn.py`, `net.py` | `$PY -B conn.py` | Is the test branch reachable? How slow is the line? |
| `seed_uitest.py`, `ids.py` | `$PY -B seed_uitest.py`, then `$PY -B ids.py` | Makes the UITEST rows, only if they are gone. Then writes `ids.json` |
| `rep.py` | `from rep import rep` | Replaces text in a project file and keeps its line endings. Each old text must be there exactly once |
| `wait1.ps1` | `powershell -NoProfile -ExecutionPolicy Bypass -File wait1.ps1` | Waits up to 50 seconds for `sweep.mjs` to finish |

## Lessons from Part 1
- At most 4 test browsers. Run slow commands in parts of about a minute, and use `LIMIT_S`. `timeout node ...` leaves browsers open.
- To find test browsers that stayed open, look for `cattle-app-ui-tools` in the command line of `chrome.exe`. Stop only those, by process ID.
- To print Marathi from Python, use `PYTHONIOENCODING=utf-8`.

---

# E. Notes for the builder (from Claude, not rules from the user)

These come from reading the code against the plan. Nothing was built or tried. Check each one before you use it. Line numbers are for commit `2675ef2`. More detail is in `plan-review.json`. Those notes were made on an earlier draft of the plan. If they differ, the plan in B is right.

## Forms and the script that remembers typed values
- Sending forms with `fetch` instead was looked at and dropped. After an error the server answers with the same redirect as after a success, so the script could not tell them apart. It would also break login, CSRF and payments.
- Way that fits the plan: keep `flash` and the redirect. The flash category carries the field name, for example `error:qty`. `_flashes.html` turns it into `class="flash error" data-field="qty"`.
- `app.js` stores the values in `sessionStorage` when a form is sent. Key: user, form address and record (price forms: the hidden `product_id`). Refill only when the page has an error message.
- Then open the nearest `<details>` or dialog. An error about a hidden field goes to the top of the form.
- Day window: set `cal.dataset.open` to the date and refill after `loaded`. `openDay` must clear old errors. The customer sheet comes back with `?open=<id>`.
- The orders list has fields outside their form (`form="order-N"`). Use `form.elements[name]`. Several forms on a page have the same field names, so error ids must be unique.
- Forms with `data-inline`: add the field name only to failed answers. `test_milk.py:748` compares a whole success answer.
- `_milk_subscribe.html`: the variable `form` there means the products. Rename it, and pass the typed values as `form`. `terms_fields()` must not use `|num` on typed text. Read the weekdays with `getlist`.
- Add `data-once` to `_milk_subscribe.html` and `milk_subscription_form.html`. The "already a subscription" message must also show when the product list is empty. Cancel only when `request.endpoint == 'milk_new'`.
- `_terms_from` and `create_subscription` can return field and message. `_address()` can return all problems. The City box also needs `fx.inv` and `fx.err`.
- The `field` macro: pass the value and a label that is already translated in the template, so `test_i18n` finds it. Keep the order of attributes that tests check.
- Cart: the first submit button is Remove, so Enter removes a product. Fix: a hidden first submit button with `name="action" value="update" formnovalidate`.
- Rare, to report: two people saving the same username or tag at the same moment can get error page 500.

## Cards and CSS
- Put all card rules in `@media screen`, also the present 700 px `.farm-list` block. An A4 page is about 720 px wide.
- `.cards [hidden] { display: none !important }`, or the customer search shows hidden rows.
- Card rules must beat `table.compact td`. Set `td` to normal wrapping. `.table-wrap.scroll` needs `max-height: none` up to 1100 px.
- Cart, calendar year table and Nakshatras need `thead`. Mark the title cell with a class, not `:first-child`. `:empty` works only if the cell has no spaces.
- Milk bill: repeat the date or order number in each card.
- Task list: a container query (`container-type: inline-size`) and `td.task-what { min-width: 0 }`.
- Headings: `h3, .card h2 { font-size: 18px }`, and `.mcal-nav h2`, `.price-card h3`, `.mday-head h2`, `.sheet-head h2`.
- N3: `:last-child` is the Analytics link for admin. Use `.page-head .quick > details.menu:last-of-type .menu-items`.

## Menu and "Back to top"
- Make the list of Tab stops at each key press, only with items that can be seen, and ☰ last. Close the menu at `(min-width: 1101px)`. Open menu: `max-height: calc(100dvh - 62px); overflow-y: auto`.
- "Back to top": inside `<main>`, not on `body.home` and `body.an-body`. Decide from the height of `main`, not from the scroll position. Keep it out of print.
- Analytics height: use `getBoundingClientRect().top + scrollY`.

## Words
- Delete: `cattle_list.html`, `users.html`, `user_form.html`, `milk_bill.html`, `milk_farm_settings.html`, and the messages in `app.py` (about lines 1091, 1107, 3493, 3697).
- Approve and Reject: `app.py` (about 2962, 3096, 3520, 3554, 3822), `milk_bill.html:45-46`, `milk_farm_today.html:74`, `milk_my.html:57-58`. The posted and saved values stay the same.

## Test lines that will probably change
Do not weaken any check on what is saved. Show each old and new line in the report.
- `test_milk.py`: 201, 206, 207, 329, 850, 852, 868
- `test_customers.py`: 34, 63 to 65, 74, 83, 206
- `test_app.py`: 167, 169, 189, 421, 442 (must check "Delete"), 447, 448
- `test_ui.py`: 255, 321 to 326, 363, 364
- `test_flows.py`: 201
- `test_validation.py`: perhaps 426, 465, 466, 497 to 499

---
# F. Progress (written while building)

**28 Dec 2026, started 21:35.** The checks before the start were all correct. Before any change the rows for "Saved rows" were made with the Part 1 code: `hb-p2before-task.json` and `hb-p2before-milk.json` in `C:\Users\niran\cattle-app-ui-tools`.

- **Section 1, Forms: built, 22:10.** All forms use `fx.field` (`templates/_fields.html`). Task, register, login, cart, import and both subscription forms come back with typed values and messages beside the fields. Messages inside a page: flash category `error:<field>`, remembered values in `static/app.js` ("typed values"), form attribute `data-remember="<form>:<record>"`. `test_milk`, `test_customers`, `test_flows`, `test_validation`, `test_ui`, `test_app`: 178 passed. Changed test lines: `git diff tests`. Not yet checked in a real browser.
- **Section 2, Cards: built, 22:00.** `table.cards` in `static/style.css` (`wide`: up to 1100 px; the others by the width of their box, 632 px). Looked at in the browser at 390 and 768 px.
- **Sections 3 Menu, 4 Filters and words, 5 Look: built, 22:07.** New files `templates/_filters.html` and `templates/_to_top.html`. Full suite on the local database: 521 passed (22:07). Changed test lines: `git diff tests`.
- 22:16 Forms inside pages, real browser (`vforms.mjs admin|admin2|customer`): 45 ok, 0 bad.
- 22:18 Payments (`vpay.mjs`): 18 ok: double click, lost reply, error then corrected: always one payment. Remember script (`vkeep.mjs`): 16 ok.
- 22:24 JavaScript off (`vnojs.mjs`, first `MODE=bad`, then `MODE=good`): every form shows its message and saves.
- 22:28 Menu keys (`vmenu.mjs`): 16 ok. Same actions on cards as in the table (`vcards.mjs`): 35 lists ok. Hidden parts (`hid.mjs`): 26 ok.
- 22:30 New tests in `tests/test_forms.py` (30). **Full suite on the local database: 551 passed** (started 22:27). If code changes after this, run it again.
- 22:31 Measuring all pages again (`sweep.mjs`, results in `out/`, pictures in `shots/`), local copy on port 5055.
- 22:41 All 406 page results measured again and compared with Part 1. Fixed after that: task lists are cards up to 1100 px, delivery date box on phones, `*` on two more dates, space in the payment form.
- 22:41 Prints (`print2.mjs`, old app on port 5056 with `run_old_app.py`): 34 of 36 the same number of pages. Lists at 1024 px and customer menu at 1101 and 1280 px (`sweepx.mjs`): nothing cut.
- 22:47 **Full suite on the final code: 552 passed** (started 22:45).
- 22:52 Real Tab and Shift+Tab: 508 runs, no field covered. Payments (18), forms (45) and remembered values (16) checked again on the final code: all ok.
- 22:55 **Part 2 is done.** Report: section 8 of `UI_CONSISTENCY.md`. Pictures: `C:\Users\niran\cattle-app-ui-pictures\part2` (86). Test server stopped, `testbranch.dump` and `testbranch.sql` deleted. Nothing committed or pushed: that is for the user to decide.
