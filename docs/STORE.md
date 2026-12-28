# The store

Public pages at `/store`. Your side is **Admin → Store**.

## What you'll see in the dashboard

| Tab | What's there |
|---|---|
| To do | Paid orders waiting for you, and any payment to check |
| Done | Finished and refunded orders |
| All | Everything, including checkouts nobody paid for (deleted after 30 days) |
| Products | Change a name, description or price, or hide something |

Each order shows its type (service or 3D models), the customer, what they paid and every answer they gave. Model bundles deliver themselves, so they go straight to Done. You get an email for every order, and the money is in **Money** under Store.

**Refunds:** make them in PayPal. The order changes to Refunded and its downloads stop.

## Who can see the store

Only you, until PayPal has **live** keys. In test mode (sandbox) you can buy things with pretend money. Those orders are marked Test and never counted in Money.

## Prices

- Support is the UK minimum wage for 21 and over, plus 35%. That's £17.16 an hour now and £17.83 from 1 April 2027. It changes by itself. The rates are in `utils/store.py` (`WAGE`): add the new one each year when gov.uk announces it.
- A week is 37.5 hours, two weeks 75, a month 150.
- Type a price on a support product to use that instead.

## Changing what's sold

Descriptions, questions and bundle contents are in `utils/store_catalogue.json`. After adding a product, run `flask --app app deploy` on the server.

Bundle files: `node tools/store/pack.mjs` makes the zips and pictures, `--server` sends the zips. A bundle stays hidden until its zip is on the server.

## For developers

- `routes/store.py` pages and downloads · `utils/store.py` prices, basket, PayPal, emails · `routes/admin/store.py` dashboard · `models/store.py` tables `store_products`, `store_orders`
- PayPal calls and the webhook are shared with invoices (`utils/paypal.py`, docs/PAYMENTS.md).
- Tests: `tests/test_store.py`
