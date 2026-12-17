"""Author the hardware in Blender and render the camera-registered Cycles plates.

blender -b --factory-startup --python-exit-code 1 -P scripts/render_deck.py
Append -- --only reel,needle or --draft for iteration.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware import Workshop, polar

ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080
parser = argparse.ArgumentParser()
parser.add_argument("--only", help="comma separated plate keys")
parser.add_argument("--draft", action="store_true")
parser.add_argument("--samples", type=int)
parser.add_argument("--projection-only", action="store_true")
parser.add_argument(
    "--tile-back",
    action="store_true",
    help="Render a resumable full resolution backplate using 4 × 3 borders",
)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
out = ROOT / ".cache" / ("draft" if args.draft else "cycles")
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = args.samples or (8 if args.draft else 256)
scene.cycles.use_adaptive_sampling = not args.draft
scene.cycles.adaptive_threshold = 0.008
scene.cycles.adaptive_min_samples = 48
scene.cycles.max_bounces = 5
scene.cycles.diffuse_bounces = 2
scene.cycles.glossy_bounces = 3
scene.cycles.transmission_bounces = 4
scene.cycles.transparent_max_bounces = 8
scene.cycles.use_denoising = False
scene.cycles.seed = 77
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "16"
scene.render.resolution_x = 2 * W
scene.render.resolution_y = 2 * H
scene.render.resolution_percentage = 50 if args.draft else 100
scene.render.use_file_extension = True
scene.render.dither_intensity = 0
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.1
scene.render.use_border = True
scene.render.use_crop_to_border = True
cam = bpy.data.cameras.new("Front elevation · telecentric")
camera = bpy.data.objects.new("Stage", cam)
scene.collection.objects.link(camera)
camera.location = (0, 0, 3000)
cam.type = "ORTHO"
cam.ortho_scale = W
cam.clip_end = 8000
scene.camera = camera
bpy.context.view_layer.update()

# Stage drawing coordinates are shop units. Conversion to runtime coordinates
# only happens through the final render camera, including for legends.
shop = Workshop(scene, W, H)
A = {
    "schema": 1,
    "size": [W, H],
    "rects": {},
    "points": {},
    "reels": {},
    "meters": {},
    "buttons": [],
    "labels": [],
    "plates": {},
}
plates = {}


def project(x, y, z=0):
    uv = world_to_camera_view(scene, camera, Vector(shop.xyz(x, y, z)))
    return {"x": round(uv.x, 8), "y": round(1 - uv.y, 8)}


def delta(x, y, dx, dy):
    p, q = project(x, y), project(x + dx, y + dy)
    return {k: round(q[k] - p[k], 8) for k in p}


def radius(x, y, r):
    return delta(x, y, r, 0)["x"]


def point(key, x, y, z=0):
    p = project(x, y, z)
    A["points"][key] = p
    return p


def rect(key, x, y, w, h, z=0):
    # Sub-millipixel tolerance accounts for Blender's 32-bit view matrix.
    p, q = project(x - w / 2, y - h / 2, z), project(x + w / 2, y + h / 2, z)
    left, t = math.floor(p["x"] * W + 0.001), math.floor(p["y"] * H + 0.001)
    r, b = math.ceil(q["x"] * W - 0.001), math.ceil(q["y"] * H - 0.001)
    if not (0 <= left < r <= W and 0 <= t < b <= H):
        raise ValueError((key, left, t, r, b))
    A["rects"][key] = {"x": left / W, "y": t / H, "w": (r - left) / W, "h": (b - t) / H}
    return key


def label(name, text, x, y, w, h, px, style="ink", spacing=1.2, weight=700, align="center"):
    key = rect("ink_" + name, x, y, w, h)
    A["labels"].append(
        {
            "rect": key,
            "text": text,
            "px": radius(x, y, px),
            "style": style,
            "spacing": spacing,
            "weight": weight,
            "align": align,
        }
    )


def plate(name, key, *groups, raw=False):
    A["plates"][name] = key
    plates[name] = (groups, raw)


def dimensions(key):
    r = A["rects"][key]
    return tuple(round(r[k] * d) for k, d in zip("xywh", (W, H, W, H)))


shop.studio()
s = shop
b = s.box
d = s.disc
ring = s.ring
s.group("back")
plate("back", rect("stage", 960, 540, W, H), "back")
# Aluminium stack and black rack. Independent cheeks have matching outside
# grain but a gasket at the break between components.
b("Booth", 960, 540, -48, 2100, 1190, 30, s.dark, 5)
for cy, ht in ((325, 620), (852, 419)):
    b("Rack tray", 960, cy, -22, 1886, ht, 22, s.black, 7)
    b("Inner extrusion", 960, cy, -10, 1760, ht - 7, 16, s.gun, 6)
    b("Shadow gap", 960, cy, -4, 1738, ht - 10, 10, s.dark, 3)
    b("Radiused aluminium fascia", 960, cy, 0, 1718, ht - 16, 11, s.panel, 5.15)
    for sign in (-1, 1):
        x = 960 + sign * 885
        b("Walnut cheek", x, cy, 9, 55, ht - 1, 48, s.wood, 7.5)
        b("Edge band", x + sign * 26, cy, 5, 4, ht - 12, 6, s.wood, 1.8)
        b("Shadowline", x - sign * 28, cy, 2, 2.2, ht - 13, 3, s.black, 0.85)
        b("Inlaid trim", x - sign * 30, cy, 2.4, 1.4, ht - 18, 2, s.silver, 0.52)
        b("Rack ear", 960 + sign * 928, cy, -13, 29, ht - 6, 14, s.charcoal, 3)
        for side in (-1, 1):
            y = cy + side * (ht / 2 - 32)
            s.screw(960 + sign * 928, y, -12.8, 8.8, cy + 24 * side, True, True)
            s.screw(960 + sign * 837, y, 0, 6.3, cy + 41 * sign, False, True)
            b("Gasket", 960, y + side * 21, 0.15, 1708, 1.0, 0.5, s.steel, 0.17)
R, CORE, FULL = 252, 105, 231
for hand, x in zip("LR", (555, 1365)):
    y = 289
    s.group("back")
    s.shadow_cast(d("Motor shadow caster", x, y, 31, R, 26, s.charcoal, 1, 384))
    d("Motor well", x, y, 1, 165, 3, s.black, 0.8, 384)
    s.group("rear_" + hand)
    d("Backing flange", x, y, 1.4, 248, 3, s.charcoal, 0.9, 384)
    ring("Bearing rim", x, y, 2.5, 247, 242, 2.5, s.steel, 0.9, 384)
    ring("Shadowed rear flange", x, y, 3, 239, 82, 3, s.gun, 0.6, 384)
    for r in (198, 204, 212, 220, 228):
        ring("Rear track", x, y, 3.34, r, r - 1.2, 1, s.charcoal, 0.21, 384)
    key = rect("reel_" + hand, x, y, 2 * R + 8, 2 * R + 8, 31)
    A["reels"][hand] = {
        "pivot": point("spindle_" + hand, x, y, 31),
        "radius": radius(x, y, R),
        "core": radius(x, y, CORE),
        "full": radius(x, y, FULL),
        "rect": key,
    }
    plate("rear_" + hand, key, "rear_" + hand)
    if hand == "L":
        s.group("reel")
        s.nab(x, y, 31, R)
        plate("reel", key, "reel")
        s.group("pack")
        s.tape_pack(x, y, 12, CORE - 2, FULL + 1)
        s.shadow_cast(d("Shade through spokes", x, y, 34, 95, 3, s.gun, 1, 128))
        plate("pack", key, "pack")
s.group("back")

# Upper unit · card cages and the recording amplifier.
rect("top_fascia", 960, 325, 1702, 592)
rect("lower_fascia", 960, 852, 1702, 390)
for hand, sign in zip("LR", [-1, 1]):
    cx = 960 + sign * 751
    for j in range(13):
        s.vent(cx, 232 + j * 10, 0, 114, 5.1)
    for side in (-1, 1):
        x = cx + side * 32
        s.socket(x, 482, 0)
        label(f"{hand}_port_{side}", "L" if side < 0 else "R", x, 520, 35, 17, 12)
    label(hand + "_ports", "MIC INPUT" if hand == "L" else "LINE OUT", cx, 438, 143, 20, 13)
    for pos in (-1, 1):
        b("Jack brackets", cx + pos * 62, 438, 0.28, 23, 0.85, 0.6, s.gun, 0.18)
    b("Insignia rule", cx, 128, 0.34, 138, 1.7, 0.78, s.gun, 0.19)
    b("Label emboss", cx, 129, 0.38, 138, 0.59, 0.69, s.silver, 0.15)

label("reel_model", "RT-77", 209, 100, 146, 45, 36, "ink", 1.8, 850)
label("reel_type", "STEREO TAPE DECK", 209, 147, 165, 21, 12, "ink", 1.15)
label("reel_series", "N A B", 1711, 101, 142, 42, 29, "ink", 1.7, 800)
label("reel_size", "26.5 cm  /  10½ IN", 1711, 147, 160, 22, 12, "ink", 1.25)

# Central etched nameplate and mounting rails.
for shift, metal in ((-11, s.gun), (0, s.black), (11, s.gold)):
    b("Inlaid crest", 960 + shift, 86, 3, 8, 27, 4, metal, 1, -27)
label("deck_brand", "SILVERFACE", 960, 127, 253, 38, 29, "brand", 2.4, 850)
label("deck_sub", "PRECISION AUDIO", 960, 156, 223, 21, 12, "ink", 3.1, 650)
for i in range(6):
    s.vent(960, 202 + 10 * i, 0, 137, 4.6)
# Tape travels from a changing tangent to the first guide on each side.
# The straight edge is a rendered Mylar ribbon whose ends are transformed
# together in the compositor.
for hand, sign in zip("LR", [-1, 1]):
    ax = 960 + sign * 227
    ay = 507
    gx = 960 + sign * 155
    gy = 405
    s.beam("Tension arm", (ax, ay), (gx, gy), 9, 23, 10, s.gun, 3)
    s.beam("Cut rail", (ax, ay), (gx, gy), 11, 15, 6, s.key, 2)
    s.beam("Inlay", (ax, ay), (gx, gy), 12, 4, 3, s.black, 0.55)
    s.spindle(gx, gy, 12, 15)
    s.spindle(ax, ay, 12, 22)
    # A small guide and pinch assembly either side of the head shield.
    ox = 960 + sign * 152
    s.beam("Running tape", (ax, ay + 22), (ox, 489), 17, 4, 3, s.ribbon, 0.95)
    s.beam("Across head", (ox, 489), (960, 491), 17, 4, 3, s.ribbon, 0.95)
    s.spindle(ox, 466, 22, 22, True)
    s.spindle(ox, 502, 22, 13)
    A["reels"][hand].update(guide=point("guide_" + hand, ax, ay), guideRadius=radius(ax, ay, 22))
s.group("ribbon")
b("Ferric oxide", 960, 430, 6, 370, 3.6, 3, s.ribbon, 0.78)
b("Tape edge", 960, 431, 6.32, 370, 0.63, 1, s.gun, 0.22)
plate("ribbon", rect("ribbon", 960, 430, 370, 6), "ribbon")
s.group("back")

# Hinged head cover with a stepped lid, black Bakelite inlay and lower lip.
b("Head plate", 960, 445, 6, 255, 160, 9, s.black, 4.35)
b("Head trim", 960, 444, 9, 248, 151, 6, s.silver, 2.9)
b("Cast housing", 960, 441, 24, 243, 144, 18, s.charcoal, 8)
b("Shadowed lip", 960, 504, 28, 236, 14, 8, s.black, 3.25)
b("Shield trim", 960, 397, 28, 231, 42, 6, s.gun, 2.48)
b("Top extrusion", 960, 396, 31, 226, 37, 5, s.key, 2.26)
b("Enamel panel", 960, 457, 28, 226, 75, 7, s.black, 3.4)
for j in range(3):
    b("Cooling flute", 960, 484 - j * 4.1, 29, 194, 1.97, 2, s.gun, 0.65)
for x in (859, 1061):
    s.screw(x, 395, 31, 5.3, 40 if x == 859 else -5, True)
label("head", "THREE  HEAD", 960, 396, 174, 24, 14, "ink", 2.1)
label("headdesc", "DIRECT DRIVE", 960, 447, 209, 29, 21, "white", 2.0, 800)
label("headsub", "DUAL CAPSTAN", 960, 466, 178, 14, 10, "alum", 2.5, 650)
for x in (861, 1059):
    s.screw(x, 342, 0, 5.95, x - 25, False, True)
# Four free-running number drums in a dedicated mechanical counter.
label("direction", "TAPE  COUNTER", 960, 279, 198, 20, 12, "ink", 1.74)
b("Counter well", 960, 320, 3, 156, 51, 7, s.steel, 3)
b("Black gasket", 960, 320, 5, 152, 48, 5, s.black, 2.3)
b("Escutcheon", 960, 320, 6, 144, 42, 4, s.dark, 1.8)
A["counter"] = []
for i in range(4):
    x = 909 + i * 34
    drum = d("Number drum", x, 320, -16, 34, 30, s.black if i < 3 else s.gun, 1.85, 128)
    drum.rotation_euler.y = math.pi / 2
    drum.location.x += 15
    A["counter"].append(rect("drum_" + str(i), x, 320, 29, 35, 13))
for y in (298, 342):
    b("Counter lip", 960, y, 14, 146, 7, 8, s.charcoal, 2.6)

# Transport interlock and independently illuminated keys.
b("Chrome surround", 960, 582, 3, 904, 81, 6, s.steel, 2.8)
b("Button well", 960, 582, 6, 901, 78, 6, s.black, 2.93)
b("Interlock", 960, 582, 6.3, 890, 71, 4, s.dark, 1.54)
for idx, name in enumerate(("prev", "rew", "play", "pause", "stop", "ff", "next")):
    x, y = 960 + (idx - 3) * 126, 582
    key = rect("key_" + name, x, y, 126, 70)
    switch = {"id": name, "rect": key, "hit": rect("hit_" + name, x, y, 122, 64)}
    for state in ("up", "down"):
        ident = name + "_" + state
        s.group(ident)
        cy, z = s.keycap(x, y, 120, 64, state == "down")
        plate(ident, key, ident)
        switch[state] = {
            "led": rect("led_" + ident, x - 39, cy - 7, 32, 32, z),
            "symbol": rect("symbol_" + ident, x, cy - 9, 48, 23, z),
            "text": rect("text_" + ident, x, cy + 11, 90, 17, z),
        }
    A["buttons"].append(switch)
s.group("back")
for sign in (-1, 1):
    b("Key bracket", 960 + sign * 461, 582, 3, 12, 71, 5, s.key, 2.1)
    s.screw(960 + sign * 461, 582, 3.1, 4.4, 38 * sign, True)
    x = 960 + sign * 634
    for side in (-1, 1):
        b("Rule", x + side * 127, 582, 0.2, 62, 1.3, 0.88, s.gun, 0.25)
        b("Highlight", x + side * 127, 583, 0.3, 62, 0.59, 0.6, s.silver, 0.15)
label("speed", "19   /   38  cm/s", 326, 582, 181, 24, 15, "ink", 1.4)
label("track", "4 TRACK   ·   2 CH", 1594, 582, 177, 24, 14, "ink", 1.4)
# Luminous filament, including the shaped lens and glint, for additive
# optical spread. A shared tintable emission pass keeps each hue consistent.
s.group("filament")
s.jewel_light(
    960,
    425,
    0,
    5,
    s.material(
        "Filament envelope",
        (0.9, 0.9, 0.9),
        0.04,
        0.19,
        0.3,
        "lacquer",
        emission=((0.94, 0.89, 0.84), 2.5),
    ),
)
d(
    "Die",
    960,
    424,
    3.4,
    2.42,
    2,
    s.material("Die", (0.96, 0.91, 0.85), 0.04, 0.25, 0.12, "lacquer", emission=((1, 1, 1), 7)),
    0.81,
)
plate("filament", rect("filament", 960, 425, 38, 38), "filament")
s.group("back")


# Lower unit · DIN size twin moving-coil instruments.
def vu_angle(db):
    return -45 + 90 * 10 ** ((db - 3) / 20)


def arc(x, y, r, a0, a1, z, thick, mat):
    count = max(2, round((a1 - a0) * 1.8))
    for i in range(count):
        p = polar(x, y, r, a0 + (a1 - a0) * i / count)
        q = polar(x, y, r, a0 + (a1 - a0) * (i + 1) / count)
        s.beam("Silk-screen arc", p, q, z, thick, 0.19, mat, 0.032)


def graduation(x, y, a, lo, hi, size, ink):
    s.beam(
        "Scale graduation", polar(x, y, lo, a), polar(x, y, hi, a), 17.17, size, 0.21, ink, 0.041
    )


def scale_art(x, y, hand):
    red = s.material("Vermilion lacquer", (0.48, 0.012, 0.005), 0, 0.56, 0.05, "fibre")
    black = s.pin
    # Common VU calibration, with +3 dB at full travel. The lower reading
    # is voltage as a percentage of the reference, linear with deflection.
    for start, end, r, thick, ink in [
        (-45, vu_angle(0), 166, 2.3, black),
        (vu_angle(0), 45, 168, 6.1, red),
        (-45, vu_angle(0), 150, 1.24, black),
    ]:
        arc(x, y, r, start, end, 17.155, thick, ink)
    for percent in range(0, 101, 2):
        a = -45 + percent * (vu_angle(0) + 45) / 100
        graduation(
            x,
            y,
            a,
            143 if percent % 10 == 0 else 146,
            150,
            1.27 if percent % 10 == 0 else 0.81,
            black,
        )
    db_marks = []
    for val in [-20, -15, -12, -10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3]:
        a = vu_angle(val)
        major = val in (-20, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3)
        graduation(
            x, y, a, 162, 181 if major else 174, 2.22 if major else 1.22, red if val >= 0 else black
        )
        if major:
            db_marks.append({"value": val, "angle": a, "point": project(*polar(x, y, 195, a))})
    for i in range(-5, 6, 2):
        v = i * 0.5
        graduation(x, y, vu_angle(v), 166, 176, 1, red if v > 0 else black)
    graduation(x, y, -45, 160, 180, 2.1, black)
    pcs = [
        {
            "value": n,
            "angle": -45 + n * (vu_angle(0) + 45) / 100,
            "point": project(*polar(x, y, 133, -45 + n * (vu_angle(0) + 45) / 100)),
        }
        for n in range(0, 101, 20)
    ]
    return db_marks, pcs


for x, hand in zip((348, 756), "LR"):
    cy, py = 841, 937
    s.group("back")
    s.meter_case(x, cy)
    key = rect("meter_" + hand, x, cy, 364, 232, 18)
    plate("scale_" + hand, key, "scale_" + hand)
    s.group("scale_" + hand)
    s.paper(x, cy)
    marks, pcts = scale_art(x, py, hand)
    for chan in ("spec", "normal", "rough"):
        name = chan + "_" + hand
        s.group(name)
        s.lens(x, cy, chan)
        plate(name, key, name, raw=chan != "spec")
    # Mask the movement against the lower rim of the meter well.
    s.group("bearing_" + hand)
    s.escutcheon(x, py)
    plate("bearing_" + hand, key, "bearing_" + hand)
    # Cast shadow on the stock, measured from ray/body intersection.
    # Orthographic projection gives a constant vector for a distant bulb.
    light = Vector((x - 98 if hand == "L" else x + 98, cy - 164, 382))
    body = Vector((x, py, 27))
    projected = body + (body - light) * ((27 - 17) / (light.z - 27))
    shade = delta(x, py, projected.x - x, projected.y - py)
    ptr = rect("pointer_" + hand, x, py - 89, 26, 214, 27)
    if hand == "L":
        for obj in ("needle", "shadow"):
            s.group(obj)
            s.pointer(x, py, 27, obj == "shadow")
            plate(obj, ptr, obj)
    s.group("back")
    s.jewel_light(x + 94, 1005, 1, 5.4, s.red)
    peak = rect("peak_" + hand, x + 94, 1005, 42, 42)
    label(hand + "_clip", "PEAK", x + 55, 1005, 57, 21, 13)
    label(
        hand + "_name",
        "LEFT" if hand == "L" else "RIGHT",
        x - 64,
        1005,
        112,
        24,
        16,
        "ink",
        2.7,
        750,
    )
    b("Separator", x, 1005, 1, 1, 17, 1.5, s.gun, 0.42)
    meter = {
        "rect": key,
        "pivot": point("pivot_" + hand, x, py, 27),
        "radius": radius(x, py, 188),
        "minAngle": -45,
        "maxAngle": 45,
        "reference": vu_angle(0),
        "shadow": shade,
        "marks": marks,
        "percent": pcts,
        "pointer": ptr,
        "clip": peak,
        "vu": rect("vu_" + hand, x, 844, 121, 44),
        "channel": rect("channel_" + hand, x, 881, 46, 26),
        "unit": rect("db_" + hand, x + 110, 874, 54, 26),
        "percentLabel": rect("percent_" + hand, x - 106, 874, 54, 26),
        "bulb": point("bulb_" + hand, light.x, light.y, light.z),
    }
    A["meters"][hand] = meter

for notch in (0, 1, 2):
    b("Crest", 163 + notch * 9, 687, 2, 6, 20, 3, (s.gun, s.black, s.gold)[notch], 0.91, -27)
label("receiver_brand", "SILVERFACE", 306, 686, 218, 32, 25, "brand", 2.1, 850)
label("receiver_desc", "STEREO RECEIVER", 530, 687, 229, 23, 15, "ink", 2.2, 650)
label("receiver_model", "SR-77", 897, 686, 113, 30, 22, "ink", 1.95, 800, "right")
b("Model rule", 742, 686, 0.24, 167, 1.06, 0.82, s.gun, 0.21)

# Smoked lens over separate phosphor and LED compartments.
s.nameglass(1383, 731, 0, 776, 115, s.perspex)
b("Display mask", 1450, 731, 9, 3.45, 94, 3, s.black, 1.28)
b("Display insert", 1452, 731, 9.2, 0.74, 88, 1, s.gun, 0.22)
rect("display", 1383, 731, 760, 99)
rect("vfd", 1226, 743, 408, 48)
rect("clock", 1606, 743, 262, 51)
label("vfd_legend", "PROGRAM   /   STEREO", 1226, 702, 408, 20, 12, "glass", 2.31, 700, "left")
label("timer_legend", "ELAPSED    /    TOTAL", 1606, 702, 260, 20, 12, "glass", 2.2)
b("Phosphor hairline", 1226, 715, 8.2, 408, 0.8, 0.9, s.gun, 0.29)
b("Amber hairline", 1606, 715, 8.2, 260, 0.8, 0.9, s.gun, 0.29)

# Three stable positions, and a pressed frame at each detent.
sx, sy = 1104, 921
b("Recess", sx, sy, 4, 194, 59, 7, s.gun, 3.3)
b("Rim", sx, sy, 5.2, 190, 56, 6, s.steel, 2.3)
b("Gate", sx, sy, 6, 187, 55, 6, s.black, 2.3)
rect("source", sx, sy, 194, 65)
A["source"] = []
for i, k in enumerate(("auto", "aud", "mpv")):
    x = sx + (i - 1) * 54
    A["source"].append(
        {
            "id": k,
            "hit": rect("source_" + k + "_hit", x, sy - 12, 54, 100),
            "pivot": point("switch_" + k, x, sy, 18),
        }
    )
    b("Stop index", x, 879, 1, 1.36, 9, 1.7, s.black, 0.53)
    label("switch_" + k, k.upper(), x, 861, 57, 22, 13, "ink", 0.55, 750)
    for pressed in (False, True):
        name = "source_" + k + ("_down" if pressed else "")
        s.group(name)
        s.switch(sx, sy, 7, i, pressed)
        plate(name, "source", name)
    s.group("back")
label("source", "SOURCE", sx, 984, 190, 27, 18, "ink", 2.55, 800)
for sign in (-1, 1):
    b("Source dash", sx + sign * 78, 984, 0.28, 34, 1, 0.9, s.gun, 0.27)
for name, tag, y in [("aud", "TAPE  /  AUDACIOUS", 875), ("mpv", "AUX  /  MPV", 953)]:
    s.nameglass(1347, y, 0, 217, 58, s.perspex)
    rect("lamp_" + name, 1347, y, 199, 40)
    rect("lamp_" + name + "_label", 1347, y, 191, 33)
    s.group("lamp_" + name)
    b("Diffuser", 1347, y, 8.1, 199, 40, 5, s.stock, 2.48)
    plate("lamp_" + name, "lamp_" + name, "lamp_" + name)
    s.group("back")
for y in (824, 1004):
    s.screw(1221, y, 0, 4.7, y, False, True)
    s.screw(1471, y, 0, 4.7, y + 30, False, True)
b("Division", 972, 850, 0.4, 1.26, 339, 1.1, s.gun, 0.4)
b("Division light", 973.6, 850, 0.4, 1, 337, 1.1, s.silver, 0.4)

# Volume pot with a fixed calibrated skirt and a moving knurled cap.
vx, vy = 1624, 914
s.shadow_cast(d("Control shadow", vx, vy, 19, 89, 16, s.black, 3.1, 192))
d("Pot well", vx, vy, 3, 94, 6, s.black, 2.6, 256)
ring("Control trim", vx, vy, 5, 93, 87, 4, s.steel, 0.9, 256)
ring("Under cut", vx, vy, 6.4, 91, 83, 4, s.rubber, 1.2, 256)
knob = {
    "pivot": point("knob", vx, vy, 32),
    "radius": radius(vx, vy, 88),
    "minAngle": -145,
    "maxAngle": 145,
    "rect": rect("volume", vx, vy, 180, 180),
    "marks": [],
}
A["knob"] = knob
for i in range(51):
    deg = -145 + i * 5.8
    major = i % 5 == 0
    s.beam(
        "Calibration tick",
        polar(vx, vy, 97, deg),
        polar(vx, vy, 106 if major else 101.5, deg),
        1,
        2.32 if major else 1.14,
        1.51,
        s.black,
        0.34,
    )
    if major:
        x, y = polar(vx, vy, 117, deg)
        label("vol_" + str(i), str(i // 5), x, y, 28, 19, 12, "ink", 0.5, 750)
        knob["marks"].append({"deg": deg, "point": project(x, y)})
for pressed in (False, True):
    name = "volume_" + ("down" if pressed else "up")
    s.group(name)
    s.volume(vx, vy, 19, pressed)
    plate(name, "volume", name)
s.group("back")
label("volume", "VOLUME", vx, 1024, 140, 27, 17, "ink", 2.4, 800)
# Studio reflections move across the cutouts as the rotor turns. Use
# actual lathed witness plates and narrow strip lights, isolated from key
# and fill. The real-time compositor has no procedural hardware geometry.
s.group("reflection")
s.reflection_rig()
for obj, x, y, r, key in (("reel", 555, 289, R, "reel_L"), ("knob", vx, vy, 73.2, "volume")):
    name = "sweep_" + obj
    s.group(name)
    mat = s.concentric("Strip reflection", (0.77, 0.758, 0.735), 2 * r, 0.287)
    if obj == "reel":
        ring("Spun finish", x, y, 31, r - 0.75, 77, 6, mat, 1, 512)
        d("Hub", x, y, 50, 37.8, 5, mat, 1, 192)
    else:
        d("Control", x, y, 34, r, 8, mat, 2, 256)
    plate(name, key, name, "reflection")

# Validate the projection and render each isolated collection. Borders use
# half-open pixel ranges with a tiny inward/outward float correction for
# Blender's conversion to integer pixels by truncation.
bpy.context.view_layer.update()
(out / "anchors.json").write_text(json.dumps(A, indent=2, ensure_ascii=False) + "\n")
if not args.projection_only:
    selected = args.only.split(",") if args.only else [n for n in plates if n != "back"] + ["back"]
    for name in selected:
        groups, raw = plates[name]
        for key, col in s.groups.items():
            col.hide_render = key not in groups
        reflection = name.startswith("sweep_")
        for light in scene.collection.objects:
            if light.type == "LIGHT":
                light.hide_render = reflection
        scene.world.node_tree.nodes["Background"].inputs[1].default_value = (
            0 if reflection else 0.072
        )
        x, y, w, h = dimensions(A["plates"][name])
        res = scene.render
        res.border_min_x = (x + 0.01) / W
        res.border_min_y = (H - y - h + 0.01) / H
        res.border_max_x = min(1, (x + w + 0.01) / W)
        res.border_max_y = min(1, (H - y + 0.01) / H)
        scene.view_settings.view_transform = "Raw" if raw else "AgX"
        scene.view_settings.look = "None" if raw else "AgX - Medium High Contrast"
        scene.view_settings.exposure = 0 if raw else 0.1
        scene.cycles.samples = 16 if raw else (args.samples or (8 if args.draft else 256))
        res.filepath = str(out / (name + ".png"))
        print(f"PLATE {name} {w} × {h} @ {res.resolution_percentage / 50}x", flush=True)
        if name != "back" or not args.tile_back:
            bpy.ops.render.render(write_still=True)
            continue
        if args.draft:
            raise ValueError("Tile mode requires the 3840 × 2160 production camera")
        # A 4-stage-pixel guard band exceeds the radius of the reconstruction
        # filter. Adjacent tiles index the very same camera-space samples.
        tiles = out / "tiles"
        tiles.mkdir(exist_ok=True)
        plan = []
        for row in range(3):
            for column in range(4):
                tx, ty = column * 480, row * 360
                x0, y0 = max(0, tx - 4), max(0, ty - 4)
                x1, y1 = min(W, tx + 484), min(H, ty + 364)
                file = tiles / f"back-{row}-{column}.png"
                plan.append(
                    {
                        "file": file.name,
                        "crop": [2 * (tx - x0), 2 * (ty - y0), 960, 720],
                        "position": [tx * 2, ty * 2],
                        "size": [(x1 - x0) * 2, (y1 - y0) * 2],
                    }
                )
                if file.exists():
                    continue
                res.border_min_x = (x0 + 0.01) / W
                res.border_min_y = (H - y1 + 0.01) / H
                res.border_max_x = min(1, (x1 + 0.01) / W)
                res.border_max_y = min(1, (H - y0 + 0.01) / H)
                res.filepath = str(file.with_suffix(".part.png"))
                bpy.ops.render.render(write_still=True)
                Path(res.filepath).replace(file)
        (tiles / "plan.json").write_text(json.dumps(plan, indent=2))
