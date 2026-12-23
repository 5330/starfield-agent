"""Example prop: a tuning driver, a watchmaker's tool with a tuning fork for a tip, built and drawn by Blender.

  blender -b --factory-startup --python-exit-code 1 -P example_tuning_driver.py -- --out <folder> [hero side tip dial]

Writes tuning_driver.blend, ready for export_prop.py, and one PNG for each view named (default: hero).
Metres. The tool lies along +Y with its screen facing +Z.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if "--out" not in args[:-1]:
    sys.exit(__doc__)
OUT = os.path.abspath(args[args.index("--out") + 1])
views = [a for a in args if a in ("hero", "side", "tip", "dial")] or ["hero"]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
tool = bpy.data.collections.new("Prop")
stage = bpy.data.collections.new("Stage")
scene.collection.children.link(tool)
scene.collection.children.link(stage)


def material(name, color, metal=0.0, rough=0.5, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


SHELL = material("Shell", (0.72, 0.69, 0.62), 0.0, 0.42)
RUBBER = material("Rubber", (0.018, 0.019, 0.021), 0.0, 0.72)
STEEL = material("Steel", (0.56, 0.57, 0.58), 1.0, 0.24)
BRASS = material("Brass", (0.72, 0.43, 0.16), 1.0, 0.27)
ORANGE = material("Orange", (0.80, 0.16, 0.02), 0.0, 0.40)
GLASS = material("Glass", (0.004, 0.010, 0.012), 0.0, 0.08)
GLOW = material("Glow", (0.02, 0.62, 0.58), 0.0, 0.5, 2.2)


# What export_prop.py reads: the game material for each Blender material. Order is the order of the model's parts.
COMMON = "Materials\\Common\\"
scene["sf_materials"] = json.dumps({
    "Shell": "Materials\\Architecture\\City\\NewAtlantis\\NAPlasticPlainSmooth02_White01.mat",
    "Rubber": COMMON + "Rubber\\RubberBare01.mat",
    "Steel": COMMON + "Metal\\MetalSteelBrushed01.mat",
    "Brass": COMMON + "Metal\\MetalBrass01.mat",
    "Orange": COMMON + "Glow\\GlowBright01Orange01.mat",
    "Glass": COMMON + "Glass\\GlassCleanOpaqueDark01.mat",
    "Glow": COMMON + "Glow\\GlowBright01Teal.mat",
})


def add(name, verts, faces, mat, angle=35, bevel=0.0):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    tool.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    if bevel:
        mod = ob.modifiers.new("Bevel", "BEVEL")
        mod.width, mod.segments, mod.limit_method = bevel, 1, "ANGLE"
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle))
    return ob


def lathe(name, profile, mat, segs=32, ridge=None, angle=35):
    """profile: [(y, radius)] in mm. ridge: (count, depth mm, y0, y1) cuts grooves along the axis."""
    verts, faces = [], []
    for y, r in profile:
        for i in range(segs):
            a = 2 * math.pi * i / segs
            rr = r
            if ridge and ridge[2] <= y <= ridge[3]:
                rr -= ridge[1] * (0.5 - 0.5 * math.cos(a * ridge[0]))
            verts.append((rr * math.cos(a) / 1000, y / 1000, rr * math.sin(a) / 1000))
    for j in range(len(profile) - 1):
        for i in range(segs):
            k = (i + 1) % segs
            faces.append((j * segs + i, j * segs + k, (j + 1) * segs + k, (j + 1) * segs + i))
    faces.append(tuple(range(segs)))
    faces.append(tuple(range((len(profile) - 1) * segs, len(profile) * segs)))
    return add(name, verts, faces, mat, angle)


def box(name, cx, cy, cz, sx, sy, sz, mat, bevel=0.0):
    v = [((cx + dx * sx / 2) / 1000, (cy + dy * sy / 2) / 1000, (cz + dz * sz / 2) / 1000)
         for dz in (-1, 1) for dy in (-1, 1) for dx in (-1, 1)]
    f = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    return add(name, v, f, mat, 35, bevel / 1000)


# --- handle, back to front (y in mm) ---
lathe("Finger rest", [(-168, 8), (-167, 10.5), (-164, 11.5), (-160, 11.5), (-157, 10), (-156, 5.5), (-150, 5.5)], BRASS)
lathe("Rear cap", [(-151, 8), (-149, 12), (-146, 14), (-133, 15.5), (-132, 15)], SHELL)
lathe("Rear band", [(-132, 15.2), (-131.5, 16.2), (-127.5, 16.2), (-127, 15.2)], ORANGE)
grip = [(-127, 14.5)]
for i in range(9):
    y = -126 + i * 7
    grip += [(y, 14.6), (y + 1, 16.6), (y + 5, 16.6), (y + 6, 14.6)]
lathe("Grip", grip + [(-63, 14.5)], RUBBER, 32)
lathe("Body", [(-63, 15.5), (-62, 17), (-60, 17.5), (-14, 17.5), (-13.4, 16.8), (-12.6, 16.8), (-12, 17.5),
               (8, 17.5), (10, 17), (11, 15.5)], SHELL, 40)
# --- tuning dial: knurled brass ring with an index mark ---
lathe("Dial seat", [(11, 14), (31, 14)], RUBBER)
lathe("Dial", [(13, 16.5), (14, 18.5), (15, 19), (27, 19), (28, 18.5), (29, 16.5)], BRASS, 96, (24, 1.1, 14.5, 27.5), 50)
box("Dial index", 0, 21, 19, 1.4, 10, 1.2, ORANGE, 0.2)
# --- nose, collet, shaft ---
lathe("Nose", [(31, 15.5), (32, 16.5), (36, 16.5), (58, 10.5), (60, 9.5)], SHELL, 40)
lathe("Collet", [(59, 8.2), (60, 9), (73, 8.4), (76, 6.5), (77, 5)], STEEL, 48, (12, 1.3, 61, 74), 40)
lathe("Shaft", [(76, 3.6), (108, 3.6), (109, 4.6), (113, 4.6), (114, 3.6), (118, 3.6)], STEEL, 20)

# --- tuning fork tip: one U-shaped solid, driver bit between the tines ---
outer, inner = [], []
for i in range(17):
    a = math.pi + math.pi * i / 16
    outer.append((11 * math.cos(a), 129 + 11 * math.sin(a)))
    inner.append((7 * math.cos(a), 129 + 7 * math.sin(a)))
ring = [(-11, 176)] + outer + [(11, 176), (7, 176)] + inner[::-1] + [(-7, 176)]
n = len(ring)
verts = [(x / 1000, y / 1000, z / 1000) for z in (-2.4, 2.4) for x, y in ring]
faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
for i in range(n // 2 - 1):  # outer point i pairs with inner point n-1-i
    faces.append((i, i + 1, n - 2 - i, n - 1 - i))
    faces.append((n + i, n + i + 1, n + n - 2 - i, n + n - 1 - i))
add("Fork", verts, faces, STEEL, 35, 0.0006)
lathe("Bit", [(121, 2.6), (140, 2.6), (143, 1.7), (160, 1.7), (161.5, 0.9)], BRASS, 12)
for x in (-9, 9):
    box("Tine tip", x, 174, 0, 4.7, 6, 5.5, GLOW, 0.9)

# --- screen housing on top of the body ---
box("Housing", 0, -37, 16, 21, 42, 9, RUBBER, 1.6)
box("Screen", 0, -39, 20.4, 15.5, 31, 0.9, GLASS, 0.3)
wave = [2, 3.5, 6, 10, 7, 4, 8, 11.5, 8, 5, 3, 6, 9, 5, 2.5]
for i, h in enumerate(wave):
    box("Wave", 0, -52 + i * 1.85, 20.95, h, 0.85, 0.25, GLOW)
for i, mat in enumerate((ORANGE, SHELL)):
    box("Button", -4 + 8 * i, -20, 20.8, 4.5, 3, 1.6, mat, 0.5)
for s in (-1, 1):
    for y in (-55, -4):
        ob = lathe("Screw", [(0, 1.9), (0.8, 1.9), (1.1, 1.5)], STEEL, 16)
        ob.rotation_euler = (0, 0, -s * math.pi / 2)
        ob.location = (s * 0.0172, y / 1000, 0)

parts = list(tool.objects)
bpy.context.view_layer.update()
pts = [o.matrix_world @ v.co for o in parts for v in o.data.vertices]
lo = [min(p[i] for p in pts) for i in range(3)]
hi = [max(p[i] for p in pts) for i in range(3)]
tris = sum(len(p.vertices) - 2 for o in parts for p in o.data.polygons)
print("size in cm", [round((hi[i] - lo[i]) * 100, 2) for i in range(3)], "tris", tris, "parts", len(parts))

os.makedirs(OUT, exist_ok=True)
# --- stage ---
me = bpy.data.meshes.new("Bench")
me.from_pydata([(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [], [(0, 1, 2, 3)])
me.materials.append(material("BenchMat", (0.035, 0.040, 0.047), 0.0, 0.38))
bench = bpy.data.objects.new("Bench", me)
bench.location.z = lo[2]
stage.objects.link(bench)


def light(loc, power, size, color):
    d = bpy.data.lights.new("Area", "AREA")
    d.energy, d.size, d.color = power, size, color
    o = bpy.data.objects.new("Area", d)
    o.location = loc
    o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    stage.objects.link(o)


light((0.5, 0.1, 0.6), 9, 0.35, (1.0, 0.93, 0.84))
light((-0.6, 0.3, 0.35), 6, 0.5, (0.62, 0.78, 1.0))
light((-0.1, -0.7, 0.4), 4, 0.3, (1.0, 0.85, 0.7))
scene.world = bpy.data.worlds.new("World")
scene.world.use_nodes = True
for node in scene.world.node_tree.nodes:
    if node.type == "BACKGROUND":
        node.inputs[0].default_value = (0.02, 0.025, 0.035, 1)

cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
stage.objects.link(cam)
scene.camera = cam
CAMS = {  # location, target, lens
    "hero": ((0.36, 0.24, 0.28), (0, 0.022, 0), 44),
    "side": ((0.62, 0.0, 0.10), (0, 0.0, 0), 55),
    "tip": ((0.12, 0.27, 0.11), (0, 0.13, 0), 50),
    "dial": ((0.12, 0.06, 0.15), (0, -0.015, 0.008), 50),
}
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):  # the first graphics card found, else the processor
    try:
        prefs.compute_device_type = backend
        prefs.get_devices()
    except TypeError:
        continue
    cards = [d for d in prefs.devices if d.type == backend]
    if cards:
        for d in prefs.devices:
            d.use = d in cards
        scene.cycles.device = "GPU"
        break
scene.cycles.samples = 96
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 900
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "tuning_driver.blend"))
for v in views:
    loc, target, lens = CAMS[v]
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.005
    scene.render.filepath = os.path.join(OUT, f"tuning_driver_{v}.png")
    bpy.ops.render.render(write_still=True)
print("RESULT: OK, wrote", OUT)
