# utils/invoice_paypal.py — paying a HapiTech invoice with PayPal, and marking it paid once PayPal confirms the money.
# Only HapiTech's own invoices: invoices that clients send to THEIR customers never get this button.
import datetime as dt

from flask import url_for

from models import db
from models.projects import PaypalPayment
from models.work import Invoice
from utils import paypal
from utils.links import public_url


def pence(inv):
    return int(round(inv.totals[2] * 100))


def offered(inv):
    from utils.store import visible
    return (paypal.ready() and visible() and inv.status == "sent" and inv.lead and inv.lead.account
            and inv.lead.account.slug == "hapitech" and pence(inv) > 0)


def start(inv):
    """Start a PayPal checkout for the invoice. Returns the PayPal address to send the customer to."""
    if not offered(inv):
        raise paypal.PayPalError("This invoice can't be paid with PayPal.")
    import secrets
    amount = pence(inv)
    order_id, link = paypal.create_order(
        amount, f"invoice:{inv.id}", f"HapiTech invoice {inv.number}",
        public_url(url_for("customer.paypal_return", token=inv.token)), public_url(url_for("customer.invoice", token=inv.token)),
        request_id=f"ht-inv-{inv.id}-{secrets.token_hex(6)}")
    db.session.add(PaypalPayment(invoice_id=inv.id, order_id=order_id, amount_pence=amount))
    db.session.commit()
    return link


def finish(row):
    """Take the approved payment and settle the invoice. Safe to call twice. Returns the row's status."""
    if row.status in ("paid", "check", "refunded"):
        return row.status
    cap = paypal.capture(row.order_id)
    return settle(row, cap)


def settle(row, cap):
    if cap["status"] != "COMPLETED":
        raise paypal.PayPalError("PayPal is still processing this payment. We'll update the invoice when it clears.", "PENDING")
    # one winner if the customer's return and PayPal's webhook land together
    won = PaypalPayment.query.filter_by(id=row.id, status="created").update(
        {"status": "paid", "capture_id": cap["id"], "paid_at": dt.datetime.utcnow()}, synchronize_session=False)
    if not won:
        db.session.rollback()
        db.session.refresh(row)
        return row.status
    db.session.expire_all()
    row = db.session.get(PaypalPayment, row.id)
    inv = db.session.get(Invoice, row.invoice_id)
    problem = None
    if cap["currency"] != "GBP" or cap["pence"] != row.amount_pence:
        problem = f"PayPal took {cap['pence'] / 100:.2f} {cap['currency']}, not the £{row.amount_pence / 100:.2f} asked for."
    elif inv.status == "paid":
        problem = "The invoice was already marked paid, so this may be a second payment."
    elif pence(inv) != row.amount_pence:
        problem = f"The invoice changed to £{pence(inv) / 100:.2f} after the customer started paying £{row.amount_pence / 100:.2f}."
    if problem:
        row.status, row.note = "check", problem[:300]
        db.session.commit()
        _tell_aaron(inv, row, problem)
        return "check"
    from utils.task_money import record_payment
    inv.status, inv.paid_at = "paid", row.paid_at
    record_payment(inv)
    db.session.commit()
    _tell_aaron(inv, row)
    if inv.lead.email:
        try:
            from utils.client_mail import send_receipt
            send_receipt(inv)
        except Exception as exc:                         # the money is in: a failed email must not undo that
            print(f"[PAYPAL receipt {inv.number}] {exc}")
    return "paid"


def webhook(event):
    """A verified PayPal event. Anything that isn't one of our invoices (e.g. a Kindred order) is ignored."""
    kind, res = event.get("event_type"), event.get("resource") or {}
    if kind == "CHECKOUT.ORDER.APPROVED":                # they approved, then closed the tab before coming back
        row = PaypalPayment.query.filter_by(order_id=str(res.get("id") or "")).first()
        return finish(row) if row else "ignored"
    if kind == "PAYMENT.CAPTURE.COMPLETED":
        oid = ((res.get("supplementary_data") or {}).get("related_ids") or {}).get("order_id")
        row = PaypalPayment.query.filter_by(order_id=str(oid or "")).first()
        if not row or row.status != "created":
            return "ignored"
        return settle(row, {"id": res["id"], "status": res.get("status"), "currency": res["amount"]["currency_code"],
                            "pence": paypal.to_pence(res["amount"]["value"])})
    if kind == "PAYMENT.CAPTURE.REFUNDED":
        up = next((l["href"] for l in res.get("links", []) if l.get("rel") == "up"), "")
        row = PaypalPayment.query.filter_by(capture_id=up.rsplit("/", 1)[-1]).first() if up else None
        if not row or row.status == "refunded":
            return "ignored"
        back = paypal.to_pence(res["amount"]["value"])
        full = back >= row.amount_pence
        row.status = "refunded" if full else "check"
        row.note = f"£{back / 100:.2f} refunded in PayPal."
        db.session.commit()
        _tell_aaron(row.invoice, row, f"{row.note} The invoice still says paid: reopen it if it should be unpaid.")
        return row.status
    return "ignored"


def _tell_aaron(inv, row, problem=None):
    try:
        from routes.reviews_public import ADMIN_EMAIL
        from utils import email_html
        lead = inv.lead
        email_html.send(ADMIN_EMAIL, f"Check PayPal payment for {inv.number}" if problem else f"Paid: {inv.number} from {lead.name}",
                        heading="A PayPal payment needs checking" if problem else "Invoice paid with PayPal",
                        lines=[problem] if problem else [f"{lead.name} paid invoice {inv.number}. It's marked as paid."],
                        box=[("Invoice", inv.number), ("Amount", f"£{row.amount_pence / 100:,.2f}"), ("PayPal reference", row.capture_id or row.order_id)],
                        button={"label": "Open Money", "url": public_url(url_for("admin.money"))})
    except Exception as exc:
        print(f"[PAYPAL notify] {exc}")
