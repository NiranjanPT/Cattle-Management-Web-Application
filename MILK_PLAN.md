# MILK_PLAN: handover for a new chat

Written on 28 Dec 2026. Changed on 29 Dec 2026 with the user's four decisions (marked **[29 Dec]**).

**State:** step 1 is done on the local branch `milk-orders`, not committed: migration 0013 is approved, and is in
`schema.sql` and `tests/test_scripts.py`. It has run on the local `cattle_test` database only, never on Neon.
Every step of the plan is built (steps 1 to 5). See "Progress".

- **A.** The user's request, word for word
- **B.** The approved plan, changed only where a **[29 Dec]** decision replaces it
- **C.** The user's additions, word for word. **Where B and C differ, C wins. The [29 Dec] decisions win over all.**
- **D.** What C changes in B, and the answers to additions 7 and 8
- **E.** Files and line numbers
- **F.** Warnings for the builder

---

# A. The user's request, word for word

```text
Change how milk is added and ordered. First only read the code and show me a plan. Change nothing before my yes.

Problem: when I add milk in the Milk module, the app sends me to Products & stock and asks for stock. Milk needs no stock.

What I want:
1. ADD MILK: I add, edit, price and hide a kind of milk inside the Milk module (Milk > Settings). Fields: name, price per litre, short description, optional photo, available yes/no. No stock field. After saving I stay in the Milk module.
2. ONE MILK, TWO PLACES: the same milk also shows in Products & stock and in the shop. It is one record, so a price or name changed in one place changes everywhere. In Products & stock, the stock column says "Not needed" for milk, and its Edit opens the milk form and returns to the page I came from.
3. NO STOCK FOR MILK: never ask for, check, reduce or show stock for milk, and leave it out of low-stock warnings and stock counts. Ghee, paneer and other products keep stock exactly as now.
4. CUSTOMER: anyone can see the milk and its price per litre. The customer chooses the litres, then one of two ways:
   a) "Order once": for one chosen delivery date, through the normal cart and order
   b) "Subscribe": the existing milk subscription
   A visitor logs in or registers first, then returns to the same milk with the litres kept.
5. APPROVAL: both ways are "Waiting for approval" until the admin approves. Before that, nothing appears in deliveries, bills or sales. If rejected, the customer sees it with the reason. The customer always sees the status.
6. AFTER APPROVAL: one-time milk orders for today also appear on Milk > Today, marked "One time", so I can see all the milk to deliver. A one-time order is charged only in its order, never also in the monthly milk bill, and is counted only once in Analytics.
7. Staff cannot add milk, change prices or approve.
8. Existing subscriptions, prices, price history, bills, payments and old orders stay unchanged.

In the plan, tell me:
- how milk is stored now, why it opens Products & stock, and every place that uses stock for milk
- what already works, especially order and subscription approval, so it is not built twice
- how a cart with both milk and other products works: approval, stock and cancelling
- how the maximum litres and the milk cutoff time apply to one-time orders
- whether a migration is needed. If yes, show it to me and do not run it.
- any question only I can answer

Rules: English and Marathi, the same shared form fields and cards as the other pages, works at 390 px, with tests for each point. Local test database and Neon test branch only. No commit, no push, nothing on main.
```

---

# B. The approved plan

# Milk: add it in the Milk module, order it once or subscribe, approve before anything counts

## Context

Adding milk sends you to Products & stock and asks for stock, which milk does not need. You want milk managed in the Milk module as one record that also shows in Products & stock and the shop. Customers can order it once or subscribe, and nothing counts until the admin approves.

**Your decisions (28 Dec 2026)**
- One-time milk: the customer chooses Morning or Evening.
- Milk photo: left out for now.
- Staff limits cover **all** products: only the admin changes prices and approves orders. Staff can still change stock and mark orders delivered.
- A plan change to **more** milk also waits for approval. Less milk is still done at once.

I read the code only. I did not look at the main database.

---

## 1. How it works today

**How milk is stored.** Milk is a row in `products` with category `Milk`. Subscriptions point to that row, so it is already one record for the name. The **price is in two places**, and this is the real fault:

| Price | Used by |
|---|---|
| `products.price` | shop, website, cart, orders, Products & stock |
| `milk_prices` (price from a date, with history) | subscriptions, bills, Milk > Settings |

Changing one does not change the other.

**Why it opens Products & stock.** Milk > Settings has no form to add milk. With no milk yet it shows a link to the general product form (`templates/milk_farm_settings.html:28`; the same link is in `templates/milk_subscription_form.html:5`). That form has a Stock box and returns to Products & stock after saving. Once one milk exists, Milk > Settings has no "add" link at all.

**Every place that uses stock for milk** (milk is treated like any product)

| Place | What it does |
|---|---|
| `app.py` `product_form` (2577), `services/checks.py` `product_problems` | asks for stock, checks it, saves it |
| `templates/products.html:11` | shows stock, red or yellow at 5 or less |
| `templates/shop.html:17-21`, `templates/site_products.html:16-17` | "n in stock", "Out of stock", highest quantity |
| `app.py` `cart_add` (2367), `cart` (2408, 2439) | refuses more than the stock |
| `app.py` `cart` (2448) | takes stock when the order is placed |
| `app.py` `order_status` (2528-2535) | returns stock on Cancel, takes it again on un-cancel |

The red/yellow number is the only low-stock warning. The dashboard and Analytics have no stock counts. Subscriptions never touch stock.

## 2. What already works (used again, not built twice)

| Already there | Still missing |
|---|---|
| Orders start as `Pending`. Only `Confirmed` orders reach the delivery list; only `Delivered` ones reach bills and sales | Staff can confirm. An order can jump from Pending to Delivered. No "Rejected", no reason |
| Extra milk on one day waits for the admin, with Approve / Reject and a remark, in "Needs your answer" on Milk > Today | **A new subscription has no approval: it is active and billed from its first day.** Raising the plan has none either |
| Price history, 0.5 L steps, 50 L limit, cutoff, `parse_qty`, `locked_reason`, `earliest_start` in `services/milk.py` | One-time orders do not use them: whole numbers only, no date |
| Login returns to the page asked for | It drops what follows `?`, so the litres are lost. Registering always goes to the shop |

---

## 3. What I will build

### Milk form (admin only)
- Milk > Settings gets **+ Add milk**, and **Edit** on each milk. Fields: name, price per litre, short description, available yes/no. No stock, no unit (always litre). Saving stays in Milk > Settings.
- The price typed there applies from today and is added to the history. An unchanged price adds nothing. The "price from a date" form stays.
- **One price:** for milk, the shop, website, cart and Products & stock read `milk_prices`, so a price set for a later date also starts by itself. Past bills do not change.
- A milk with no price in `milk_prices` shows "Price not set yet" and cannot be ordered. Its form is filled in with the old shop price, so one Save fixes it.
- Not available: hidden from the shop and from new subscriptions. Running subscriptions continue, as now.

### Products & stock
- Milk shows "Not needed" in the stock column. Its Edit opens the milk form and returns to the same page, search and page number (`?back=`, already in the app).
- "Milk" leaves the category list of the general form, with a link to the milk form for the admin. The server also refuses it.
- **Staff:** price is shown but locked, and the server refuses a change. Stock, name and description stay editable. **Adding a new product becomes admin only**, because it needs a price.

### Customer
- Milk cards in the shop and on the public Products page show the price per litre, a litres box (− / +), **Order once** and **Subscribe**.
- A visitor logs in or registers first, then lands on the same milk with the litres kept (`next` keeps the full address, and register uses it too).
- **Order once:** choose date and Morning/Evening, then Add to cart, then the normal order.
- **Subscribe:** the existing form, with milk and litres already filled in.
- My orders and My milk show Waiting for approval, Approved/Confirmed, or Rejected with the reason. A waiting subscription can be withdrawn; **[29 Dec]** a withdrawn request is deleted, as day requests are now.
- **[29 Dec] Home delivery off:** one-time milk can still be ordered. The cart shows the notice, and the customer confirms "I will collect it from the farm". If the cart has other products too, the whole order is collected. The order keeps this pickup mark even if home delivery is switched on later. Subscriptions stay as they are now.
- **[29 Dec]** The order page of an approved pickup order shows the collection time and the farm's message, in English and Marathi.

### Approval (admin only, reason required to reject)
- **Orders:** on Customer orders, as now, plus Reject with a reason. **[29 Dec]** A rejected order is saved as `Cancelled` with a separate `rejected` mark, not as a new status. The mark counts only while the status is `Cancelled`. `Pending` is shown as "Waiting for approval". Staff cannot touch a waiting, rejected or cancelled order. On an approved one they can still set Delivered or Cancelled.
- **[29 Dec] Approving a pickup order:** the admin must enter a collection time (from and to, "to" later than "from") and can add a short message, for example "Please collect the milk from the farm between 6:00 and 8:00 AM". Only the admin can write or change them, until the order is delivered or cancelled.
- **New subscriptions and plan changes to more milk:** in the existing "Needs your answer" box on Milk > Today, and in the menu's red count. A subscription the admin adds is approved at once.
- "More milk" means more litres per delivery, or more litres per month. The old plan continues until you answer.
- **No charge for days before approval.** If the asked start day has passed, the approval form suggests tomorrow. You can change it, but not to a past day.
- Waiting and rejected subscriptions are kept out in one shared place (`_subs`), plus the five queries that read the table directly: `is_milk_subscriber`, `_TO_SETTLE`, `_bill_summary`, `create_subscription` and the Analytics snapshot.

### After approval
- One-time milk appears on Milk > Today for its date with a **One time** badge: in the Today and tomorrow lists, the litre totals, print, Excel and the dashboard's milk tile. A ✓ Delivered button marks the order delivered.
- A subscriber's extra milk on a non-delivery day is now called "One-time order". It will say "Extra day", because that one **is** on the monthly bill.
- **Analytics:** one-time milk counts under its kind of milk, with its litres, and not again under Shop. Total sales stay the same. The Milk sold tile will be higher than the Bills page by these orders. Old orders stay where they are now.

---

## 4. Your questions

**A cart with milk and other products** stays **one order with one approval**.

| Step | Milk | Ghee, paneer... |
|---|---|---|
| Place order | no stock check | stock checked and taken, as now |
| Ghee is short | nothing is ordered; milk stays in the cart | cut to what is left, as now |
| Approve | whole order, delivered on the milk date | same |
| Reject or cancel | nothing to return | stock returned once |

- You cannot approve half an order. Reject it with a reason, and the customer orders again.
- An order with one-time milk is paid on delivery. The "add to my monthly bill" tick is not offered for it, so milk can never be charged twice. Ghee ordered alone keeps the tick.

**Highest litres:** the same rule as subscriptions: 0.5 to 50 L of each milk per order, in half litres, checked in the cart and again when ordering.

**Cutoff:** the same time as in Milk > Settings (8:30 PM unless changed). Before it, the earliest date is tomorrow; after it, the day after. Never today, and at most 90 days ahead. It is checked again at Place order; if the time has passed, nothing is ordered and the message is beside the date. You can approve after the cutoff.

**Price of a one-time order:** the price valid on the delivery date, fixed when the order is placed.

**Order still waiting after its date:** it stays waiting. You give a new date or reject it.

---

## 5. Migration 0013: approved, run on local cattle_test only

**[29 Dec]** The SQL is in `migrations/versions/0013_milk_orders_approval.py`; that file replaces the draft that was here.
It only adds things. Every existing subscription becomes `Approved`. No price, bill, payment or order changes.

| Where | What is added |
|---|---|
| `milk_subscriptions` | `approval` (Waiting, Approved, Rejected), `owner_remark`, `decided_by`, `decided_at` |
| `milk_subscriptions_not_approved` | a check: Waiting and Rejected are `Stopped`, with `end_date` before `start_date` |
| `milk_subscriptions_one_waiting` | one waiting request per customer and milk. `idx_milk_sub_live` stays as it is |
| `milk_plan_requests` | requests for more milk; one waiting per subscription; weekdays need at least one day (NULL is refused); `plan_before` keeps the plan as it was when the customer asked |
| `orders.milk_slot` | marks an order with one-time milk, Morning or Evening |
| `orders.rejected` | the rejected mark; counts only while the status is `Cancelled` |
| `orders.owner_remark`, `decided_by`, `decided_at` | the reason for rejecting, who decided and when |
| `orders.farm_pickup` | the customer collects the whole order; default no |
| `orders.collect_from`, `collect_to`, `pickup_message` | collection time and message; both times or neither, "to" later than "from" |

- The milk date, and the collection day, use the existing `orders.expected_delivery`.
- `delivery_unavailable` is not used for pickup: the old code clears the date with it and resets it when it confirms.
- Old orders have none of these, so they behave exactly as today.
- Undo (downgrade): subscriptions never approved are deleted, then everything 0013 added is removed. **[29 Dec]** It does
  not change any order: a rejected order is already `Cancelled`.
- The tests run it on the local and Neon test databases only, after the user's yes. For the live site, later and only on
  the user's word: back up, run it on main, then push. The present live code keeps working with it.

---

## 6. Files

- `app.py`: milk form routes; one price helper for milk; `product_form`, `cart_add`, `cart`, `order_status`, `create_subscription`, `milk_change` (its saving part shared with approval), `milk_my`, `milk_new`, `_subs`, `_delivery_sheet`, `farm_milk_order_done`, `login_required`, `register`
- `services/milk.py` (the "more milk" rule, words), `services/checks.py`, `services/analytics.py`
- New: `migrations/versions/0013_milk_orders_approval.py`, `templates/milk_kind_form.html`, `templates/shop_milk.html`, one shared milk card, `tests/test_milk_orders.py`
- Templates changed: `milk_farm_settings`, `milk_farm_today`, `products`, `product_form`, `shop`, `site_products`, `cart`, `orders`, `order_detail`, `milk_my`, `_milk_subscribe`, `login`, `register`
- `i18n.py` (every new text in Marathi), `schema.sql`, `README.md`

All forms use `_fields.html`; litres use the existing − / + box; lists use the existing cards. The buttons work without JavaScript.

## 7. Tests and checks

- **One group of tests for each of your 8 points**, plus: mixed cart (order, reject, cancel, short ghee), cutoff and 50 L limits, Approve pressed twice, a late approval bills nothing earlier, a price change appears in every place, login and register keep the litres, staff refused by the server and not only by a hidden button.
- **Before/after check of the migration:** old subscriptions, prices, bills, payments and orders give the same numbers.
- **Existing tests that must change**, because the rule changed: staff confirming or cancelling waiting orders (`test_app`, `test_customers`, `test_ui`), staff adding products or changing prices (`test_validation`, if used there), and customers' new subscriptions being active at once (`test_milk`, `test_forms`). I will list every old and new line, and no check on saved data gets weaker.
- Full suite on local `cattle_test`, not between 23:00 and 00:30. Then `pytest --neon` once. **This wipes the Neon test branch, including the UITEST rows kept there.**
- In the browser: the whole path as visitor, customer, staff and admin, in English and Marathi, at 390 px and on a wide screen, with no sideways scrolling.
- No commit, no push, nothing on main.

## 8. My choices: tell me if you want one changed

1. Milk and other products in one cart make one order with one approval.
2. An order with one-time milk is always paid on delivery.
3. Adding any new product becomes admin only.
4. One-time milk counts under Milk in Analytics, not under Shop.
5. Customers still cannot cancel an order themselves, as now.

---

# C. The user's additions, word for word

```text
Plan approved with the additions below, but do NOT build in this chat. Write only MILK_PLAN.md in the project folder: the full plan word for word, these additions, and the file and line numbers you found. No passwords. Then stop. No commit.

Additions:
1. One order has only one milk date and one Morning/Evening. So the customer chooses them once, in the cart, for all the milk in it. Changing the date shows the right price before ordering.
2. If the price changed since the cart was shown, tell the customer the new price and ask them to press Place order again.
3. Milk that is hidden, or has no price, cannot be ordered even if it is already in a cart. An old cart with milk from before this update must open without an error.
4. If the admin changes the delivery date at approval, the ordered price stays the same and the customer sees the new date.
5. While a request for more milk is waiting: if the customer lowers, pauses or stops the plan, or sends a new request, the old request is withdrawn. Approving must never bring back an old plan.
6. New code always sets approval itself: customer = Waiting, admin = Approved. Never depend on the database default. Test it.
7. If home delivery is switched off, tell me how one-time milk works then.
8. Before go-live, tell me what happens to Waiting subscriptions if I must return to the old version, because the old code does not know "Waiting".
9. Show me the final 0013 file before you run it on ANY database, and wait for my yes.
```

---

# D. What the additions change, and the answers

These are the planner's notes, not the user's words.

**Addition 1 (date in the cart).** Replaces "choose date and Morning/Evening, then Add to cart" in B. "Order once" puts only the litres in the cart. The cart has one date and one Morning/Evening for all its milk, shown only when it holds milk.
- The separate page `templates/shop_milk.html` is no longer needed.
- The price follows the date in the browser, as the subscribe form does (`data-prices`, `static/app.js:122`). Without JavaScript, "Update quantities" shows it.
- After login or registering, the visitor returns to the same milk with the litres filled in, and presses Order once again.

**Addition 2 (changed price).** The cart sends back the prices it showed. The server compares them inside the order's transaction. If one differs, nothing is ordered, no stock is taken, and the new price is shown. Do it for every product, not only milk.

**Addition 3 (hidden or no price, old carts).** Today a hidden product drops out of the cart without a word (`_cart_lines`, `app.py:2347`). Milk must be named in a message instead, and Place order must refuse it. Old carts hold `{product id: whole number}` and no date: read the litres as they are, and let the customer choose the date.

**Addition 4 (new date at approval).** The price is already fixed in `order_items.price`; approval must not touch it or `orders.total`.

**Addition 5 (waiting request for more milk).** Lower, pause, stop, or a new request withdraws (**[29 Dec]** deletes) the waiting one, in the same transaction. A plan change by the admin should withdraw it too. Approve locks the subscription, then the request, and refuses if the request is no longer waiting or the plan has stopped.

**[29 Dec] Rule:** a request for more milk cannot be approved if the plan was changed, paused or stopped after the
request. The admin sees why and can only reject it. (The new code deletes the request at such a change; this rule also
catches changes made in the old version.)

**[29 Dec] How the rule is checked:** `milk_plan_requests.plan_before` (TEXT NOT NULL) holds the plan at the time of the
request, always in this fixed form: `litres|frequency|weekdays|slot|status`.

| Part | Form | From |
|---|---|---|
| litres | always one decimal: `2.0` | the subscription's **last** row in `milk_subscription_terms` |
| frequency | `daily`, `every_2`, `every_3`, `weekdays` | the same row |
| weekdays | sorted numbers with commas, `0,3`; empty for the other frequencies | the same row |
| slot | `Morning`, `Evening` | `milk_subscriptions.slot` |
| status | `Active`, `Paused`, `Stopped` | `milk_subscriptions.status` |

Examples: `2.0|daily||Morning|Active`, `1.5|weekdays|0,3|Evening|Paused`.
- One function in `services/milk.py` writes it, both when the customer asks and when the admin answers. Test it.
- Use the **last** terms row, not the one in force today. A change planned before the request must not look like a new
  change when its day comes. A later change is always the last row.
- Use the saved status, never "paused today", for the same reason.
- A pause with a last day (all pauses by customers) leaves the status `Active`, so the text does not show it. Approving
  must also refuse if a row in `milk_pauses` for that subscription has a later `created_at` than the request.

**Addition 6.** `create_subscription` gets the approval as a required argument with no default value, and writes it in the INSERT.

## Answer to addition 7: home delivery switched off

**Today** the switch is only a notice. Customers see "No home delivery available for now", and the admin's approval form starts with "Delivery unavailable" ticked. It blocks no order, and subscriptions ignore it. It counts as off until the admin turns it on.

**[29 Dec] The user's decision:** one-time milk can still be ordered while the switch is off.
- The cart shows the notice, and the customer confirms "I will collect it from the farm".
- The order waits for the admin's approval. If the cart has other products too, the whole order is collected.
- Approving it needs a collection time, and can have a message (see "Approval" in B).
- "Delivery unavailable" is not offered for one-time milk, because that order always has a date.
- The pickup mark stays on the order even if home delivery is switched on later.
- Subscriptions stay as they are now.

## Answer to addition 8: returning to the old version

**With the first draft of the migration, this was not safe.** The old code reads a Waiting **or Rejected** subscription as an active one. It would show it for delivery and bill every past day from its first day.

**[29 Dec] The fix, now in 0013:** save Waiting and Rejected subscriptions in a form the old code already treats as "stopped before it started":
- `status = 'Stopped'`, and `end_date` = the day before the request was made, which is always before its first day.
- Approving sets `status = 'Active'`, clears `end_date`, and sets the first day, in one UPDATE with `approval`.

The old code then delivers nothing and bills nothing. The customer's request is not visible there, and they can subscribe again. When the new version returns, the requests are still waiting.

`idx_milk_sub_live` stays **as it is**, and `milk_subscriptions_one_waiting` is added.

Other effects of the old version:

| What | In the old version |
|---|---|
| Waiting request for more milk | not seen; the old plan continues |
| Approved one-time milk order | missing from Milk > Today; visible only in Customer orders |
| Waiting orders | staff can confirm them again |
| Rejected orders | shown as Cancelled, without the reason. Saving the row does not return ghee stock again |
| Pickup orders | look like delivery orders; the collection time and message are not shown |
| Cancelling an order with one-time milk | adds its litres to the milk's stock, which was never taken |
| Milk added in the new version | "Out of stock" in the shop, because its stock is 0. Its price is the last one saved, if the milk form also writes `products.price` |

To return: put the old code back, but **do not undo migration 0013**. Undoing it deletes the waiting requests. Add a test that runs the old rules on Waiting and Rejected rows: no delivery and no bill.

Repeat this answer to the user before go-live.

**Found in the code while writing 0013 (29 Dec), for the next steps:**
- **Cart:** the old code adds up `session["cart"]` on every page and multiplies it by the price. Half litres saved there
  can break its pages. Keep one-time milk in its own session key, so an open cart survives a return to the old version.
- **Stale requests for more milk:** the old code lets a customer lower or stop a plan without withdrawing the waiting
  request. The rule under addition 5 blocks approving it, with `plan_before` and `milk_pauses.created_at`.
- **Two subscriptions:** a customer can subscribe again in the old version while a request waits. Approving must first
  check for a running one. `idx_milk_sub_live` refuses it too, but as a database error.
- **First day moved at approval:** the row in `milk_subscription_terms` (`effective_from`, `anchor`) must move with it.
- **Rejected mark:** clear it when an order leaves `Cancelled`, or a later normal cancel would show as Rejected.

---

# E. Files and line numbers

At commit `8c075b8`, branch `ui-fixes`. Search by name if the numbers have moved.

**`app.py`: products, shop, cart, orders**

| Line | What |
|---|---|
| 302, 310 | `login_required`; line 310 drops what follows `?` |
| 563, 582-587 | `inject`: menu counts; `cart_count` adds up quantities (count a milk line as 1) |
| 618, 646 | `_parent`, `_page_label`: add the new milk form here |
| 876, 889, 919, 939 | `login`; `logout` (clears the cart); `register`; line 939 always goes to the shop |
| 2310 | `PRODUCT_CATEGORIES` |
| 2316, 2329, 2347 | `shop`, `_cart_cut_to_stock`, `_cart_lines` |
| 2360, 2367 | `cart_add`; stock check |
| 2401, 2406-2410, 2438-2441, 2448 | `cart`; whole numbers and stock check; locked check; stock taken |
| 2427-2428 | the monthly bill tick |
| 2470, 2479 | `order_detail`, `ORDER_STATUSES` |
| 2509, 2528-2535 | `order_status` (staff and admin today); stock returned and taken again |
| 553, 2552 | `home_delivery`, `set_home_delivery` |
| 2564, 2577, 2581-2603 | `products`; `product_form` (staff and admin today); saving |
| 4066 | dashboard count of pending orders |

**`app.py`: milk**

| Line | What |
|---|---|
| 1008, 1090 | why an account is kept |
| 2626, 2632 | `milk_products`, `_price_history` |
| 2618, 2642 | `_SUB_SQL`, `_subs` |
| 2681, 2687 | `is_milk_subscriber`, `milk_waiting` |
| 2694, 2711, 2715 | `_price_deliveries`, `_TO_SETTLE`, `settle_deliveries` |
| 2753, 2763 | `_bill_summary`; the list of people |
| 2815, 2834 | `_sub_or_404`, `_terms_from` |
| 2858, 2879, 2883 | `create_subscription`; "already subscribed" check; INSERT |
| 2995, 3010, 3062 | `_subscribe_offer`, `milk_my`, `milk_new` |
| 3218, 3230-3243 | `milk_change`; the saving part to share with approval |
| 3269, 3312 | `milk_pause`, `milk_stop` |
| 3378, 3392, 3426 | `_delivery_orders`, `_delivery_sheet`, `milk_delivery_export` |
| 3476, 3490-3496 | `milk_prices`; the saving part to share with the milk form |
| 3524, 3587 | `milk_request_decide` (pattern for approve/reject), `milk_sub_new` |
| 3732, 3759, 3785 | `_reply`, `_open_requests`, `_milk_top` |
| 3794, 3868, 3870 | `farm_milk`; `farm_milk_order_done`; it takes only orders on the milk bill |
| 3945, 3971 | `farm_milk_settings`, `milk_dashboard` |
| 4151, 4169 | `_analytics_links`; the customer link uses the "milk" mark |

**Services**

| Place | What |
|---|---|
| `services/milk.py:27, 60` | `MAX_LITRES`, `parse_qty` |
| `services/milk.py:36, 46` | `KINDS`, `REASONS` ("One-time order" becomes "Extra day") |
| `services/milk.py:103, 114, 130` | `requests_open`, `earliest_start`, `locked_reason` |
| `services/milk.py:255, 264` | `deliveries_per_month`, `price_on` |
| `services/checks.py:155` | `product_problems` |
| `services/analytics.py:161, 168-176` | `_SALES`; shop orders by category |
| `services/analytics.py:297, 301` | running subscriptions; orders on the milk bill |

**Templates and script**

| Place | What |
|---|---|
| `shop.html:16-21`, `site_products.html:15-17` | price, stock, order button |
| `cart.html:15-16, 26, 31, 33` | lines, delivery details, bill tick, Place order |
| `orders.html:16, 29-33`, `order_detail.html:3, 7, 13, 17` | statuses and expected delivery |
| `_order_date.html:6-8` | "Delivery unavailable" and the date |
| `products.html:3, 10-12`, `product_form.html:11` | Add product, price, stock, Edit; Stock box |
| `milk_farm_settings.html:18, 21, 28`, `milk_subscription_form.html:5` | price cards; the links to the product form |
| `milk_farm_today.html:15-39, 55, 59-86, 94-96` | "Needs your answer", totals, list, products only |
| `milk_my.html:10-17`, `_milk_subscribe.html:6, 9, 19, 26` | subscribe form; values filled in |
| `login.html:14`, `register.html:15` | links that must keep `next` |
| `base.html:30, 40, 49` | menu marks; the Milk item |
| `static/app.js:44, 101, 122, 411, 430` | order status, − / + box, price by date, `data-once`, remembered values |

**Tests that meet the changed rules**

| Place | Why |
|---|---|
| `test_app.py:353-359` | staff cancel a waiting order and un-cancel it |
| `test_customers.py:153-176, 188-192, 202-213` | staff confirm orders |
| `test_ui.py:171`, and `:91` if opened by staff | staff confirm; the Add product page |
| `test_app.py:71` | staff may open `/admin/products/new` |
| `test_validation.py:396-399` | staff add a product |
| `test_milk.py:200-216, 520`, `test_forms.py:166-173` | a customer's subscription is active at once |
| `test_dashboard.py:29, 93` | only if the "Pending orders" tile gets the new words |
| `test_scripts.py:19-23` and `TABLES` | list 0013 and the new table |

---

# F. Warnings for the builder

1. **`alembic upgrade head` in the project folder uses `DATABASE_URL`, which is the MAIN database.** Never run it by hand for this work. The tests pass their own test address.
2. **Running `pytest` runs every file in `migrations/versions/`.** So once 0013 is there, any test run applies it. Because of addition 9: write 0013, show it, wait for the user's yes, and only then run `pytest`.
3. `schema.sql` must hold the same statements as the migrations, in the same order (`test_scripts.py:38`).
4. `pytest --neon` wipes the Neon test branch, including the UITEST rows.
5. Do not start the full suite between 23:00 and 00:30.
6. Never put the `csrf` value in a form that uses GET: it would appear in the address.
7. For every changed test, show the old and new lines. Do not weaken a check on saved data.
8. No commit, no push, nothing on main without the user's word.

---

# Progress

| Step | State |
|---|---|
| 1. Migration 0013, `schema.sql`, migration tests | done 29 Dec 2026, local `cattle_test` only, not committed |
| 2a. Milk form and one milk price | done 29 Dec 2026, not committed. Full suite 580 passed (local `cattle_test`) |
| 2b. Order once, and staff limits on all products and orders | done 29 Dec 2026, not committed. Full suite 600 passed (local `cattle_test`) |
| 2c. The admin's answer to orders, and one-time milk on Milk > Today | done 29 Dec 2026, not committed. Full suite 623 passed (local `cattle_test`) |
| 5A. Subscription approval and "more milk" approval | done 29 Dec 2026 |
| 5B. Analytics for one-time milk, waiting count under filters, un-cancel stock check, the rest of B | done 29 Dec 2026 |
| 5C. Full suite on local `cattle_test` | 656 passed, 29 Dec 2026 |
| 5D. Commit, 0013 on the Neon test branch, test app with UITEST examples | done 29 Dec 2026: commit `b102033` on `milk-orders`; test branch 0012 -> 0013; app on port 5055 |
| 3. Neon test branch, then main, then push | done 29 Dec 2026, with the user's yes: test branch, then main (backup `backup-before-0013`), then `main` fast-forwarded to `milk-orders` |

Tests of step 1, in `tests/test_scripts.py` (search "0013"): old rows stay the same and become Approved; wrong rows are
refused, also a request without `plan_before`; undo with new rows and upgrade again; Waiting and Rejected milk is never delivered or billed by the app code of
`8c075b8`. Full suite: 556 passed.

**Step 2a (29 Dec 2026), built as the user asked:**
- `farm_milk_kind` in `app.py`, `/farm/milk/settings/milk/new` and `/farm/milk/settings/milk/<id>`, admin only:
  name (80), price per litre, short description (300), available. Unit is always `litre`; stock 0 and never asked.
  Saving goes to Milk > Settings, or to a safe `?back=` (Products & stock keeps its search and page).
- The price typed applies from today (`_save_milk_price`, shared with the "price from a date" form); an unchanged price
  adds nothing; deliveries before today keep their rate. `products.price` of a milk is kept equal to today's price only
  for the old code (`_copy_milk_price`); the new code never reads it for milk.
- One price: `with_milk_price` gives milk its `milk_prices` price in `shop`, `site_products`, `_cart_lines`, `cart_add`
  and `products`. No price yet: "Price not set yet", no Add to cart, left out of the cart; its form offers the old shop
  price, so one Save sets it.
- Products & stock: milk stock "Not needed"; Edit (admin only) opens the milk form with `?back=`. Staff see milk without
  Edit. `product_form` has no Milk category (`OTHER_CATEGORIES`, refused by the server too); an old link to a milk there
  goes to the milk form for the admin and is 403 for staff. Milk > Settings and the admin's subscription form link to the
  milk form, never to the product form.
- Tests: `tests/test_milk_orders.py` (24), English and Marathi. `test_app.py` (`ADMIN_ONLY`) and `test_forms.py` (`FORMS`)
  list the new page; no existing check was changed or weakened.

**Step 2b (29 Dec 2026), built as the user asked: order once, and staff limits.**
- **Shop:** a milk card has a litres box (0.5 to 50, half litres, − / +) and **Order once**; no stock is shown, checked
  or taken for milk (`_milk_add`). The website's Order button ignores milk stock. Other products: as before.
- **Cart:** one-time milk is in `session["milk_cart"]` ({id: "1.5"}), apart from `session["cart"]`, so an open cart
  survives a return to the old version. Milk left in an old `cart` (whole numbers) moves there as it is
  (`_milk_cart`). One milk day and Morning/Evening for all milk (`session["milk_when"]`), from `_milk_days`: tomorrow
  until the cutoff, then the day after, at most 90 days ahead. Prices are the ones of the milk day; app.js updates
  them when the day changes; without JavaScript, Update quantities does. A milk line counts 1 in the menu's cart count.
- **Hidden or unpriced milk** stays in the cart, named "Cannot be ordered now: why", and Place order refuses while it is
  there. Checked again inside the order's transaction.
- **Place order** (`_place_order`): the page sends back the price of every line (`price_N`, all products, not only
  milk) and the newest order number (`last_order`). In one transaction with `pg_advisory_xact_lock(ORDER_LOCK,
  customer)`: an order newer than `last_order` with the same lines is a double click (shown, nothing new); with other
  lines, nothing is ordered and the customer checks again. Then products are locked; a price that differs (or is not
  sent) is shown as "The price of X is now ₹Y" and nothing is ordered; stock as before (milk excluded). The order is
  saved with `status='Pending'` written by the code, `milk_slot`, `expected_delivery` = the milk day, `farm_pickup`,
  and `bill_with_milk=0` whenever it has milk (the tick is not offered).
- **Home delivery off and milk in the cart:** the notice and "I will collect it from the farm" (" (the whole order)" with
  other products) must be ticked; the order gets `farm_pickup=1`. A cart without milk: as before.
- **Order page:** "Milk day: Wed 16 Dec 2026, Evening" and "Collect from the farm".
- **Staff limits, all products** (`product_form`, `order_status`): only the admin adds a product (staff 403, no
  "+ Add product"), changes a price (staff see it read-only; a changed price is refused beside the field and nothing
  is saved), and confirms, cancels or sets any status. Staff may only set Delivered on a Confirmed order (403 for the
  rest); they see a status box only on confirmed orders, with Confirmed/Delivered, and "✓ Mark delivered" on its page.
- **Cancel or un-cancel** returns or takes stock only for products that are not milk. "Delivery unavailable" is ignored
  for an order with milk, so its day is kept.
- Tests: `tests/test_milk_order_once.py` (20, English and Marathi), including two clicks at the same moment in two
  threads. Full suite 600 passed.

**Existing tests changed in 2b, because the rule changed (no check on saved data weakened):**

| Test | Old | New |
|---|---|---|
| `test_app.py` `farm_pages`, `ADMIN_ONLY` | staff open `/admin/products/new` (200) | the page is in `ADMIN_ONLY`: staff get 403 |
| `test_app.py` `test_order_then_cancel_returns_stock` | staff cancel, un-cancel, cancel | staff are refused (403, stock unchanged); the admin does the same steps, same stock checks |
| `test_app.py` two checkouts | no price sent | `price_N` of the price shown is sent |
| `test_validation.py` `test_product_rules_beside_the_field` | staff add a product | the admin adds it; same five messages |
| `test_validation.py` "pressed again: now it is ordered" | no price sent | `price_N` sent |
| `test_customers.py` three expected-delivery tests | staff confirm | the admin confirms; same checks |
| `test_customers.py` home delivery switch | `delivery_unavailable` read on staff's list | read on the admin's list (staff have no form on a waiting order) |
| `test_ui.py` green count | staff confirm the order | the admin confirms it |
| `test_milk_orders.py` (2a) | staff new milk product: category refused; cart showed today's price; old cart milk left out | 403; the cart shows the price of the milk day; old milk is named "Cannot be ordered now" |

**My choices in 2b, tell me if one should change:**
1. Staff may only set **Delivered** on a confirmed order, not Cancelled (B said "Delivered or Cancelled"; your 2b words
   name only delivered).
2. Staff can still change a product's name, unit, category and "Show in shop"; only the price is locked.
3. The milk day is filled in with the first possible day; Morning/Evening must be chosen.
4. A page that sends no price (opened before this update) is refused once like a changed price.
5. The cart's "Delivery address" stays required for pickup orders.

**Not built yet (as asked):** reject with a reason, collection time and message, subscription approval and "more
milk" approval, "Waiting for approval" as the shown word, the One time badge on Milk > Today, Analytics for one-time
milk, the shop's Subscribe button and login keeping the litres, and the menu's green count for staff.

**Step 2c (29 Dec 2026), built as the user asked: the admin's answer to orders.**
- **Customer orders** (`manage_orders`): "Waiting for approval (n)" first, oldest first, following the list's search and
  area filters (hidden while another status is chosen). Each: items (milk in litres), total, milk day and
  Morning/Evening, phone, address, "Home delivery" or "Farm pickup", notes. The admin answers there
  (`templates/_order_answer.html`); staff see it without forms. In the list below a waiting order has no status box,
  only "Answer". Words shown: Waiting for approval, Approved, Delivered, Cancelled, Rejected (`ORDER_WORDS`,
  `order_word`; saved values unchanged).
- **One endpoint** (`order_status`, row locked `FOR UPDATE`). Pending -> Confirmed = Approve (`_approval`): a day (not
  in the past), Morning/Evening for milk, for pickup `collect_from` < `collect_to` and a message of 200 at most; sets
  `decided_by`, `decided_at`; prices and total are never touched. Pending -> Cancelled = Reject: a reason (200 at most)
  is required; saved as Cancelled, `rejected=1`, `owner_remark`; stock of products that are not milk returns once.
  Pending -> Delivered is refused. Forms from the answer (`answer=1`) find an answered order and say "Order #N was
  already answered: X. Nothing was changed." Leaving Cancelled drops the mark and the reason.
- **Later changes:** on the order's page the admin changes the status, the day, Morning/Evening and, while approved,
  the collection time and message. The list's row form has no time fields: it keeps what is saved.
- **Customer's order page:** Status (with the reason when rejected), milk day and Morning/Evening, Home delivery or
  Collect from the farm, collection time and message (not when cancelled). My orders shows the same words.
- **Milk > Today** (`_one_time_orders`, `_delivery_sheet`): approved (and delivered) one-time milk for the day and slot,
  in its own table "One-time milk", marked "One time" or "Farm pickup" (with the collection time), no prices, its
  litres in the day's totals, the first line, the Excel list and the dashboard's tile (read in the dashboard's order
  count statement, so it stays at 20 statements). ✓ Delivered (`farm_milk_order_done`, staff too) on its day or later;
  it is never on a monthly bill (`bill_with_milk` stays 0).
- From the plan: a subscriber's extra milk on a non-delivery day is now called **"Extra day"** (`msub.KINDS`,
  `REASONS`; the saved value stays "One-time").
- Tests: `tests/test_order_answer.py` (23, English and Marathi), including two admins answering at the same moment.
  Changed old tests (rule or word changed): `test_app.py` cancel test (rejecting a waiting order now needs a reason,
  one refused try added); `test_customers.py` two messages "confirmed:" -> "approved:"; `test_milk_order_once.py`
  "Pending" -> "Waiting for approval" in the staff list. No check on saved data weakened.

**Choices in 2c, tell me if one should change:**
1. A waiting order can only be approved or rejected: the status box no longer offers Pending, and cancelling a waiting
   order is always a reject with a reason.
2. The waiting list follows the search and area filters.
3. Un-cancelling a rejected order removes the rejected mark and the reason.
4. Staff see the waiting list, read only.

**Not built yet:** subscription approval and "more milk" approval (and their red count), Analytics for one-time milk
(the plan: under its milk, not under Shop), the shop's Subscribe button, login keeping the litres, the green count for
staff.

**Next step:** 2d only when the user asks: subscription approval (B "Approval", "New subscriptions and plan changes to
more milk", additions 5 and 6).

**Step 5, part A (29 Dec 2026): approval of subscriptions and of more milk.**
- `create_subscription(..., *, approval)`: no default. A customer's (`milk_new`) is `Waiting`: saved `Stopped`, ending
  yesterday (before its first day), so no version of the app delivers or bills it. The admin's (`milk_sub_new`) is
  `Approved`. One waiting request per customer and milk (a clear message, before the unique index). The subscribe
  form offers only milk not asked for.
- Kept out everywhere: `_subs` reads only `approval='Approved'` (so do `_sub_or_404`, the delivery list, settling and
  the customer's own changes); also `is_milk_subscriber`, `_TO_SETTLE`, `_bill_summary` and the Analytics snapshot.
- `milk_sub_answer` (admin): Approve from a first day (suggested: the asked day, or tomorrow once passed; never in the
  past): Active, no end, `settled_through` cleared, the terms row moved to the first day. Refused while a subscription
  for the same milk runs (asked in an older version). Reject: a reason (200 at most); the customer can ask again.
  Withdrawn (deleted) by the customer while waiting (`milk_sub_withdraw`).
- More milk (`milk_change`, a customer): `msub.is_more` (more litres a delivery, or a month) makes a
  `milk_plan_requests` row with `plan_before` (`msub.plan_text`, from the LAST terms row and the saved slot and
  status); the plan stays. Less or the same: at once. A new request, less milk, pause, stop and any change by the admin
  withdraw (delete) the waiting one (`_withdraw_plan_request`); the customer can withdraw it (`milk_plan_withdraw`).
- `milk_plan_answer` (admin): locks the subscription, then the request. Refused when the request is no longer waiting,
  or `_plan_ask_problem`: stopped, `plan_before` differs, or a pause created after the request; then only Reject.
  Approve from a day (suggested as above, never in the past, not after the plan's end), with the shared `_save_terms`.
- Milk > Today, "Needs your answer": new subscriptions (asked terms, slot, first day) and more milk (now and asked),
  with the reason a request can only be rejected; counted in the box and in the menu's red count (`milk_waiting`).
- My milk: "Your requests" (Waiting with Withdraw; Rejected with the reason and Ask again, for 30 days or until asked
  again), and "More milk asked" on the plan (also in its settings). Read in the page's first query (`_my_milk`), so the
  page keeps its query count.
- Tests: `tests/test_milk_approval.py` (27, English and Marathi), including two admins at once. Changed old tests (the
  rule changed: a customer's subscription and more milk wait): `test_milk.py` (Bala's and Meera's subscriptions are
  approved by the admin; Kiran's 1 -> 1.5 L is a request the admin approves), `test_forms.py` `subscription()`.

**Step 5, part B (29 Dec 2026): the remaining parts.**
- Analytics (`services/analytics.py` `_SALES`): delivered one-time milk (an order with `milk_slot`) counts under its
  milk (`milk:<id>`, with its litres in Milk sold), not under the shop; older orders with milk stay under the shop's
  Milk. Waiting, approved and cancelled orders count nothing, as before.
- Customer orders: a filter (area, search or another status) that hides waiting orders shows "N orders wait for
  approval in all" with "Show all orders".
- Un-cancelling an order (also a rejected one): its products are locked, then compared with the stock; not enough of
  one: nothing changes and the message names it. Taken once (the order row is locked).
- From B "Customer": the shop's milk card has **Subscribe** for customers (the subscribe form with the milk and the
  litres; app.js keeps the link's litres). The website's milk card has the litres, **Order once** and **Subscribe**
  (a GET form, no csrf). `login_required` keeps the whole address (`next` with what follows "?"); the login page's
  sign-up link and register keep `next`, so a visitor comes back to the same milk with the litres. The shop shows that
  milk with the litres filled in; the subscribe form takes `?product_id=` and `?qty=`.
- README.md: the module "Milk orders and approval" and `milk_plan_requests` in the data model.
- Tests: `tests/test_milk_finish.py` (6). Changed: `test_milk_order_once.py` (the website's milk card is now a form).
- Kept as is (a choice): staff still see the green count of waiting orders on Customer orders.

**Step 5, part D (29 Dec 2026).**
- Commit `b102033` "Milk orders step 5: subscription approval, analytics", pushed to `origin/milk-orders` only;
  `origin/main` is still `8c075b8`.
- Migration 0013 ran on the **Neon test branch only** (script in the session's scratch folder, not in the project).
  Proof before it ran, printing no address: the guard (test host differs from main's and is `ep-fancy-truth`), then
  the database itself (3 demo users, 63 UITEST users, revision 0012). After: 0013; its 15 subscriptions are Approved.
  **Main is still at 0012.**
- UITEST examples on the test branch: milk order #65 (home delivery), farm pickup order #66 (both for 31 Dec 2026),
  a waiting subscription (id 36, from 1 Jan 2027) and a request for more milk (id 1). Orders carry the note
  "UITEST example".
- **Go-live (29 Dec 2026, the user's yes):** the user made the Neon backup `backup-before-0013`
  (br-hidden-morning-a180c0md, from production). 0013 ran on main once, after proving the target (DATABASE_URL is the
  production endpoint ep-cold-salad-a1k7hv5a, revision 0012, no UITEST rows): main is at **0013**, every row count is
  the same. Then `main` was fast-forwarded to `milk-orders` and pushed. Going back: roll back in Vercel and **keep
  0013** ("Answer to addition 8": the old code runs on it; undoing it deletes waiting requests).
