"""Runs inside the locked-away Blender (see box.py). argv: mode [file]. Everything it reads and writes is in /box."""
import contextlib
import io
import json
import math
import os
import sys
import traceback
import warnings

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

N, SCENE = 64, "/box/scene.blend"
mode, *rest = sys.argv[sys.argv.index("--") + 1:]


warnings.simplefilter("ignore", DeprecationWarning)


def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def solid():
    """Every visible mesh as it finally looks (modifiers included): points, triangles and a colour per triangle."""
    deps, pts, tris, cols = bpy.context.evaluated_depsgraph_get(), [], [], []
    for inst in deps.object_instances:
        o = inst.object
        if o.type not in ("MESH", "CURVE", "SURFACE", "META", "FONT") or o.original.hide_render:
            continue
        try:
            me = o.to_mesh()
        except RuntimeError:
            continue
        if me is None:
            continue
        me.calc_loop_triangles()
        base, mw = len(pts), inst.matrix_world.copy()
        pts += [mw @ v.co for v in me.vertices]
        for t in me.loop_triangles:
            tris.append([base + i for i in t.vertices])
            m = me.materials[t.material_index] if t.material_index < len(me.materials) else None
            c = (0.6, 0.62, 0.66)
            if m:
                c = tuple(m.diffuse_color[:3])
                node = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
                if node:
                    c = tuple(node.inputs["Base Color"].default_value[:3])
            cols.append(tuple(round(x, 3) for x in c))
        o.to_mesh_clear()
        if len(tris) > 2_000_000:
            raise SystemExit("too many faces")
    return pts, tris, cols


def box_of(pts):
    lo = Vector(min(p[i] for p in pts) for i in range(3))
    hi = Vector(max(p[i] for p in pts) for i in range(3))
    return lo, hi


def info():
    rows = []
    bpy.context.view_layer.update()
    for o in bpy.context.scene.objects:
        rows.append(f"{o.name} ({o.type.lower()}): centre {[round(x, 3) for x in o.matrix_world.translation]}, size {[round(x, 3) for x in o.dimensions]}")
    pts, tris, _ = solid()
    if pts:
        lo, hi = box_of(pts)
        rows.append(f"Whole model: from {[round(x, 3) for x in lo]} to {[round(x, 3) for x in hi]}, {len(tris)} triangles")
    return "\n".join(rows[-60:]) or "The scene is empty."


def measure():
    """Size, and how far away the surface is from the front, right side and top on a grid, for four turns about the upright axis."""
    pts, tris, _ = solid()
    if not tris:
        return None
    lo, hi = box_of(pts)
    size, mid = hi - lo, (hi + lo) / 2
    big = max(size)
    if not (0 < big < 1e6):
        return None
    out = {"size": [round(x, 4) for x in size], "triangles": len(tris), "turns": []}
    for q in range(4):
        r = Matrix.Rotation(q * math.pi / 2, 3, "Z")
        tree = BVHTree.FromPolygons([r @ ((p - mid) / big) for p in pts], tris)
        views = {}
        for name, start in (("front", lambda a, b: ((a, -1, b), (0, 1, 0))), ("side", lambda a, b: ((1, a, b), (-1, 0, 0))), ("top", lambda a, b: ((a, b, 1), (0, 0, -1)))):
            grid = []
            for j in range(N):
                for i in range(N):
                    o, d = start((i + .5) / N * 1.1 - .55, (j + .5) / N * 1.1 - .55)
                    hit = tree.ray_cast(Vector(o), Vector(d), 2)
                    grid.append(-1 if hit[0] is None else round(hit[3] * 100))
            views[name] = grid
        out["turns"].append(views)
    return out


def sheet(path, labels=True, wide=1000):
    """One picture with the model seen from the front, the right, the top and an angle."""
    pts, tris, cols = solid()
    if not tris:
        return False
    lo, hi = box_of(pts)
    mid, big = (hi + lo) / 2, max(hi - lo)
    pts = [tuple((p - mid) / big) for p in pts]
    fresh()
    me = bpy.data.meshes.new("m")
    me.from_pydata(pts, [], tris)
    seen = {}
    for c in cols:
        if c not in seen:
            m = bpy.data.materials.new("c")
            m.use_nodes = True
            b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*c, 1), .6
            seen[c] = len(me.materials)
            me.materials.append(m)
    me.polygons.foreach_set("material_index", [seen[c] for c in cols])
    sc, R = bpy.context.scene, Matrix.Rotation
    rad = math.radians
    for name, x, z, rot in (("FRONT", -.72, .68, R(0, 4, "X")), ("RIGHT SIDE", .72, .68, R(rad(-90), 4, "Z")), ("TOP", -.72, -.68, R(rad(90), 4, "X")), ("ANGLE", .72, -.68, R(rad(28), 4, "X") @ R(rad(-35), 4, "Z"))):
        o = bpy.data.objects.new(name, me)
        o.matrix_world = Matrix.Translation((x, 0, z)) @ rot @ Matrix.Scale(.86 if name == "ANGLE" else 1, 4)
        sc.collection.objects.link(o)
        if labels:
            t = bpy.data.curves.new(name, "FONT")
            t.body, t.size, t.align_x = name, .07, "CENTER"
            m = bpy.data.materials.new("ink")
            m.use_nodes = True
            b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            b.inputs["Base Color"].default_value = (.01, .01, .01, 1)
            t.materials.append(m)
            lab = bpy.data.objects.new(name + " label", t)
            lab.matrix_world = Matrix.Translation((x, -1, z - .64)) @ R(rad(90), 4, "X")
            sc.collection.objects.link(lab)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type, cam.data.ortho_scale = "ORTHO", 2.9
    cam.matrix_world = Matrix.Translation((0, -6, 0)) @ R(rad(90), 4, "X")
    sc.collection.objects.link(cam)
    sc.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.data.angle = 2.5, .3
    sun.matrix_world = R(rad(48), 4, "X") @ R(rad(-28), 4, "Y")
    sc.collection.objects.link(sun)
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (.86, .89, .93, 1), .8
    sc.render.engine = "CYCLES"
    sc.cycles.device, sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.max_bounces, sc.cycles.seed = "CPU", 24, True, 3, 1
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = wide, wide, 100
    sc.render.dither_intensity = 0                               # smooth areas, so a small file
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode, sc.render.image_settings.compression, sc.render.filepath = "PNG", "RGB", 100, path
    bpy.ops.render.render(write_still=True)
    return True


fresh()
if os.path.exists(SCENE) and mode != "reference":
    bpy.ops.wm.open_mainfile(filepath=SCENE, use_scripts=False)
result = {}
if mode in ("run", "reference"):
    out = io.StringIO()
    with open(rest[0], encoding="utf-8") as f:
        code = f.read()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            exec(compile(code, "your_code.py", "exec"), {"__name__": "__main__", "bpy": bpy})
        result["ok"] = True
    except BaseException as exc:                                    # their code can raise anything, SystemExit too
        lines = [f"line {t.lineno}" for t in traceback.extract_tb(exc.__traceback__) if t.filename == "your_code.py"]
        result["ok"], result["error"] = False, f"{type(exc).__name__}: {exc}" + (f" ({lines[-1]})" if lines else "")
    result["printed"] = out.getvalue()[-1500:]
    with contextlib.suppress(RuntimeError):
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
    result["scene"] = info()
    bpy.ops.wm.save_as_mainfile(filepath=SCENE, check_existing=False)
elif mode == "info":
    result["scene"] = info()
if mode in ("measure", "reference"):
    result["measured"] = measure()
if mode in ("look", "reference"):
    result["drawn"] = sheet("/box/look.png", wide=int(rest[1]) if len(rest) > 1 else 800)
with open("/box/result.json", "w", encoding="utf-8") as f:
    json.dump(result, f)
