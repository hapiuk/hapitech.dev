"""Our own versions of the three objects. Run this to draw the reference pictures and save the shapes answers are marked against.

  python3 tools/lab/blender/references.py
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../../.."))
sys.path.insert(0, HERE)
KIT = '''
import bpy, math
def mat(o, c):
    m = bpy.data.materials.new("m"); m.use_nodes = True
    next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (*c, 1); o.data.materials.append(m)
def box(x0, x1, y0, y1, z0, z1, c):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0+x1)/2, (y0+y1)/2, (z0+z1)/2)); o = bpy.context.object; o.scale = (x1-x0, y1-y0, z1-z0); mat(o, c)
def cone(r1, r2, z0, z1, c, n=64):
    bpy.ops.mesh.primitive_cone_add(vertices=n, radius1=r1, radius2=r2, depth=z1-z0, location=(0, 0, (z0+z1)/2)); mat(bpy.context.object, c)
def lathe(prof, c, n=64):
    v = [(r*math.cos(2*math.pi*k/n), r*math.sin(2*math.pi*k/n), z) for r, z in prof for k in range(n)]
    f = [(i*n+k, i*n+(k+1)%n, (i+1)*n+(k+1)%n, (i+1)*n+k) for i in range(len(prof)-1) for k in range(n)]
    me = bpy.data.meshes.new("l"); me.from_pydata(v, [], f); o = bpy.data.objects.new("l", me); bpy.context.collection.objects.link(o); mat(o, c)
'''
OBJECTS = {
    "chair": KIT + '''
w = (.42, .2, .07)
for x in (-.25, .20):
    for y in (-.25, .20): box(x, x+.05, y, y+.05, 0, .45, w)
box(-.25, .25, -.25, .25, .45, .50, (.62, .33, .13))
box(-.25, .25, .20, .25, .50, 1.0, w)
''',
    "mug": KIT + '''
c = (.05, .28, .5)
lathe([(.001, 0), (.4, 0), (.4, 1), (.34, 1), (.34, .08), (.001, .08)], c)
bpy.ops.mesh.primitive_torus_add(major_radius=.25, minor_radius=.05, location=(.40, 0, .5), rotation=(math.pi/2, 0, 0), major_segments=48, minor_segments=16); mat(bpy.context.object, c)
# only the half outside the mug
import bmesh
o = bpy.context.object; bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
b = bmesh.new(); b.from_mesh(o.data); bmesh.ops.bisect_plane(b, geom=b.verts[:]+b.edges[:]+b.faces[:], plane_co=(.37, 0, 0), plane_no=(-1, 0, 0), clear_outer=True); b.to_mesh(o.data)
''',
    "rocket": KIT + '''
red = (.6, .05, .04)
cone(.3, .3, .3, 1.5, (.8, .8, .82)); cone(.3, 0, 1.5, 2.1, red); cone(.25, .15, .1, .3, (.12, .12, .13))
for k in range(4):
    a = k*math.pi/2; p = [(.28, .3), (.7, 0), (.7, .3), (.28, .9)]
    v = [(r*math.cos(a)-s*math.sin(a), r*math.sin(a)+s*math.cos(a), z) for s in (-.025, .025) for r, z in p]
    f = [(0, 1, 2, 3), (7, 6, 5, 4)] + [(i, i+4, (i+1)%4+4, (i+1)%4) for i in range(4)]
    me = bpy.data.meshes.new("f"); me.from_pydata(v, [], f); o = bpy.data.objects.new("f", me); bpy.context.collection.objects.link(o); mat(o, red)
''',
}


def main():
    from box import Box
    shapes = {}
    for name, code in OBJECTS.items():
        b = Box()
        r = b.call("reference", code, wide=1000)
        b.close()
        if not r.get("ok") or not r.get("png"):
            sys.exit(f"{name}: {r}")
        with open(os.path.join(ROOT, "lab/pictures", f"3d-{name}.png"), "wb") as f:
            f.write(base64.b64decode(r["png"]))
        shapes[name] = {"size": r["measured"]["size"], "turns": r["measured"]["turns"][:1]}
        print(name, r["measured"]["size"], r["measured"]["triangles"], "triangles")
    with open(os.path.join(HERE, "shapes.json"), "w") as f:
        json.dump(shapes, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
