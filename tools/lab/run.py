#!/usr/bin/env python3
"""Run the Lab tests on one model and save lab/results/<id>.json. Standard library only.

  python3 tools/lab/run.py qwen4-35b-a3b                 every test (skips answers it already has)
  python3 tools/lab/run.py qwen4-35b-a3b --only maths    one test, asked again
  python3 tools/lab/run.py qwen4-35b-a3b --remark        mark the saved answers again without asking the model

The model must be listed in lab/models.json and already running in llama-server (--url, default http://127.0.0.1:8001).
One attempt per question, the model's own recommended settings, seed 1. Then: flask import-lab lab/results/<id>.json
"""
import argparse
import base64
import datetime as dt
import json
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../.."))
sys.path.insert(0, HERE)
from marking import extract, mark  # noqa: E402

STOCK = {"blue mug": 17, "tea towel": 42, "candle": 8, "notebook": 0}
PRICE = {"blue mug": 8.5, "tea towel": 5.5, "candle": 6.25, "notebook": 3.0}
ORDERS = {"1041": "notebook", "1042": "candle", "1043": "blue mug"}


def _tool(name, about, arg, meaning):
    return {"type": "function", "function": {"name": name, "description": about, "parameters": {
        "type": "object", "properties": {arg: {"type": "string", "description": meaning}}, "required": [arg]}}}


TOOLS = [_tool("stock", "How many of an item are in stock.", "item", "Item name, singular, e.g. blue mug"),
         _tool("price", "The price of one item in pounds.", "item", "Item name, singular, e.g. blue mug"),
         _tool("order", "What a customer's order contains.", "number", "Order number, e.g. 1042")]


def use_tool(name, args):
    key = str(args.get("item") or args.get("number") or "").strip().lower().lstrip("#")
    key = key[:-1] if key.endswith("s") else key
    table = {"stock": STOCK, "price": PRICE, "order": ORDERS}.get(name)
    if table is None:
        return "Error: there is no such tool."
    if key not in table:
        return "Error: not found."
    return json.dumps({"stock": {"in_stock": table[key]}, "price": {"pounds": table[key]}, "order": {"item": table[key]}}[name])


def diary():
    """About 20,000 words of quiet days, the same every time, with five facts tucked in."""
    r = random.Random(7)
    who, weather = ["Nora", "Mr Bell", "Imran", "the postman", "Gwen", "our cousin Theo"], ["rain", "a hard frost", "thin sun", "fog off the river", "a warm wind", "low cloud"]
    did = ["walked to the bridge and back", "mended the kitchen chair", "sorted the bookshelf", "planted beans along the wall", "cleaned the lamp glass", "wrote two letters", "baked bread", "swept the yard", "listened to the radio play", "patched the old coat"]
    talk = ["the price of coal", "the choir", "a lost umbrella", "the new timetable", "the state of the lane", "an old film", "the harvest supper"]
    facts = {12: "I changed the code for the garden shed to 7319 and told nobody but you.", 70: "The neighbours have named their new boat Silver Heron.",
             140: "A card came from Aunt Rosa, who has moved to Tenby for good.", 210: "We made 23 jars of plum jam and ran out of lids.", 268: "The front door is painted at last, dark green, and it looks very smart."}
    out = []
    for day in range(1, 281):
        a, b = r.sample(did, 2)
        v = r.choice(who)
        out.append(f"Day {day}. We woke to {r.choice(weather)}. In the morning I {a}, and later I {b}. {v[0].upper() + v[1:]} called in and we talked about "
                   f"{r.choice(talk)} for a good while. " + (facts[day] + " " if day in facts else "")
                   + f"In the afternoon I {r.choice(did)} and then sat by the window until the light went. Supper was simple and I was in bed by "
                   f"{r.choice(['nine', 'ten', 'half past nine'])}, still thinking about {r.choice(talk)}.")
    return "\n\n".join(out)


def post(url, body, timeout):
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.load(res)


def ask(url, task, item):
    vars_ = dict(item["vars"])
    if item.get("generate") == "diary":
        vars_["document"] = diary()
    prompt = task["template"].format(**vars_)
    content = prompt
    if item.get("image"):
        with open(os.path.join(ROOT, "lab/pictures", item["image"] + ".png"), "rb") as f:
            content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(f.read()).decode()}}, {"type": "text", "text": prompt}]
    messages, used, tot = [{"role": "user", "content": content}], [], dict(tokens=0, read=0, write_ms=0.0, wait_ms=0.0)
    begun = time.time()
    for _ in range(8):
        body = {"messages": messages, "max_tokens": task["max_tokens"], "seed": 1, "cache_prompt": False}
        if task.get("needs") == "tools":
            body["tools"] = TOOLS
        d = post(url, body, 1500)
        c, tm = d["choices"][0], d.get("timings") or {}
        m = c["message"]
        tot["tokens"] += tm.get("predicted_n", 0)
        tot["read"] += tm.get("prompt_n", 0)
        tot["write_ms"] += tm.get("predicted_ms", 0)
        tot["wait_ms"] += tm.get("prompt_ms", 0)
        if not m.get("tool_calls"):
            break
        messages.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": m["tool_calls"]})
        for call in m["tool_calls"]:
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
            except ValueError:
                args = {}
            name = call["function"]["name"]
            used.append(name)
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": use_tool(name, args if isinstance(args, dict) else {})})
    shown = task["template"].format(**{**vars_, "document": "[the diary: about 20,000 words]"}) if item.get("generate") else prompt
    return {"label": item["label"], "prompt": shown, "image": item.get("image"), "answer": m.get("content") or "", "thinking_chars": len(m.get("reasoning_content") or ""),
            "tools_used": used, "cut_off": c.get("finish_reason") == "length", "seconds": round(time.time() - begun, 2), "words_per_second": round(tot["tokens"] / tot["write_ms"] * 750, 1) if tot["write_ms"] else None,
            "tokens": tot["tokens"], "tokens_read": tot["read"], "tokens_per_second": round(tot["tokens"] / tot["write_ms"] * 1000, 1) if tot["write_ms"] else None, "first_wait_ms": round(tot["wait_ms"])}


def gpu_mb():
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=process_name,used_memory", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        return max([int(x.rsplit(",", 1)[1]) for x in out.splitlines() if "llama" in x] or [0]) or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--remark", action="store_true")
    o = ap.parse_args()
    with open(os.path.join(ROOT, "lab/models.json"), encoding="utf-8") as f:
        model = next((m for m in json.load(f) if m["id"] == o.model), None) or sys.exit(f"{o.model} isn't in lab/models.json")
    path = os.path.join(ROOT, "lab/results", o.model + ".json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"format": "hapitech-lab/2", "model": o.model, "tests": {}}
    if not o.remark:
        with urllib.request.urlopen(o.url + "/props", timeout=10) as res:
            props = json.load(res)
        if props.get("model_alias") != o.model:
            sys.exit(f"The server is running {props.get('model_alias')}, not {o.model}.")
        data["setup"] = {"engine": "llama.cpp " + str(props.get("build_info")), "quant": props.get("model_ftype"), "context": props.get("default_generation_settings", {}).get("n_ctx"),
                         "gpu": "RTX 4070 Ti Super (16 GB)", "cpu": "Ryzen 7 9800X3D", "ram": "32 GB", "gpu_mb": gpu_mb(),
                         "settings": {k: round(v, 3) for k, v in (props.get("default_generation_settings", {}).get("params") or {}).items() if k in ("temperature", "top_p", "top_k", "min_p")}}

    def save():
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    failed = []
    for name in sorted(os.listdir(os.path.join(ROOT, "lab/tasks"))):
        with open(os.path.join(ROOT, "lab/tasks", name), encoding="utf-8") as f:
            task = json.load(f)
        slug = task["slug"]
        if (o.only and slug not in o.only) or (task.get("needs") and not model.get(task["needs"])):
            continue
        old = data["tests"].get(slug)
        fresh = not o.remark and (bool(o.only) or not old or old["version"] != task["version"])
        t = {"version": task["version"], "items": []} if fresh else old
        if not t:
            continue
        data["tests"][slug] = t
        have = {i["label"]: i for i in t["items"]}
        for item in task["items"]:
            r = have.get(item["label"])
            if r is None:
                if o.remark:
                    continue
                try:
                    r = ask(o.url, task, item)
                except urllib.error.HTTPError as exc:              # the server refused: not an answer, so not marked
                    failed.append(f"{slug}: {item['label']}")
                    print(f"{slug:10} {item['label'][:30]:30} ERROR {exc.code} {exc.read()[:300]}", flush=True)
                    continue
                t["items"].append(r)
                t["ran_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            r["passed"], r["reason"] = mark(item["check"], r["answer"], r["tools_used"], r["cut_off"])
            if task.get("artefact"):
                r["artefact"] = extract(task["artefact"], r["answer"])
            save()
            print(f"{slug:10} {item['label'][:30]:30} {({True: 'PASS', False: 'FAIL'}).get(r['passed'], '-'):5} {r['seconds']:7.1f}s {r['tokens']:6} tokens  {'' if r['passed'] else r['reason'][:110]}", flush=True)
    save()
    if failed:
        sys.exit("No answer for: " + "; ".join(failed))


if __name__ == "__main__":
    main()
