# tests/test_lab_marking.py — the Lab's marking: a wrong marker would make every published score wrong.
import glob
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools/lab"))
import run  # noqa: E402
from marking import extract, mark  # noqa: E402

TASKS = {t["slug"]: t for t in (json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(ROOT + "/lab/tasks/*.json")))}
RIGHT = {
    "tidy_phone": "import re\ndef tidy_phone(t):\n    t=re.sub(r'[^\\d+]','',t.replace('(0)',''))\n    for p in('+44','0044'):\n        if t.startswith(p): t='0'+t[len(p):]\n    return t if len(t)==11 and t.isdigit() and t[0]=='0' else None",
    "split_bill": "def split_bill(t,n):\n    if n<1: raise ValueError\n    q,r=divmod(t,n)\n    return [q+1]*r+[q]*(n-r)",
    "merge": "def merge(b):\n    o=[]\n    for s,e in sorted(b):\n        if o and s<=o[-1][1]: o[-1]=(o[-1][0],max(e,o[-1][1]))\n        else: o.append((s,e))\n    return o",
    "ago": "def ago(s):\n    if s<60: return 'just now'\n    for n,u in((86400,'day'),(3600,'hour'),(60,'minute')):\n        if s>=n:\n            k=s//n\n            return f'{k} {u}'+('s' if k>1 else '')+' ago'",
    "second_largest": "def second_largest(n):\n    s=sorted(set(n))\n    return s[-2] if len(s)>1 else None",
    "from_roman": "def from_roman(t):\n    V=[(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]\n    for n in range(1,4000):\n        k,o=n,''\n        for v,s in V:\n            while k>=v: o+=s;k-=v\n        if o==t.upper(): return n\n    raise ValueError",
}


def test_every_template_fills_in_and_every_label_is_unique():
    assert len(TASKS) == 11
    for t in TASKS.values():
        assert t["template"] and t["question"].endswith("?") and len({i["label"] for i in t["items"]}) == len(t["items"])
        for i in t["items"]:
            text = t["template"].format(**{**i["vars"], **({"document": "x"} if i.get("generate") else {})})
            assert "{" not in text or t["slug"] == "coding"
            assert not i.get("image") or os.path.exists(f"{ROOT}/lab/pictures/{i['image']}.png")


@pytest.mark.parametrize("reply,ok", [("so 6.\n\nAnswer: 6", True), ("**Answer:** six", True), ("Answer: **6**", True), ("Answer: 6 people", True), ("Answer: 16", False),
                                      ("Answer: 6.5", False), ("Answer: 60", False), ("Answer: 5\nWait.\nAnswer: 6", True), ("It is 6", False), ("", False)])
def test_short_answers(reply, ok):
    assert mark({"type": "text", "any": ["6", "six"]}, reply)[0] is ok


def test_not_stated_no_and_yes_dont_blur():
    boat = {"type": "text", "any": ["lifeboat station"], "contains": True}
    assert mark(boat, "Answer: It was an old lifeboat station.")[0] and not mark(boat, "Answer: not stated")[0]
    ns, no = {"type": "text", "any": ["not stated"]}, {"type": "text", "any": ["no"]}
    assert mark(ns, "Answer: Not stated.")[0] and not mark(ns, "Answer: £12")[0]
    assert mark(no, "Answer: No, only on the terrace")[0] and not mark(no, "Answer: not stated")[0] and not mark(no, "Answer: yes")[0]
    assert mark({"type": "text", "any": ["16:40", "4:40"]}, "Answer: 4:40")[0] and not mark({"type": "text", "any": ["4:40"]}, "Answer: 14:40")[0]
    look = {"type": "text", "any": ["17"], "tools": ["stock"]}
    assert mark(look, "Answer: 17", ["stock"])[0] and "guessed" in mark(look, "Answer: 17", [])[1]


@pytest.mark.parametrize("reply,ok", [("Answer: £19.44", True), ("Answer: 19.44 pounds each", True), ("Answer: 19.4", False), ("Answer: £1,590", False), ("Answer: none", False)])
def test_numbers(reply, ok):
    assert mark({"type": "number", "value": 19.44}, reply)[0] is ok
    assert mark({"type": "number", "value": 1590}, "Answer: £1,590.00")[0]


def test_emails():
    c = TASKS["email"]["items"][0]["check"]
    good = "Subject: Sofa\n\nHello, my order 48213 was due last Friday. When will it come?\n\nThanks"
    assert mark(c, good)[0] and "left out" in mark(c, good.replace("48213", ""))[1] and "told not to" in mark(c, good + " I am furious")[1]
    assert "Too long" in mark(c, good + " word" * 90)[1] and not mark(c, good.replace("Subject: ", ""))[0]


def test_details():
    for i in TASKS["details"]["items"]:
        right = i["check"]["expect"]
        assert mark(i["check"], "```json\n" + json.dumps(right) + "\n```")[0]
        assert not mark(i["check"], json.dumps({**right, list(right)[-1]: "wrong"}))[0] and not mark(i["check"], json.dumps({**right, "extra": 1}))[0]
    assert not mark(TASKS["details"]["items"][0]["check"], "[]")[0]


@pytest.mark.skipif(not shutil.which("bwrap") or not shutil.which("prlimit"), reason="needs bwrap (only the benchmarking PC runs AI-written code)")
def test_code_runs_in_a_locked_box(tmp_path):
    for item, code in zip(TASKS["coding"]["items"], RIGHT.values()):
        assert mark(item["check"], f"Here:\n```python\n{code}\n```") == (True, "The code works. Every hidden check passed."), item["label"]
    bug = TASKS["coding"]["items"][4]
    assert not mark(bug["check"], "```python\ndef second_largest(nums):\n    nums.sort()\n    return nums[-2]\n```")[0]
    c, target = {"type": "python", "tests": ""}, tmp_path / "made"
    assert "crashed" in mark(c, f"```python\nopen({str(target)!r},'w')\n```")[1] and not target.exists()
    assert "crashed" in mark(c, f"```python\nopen({__file__!r})\n```")[1]
    assert "crashed" in mark(c, "```python\nimport socket\nsocket.create_connection(('1.1.1.1',53),2)\n```")[1]
    assert not mark(c, "```python\nprint('ALL-CHECKS-PASSED')\nraise SystemExit\n```\n")[0]
    assert not mark(c, "```python\nwhile True: pass\n```")[0]


def test_drawings_and_pages_are_cleaned():
    assert extract("svg", '```svg\n<svg viewBox="0 0 1 1"><rect fill="url(#a)"/></svg>\n```').startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    for bad in ("<script>1</script>", '<rect onload="x"/>', '<image href="https://x.test/a.png"/>', "<foreignObject/>"):
        assert extract("svg", f"<svg>{bad}</svg>") is None
    assert extract("html", "```html\n<!DOCTYPE html><html><body></body></html>\n```").endswith("</html>") and extract("html", "sorry") is None


def test_diary_and_shop():
    d = run.diary()
    assert d == run.diary() and 19000 < len(d.split()) < 21500
    for i in TASKS["memory"]["items"]:
        fact = {"23": "23 jars"}.get(i["check"]["any"][0], i["check"]["any"][0])
        assert d.lower().count(fact) == 1, i["label"]
    assert run.use_tool("stock", {"item": "Blue mugs"}) == '{"in_stock": 17}' and "not found" in run.use_tool("order", {"number": "9999"}) and "not found" not in run.use_tool("order", {"number": "#1042"})


def test_dates_and_bare_answers_are_marked_fairly():
    from marking import mark
    c = {"type": "email", "max_words": 50, "must": ["14 May", "15 May"], "avoid": []}
    for words in ("14 May and 15 May", "May 14th and May 15th", "the 14th and 15th of May", "14\u202fMay and 15\u202fMay"):
        assert mark(c, "Subject: Leave\n\nI need " + words + " off.")[0], words
    assert not mark(c, "Subject: Leave\n\nI need 14 May off.")[0]
    assert mark({"type": "text", "any": ["nehctik"]}, "nehctik")[0] and not mark({"type": "text", "any": ["nehctik"]}, "I think\nit is nehctik")[0]
    assert mark({**c, "must": ["Mrs Okafor"]}, "Subject: Invoice\n\nDear Mrs. Okafor, please pay.")[0]
