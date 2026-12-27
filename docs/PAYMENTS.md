# Payments: how the money works

Updated 27 Dec 2026. **Admin → Money** shows every payment in one place. Each pound is counted once.

| Money from | How it's paid | How it reaches the dashboard |
|---|---|---|
| HapiTech invoices | "Pay with PayPal" on the invoice, or bank transfer | PayPal marks it paid by itself. For a transfer, press **Mark paid** |
| Client payments (upkeep, website work) | As now | You record them on the client's Money tab |
| Kindred orders | PayPal on the Kindred website | Copied from Kindred. You accept or decline in **Admin → Kindred orders** |

**Not affected:** invoices that clients (Roland, Ray and so on) send to their own customers. They never get a PayPal button, and that money never touches HapiTech.

## 1. HapiTech invoices

1. Send an invoice as usual.
2. The customer opens their link and presses **Pay with PayPal**. PayPal hosts the payment page; no card details reach our server.
3. When PayPal confirms the money, the invoice is marked paid, the customer gets a receipt and you get an email.

If they close the tab before coming back, PayPal's notification (the webhook) finishes the job.

**"Check this payment"** appears in Money when something doesn't add up: the amount differs, the invoice changed while they were paying, or it was already paid. The invoice is left alone. Look at it in PayPal, put it right, then press **Sorted**.

**Refunds:** make them in PayPal. Money shows the refund and you get an email. The invoice still says paid, so reopen it if it should be unpaid.

## 2. Kindred orders

Kindred takes the order and the money itself. The dashboard reads its orders and passes on your answer.

| Status | Meaning | What you can do |
|---|---|---|
| Awaiting payment | Ordered, not paid | Cancel |
| Review | Paid, waiting for you | **Accept**, or **Decline** (refunds the customer in full) |
| Accepted | You're making it | Refund only in PayPal |
| Delivered | Finished | |
| Refunded / Cancelled | Closed | |

- Orders refresh when you open the page (at most once a minute) and in the site's regular background jobs.
- If Kindred is down, the last copy stays on screen with a note, and nothing is lost.
- Delivering files is still done with Kindred's own command (see its `website/README.md`).

## 3. Switching it on (once, needs sudo)

Nothing below is set yet. Until it is, there's no PayPal button and Kindred orders shows "Not connected yet".
**Never put these values in the code, in chat or in email.**

### PayPal on HapiTech invoices
1. At developer.paypal.com → Apps & Credentials, create an app on your business account. Start with **Sandbox**.
2. In the app, add a webhook to `https://hapitech.dev/api/v1/paypal/webhook` with these events: `CHECKOUT.ORDER.APPROVED`, `PAYMENT.CAPTURE.COMPLETED`, `PAYMENT.CAPTURE.REFUNDED`.
3. Add to `/etc/hapitech/hapitech.env`:

   ```
   PAYPAL_CLIENT_ID=...
   PAYPAL_SECRET=...
   PAYPAL_WEBHOOK_ID=...
   PAYPAL_MODE=sandbox
   ```
4. `sudo systemctl restart hapitech`, then pay a test invoice with a sandbox account.
5. When that works, make the same app and webhook under **Live**, swap in the live values and set `PAYPAL_MODE=live`.

Sandbox and Live have different IDs, secrets and webhook IDs. Mixing them is the usual cause of failures.

### Kindred orders
1. Make one long random key: `openssl rand -hex 32`
2. Put the **same** line in both `/etc/hapitech/hapitech.env` and `/etc/kindred/kindred.env`:

   ```
   KINDRED_DASHBOARD_KEY=...
   ```
3. `sudo systemctl restart kindred hapitech`
4. Open Admin → Kindred orders. Use `KINDRED_URL` only if Kindred moves from `https://hapitech.dev/kindred/`.

Kindred needs the version with the dashboard link installed first (branch `dashboard-link`). Its own PayPal settings are separate and live in `/etc/kindred/kindred.env`.

## 4. If something's wrong

| You see | Likely cause |
|---|---|
| No PayPal button | ID or secret missing, the invoice isn't "sent", or its total is £0 |
| "PayPal notifications: Not set up" | `PAYPAL_WEBHOOK_ID` is missing. Payments still work if the customer returns to the invoice |
| Paid in PayPal, not here | Check the webhook's event log in PayPal. A wrong webhook ID makes us refuse the message |
| "Kindred answered with an error (404)" | Kindred has no key set (it needs 32+ characters), or it's an older version |
| "Not allowed" from Kindred | The two keys don't match |
| "Couldn't reach Kindred" | `systemctl status kindred` |

`journalctl -u hapitech | grep -E "PAYPAL|KINDRED"` shows what failed. Secrets are never logged.

## 5. For developers

- `utils/paypal.py` PayPal calls and webhook checks · `utils/invoice_paypal.py` invoice rules · `utils/kindred.py` order copy and actions · `utils/ledger.py` counts each payment once · `routes/admin/money.py` screens and CSV
- Tables: `paypal_payments`, `shop_orders`
- Webhook messages are verified with PayPal before they're trusted, and a payment is settled once even if the customer's return and the webhook arrive together.
- Tests: `tests/test_dashboard.py`; Kindred's side: `website/test_server.py` (`DashboardLinkTest`)
