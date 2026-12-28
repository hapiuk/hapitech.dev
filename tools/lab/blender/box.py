"""A locked-away Blender for the Lab: no network, none of our files, its own empty scene. Never the Blender on the desktop."""
import base64
import json
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.path.dirname(os.path.realpath(shutil.which("blender") or os.path.expanduser("~/.local/bin/blender")))

TOOLS = [
    {"type": "function", "function": {"name": "run_blender_code", "description": "Run Python in Blender (bpy). Objects stay between calls, variables don't. Returns what it printed, any error, and a list of what is in the scene.",
                                      "parameters": {"type": "object", "properties": {"code": {"type": "string", "description": "Python code that uses bpy"}}, "required": ["code"]}}},
    {"type": "function", "function": {"name": "get_scene_info", "description": "List every object in the scene with its position and size.", "parameters": {"type": "object", "properties": {}}}}]
LOOK = {"type": "function", "function": {"name": "look", "description": "Take a picture of your model from the front, right side, top and an angle.", "parameters": {"type": "object", "properties": {}}}}


class Box:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="ht-blend-")

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def call(self, mode, code=None, wide=800, seconds=90):
        """Run one step. A step that hangs or crashes leaves the scene as it was."""
        for f in ("result.json", "look.png"):
            if os.path.exists(os.path.join(self.dir, f)):
                os.remove(os.path.join(self.dir, f))
        with open(os.path.join(self.dir, "code.py"), "w", encoding="utf-8") as f:
            f.write(code or "")
        cmd = ["nice", "-n", "5", "prlimit", "--as=17179869184", "--cpu=400", "--fsize=209715200",
               "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "HOME", "/tmp", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--ro-bind", BLENDER, "/blender",
               "--ro-bind", HERE, "/kit", "--bind", self.dir, "/box", "--chdir", "/box",
               "/blender/blender", "-b", "--factory-startup", "--disable-autoexec", "-t", "6", "--python-exit-code", "3", "--python", "/kit/inside.py", "--", mode, "/box/code.py", str(wide)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=seconds)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"That took longer than {seconds} seconds, so it was stopped. The scene is as it was before."}
        if "bwrap:" in r.stderr or "prlimit:" in r.stderr:
            raise RuntimeError("The locked box didn't start: " + r.stderr[-300:])
        try:
            with open(os.path.join(self.dir, "result.json"), encoding="utf-8") as f:
                out = json.load(f)
        except (OSError, ValueError):
            return {"ok": False, "error": "Blender crashed. The scene is as it was before.", "log": (r.stdout + r.stderr)[-600:]}
        if out.get("drawn"):
            with open(os.path.join(self.dir, "look.png"), "rb") as f:
                out["png"] = base64.b64encode(f.read()).decode()
        return out

    def tool(self, name, args):
        """(words for the model, picture or None)."""
        if name == "run_blender_code":
            r = self.call("run", str(args.get("code") or ""))
            return "\n".join(x for x in ("Done." if r.get("ok") else "Error: " + r.get("error", "it failed"), r.get("printed", "").strip(), r.get("scene", "")) if x), None
        if name == "get_scene_info":
            r = self.call("info")
            return r.get("scene") or "Error: " + r.get("error", "it failed"), None
        if name == "look":
            r = self.call("look")
            return ("Here is your model.", r["png"]) if r.get("png") else (r.get("error") or "There is nothing to see yet.", None)
        return "Error: there is no such tool.", None


def compare(ref, got, sizes=None):
    """How close a model is to ours. sizes: check real measurements (metres) too. Returns (passed, reason, match %)."""
    if not got:
        return False, "There was nothing in the scene at the end.", 0
    best = None
    for q, turn in enumerate(got["turns"]):
        out, deep = {}, {}
        for v, a in ref["turns"][0].items():
            b = turn[v]
            both = sum(x >= 0 and y >= 0 for x, y in zip(a, b))
            out[v] = both / max(1, sum(x >= 0 or y >= 0 for x, y in zip(a, b)))
            deep[v] = sum(x >= 0 and y >= 0 and abs(x - y) <= 8 for x, y in zip(a, b)) / max(1, both)
        share = sum(out[v] * deep[v] for v in out) / 3
        if best is None or share > best[0]:
            best = (share, q, out, deep)
    share, q, out, deep = best
    pct = round(share * 100)
    if sizes:
        have = got["size"] if q % 2 == 0 else [got["size"][1], got["size"][0], got["size"][2]]
        for word, want, is_ in zip(("wide", "deep", "tall"), sizes, have):
            if abs(is_ - want) > .05 * want:
                return False, f"It should be {want:g} m {word}, and it's {is_:.2f} m.", pct
    names = {"front": "the front", "side": "the side", "top": "above"}
    for v in out:
        if out[v] < .85:
            return False, f"The outline is wrong from {names[v]}: {out[v] * 100:.0f}% matches ours, and it needs 85%.", pct
    for v in deep:
        if deep[v] < .8:
            return False, f"The outline is right but the shape isn't, seen from {names[v]}.", pct
    return True, f"{pct}% the same shape as ours.", pct
