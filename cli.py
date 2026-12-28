# cli.py — operational commands (run with `flask <command>` from the app folder).
#
#   flask deploy                    backup DB, bring migrations up to date (used by the server one-liner)
#   flask create-admin EMAIL        make EMAIL an admin (login is by emailed code, no passwords)
#   flask setup-clients             fill in Roland's / Ray G account details (idempotent)
#   flask import-site-reviews SLUG PATH_TO_CLIENT_SITE
#                                   import the reviews hard-coded in a client site's app.py (idempotent)
#   flask import-bench PATH         import benchmark models/prompts/fixtures/published results (idempotent)
#   flask seed-dev                  LOCAL ONLY: demo logins + data (codes show on screen locally)
import ast
import datetime as dt
import json
import os
import secrets
import shutil

import click
from flask import current_app

from models import db


def register_cli(app):
    for cmd in (deploy, create_admin, setup_clients, import_site_reviews, import_google_reviews, import_review_file, import_lab, clear_lab, add_tasks, open_tasks, seed_dev, tick, add_draft_posts, import_assets):
        app.cli.add_command(cmd)


# ---------------------------------------------------------------- deploy

def _sqlite_path():
    uri = current_app.config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        return None
    p = uri[len("sqlite:///"):]
    return p if os.path.isabs(p) else os.path.join(current_app.instance_path, p)


def _pg_backup():
    """PostgreSQL: pg_dump to <instance>/backups/<db>-<time>.sql.gz. Stops the deploy if it fails."""
    import gzip
    import subprocess
    uri = current_app.config["SQLALCHEMY_DATABASE_URI"].replace("+psycopg", "").replace("+psycopg2", "")
    bdir = os.path.join(current_app.instance_path, "backups")
    os.makedirs(bdir, exist_ok=True)
    dest = os.path.join(bdir, f"hapitech-db.{dt.datetime.utcnow():%Y%m%dT%H%M%SZ}.sql.gz")
    try:
        out = subprocess.run(["pg_dump", uri, "--no-owner", "--no-privileges"], check=True,
                             capture_output=True, timeout=600).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise click.ClickException(f"Database backup failed, so nothing was changed: {exc}")
    with gzip.open(dest, "wb") as f:
        f.write(out)
    os.chmod(dest, 0o600)
    click.echo(f"Backed up database -> {dest} ({len(out) // 1024} KB)")


@click.command("deploy")
@click.option("--no-backup", is_flag=True)
def deploy(no_backup):
    """Back up the database, then apply any pending migrations."""
    from flask_migrate import stamp, upgrade
    from sqlalchemy import inspect

    db_path = _sqlite_path()
    if db_path and os.path.exists(db_path) and not no_backup:
        bdir = os.path.join(current_app.instance_path, "backups")
        os.makedirs(bdir, exist_ok=True)
        dest = os.path.join(bdir, f"{os.path.basename(db_path)}.{dt.datetime.utcnow():%Y%m%dT%H%M%SZ}")
        shutil.copy2(db_path, dest)
        click.echo(f"Backed up database -> {dest}")
    elif not db_path and not no_backup:
        _pg_backup()

    tables = set(inspect(db.engine).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        # Older installs created tables with create_all() and were never stamped.
        rev = ("c4d5e6f7a8b9" if "monthly_payment_status" in tables else
               "ba2985044551" if "clients" in tables else "e31e40d8f497")
        click.echo(f"Database was never stamped; marking it as revision {rev}.")
        stamp(revision=rev)
    upgrade()
    click.echo("Database is up to date.")
    # keep each client's "My website" list in step with their site (new editable sections, site order)
    from models.core import Account
    from utils.content_blocks import ensure_blocks
    from utils.hapitech_account import ensure_own_sites
    ensure_own_sites()
    added = sum(ensure_blocks(a, None) for a in Account.query.filter(Account.kind.in_(["client", "internal"])).all())
    db.session.commit()
    click.echo(f"Website sections checked ({added} new).")
    from utils.assets import ensure_projects
    click.echo(f"Projects checked ({ensure_projects()} new).")
    from utils.store import ensure_products
    click.echo(f"Store products checked ({ensure_products()} new).")
    db.session.commit()


@click.command("import-assets")
@click.argument("manifest", type=click.Path(exists=True, dir_okay=False))
def import_assets(manifest):
    """Load the Asset Register list made by tools/assets/push.mjs."""
    import json

    from utils.assets import ensure_projects, load
    ensure_projects()
    with open(manifest, encoding="utf-8") as f:
        try:
            n = load(json.load(f))
        except (ValueError, KeyError, TypeError) as exc:
            db.session.rollback()
            raise click.ClickException(f"Nothing was changed: {exc}")
    click.echo(f"Assets: {n['added']} added, {n['updated']} updated, {n['retired']} no longer in a register.")


# ---------------------------------------------------------------- users

@click.command("create-admin")
@click.argument("email")
@click.option("--name", default="Aaron")
def create_admin(email, name):
    """Make EMAIL an admin (creates the user if needed). Log in with an emailed code; no password."""
    from models.core import User
    email = email.strip().lower()
    u = User.query.filter(db.func.lower(User.email) == email).first()
    if u is None:
        u = User(email=email, username=email, name=name, role="admin")
        db.session.add(u)
    u.role, u.is_active_flag, u.password_hash = "admin", True, ""
    db.session.commit()
    click.echo(f"Admin ready: {email}")


# ---------------------------------------------------------------- clients

CLIENT_DETAILS = {
    # matched by domain; safe to re-run
    "rolandshandyman.co.uk": dict(
        name="Roland's Handyman", slug="rolands-handyman", trade="Handyman & property maintenance",
        town="West Midlands", contact_name="Roland", contact_phone="+447554585833",
        contact_email="enquiries@rolandshandyman.co.uk",
        google_profile_url="https://g.page/r/CexidGdXUTMsEAE/review",
        google_reviews_url='https://www.google.com/search?client=ms-android-samsung-ss&hs=lZg9&sca_esv=7dc7437ea5d14899&sxsrf=AE3TifPAqD-KGXIlkKVwOwrEl1yObK617w:1766335794672&si=AMgyJEtREmoPL4P1I5IDCfuA8gybfVI2d5Uj7QMwYCZHKDZ-E1Rp3wUeVnrw7EH22mZBBxDpQe7Nr5fLoyVL5ZXESipRugQcPmdhiyxsp4UR9STLFTHGrZ3aAFrI7GK_XnBEZaZg6HfVqOV7B0502kQ9KxvMJxd0lGgg1ARKI2p0y8ns-D7Ry8A%3D&q=Rolands-handyman+/+Flatpack+Assembly+Reviews&sa=X&ved=2ahUKEwj6ueHMkc-RAxXXT0EAHRKMGv0Q0bkNegQIIRAD&biw=1387&bih=1323&dpr=1&sei=PSVIacXhJI_OhbIPysHz-A8',
        logo_path="media/clients/rolandshandyman.png", brand_colour="#f97316"),
    "rayghandymanservice.co.uk": dict(
        name="Ray G Handyman Services", slug="ray-g-handyman", trade="Home improvement & renovation",
        town="Wolverhampton", contact_name="Ray", contact_phone="+447379195256",
        contact_email="enquiries@rayghandymanservice.co.uk",
        google_profile_url="https://g.page/r/CeR53HEINwUDEAE/review",
        google_reviews_url='https://www.google.com/search?q=RayG+Handyman+Services+Wolverhampton+Reviews',
        logo_path="media/clients/rayg.png", brand_colour="#dc2626"),
}


@click.command("setup-clients")
def setup_clients():
    """Fill in Roland's and Ray G's account details (creates the accounts if missing)."""
    from models.core import Account
    for domain, d in CLIENT_DETAILS.items():
        acct = Account.query.filter_by(domain=domain).first() or Account.query.filter_by(slug=d["slug"]).first()
        if acct is None:
            slug = d["slug"] if not Account.query.filter_by(slug=d["slug"]).first() else f"{d['slug']}-2"
            acct = Account(domain=domain, kind="client", status="active", name=d["name"], slug=slug)
            db.session.add(acct)
            db.session.flush()
        for k, v in d.items():
            if k == "slug" and Account.query.filter(Account.slug == v, Account.id != acct.id).first():
                continue
            setattr(acct, k, v)
        acct.domain = domain
        db.session.flush()
        from utils.content_blocks import ensure_blocks
        ensure_blocks(acct, None)
        _ensure_owner(acct, d["contact_email"], d["contact_name"])
    db.session.commit()
    click.echo("Client accounts (and their editable website blocks) up to date: " + ", ".join(d["slug"] for d in CLIENT_DETAILS.values()))


def _ensure_owner(acct, email, name):
    """The owner's login. Created switched OFF: it only works after Admin → Logins → Send invite."""
    from models.core import User
    u = User.query.filter(db.func.lower(User.email) == email.lower()).first()
    if u is None:
        stale = User.query.filter_by(account_id=acct.id, role="owner").first()   # e.g. an old demo login
        if stale and stale.email.endswith("@demo.local"):
            stale.email = stale.username = email
            return
        db.session.add(User(email=email, username=email, name=name, role="owner", account_id=acct.id,
                            is_active_flag=False))


def _extract_list(path, var="reviews"):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == var for t in node.targets):
            return ast.literal_eval(node.value)
    raise click.ClickException(f"No `{var} = [...]` list found in {path}")


@click.command("import-site-reviews")
@click.argument("slug")
@click.argument("site_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--source", default="google", show_default=True)
def import_site_reviews(slug, site_dir, source):
    """Import the reviews list from a client site's app.py (photos copied from static/img/reviews)."""
    from models.content import Media
    from models.core import Account
    from models.reviews import Review
    from utils.uploads import account_dir
    acct = Account.query.filter_by(slug=slug).first()
    if not acct:
        raise click.ClickException(f"No account with slug {slug}. Run `flask setup-clients` first.")
    reviews = _extract_list(os.path.join(site_dir, "app.py"))
    added = 0
    for i, r in enumerate(reviews):
        key = f"site-import:{r['name'].strip().lower()}"
        if Review.query.filter_by(account_id=acct.id, source=r.get("source", source), external_id=key).first():
            continue
        photo_ids = []
        for ph in r.get("photos", []):
            src = os.path.join(site_dir, "static", "img", "reviews", ph)
            if not os.path.exists(src):
                continue
            dest_dir = account_dir(acct)
            fname = f"review-{secrets.token_hex(6)}{os.path.splitext(ph)[1].lower()}"
            shutil.copy2(src, os.path.join(dest_dir, fname))
            m = Media(account_id=acct.id, file_path=f"{acct.slug}/{fname}", alt=f"Photo from {r['name']}'s review")
            db.session.add(m)
            db.session.flush()
            photo_ids.append(m.id)
        db.session.add(Review(
            account_id=acct.id, source=r.get("source", source), external_id=key,
            source_url=acct.google_profile_url, author_name=r["name"].strip(), rating=int(r.get("rating", 5)),
            body=r.get("text", "").strip(), photos=json.dumps(photo_ids), status="published",
            verified=False, sort_hint=i, reviewed_at=None))   # real date unknown: never invent one
        added += 1
    db.session.commit()
    click.echo(f"{acct.name}: {added} new review(s) imported, {len(reviews) - added} already present.")


# ---------------------------------------------------------------- benchmarks

@click.command("import-lab")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.option("--publish", "live", is_flag=True, help="Show them on the public page straight away.")
def import_lab(path, live):
    """Load a results file made by tools/lab/run.py (as drafts unless --publish)."""
    import json

    from utils import lab
    try:
        with open(path, encoding="utf-8") as f:
            m, n = lab.load(json.load(f))
    except ValueError as exc:
        db.session.rollback()
        raise click.ClickException(f"Nothing was changed: {exc}")
    if live:
        db.session.flush()
        db.session.refresh(m)
        lab.publish(m)
    db.session.commit()
    click.echo(f"{m.display_name}: {n} tests {'published' if live else 'loaded as drafts'}.")


@click.command("add-tasks")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
def add_tasks(path):
    """Add Aaron's to-dos and "have a look" checks from a JSON list (docs/tasks/*.json). Running it again adds nothing twice."""
    import json

    from models.tasks import add_from_list
    with open(path, encoding="utf-8") as f:
        n = add_from_list(json.load(f))
    db.session.commit()
    click.echo(f"{n} task(s) added.")


@click.command("open-tasks")
def open_tasks():
    """List the open tasks with their notes, so whoever works on a project can read what Aaron said."""
    from models.tasks import Task
    for t in Task.query.filter(Task.status != "done").order_by(Task.id):
        click.echo(f"{t.ref} [{t.status}{', check' if t.is_check else ''}] {t.tag}: {t.title}")
        for n in t.notes:
            click.echo(f"    {n.author_label}, {n.created_at:%-d %b}: {n.body}")


@click.command("clear-lab")
def clear_lab():
    """Remove every benchmark entry, after saving them all to <instance>/backups/."""
    from utils import lab
    path, n = lab.clear(os.path.join(current_app.instance_path, "backups"))
    db.session.commit()
    click.echo(f"{n} runs removed. Saved first to {path}")


# ---------------------------------------------------------------- local demo

@click.command("seed-dev")
@click.option("--clients-dir", default="/mnt/data/Hapitech_AI/projects/clients", show_default=True)
def seed_dev(clients_dir):
    """LOCAL ONLY. Demo logins (random passwords) + client data for reviewing the build."""
    from models.core import AddOn, Account, Job, Note, Subscription, User
    if current_app.config.get("MAIL_MODE") != "log" or not (os.getenv("FLASK_DEBUG") == "1"):
        raise click.ClickException("seed-dev only runs locally (FLASK_DEBUG=1 and MAIL_MODE=log).")
    ctx = click.get_current_context()
    ctx.invoke(setup_clients)
    lines = [f"# HapiTech local logins — generated {dt.datetime.now():%Y-%m-%d %H:%M}. Local only; never commit.",
             "# Log in at http://127.0.0.1:5077 via 'Client login': enter the email, and in local test mode",
             "# the 6-digit code is shown right there (nothing is really emailed).", ""]
    people = [("aaron@hapitech.dev", "Aaron", "admin", None),
              ("enquiries@rolandshandyman.co.uk", "Roland", "owner", "rolands-handyman"),
              ("enquiries@rayghandymanservice.co.uk", "Ray", "owner", "ray-g-handyman")]
    for email, name, role, slug in people:
        u = User.query.filter_by(email=email).first()
        if u is None:
            u = User(email=email, username=email, name=name, role=role)
            db.session.add(u)
        u.name, u.role, u.is_active_flag, u.password_hash = name, role, True, ""
        u.account = Account.query.filter_by(slug=slug).first() if slug else None
        lines.append(f"{role:6}  {email:24}" + (f"   ({slug})" if slug else ""))
    db.session.commit()

    for slug, site in (("rolands-handyman", "rolandshandyman.co.uk"), ("ray-g-handyman", "rayghandymanservice.co.uk")):
        acct = Account.query.filter_by(slug=slug).first()
        if not acct.addon():
            db.session.add(AddOn(account_id=acct.id, kind="reviews_updates", status="trial",
                                 trial_ends_at=dt.date.today() + dt.timedelta(days=30)))
        if not acct.subscriptions:
            db.session.add(Subscription(account_id=acct.id, title="Hosting & maintenance", amount_gbp=0,
                                        interval="monthly", status="active",
                                        next_due=dt.date.today().replace(day=1) + dt.timedelta(days=32)))
        if not acct.notes_log:
            db.session.add(Note(account_id=acct.id, body="Demo note: site launched and handed over."))
        db.session.commit()
        site_dir = os.path.join(clients_dir, site)
        if os.path.isdir(site_dir):
            ctx.invoke(import_site_reviews, slug=slug, site_dir=site_dir, source="google")
            from utils.content_blocks import ensure_blocks
            ensure_blocks(acct, site_dir)
            db.session.commit()

    path = os.path.join(current_app.instance_path, "dev-credentials.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(path, 0o600)
    click.echo("\n".join(lines[4:]))
    click.echo(f"\nSaved to {path}")


@click.command("tick")
def tick():
    """Run background jobs now (reminders, retention). They also run automatically every few minutes."""
    from utils.tasks import run_all
    click.echo(run_all(current_app._get_current_object(), force=True))



@click.command("import-google-reviews")
@click.argument("slug")
@click.argument("copy_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--date", "copied_on", required=True, help="Day the list was copied (YYYY-MM-DD); '3 months ago' counts back from it.")
@click.option("--dry-run", is_flag=True)
def import_google_reviews(slug, copy_file, copied_on, dry_run):
    """Add / update a client's Google reviews (and their replies) from a copied list. Safe to run again."""
    import datetime as dt

    from models.core import Account
    from utils.review_import import import_google
    a = Account.query.filter_by(slug=slug).first()
    if not a:
        raise click.ClickException(f"No account {slug}")
    res = import_google(a, open(copy_file, encoding="utf-8").read(), dt.date.fromisoformat(copied_on), dry_run=dry_run)
    click.echo(f"{a.name}: {res['parsed']} reviews in the copy · {len(res['added'])} added · {len(res['updated'])} updated"
               + (" (dry run, nothing saved)" if dry_run else ""))
    if res["not_five"]:
        click.echo("Not 5 stars: " + ", ".join(f"{n} ({s}★)" for n, s in res["not_five"]))



@click.command("import-review-file")
@click.argument("slug")
@click.argument("export_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--no-photos", is_flag=True)
@click.option("--dry-run", is_flag=True)
def import_review_file(slug, export_file, no_photos, dry_run):
    """Import a Google / Facebook export file (from tools/*_reviews_export.js). Safe to run again."""
    import json

    from models.core import Account
    from utils.review_import import import_file
    a = Account.query.filter_by(slug=slug).first()
    if not a:
        raise click.ClickException(f"No account {slug}")
    res = import_file(a, json.load(open(export_file, encoding="utf-8")), photos=not no_photos, dry_run=dry_run)
    click.echo(f"{a.name} · {res['source']}: {res['in_file']} in file · {len(res['added'])} added · {len(res['updated'])} updated · "
               f"{len(res['skipped'])} skipped · {res['photos']} photos" + (" (dry run)" if dry_run else ""))


@click.command("add-draft-posts")
@click.argument("md_file", type=click.Path(exists=True, dir_okay=False))
def add_draft_posts(md_file):
    """Add each "## " section of a Markdown file as a DRAFT post on HapiTech's own account (skips existing titles)."""
    import re

    from models import db
    from models.content import Post
    from utils.hapitech_account import get
    a = get()
    raw = re.sub(r"<!--.*?-->", "", open(md_file, encoding="utf-8").read(), flags=re.S)
    added = 0
    for block in re.split(r"^## ", raw, flags=re.M)[1:]:
        title, _, body = block.partition("\n")
        title, body = title.strip()[:160], body.strip()
        if not title or Post.query.filter_by(account_id=a.id, title=title).first():
            continue
        db.session.add(Post(account_id=a.id, title=title, body=body, status="draft"))
        added += 1
    db.session.commit()
    click.echo(f"{added} draft post(s) added to {a.name}. Open Admin → HapiTech posts to check and publish.")
