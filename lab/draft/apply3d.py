"""apply3d.py ROOT: wire the Blender tests into ROOT's runner, marking and tests."""
import os, shutil, sys
R=sys.argv[1]
def sub(p,*prs):
    p=os.path.join(R,p); s=open(p).read()
    for a,b in prs:
        assert s.count(a)==1,(p,s.count(a),a[:80]); s=s.replace(a,b)
    open(p+'.new','w').write(s); os.replace(p+'.new',p)
sub('tools/lab/marking.py',('def mark(check, text, tools_used=(), cut_off=False):\n','''def _model(c, made):
    """A 3D model against ours. `made` is what blender/box.py measured."""
    from blender.box import compare
    with open(os.path.join(HERE, "blender/shapes.json"), encoding="utf-8") as f:
        return compare(json.load(f)[c["shape"]], json.loads(made or "null"), c.get("size"))[:2]


def mark(check, text, tools_used=(), cut_off=False, made=None):
    if check["type"] == "model":                    # what it built counts, not what it says about it
        return _model(check, made)
'''))
sub('tools/lab/run.py',('from marking import extract, mark  # noqa: E402\n','from blender import box as blender  # noqa: E402\nfrom marking import extract, mark  # noqa: E402\n\nTURNS = 16                       # how many times it may go back to Blender\n'),
('def ask(url, task, item):\n','''def ask(url, task, item):
    """Ask one question. Blender questions get their own empty, locked-away Blender."""
    box = blender.Box() if item["check"]["type"] == "model" else None
    try:
        r = _ask(url, task, item, box)
        if box:
            r["made"] = json.dumps(box.call("measure").get("measured"), separators=(",", ":"))
            r["shape"] = item["check"]["shape"]
            r["artefact"] = box.call("look", wide=900).get("png")
        return r
    finally:
        if box:
            box.close()


def _ask(url, task, item, box):
'''),
('    for _ in range(8):\n','    c, m, ended = {}, {}, None\n    for _ in range(TURNS if box else 8):\n'),
('''        if task.get("needs") == "tools":
            body["tools"] = TOOLS
        d = post(url, body, 1500)
''','''        if box:
            body["tools"] = blender.TOOLS + ([blender.LOOK] if task.get("tools") == "look" else [])
        elif task.get("needs") == "tools":
            body["tools"] = TOOLS
        try:
            d = post(url, body, 1500)
        except urllib.error.HTTPError as exc:
            if not (box and used):                              # it has built something: that is what gets marked
                raise
            ended = "It ran out of room." if b"context" in exc.read() else "Its last step couldn't be read."
            break
'''),
('''        for call in m["tool_calls"]:
''','''        seen = []
        for call in m["tool_calls"]:
'''),
('''            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": use_tool(name, args if isinstance(args, dict) else {})})
''','''            args = args if isinstance(args, dict) else {}
            words, picture = box.tool(name, args) if box else (use_tool(name, args), None)
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": words[:6000]})
            if box:
                steps.append({"tool": name, "code": str(args.get("code") or "")[:20000], "result": words[:1500]})
            if picture:
                seen.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + picture}})
        if seen:                                                # not every model's format allows a picture inside a tool's reply
            messages.append({"role": "user", "content": seen[-1:] + [{"type": "text", "text": "This is the picture you asked for."}]})
'''),
('messages, used, tot = [{"role": "user", "content": content}], [], dict(','messages, used, steps, tot = [{"role": "user", "content": content}], [], [], dict('),
('    return {"label": item["label"], "prompt": shown,','    return {**({"steps": steps, "ended": ended} if box else {}), "label": item["label"], "prompt": shown,'),
('r["tools_used"], r["cut_off"])\n            if task.get("artefact"):','r["tools_used"], r["cut_off"], r.get("made"))\n            if task.get("artefact") in ("svg", "html"):'))
for f in ('12-blender.json','13-blender-copy.json'): shutil.move(os.path.join(R,'lab/draft',f),os.path.join(R,'lab/tasks',f))
