# routes/admin/contact.py — Contact customers: write to any client or past customer, see what was sent, invite people to a dashboard.
import json
import re
import secrets
from types import SimpleNamespace

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from models import db
from models.core import Account, AddOn, Note, User, slugify
from models.projects import SentEmail
from models.work import Lead
from utils import updates as upd

from . import admin_bp

ADDED_NOTE = "Added, ready to invite to their dashboard"
INVITE_FILE = "docs/dashboard-invite.md"
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")
SIGN = "\n\nThanks,\nAaron"
STARTERS = [
    ("Quick update", "A quick update from HapiTech", "Hi {name},\n\nJust a quick note to let you know that [your news].\n\nAny questions, just reply to this email." + SIGN),
    ("Work finished", "Your work is finished", "Hi {name},\n\nThe work you asked for is finished:\n\n- [what was done]\n\nHave a look when you get a minute. If anything isn't right, just reply and I'll sort it." + SIGN),
    ("Planned work on your site", "Planned work on your website", "Hi {name},\n\nI'll be doing some work on your website on [date], between [time] and [time]. It may be unavailable for a few minutes.\n\nThere's nothing you need to do." + SIGN),
    ("Time away", "I'm away for a few days", "Hi {name},\n\nI'm away from [date] to [date]. Your website carries on as normal.\n\nIf something urgent comes up, reply to this email with \"urgent\" in the subject." + SIGN),
    ("Something new", "Something new in your dashboard", "Hi {name},\n\nThere's something new in your dashboard:\n\n- [what's new]\n\nLog in to have a look." + SIGN),
]


def _clients():
    return Account.query.filter(Account.kind == "client", Account.status != "archived").order_by(Account.name).all()


def _owner(a):
    return User.query.filter_by(account_id=a.id, role="owner").order_by(User.id).first()


def _past(clients):
    """People who've asked HapiTech for work and aren't clients: [(email, name)]."""
    from utils.hapitech_account import get
    ht, have = get(create=False), {(upd.owner_email(c) or "").lower() for c in clients}
    out = {}
    if ht:
        for lead in Lead.query.filter(Lead.account_id == ht.id, Lead.email.isnot(None), Lead.status != "spam").order_by(Lead.created_at.desc()):
            email = lead.email.strip().lower()
            if EMAIL.fullmatch(email) and email not in have:
                out.setdefault(email, lead.name)
    return sorted(out.items(), key=lambda p: p[1].lower())


def _person(name, email):
    return SimpleNamespace(id=None, name=name or "there", contact_name=name or "there", contact_email=email)


def _contacts():
    """Everyone who can be written to: [{v, name, email, kind}]. v is what the form sends: a client's slug, or an address."""
    clients = _clients()
    out = [{"v": c.slug, "name": c.name, "email": upd.owner_email(c), "kind": "Client", "who": c} for c in clients]
    return out + [{"v": e, "name": n, "email": e, "kind": "Asked for work", "who": _person(n, e)} for e, n in _past(clients)]


def _recipients(form):
    """([(client or person, address)], error). Each "to" is a client's slug, an address, or Name <address>."""
    known, out, seen = {c["v"]: c for c in _contacts()}, [], set()
    for v in [x.strip() for x in form.getlist("to") if x.strip()][:500]:
        c = known.get(v) or known.get(v.lower())
        if c and not c["email"]:
            return [], f"There's no email address for {c['name']}. Add one on their client page, or take them out."
        if not c:
            m = re.fullmatch(r"(?:(.{1,120}?)\s*<)?([^<>]+?)>?", v)
            if not m or not EMAIL.fullmatch(m.group(2)):
                return [], f"“{v[:80]}” isn't a customer or an email address."
            c = {"who": _person(m.group(1), m.group(2)), "email": m.group(2)}
        if c["email"].lower() not in seen:
            seen.add(c["email"].lower())
            out.append((c["who"], c["email"]))
    return out, None


@admin_bp.route("/updates/people")
def updates_people():
    """What the To box suggests: the best eight for what's typed, or every client (?all=1)."""
    every, words = _contacts(), (request.args.get("q") or "").lower().split()
    if request.args.get("all"):
        rows = [c for c in every if c["kind"] == "Client" and c["email"]]
    else:
        rows = [c for c in every if all(w in f"{c['name']} {c['email'] or ''}".lower() for w in words)][:8]
    return jsonify({"people": [{k: c[k] for k in ("v", "name", "email", "kind")} for c in rows],
                    "clients": sum(c["kind"] == "Client" and bool(c["email"]) for c in every)})


def _draft(form):
    return {"title": (form.get("subject") or "").strip()[:150], "body": (form.get("body") or "").strip()[:8000]}


@admin_bp.route("/updates", methods=["GET", "POST"])
def updates():
    show = {"sent": "sent", "invite": "invite", "new": "invite"}.get(request.args.get("show"), "write")
    if request.method == "POST":
        return _invite() if request.form.get("kind") == "invite" else _write()
    if show == "sent":
        batches = {}
        for m in SentEmail.query.order_by(SentEmail.id.desc()).limit(300):
            batches.setdefault(m.batch, []).insert(0, m)
        first = db.session.query(db.func.min(SentEmail.created_at)).scalar()
        older = Note.query.filter(db.or_(*(Note.body.like(f"{k} emailed: %") for k in ("Message", "Update", "Invite"))))
        older = older.filter(db.or_(Note.body.like("Invite emailed: %"), Note.created_at < first)) if first else older
        return render_template("admin/contact/sent.html", show=show, batches=list(batches.values()),
                               older=older.order_by(Note.created_at.desc()).limit(60).all())
    if show == "invite":
        return _invite_page()
    draft = {"title": "", "body": ""}
    again = SentEmail.query.filter_by(batch=request.args.get("again", "")).first()
    if again:
        draft = {"title": again.subject, "body": again.body}
    return _write_page(draft, to=request.args.getlist("to"))


# ---------------------------------------------------------------- write

def _write_page(draft, to=(), preview=None):
    known = {c["v"]: c for c in _contacts()}
    picked = [{"v": v, "name": known[v]["name"] if v in known else v} for v in dict.fromkeys(to)]
    starters = [{"label": a, "subject": b, "body": c} for a, b, c in STARTERS]
    starters += [{"label": s["title"], "subject": s["title"], "body": s["body"]} for s in upd.sections()]      # docs/client-updates.md
    return render_template("admin/contact/write.html", show="write", picked=picked, draft=draft, starters=starters, preview=preview)


def _render(people, sec):
    who = people[0][0] if people else _person("Sam", "sam@example.com")
    return upd.page(who, sec)[1]


@admin_bp.route("/updates/preview", methods=["POST"])
def updates_preview():
    people, _ = _recipients(request.form)
    sec = _draft(request.form)
    return jsonify({"html": _render(people, {"title": sec["title"] or "Subject", "body": sec["body"] or "Your message shows here."}),
                    "who": people[0][0].name if people else None, "count": len(people)})


def _write():
    f = request.form
    sec, action = _draft(f), f.get("action")
    people, error = _recipients(f)
    again = dict(to=f.getlist("to"))
    if not error and not (sec["title"] and sec["body"]):
        error = "Add a subject and a message."
    if not error and not people and action == "send":
        error = "Choose who it's for."
    gap = re.search(r"(?<!\[)\[[^\[\]\n]{1,40}\](?!\])", sec["title"] + "\n" + sec["body"])
    if not error and gap and action == "send":
        error = f"There's still a gap to fill in: {gap.group(0)}"
    if error:
        flash(error, "err")
        return _write_page(sec, **again)
    if action != "send":
        if action == "test":
            try:
                upd.send(people[0][0] if people else _person(current_user.name, current_user.email), sec, to=current_user.email)
                flash(f"Test sent to {current_user.email}.", "ok")
            except Exception as exc:
                print(f"[CONTACT test] {exc}")
                flash("The test couldn't be sent. Try again in a minute.", "err")
        return _write_page(sec, **again, preview=_render(people, sec))
    batch, sent, failed = secrets.token_hex(8), [], []
    for who, to in people:
        row = SentEmail(batch=batch, account_id=who.id, to_name=who.name[:160], to_email=to, subject=sec["title"], body=sec["body"])
        try:
            upd.send(who, sec, to=to)
            sent.append(who.name)
            if who.id:
                db.session.add(Note(account_id=who.id, author_id=current_user.id, body=f"Message emailed: {sec['title']}"))
        except Exception as exc:
            print(f"[CONTACT] {type(exc).__name__}: {exc}")
            row.error = "The mail server refused it."
            failed.append(who.name)
        db.session.add(row)
        db.session.commit()                       # one at a time, so a crash part-way still shows who has had it
    if sent:
        flash(f"Sent to {', '.join(sent)}.", "ok")
    if failed:
        flash(f"Not sent to {', '.join(failed)}. Nobody else is affected.", "err")
    return redirect(url_for("admin.updates", show="sent"))


# ---------------------------------------------------------------- dashboard invites

def _invite_section(a):
    secs = upd.sections(INVITE_FILE) or abort(500)
    return secs[0 if a.has_feature("jobs") or len(secs) < 2 else 1]


def _invite_page():
    waiting, done = [], []
    for a in _clients():
        owner = _owner(a)
        item = {"a": a, "to": upd.owner_email(a), "owner": owner}
        if owner and owner.is_active_flag:
            done.append(item)
        else:
            waiting.append({**item, "html": upd.page(a, _invite_section(a))[1]})
    return render_template("admin/contact/invite.html", show="invite", waiting=waiting, done=done)


def _invite():
    """Send (or test) a dashboard invite. Sending switches on their login, and the Friends plan if ticked."""
    from utils.plans import start_friends
    a = Account.query.filter_by(slug=request.form.get("client"), kind="client").first_or_404()
    test, to = request.form.get("action") == "test", upd.owner_email(a)
    back = redirect(url_for("admin.updates", show="invite") + f"#c-{a.slug}")
    if not to:
        flash(f"{a.name} has no email address yet. Add one on their client page.", "err")
        return back
    if not test:
        owner = _owner(a)
        if owner is None:
            owner = User(email=to, username=to, name=a.contact_name, role="owner", account_id=a.id)
            db.session.add(owner)
        owner.is_active_flag = True
        ad = a.addon()
        if ad is None:
            ad = AddOn(account_id=a.id, kind="reviews_updates", status="paused")
            db.session.add(ad)
        if request.form.get("friends") and ad.status != "friends":
            start_friends(ad)
        db.session.commit()
    sec = _invite_section(a)
    try:
        upd.send(a, sec, to=current_user.email if test else to)
    except Exception as exc:
        print(f"[INVITE] {exc}")
        flash("The email couldn't be sent. Try again in a minute.", "err")
        return back
    if test:
        flash(f"Test of {a.name}'s invite sent to {current_user.email}.", "ok")
    else:
        db.session.add(Note(account_id=a.id, author_id=current_user.id, body=f"Invite emailed: {sec['title']}"))
        db.session.commit()
        flash(f"Invite sent to {a.name}. Their login is on.", "ok")
    return back


@admin_bp.route("/updates/new", methods=["POST"])
def invite_new():
    """Add someone as a client, with their login off until the invite is sent."""
    from utils.features import PRESETS
    f = request.form
    name, who = (f.get("business") or "").strip()[:120], (f.get("contact_name") or "").strip()[:120]
    email = (f.get("email") or "").strip().lower()
    error = None
    if not name or not EMAIL.fullmatch(email):
        error = "Add their business name and email."
    elif User.query.filter(db.func.lower(User.email) == email).first():
        error = "That email already has a login."
    if error:
        flash(error, "err")
        return redirect(url_for("admin.updates", show="invite"))
    base, n, slug = slugify(name), 2, slugify(name)
    while Account.query.filter_by(slug=slug).first():
        slug, n = f"{base}-{n}", n + 1
    domain = re.sub(r"^https?://", "", (f.get("domain") or "").strip().lower()).strip("/") or None
    preset = f.get("features") if f.get("features") in PRESETS else "all"
    a = Account(kind="client", name=name, slug=slug, contact_name=who or None, contact_email=email, domain=domain,
                trade=(f.get("trade") or "").strip()[:120] or None, town=(f.get("town") or "").strip()[:120] or None,
                features=None if preset == "all" else json.dumps(PRESETS[preset]))
    db.session.add(a)
    db.session.flush()
    db.session.add(User(email=email, username=email, name=who or None, role="owner", account_id=a.id, is_active_flag=False))
    db.session.add(Note(account_id=a.id, author_id=current_user.id, body=ADDED_NOTE))
    db.session.commit()
    flash(f"{name} added. Check their invite, then send it.", "ok")
    return redirect(url_for("admin.updates", show="invite") + f"#c-{a.slug}")
