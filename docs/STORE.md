# The store

Public pages at `/store`. Your side is **Admin → Store**.

## What you'll see in the dashboard

| Tab | What's there |
|---|---|
| To do | Jobs to accept or decline, downloads to acknowledge, payments to check |
| In progress | Jobs you accepted. Each one is also a task |
| Done | Nothing left to do, or refunded |
| Customers | Everyone who has ordered. Open one to see the page they see |
| Supporters | People paying £4.99 a month |
| Products | Change a name, description or price, or hide something |

- **Jobs** (websites, apps, support, training): **Accept** makes a task with everything they told you and emails them. **Decline** refunds that job and emails them, with your reason if you give one. You can still cancel and refund a job after accepting it.
- **Downloads** are delivered at once and can't be refunded from here. Press **Got it**.
- **An order with both** has each job answered on its own. Declining a job leaves the download with them.
- **Refund not confirmed** means PayPal didn't answer. Press **Try the refund again**. It can't refund twice.
- Checkouts nobody paid for aren't shown, and are deleted after 30 days.

## What customers get

1. An order confirmation and receipt by email, straight away.
2. For jobs, a second email when you accept or decline.
3. **Your orders** at `/store/orders`: downloads, bookings, receipts and their £4.99 support. They have no password. We email a 6-digit code to the address they ordered with. It lasts 10 minutes, and they stay signed in for 24 hours. The browser that paid can open that one order for two hours without a code.

Customers pick a day, time and time zone. You see UK time and theirs, and a warning if two bookings overlap. They must give 24 hours' notice.

## VAT

Prices are the full amount paid. If **Your business** has a VAT number, the store and receipts say prices include 20% VAT and show how much. With no number, VAT isn't mentioned, because an unregistered business can't charge it.

## Monthly support

£4.99 a month at `/store/support`, run by PayPal. It's optional and unlocks nothing. People cancel it in Your orders or in PayPal. The price is `PENCE` in `utils/supporters.py`; a new price makes a new PayPal plan, and current supporters stay on theirs. Kindred's payment step links to it (`tools/paypal/kindred-support.sh` installs that line).

## Who can see the store

Only you, until PayPal has **live** keys. In test mode (sandbox) you can buy things with pretend money. Those orders are marked Test and never counted in Money.

## Prices

- Support is £18.75 an hour (`HOURLY` in `utils/store.py`). Weeks and months are that times their hours.
- A week is 37.5 hours, two weeks 75, a month 150.
- Type a price on a support product to use that instead.

## Changing what's sold

Descriptions, questions and bundle contents are in `utils/store_catalogue.json`. After adding a product, run `flask --app app deploy` on the server.

Bundle files: `node tools/store/pack.mjs` makes the zips, pictures and 3D previews, `--server` sends the zips, `--views` makes only the previews. Previews are lighter copies, never the files on sale. The viewer is `tools/store/viewer.mjs`, built by `node tools/rig/build.mjs`. A bundle stays hidden until its zip is on the server.

## For developers

- `routes/store.py` pages and downloads · `utils/store.py` prices, basket, PayPal, emails · `routes/admin/store.py` dashboard · `models/store.py` tables `store_products`, `store_orders`
- `utils/buyers.py` customer codes · `utils/supporters.py` monthly support · `static/js/store.js` basket, booking calendar, gallery · tables `store_jobs`, `supporters`, `supporter_payments`
- PayPal calls and the webhook are shared with invoices (`utils/paypal.py`, docs/PAYMENTS.md).
- Tests: `tests/test_store.py`
