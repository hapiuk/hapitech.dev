# tools/lab/marking.py — marks an AI's answers. Every rule is automatic, so each model is treated the same.
# mark(check, text, tools_used) -> (passed True/False/None, plain-English reason)
import json
import os
import re
import secrets
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def block(text, *langs):
    """The last fenced code block (or the whole reply when there isn't one)."""
    found = re.findall(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", text, re.S)
    named = [b for lang, b in found if lang.lower() in langs]
    return (named or [b for _, b in found] or [text])[-1].strip()


def answer(text):
    found = re.findall(r"answer\s*:?\**\s*:?\s*(.+)", text, re.I)
    if not found and "\n" not in text.strip() and len(text.strip()) <= 60:       # just the answer, without the word "Answer"
        found = [text]
    return found[-1].strip().strip("*_`\"' ") if found else ""


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[*_`\"'“”‘’]", "", s.lower())).strip(" .!")


def _mentions(thing, text):
    """Is it in there? Dates count however they're written: 14 May, May 14th, 14th and 15th May."""
    text = re.sub(r"[\u00a0\u202f\u2009]", " ", text)
    text = re.sub(r"\b(Mr|Mrs|Ms|Dr)\.", r"\1", text)                 # Mrs. Okafor is Mrs Okafor
    date = re.fullmatch(r"(\d{1,2}) ([A-Z][a-z]+)", thing)
    if date:
        return bool(re.search(rf"\b{date[1]}(?:st|nd|rd|th)?\b", text, re.I) and re.search(rf"\b{date[2]}\b", text, re.I))
    return thing.lower() in text.lower()


def _email(c, text, _):
    head, _, body = text.strip().partition("\n")
    if not re.match(r"\**subject", head.strip(), re.I) or not body.strip():
        return False, "It didn't start with a subject line."
    words = len(re.findall(r"\S+", body))
    if words >= c["max_words"]:
        return False, f"Too long: {words} words, and the limit was under {c['max_words']}."
    missing = [m for m in c["must"] if not _mentions(m, text)]
    if missing:
        return False, "It left out: " + ", ".join(missing) + "."
    used = [a for a in c["avoid"] if re.search(rf"\b{re.escape(a)}\b", text, re.I)]
    return (False, "It used a word it was told not to: " + ", ".join(used) + ".") if used else (True, f"{words} words, with everything it had to mention.")


def _json(c, text, _):
    try:
        got = json.loads(block(text, "json"))
        assert isinstance(got, dict)
    except (ValueError, AssertionError):
        return False, "The reply wasn't usable data."
    wrong = []
    for k, want in c["expect"].items():
        have = got.get(k, "(missing)")
        if isinstance(want, (int, float)):
            try:
                ok = abs(float(str(have).replace("£", "").replace(",", "")) - want) < 0.005
            except ValueError:
                ok = False
        elif want is None:
            ok = have is None
        else:
            ok = _norm(want) in _norm(str(have)) if not re.search(r"\d", want) else _norm(want) == _norm(str(have))
        if not ok:
            wrong.append(f"{k.replace('_', ' ')} should be {want if want is not None else 'left blank'}, it said {have}")
    if set(got) - set(c["expect"]):
        wrong.append("it added details nobody asked for")
    return (False, "; ".join(wrong).capitalize() + ".") if wrong else (True, "Every detail is right.")


def _number(c, text, _):
    nums = re.findall(r"-?\d[\d,]*(?:\.\d+)?", answer(text))
    if not nums:
        return False, "It didn't give a final answer."
    got = float(nums[0].replace(",", ""))
    ok = abs(got - c["value"]) < 0.005
    return ok, "Right." if ok else f"It said {nums[0]}. The answer is {c['value']}."


def _text(c, text, used):
    got = _norm(answer(text))
    if not got:
        return False, "It didn't give a final answer."
    want = [_norm(a) for a in c["any"]]
    # the answer on its own, or first with something after it ("6 people", "B, because ...")
    ok = any(got == w or re.match(rf"{re.escape(w)}(?![\w.]\w)(?=[\s,.;:(\-–—]|$)", got) for w in want)
    ok = ok or bool(c.get("contains")) and any(w in got for w in want)
    skipped = [t for t in c.get("tools", []) if t not in used]
    if ok and skipped:
        return False, "Right answer, but it guessed instead of looking it up."
    return ok, "Right." if ok else f"It said “{answer(text)[:120]}”. The answer is “{c['any'][0]}”."


def _python(c, text, _):
    """Run the code with the hidden checks inside a locked box: no network, no files of ours, 10 seconds, 512 MB."""
    code, done = block(text, "python", "py"), "done-" + secrets.token_hex(8)       # new each time, so code can't fake a pass
    with tempfile.TemporaryDirectory(prefix="ht-lab-") as d:
        with open(os.path.join(d, "check.py"), "w", encoding="utf-8") as f:
            f.write(code + "\n\n" + c["tests"] + f"\nprint({done!r})\n")
        cmd = ["prlimit", "--as=536870912", "--cpu=10", "--nproc=4096", "--fsize=1048576",
               "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
               "--ro-bind", d, "/box", "--chdir", "/box", "/usr/bin/python3", "-I", "check.py"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except subprocess.TimeoutExpired:
            return False, "The code never finished."
    if r.stdout.rstrip().endswith(done):
        return True, "The code works. Every hidden check passed."
    if "bwrap:" in r.stderr or "prlimit:" in r.stderr:
        raise RuntimeError("The locked box didn't start: " + r.stderr[-300:])
    last = (r.stderr.strip().splitlines() or ["it stopped early"])[-1]
    return False, "The code gave a wrong result." if last.startswith("AssertionError") else f"The code crashed: {last[:140]}"


def _svg(c, text, _):
    svg = extract("svg", text)
    return (None, "Drawn.") if svg else (None, "It didn't produce a picture.")


def extract(kind, text):
    if kind == "svg":
        m = re.search(r"<svg\b.*</svg>", text, re.S | re.I)
        if not m or re.search(r"<script|<foreignObject|\son\w+\s*=|(?:href|src)\s*=\s*[\"'](?!#)|@import|url\(\s*[\"']?(?!#)|<!ENTITY", m.group(0), re.I):
            return None
        svg = m.group(0)
        return svg if re.search(r"<svg[^>]*xmlns=", svg) else svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    m = re.search(r"<!doctype html.*</html>|<html\b.*</html>", text, re.S | re.I)
    return m.group(0) if m else None


def _game(c, text, _):
    page = extract("html", text)
    if not page:
        return False, "It didn't produce a finished page."
    with tempfile.TemporaryDirectory(prefix="ht-lab-") as d:
        p = os.path.join(d, "index.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run(["node", os.path.join(HERE, "play.mjs"), p], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError("The game check didn't run: " + r.stderr[-300:])
    problems = json.loads(r.stdout)["problems"]
    return (False, " ".join(problems)) if problems else (True, "It opens, moves, answers the keys and has no errors.")


RULES = {"email": _email, "json": _json, "number": _number, "text": _text, "python": _python, "svg": _svg, "game": _game}


def mark(check, text, tools_used=(), cut_off=False):
    if not (text or "").strip():
        why = "It ran out of room before answering." if cut_off else "It stopped without giving an answer."
        return (None if check["type"] == "svg" else False), why
    return RULES[check["type"]](check, text, list(tools_used))
