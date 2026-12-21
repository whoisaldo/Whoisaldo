"""The room: my contribution graph as a wall of lights, and my cars under it.

GitHub's graph is 53 weeks by 7 days. Nine letters, five dots wide with a dot
between them, are 53 too, so the wall can also spell WHOISALDO.

Every light is rendered on its own (--layer). The SVG adds them back together,
so switching one on relights the whole room. `weeks` is the room lit by each
column of the wall in turn; build.py mixes those by how busy the week was.

--crop sign is further down the same floor: one company's logo, standing on it
as a light.
"""
import argparse
import math
import pathlib
import sys

import bpy
from mathutils import Matrix, Vector

FONT = {
    "W": "10001 10001 10001 10101 10101 11011 10001", "H": "10001 10001 10001 11111 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "I": "11111 00100 00100 00100 00100 00100 11111",
    "S": "01111 10000 10000 01110 00001 00001 11110", "A": "01110 10001 10001 11111 10001 10001 10001",
    "L": "10000 10000 10000 10000 10000 10000 11111", "D": "11110 10001 10001 10001 10001 10001 11110",
}
NAME = "WHOISALDO"
CROPS = {
    "wide": dict(W=880, H=540, f=1107, horizon=272, cam=.72, wall=22.0, base=3.05, cars=8.6, gap=1.55),
    "phone": dict(W=390, H=340, f=498, horizon=158, cam=.72, wall=22.0, base=3.55, cars=7.5, gap=1.4),
    "sign": dict(W=300, H=270, f=1107, horizon=112, cam=.72),
}
SIGNS = [f.stem for f in sorted((pathlib.Path(__file__).parent / "signs").glob("*.png"))]
WORDS = {"who": (0, 3), "is": (3, 5), "aldo": (5, 9)}
PITCH = .3
VOLT = (.973, .855, .003)   # #fcee0a

p = argparse.ArgumentParser()
p.add_argument("--crop", default="wide", choices=CROPS)
p.add_argument("--cars")
p.add_argument("--out", required=True)
p.add_argument("--layer", default="all", choices=["all", "base", *WORDS, "s4", "s6", "weeks", *SIGNS])
p.add_argument("--samples", type=int, default=64)
p.add_argument("--scale", type=float, default=1.5)
p.add_argument("--quality", type=int, default=84)
p.add_argument("--gpu", action="store_true")
A = p.parse_args(sys.argv[sys.argv.index("--") + 1:])
C = CROPS[A.crop]
SHOW = ["base", *WORDS, "s4", "s6"] if A.layer == "all" else [A.layer]


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c)


def bsdf(m):
    return next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def material(name, color=(0, 0, 0), rough=.5, emit=None, strength=0, spec=.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = bsdf(m)
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    return m


def lamp(name, seen, light, color=VOLT):
    """Looks like `seen` to the camera and lights the room with `light`."""
    m = material(name, emit=color)
    nt = m.node_tree
    path, mix = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMapRange")
    mix.inputs["To Min"].default_value, mix.inputs["To Max"].default_value = light, seen
    nt.links.new(path.outputs["Is Camera Ray"], mix.inputs["Value"])
    nt.links.new(mix.outputs["Result"], bsdf(m).inputs["Emission Strength"])
    return m


def mesh(name, verts, faces, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


def cells(name, which, mat, y):
    """Rounded tiles on the wall at (week, day)."""
    v, f = [], []
    r, k = PITCH * .41, PITCH * .13
    for w, d in which:
        cx, cz = (w - 26) * PITCH, C["base"] + (6 - d + .5) * PITCH
        i = len(v)
        for sx, sz, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
            for a in (0, 45, 90):
                t = math.radians(a0 + a)
                v.append((cx + sx * (r - k) + k * math.cos(t), y, cz + sz * (r - k) + k * math.sin(t)))
        f.append(tuple(range(i, i + 12))[::-1])
    return mesh(name, v, f, mat) if v else None


def letters(a, b):
    return [(n * 6 + x, y) for n in range(a, b) for y, row in enumerate(FONT[NAME[n]].split()) for x, on in enumerate(row) if on == "1"]


def car(file, x, y, yaw):
    place = Matrix.Translation((x, y, .005)) @ Matrix.Rotation(math.radians(yaw), 4, "Z")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(pathlib.Path(A.cars) / file))
    new = [o for o in bpy.data.objects if o not in before]
    if "s4" in file and "s4" in SHOW:
        others = [o for o in bpy.data.objects if o not in new and not o.hide_viewport]
        for o in others:
            o.hide_viewport = True
        bpy.context.view_layer.update()
        s4_eyes(place)
        for o in others:
            o.hide_viewport = False
    for o in new:
        if o.parent is None:
            o.matrix_world = place @ o.matrix_world
    bpy.context.view_layer.update()
    return new


def s4_eyes(place):
    """The S4's daytime running lights, traced off its lamps from the front."""
    dg, scene = bpy.context.evaluated_depsgraph_get(), bpy.context.scene
    trace = [(418, 378), (330, 388), (228, 403), (252, 442), (300, 470), (420, 471), (560, 469), (622, 455), (648, 420), (656, 372)]
    white = lamp("eyes", 1.6, 34, srgb("#dbe9ff"))
    for side in (1, -1):
        cu = bpy.data.curves.new("drl", "CURVE")
        cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", .0085, 2
        sp = cu.splines.new("POLY")
        sp.points.add(len(trace) - 1)
        for pt, (px, py) in zip(sp.points, trace):
            x, z = side * (.66 + (px - 500) * .0007), .68 - (py - 300) * .0007
            hit, at, *_ = scene.ray_cast(dg, (x, -8, z), (0, 1, 0))
            pt.co = (x, at.y - .006, z, 1)
        cu.materials.append(white)
        o = bpy.data.objects.new("drl", cu)
        o.matrix_world = place
        bpy.context.collection.objects.link(o)


def sign(name):
    """A logo cut out of light, .72 m tall or .86 m wide, whichever comes first."""
    img = bpy.data.images.load(str(pathlib.Path(__file__).resolve().parent / "signs" / f"{name}.png"))
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    k = min(.86 / w, .72 / h)
    w, h, y, z = w * k, h * k, 8.6, .035
    m = lamp("sign", 1, 1.5, srgb("#f1f5ff"))
    tex = m.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image, tex.extension = img, "CLIP"
    m.node_tree.links.new(tex.outputs["Color"], bsdf(m).inputs["Alpha"])
    o = mesh("sign", [(-w / 2, y, z), (w / 2, y, z), (w / 2, y, z + h), (-w / 2, y, z + h)], [(0, 1, 2, 3)], m)
    uv = o.data.uv_layers.new()
    for loop, at in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = at


def area(name, loc, to, size, energy, color):
    l = bpy.data.lights.new(name, "AREA")
    l.shape, l.size, l.size_y, l.energy, l.color = "RECTANGLE", *size, energy, color
    o = bpy.data.objects.new(name, l)
    o.location, o.visible_camera = loc, False
    o.rotation_euler = (Vector(to) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(o)


bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
w = bpy.data.worlds.new("w")
s.world = w
w.use_nodes = True
next(n for n in w.node_tree.nodes if n.type == "BACKGROUND").inputs["Color"].default_value = (0, 0, 0, 1)

# Wet concrete: near-mirror patches between rougher ones.
floor = material("floor", srgb("#141416"), .2, spec=.6)
nt = floor.node_tree
geo, patch, ramp, fine, bump = (nt.nodes.new(n) for n in ("ShaderNodeNewGeometry", "ShaderNodeTexNoise", "ShaderNodeMapRange", "ShaderNodeTexNoise", "ShaderNodeBump"))
patch.inputs["Scale"].default_value, patch.inputs["Detail"].default_value = .55, 5
fine.inputs["Scale"].default_value = 22
nt.links.new(geo.outputs["Position"], patch.inputs["Vector"])
nt.links.new(geo.outputs["Position"], fine.inputs["Vector"])
nt.links.new(patch.outputs["Fac"], ramp.inputs["Value"])
for k, v in (("From Min", .42), ("From Max", .6), ("To Min", .045), ("To Max", .3)):
    ramp.inputs[k].default_value = v
nt.links.new(ramp.outputs["Result"], bsdf(floor).inputs["Roughness"])
nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .1, .01
nt.links.new(bump.outputs["Normal"], bsdf(floor).inputs["Normal"])
mesh("floor", [(-40, .3, 0), (40, .3, 0), (40, 60, 0), (-40, 60, 0)], [(0, 1, 2, 3)], floor)

weeks = []
if A.crop == "sign":
    sign(A.layer)
else:
    Y = C["wall"]
    cells("off", [(x, d) for x in range(53) for d in range(7)],
          lamp("off", .011 if "base" in SHOW else 0, 0, (1, 1, 1)), Y + .02)
    for word, (a, b) in WORDS.items():
        if word in SHOW:
            cells(word, letters(a, b), lamp(word, 1, 9), Y)
    if "weeks" in SHOW:   # one column at a time, unseen: the picture draws the tiles itself
        weeks = [cells(f"w{i}", [(i, d) for d in range(7)], lamp(f"w{i}", 0, 9), Y) for i in range(53)]

    for file, x, yaw in (("ali-s4.glb", -C["gap"], 13), ("ali-s6.glb", C["gap"], -13)):
        car(file, x, C["cars"], yaw)
        if "base" in SHOW:   # a thin cold line along the shoulders, or the paint disappears
            area("edge", (x, C["cars"] + 1.2, 3.3), (x, C["cars"], .9), (2.4, .14), 8, srgb("#cfe0ff"))
            area("nose", (x * 1.1, C["cars"] - 6, .25), (x, C["cars"] - 2, .45), (2.2, .1), 1.6, srgb("#cfe0ff"))
    for m in bpy.data.materials:
        if m.node_tree and m.name.startswith(("S4_", "S6_")):
            b = bsdf(m)
            b.inputs["Emission Strength"].default_value = 0
            if m.name.startswith("S6_DRL") and "s6" in SHOW:
                b.inputs["Emission Color"].default_value = (*srgb("#dbe9ff"), 1)
                b.inputs["Emission Strength"].default_value = 14
            if m.name.startswith("S6_low_beam") and "s6" in SHOW:
                b.inputs["Emission Color"].default_value = (*srgb("#dbe9ff"), 1)
                b.inputs["Emission Strength"].default_value = 5

s.render.engine = "CYCLES"
s.cycles.samples, s.cycles.use_denoising = A.samples, True
s.cycles.max_bounces, s.cycles.sample_clamp_indirect = 6, 8
if A.gpu:
    pr = bpy.context.preferences.addons["cycles"].preferences
    pr.compute_device_type = "METAL"
    pr.get_devices()
    for d in pr.devices:
        d.use = d.type == "METAL"
    s.cycles.device = "GPU"
s.render.resolution_x, s.render.resolution_y = round(C["W"] * A.scale), round(C["H"] * A.scale)
s.view_settings.view_transform, s.view_settings.look = "Standard", "None"
cam = bpy.data.cameras.new("cam")
cam.sensor_fit, cam.sensor_width, cam.lens = "HORIZONTAL", 36, 36 * C["f"] / C["W"]
cam.shift_y = (C["horizon"] - C["H"] / 2) / C["W"]
o = bpy.data.objects.new("cam", cam)
o.location, o.rotation_euler = (0, 0, C["cam"]), (math.pi / 2, 0, 0)
bpy.context.collection.objects.link(o)
s.camera = o

t = bpy.data.node_groups.new("comp", "CompositorNodeTree")
s.compositing_node_group = t
t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
rl, gl, out = t.nodes.new("CompositorNodeRLayers"), t.nodes.new("CompositorNodeGlare"), t.nodes.new("NodeGroupOutput")
gl.inputs["Type"].default_value = "Bloom"
gl.inputs["Threshold"].default_value, gl.inputs["Strength"].default_value, gl.inputs["Size"].default_value = .8, .22, .45
t.links.new(rl.outputs["Image"], gl.inputs["Image"])
t.links.new(gl.outputs["Image"], out.inputs[0])
s.render.image_settings.file_format = "WEBP" if A.out.endswith(".webp") else "PNG"
s.render.image_settings.quality = A.quality
if weeks:
    s.compositing_node_group = None
    s.render.use_persistent_data = True
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode, s.render.image_settings.color_depth = "BW", "16"
    s.view_settings.exposure = -4   # room above white, so the mix can add up first
    for i, o in enumerate(weeks):
        for other in weeks:
            other.hide_render = other is not o
        s.render.filepath = str(pathlib.Path(A.out).resolve() / f"{i:02}.png")
        bpy.ops.render.render(write_still=True)
else:
    s.render.filepath = str(pathlib.Path(A.out).resolve())
    bpy.ops.render.render(write_still=True)
