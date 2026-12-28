#!/usr/bin/env python3
"""Run every Lab test on every model (or the ones named), one model at a time and all in the same conditions.

  python3 tools/lab/run_all.py                       every model without a finished result
  python3 tools/lab/run_all.py phi-4-mini gemma-4-12b

Before each model it unloads whatever is loaded and checks the graphics card is clear. Every model gets the same questions, the same
room for text (CONTEXT), the same answer limits, seed and one warm-up question. Only the model and its maker's own settings differ.
It opens a console tab showing each question and answer as it happens. It can be stopped and started again. Leave the PC alone while it runs: other work slows the answers.
"""
import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../.."))
loader = importlib.machinery.SourceFileLoader("ai_model", os.path.join(HERE, "ai-model"))
ai = importlib.util.module_from_spec(importlib.util.spec_from_loader("ai_model", loader))
loader.exec_module(ai)
CONTEXT, URL = 49152, f"http://127.0.0.1:{ai.PORT}"
ORDER = ["phi-4-mini", "gemma-4-e4b", "gpt-oss-20b", "granite-4.2-8b", "gemma-4-12b", "ministral-3-14b", "gemma-4-26b-a4b", "nemotron-cascade-3-30b", "qwen-3.8-27b", "qwen4-35b-a3b"]


def say(*a):
    print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def test(name, tests):
    gone = ai.unload()
    say(f"== {name}: unloaded {', '.join(gone) or 'nothing'}; graphics card clear")
    with open(os.path.join(ai.RUN, "testing"), "w") as f:
        f.write(f"{os.getpid()} {name}")
    cmd, env = ai.command(name, CONTEXT, ["--cache-ram", "0"])
    with open(os.path.join(ai.RUN, name + ".log"), "w") as log:
        server = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        if not ai.wait_ready(name, lambda: server.poll() is None):
            say(f"{name} didn't start. See {log.name}")
            return False
        ai.get(URL + "/v1/chat/completions", {"messages": [{"role": "user", "content": "Say hello."}], "max_tokens": 200, "seed": 1}, 600)
        r = subprocess.run([sys.executable, os.path.join(HERE, "run.py"), name, *[x for t in tests for x in ("--only", t)]])
        say(f"{name}: " + ("finished" if r.returncode == 0 else "stopped early"))
        return r.returncode == 0
    finally:
        ai.unload()


def main():
    os.makedirs(ai.RUN, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    tests = [a[7:] for a in sys.argv[1:] if a.startswith("--only=")]
    names = [a for a in sys.argv[1:] if not a.startswith("-")] or ORDER
    with open(os.path.join(ROOT, "lab/models.json"), encoding="utf-8") as f:
        listed = {m["id"] for m in json.load(f)}
    unknown = [n for n in names if n not in listed or n not in ai.KNOWN]
    if unknown:
        sys.exit("Not in lab/models.json and tools/lab/ai-model: " + ", ".join(unknown))
    log = os.path.join(ai.RUN, "lab-run.log")
    print(f"Running. Watch it with: ai-model watch   (log: {log})", flush=True)
    with open(log, "w") as f:                                   # everything from here on goes to the log
        os.dup2(f.fileno(), 1)
        os.dup2(f.fileno(), 2)
    if shutil.which("konsole") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        with open(os.path.join(ai.RUN, "testing"), "w") as f:
            f.write(f"{os.getpid()} {names[0]}")
        subprocess.Popen(["konsole", "--new-tab", "-e", os.path.join(HERE, "ai-model"), "watch", "--hold"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        bad = [n for n in names if not test(n, tests)]
    finally:
        if os.path.exists(os.path.join(ai.RUN, "testing")):
            os.remove(os.path.join(ai.RUN, "testing"))
    say("All done." if not bad else "Not finished: " + ", ".join(bad))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
