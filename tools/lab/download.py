#!/usr/bin/env python3
"""Download the Lab's shortlist to ~/AI-models, one at a time, checking each file's published SHA-256.
Safe to stop and start: finished files are skipped and part-files carry on.   python3 tools/lab/download.py [word in the name]"""
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

HERE = os.path.expanduser("~/AI-models")
WANT = [  # folder, Hugging Face repo, files (first is the model, second reads pictures); smallest useful set first
    ("gemma-4-e4b", "unsloth/gemma-4-E4B-it-GGUF", ["gemma-4-E4B-it-Q4_K_M.gguf", "mmproj-F16.gguf"]),
    ("gpt-oss-20b", "unsloth/gpt-oss-20b-GGUF", ["gpt-oss-20b-Q4_K_M.gguf"]),
    ("gemma-4-12b", "unsloth/gemma-4-12b-it-GGUF", ["gemma-4-12b-it-Q8_0.gguf", "mmproj-F16.gguf"]),
    ("gemma-4-26b-a4b", "google/gemma-4-26B-A4B-it-qat-q4_0-gguf", ["gemma-4-26B_q4_0-it.gguf", "gemma-4-26B-it-mmproj.gguf"]),
    ("qwen-3.8-27b", "unsloth/Qwen3.8-27B-GGUF", ["Qwen3.8-27B-UD-Q3_K_XL.gguf", "mmproj-F16.gguf"]),
    ("phi-4-mini", "unsloth/Phi-4-mini-instruct-GGUF", ["Phi-4-mini-instruct.Q8_0.gguf"]),
    ("granite-4.2-8b", "ibm-granite/granite-4.2-8b-GGUF", ["granite-4.2-8b-Q8_0.gguf"]),
    ("ministral-3-14b", "unsloth/Ministral-3-14B-Instruct-2512-GGUF", ["Ministral-3-14B-Instruct-2512-Q6_K.gguf", "mmproj-F16.gguf"]),
    ("nemotron-cascade-3-30b", "bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF", ["Nemotron-Labs-Cascade-3-30B-A3B-Q4_K_M.gguf"]),
]
bad = 0
for folder, repo, files in WANT:
    if len(sys.argv) > 1 and sys.argv[1] not in folder:
        continue
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true", timeout=30) as r:
        known = {s["rfilename"]: s for s in json.load(r)["siblings"]}
    os.makedirs(os.path.join(HERE, folder), exist_ok=True)
    for f in files:
        path, part = os.path.join(HERE, folder, f), os.path.join(HERE, folder, f + ".part")
        if os.path.exists(path):
            print("have", folder, f, flush=True)
            continue
        got = subprocess.run(["curl", "-fsSL", "--retry", "8", "--retry-all-errors", "-C", "-", "-o", part, f"https://huggingface.co/{repo}/resolve/main/{f}"]).returncode
        h = hashlib.sha256()
        if got == 0:
            with open(part, "rb") as fh:
                while block := fh.read(1 << 24):
                    h.update(block)
        if got == 0 and h.hexdigest() == known[f]["lfs"]["sha256"]:
            os.replace(part, path)
            print("ok  ", folder, f, round(known[f]["size"] / 1e9, 1), "GB", flush=True)
        else:
            bad += 1
            print("FAIL", folder, f, "download error" if got else "the file doesn't match its fingerprint", flush=True)
sys.exit(bool(bad))
