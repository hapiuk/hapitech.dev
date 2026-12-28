# utils/lab.py — the HapiTech Lab: loads results made by tools/lab/run.py and turns them into plain words. See docs/LAB.md.
import datetime as dt
import glob
import json
import os
import statistics

from models import db
from models.bench import BenchModel, BenchPrompt, BenchResult, BenchRun

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lab")
READING = 4                     # words a second: an ordinary adult reading speed (about 240 a minute)
GROUPS = ["Everyday", "Thinking", "Making", "Seeing", "Trust"]


class LabError(ValueError):
    pass


def tasks():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "tasks", "*.json"))):
        with open(p, encoding="utf-8") as f:
            out.append(json.load(f))
    return sorted(out, key=lambda t: t["order"])


def known_models():
    with open(os.path.join(ROOT, "models.json"), encoding="utf-8") as f:
        return {m["id"]: m for m in json.load(f)}


# ---------------------------------------------------------------- loading results

def _prompt(task):
    row = BenchPrompt.query.filter_by(slug=task["slug"], version=task["version"]).first()
    if not row:
        row = BenchPrompt(slug=task["slug"], version=task["version"])
    for old in BenchPrompt.query.filter(BenchPrompt.slug == task["slug"], BenchPrompt.version != task["version"]):
        old.is_current = False
    row.is_current, row.name, row.category, row.kind = True, task["name"], task["group"], task.get("artefact") or "answers"
    row.description, row.prompt_text, row.pass_criteria = task["question"], task["template"], task["marked"]
    row.grading, row.max_tokens, row.repeats = "automatic", task["max_tokens"], 1
    row.config = json.dumps({k: task.get(k) for k in ("icon", "order", "why", "needs", "artefact")}, ensure_ascii=False)
    db.session.add(row)
    return row


def load(data):
    """Add a results file as drafts (replacing that model's earlier drafts). Returns (model, number of tests)."""
    if not isinstance(data, dict) or data.get("format") != "hapitech-lab/2" or not isinstance(data.get("tests"), dict) or not data["tests"]:
        raise LabError("That isn't a results file from tools/lab/run.py.")
    info, by_slug = known_models().get(data.get("model")), {t["slug"]: t for t in tasks()}
    if not info:
        raise LabError(f"{data.get('model')} isn't in lab/models.json.")
    m = BenchModel.query.filter_by(slug=info["id"]).first() or BenchModel(slug=info["id"], status="active")
    m.display_name, m.maintainer, m.blurb, m.source_url = info["name"], info["maker"], info["blurb"], info["url"]
    m.file_size_bytes, m.supports_vision, m.supports_tools = int(info["size_gb"] * 1e9), info["vision"], info["tools"]
    setup = data.get("setup") or {}
    m.quant, m.hardware_profile = (setup.get("quant") or "")[:80], (setup.get("gpu") or "")[:120]
    db.session.add(m)
    db.session.flush()
    try:
        for slug, t in data["tests"].items():
            task = by_slug.get(slug)
            if not task or task["version"] != t["version"]:
                raise LabError(f"The “{slug}” results are from a different version of that test. Run it again.")
            if len(t["items"]) != len(task["items"]):
                raise LabError(f"The “{slug}” test isn't finished ({len(t['items'])} of {len(task['items'])}).")
            p = _prompt(task)
            db.session.flush()
            for old in BenchRun.query.filter_by(prompt_id=p.id, model_id=m.id, status="draft"):
                db.session.delete(old)
            run = BenchRun(prompt=p, model=m, status="draft", engine=json.dumps(setup), context_length=setup.get("context"),
                           started_at=dt.datetime.fromisoformat(t["ran_at"]).astimezone(dt.timezone.utc).replace(tzinfo=None))
            for n, i in enumerate(t["items"], 1):
                run.results.append(BenchResult(repeat_n=n, passed=i["passed"], ttft_ms=i["first_wait_ms"], decode_tps=i["tokens_per_second"], prompt_tokens=i["tokens_read"],
                                               completion_tokens=i["tokens"], total_seconds=i["seconds"], raw=json.dumps({k: v for k, v in i.items() if k != "made"}, ensure_ascii=False)))
            db.session.add(run)
    except (KeyError, TypeError, AttributeError) as exc:
        raise LabError(f"Something is missing from that file ({exc}).")
    return m, len(data["tests"])


def publish(model):
    """Put a model's drafts on the public page, replacing what it showed before for the same tests."""
    drafts = [r for r in model.runs if r.status == "draft"]
    done = {r.prompt.slug for r in drafts}
    for old in [r for r in model.runs if r.status != "draft" and r.prompt.slug in done]:
        db.session.delete(old)
    for r in [r for r in model.runs if r.status in ("draft", "withdrawn")]:
        r.status, r.published_at = "published", dt.datetime.utcnow()
    return len(drafts)


def clear(folder):
    """Save every benchmark entry to a file, then remove them all. Returns (file, number of runs)."""
    def rows(cls):
        return [{c.name: (v.isoformat() if isinstance(v := getattr(r, c.name), dt.datetime) else v) for c in cls.__table__.columns} for r in cls.query]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"lab-{dt.datetime.utcnow():%Y%m%dT%H%M%SZ}.json")
    kinds = (BenchResult, BenchRun, BenchPrompt, BenchModel)
    data = {c.__tablename__: rows(c) for c in kinds}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    for c in kinds:
        c.query.delete()
    return path, len(data["bench_runs"])


# ---------------------------------------------------------------- showing results

def verdict(right, total):
    if not total:
        return "You decide", "open"
    share = right / total
    return (("Nailed it", "top") if share == 1 else ("Strong", "good") if share >= .8 else ("Mixed", "mid") if share >= .5 else ("Struggled", "low"))


def card(run):
    """One test by one model, in the form the pages use."""
    marked = [r for r in run.results if r.passed is not None]
    right = sum(1 for r in marked if r.passed)
    word, tone = verdict(right, len(marked))
    c = json.loads(run.prompt.config or "{}")
    return {"run": run, "model": run.model, "slug": run.prompt.slug, "name": run.prompt.name, "group": run.prompt.category, "question": run.prompt.description, "icon": c.get("icon", ""),
            "order": c.get("order", 99), "right": right, "total": len(marked), "share": right / len(marked) if marked else None, "word": word, "tone": tone,
            "seconds": statistics.median([r.total_seconds for r in run.results])}


def board():
    """Everything on the public pages: (models with their scores, tests with every model's result)."""
    cards = [card(r) for r in BenchRun.query.filter_by(status="published")]
    models, tests = {}, {}
    for c in sorted(cards, key=lambda c: c["order"]):
        models.setdefault(c["model"].id, []).append(c)
        tests.setdefault(c["slug"], []).append(c)
    out = []
    for own in models.values():
        m, marked, results = own[0]["model"], [c for c in own if c["total"]], [r for c in own for r in c["run"].results]
        right, total = sum(c["right"] for c in marked), sum(c["total"] for c in marked)
        tps = [r.decode_tps for r in results if r.decode_tps and (r.completion_tokens or 0) >= 50]
        wps = statistics.median(tps) * .75 if tps else None
        # a fair score gives each test the same say, however many questions it has
        score = round(100 * sum(c["share"] for c in marked) / len(marked)) if marked else None
        out.append({"model": m, "cards": own, "right": right, "total": total, "score": score, "wps": wps, "times": wps / READING if wps else None, "tps": statistics.median(tps) if tps else None,
                    "wait": statistics.median([r.total_seconds for c in own if not c["run"].prompt.kind in ("html", "svg", "model") for r in c["run"].results] or [0]),
                    "gb": (m.file_size_bytes or 0) / 1e9, "setup": json.loads(own[0]["run"].engine or "{}"), "best": [c for c in marked if c["share"] == 1], "when": max(c["run"].started_at for c in own)})
    out.sort(key=lambda x: (-(x["score"] or 0), -(x["wps"] or 0)))
    rank = {x["model"].id: n for n, x in enumerate(out)}
    rows = [sorted(v, key=lambda c: (-(c["share"] if c["share"] is not None else 0), rank[c["model"].id])) for v in tests.values()]
    return out, rows
