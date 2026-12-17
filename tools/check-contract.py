#!/usr/bin/env python3
"""Check the runtime manifest and cue contract using only the standard library."""

import json
import math
import struct
from pathlib import Path

root = Path(__file__).resolve().parents[1]
assets = root / "assets"
layout = json.loads((assets / "anchors.json").read_text())
cues = json.loads((assets / "cues.json").read_text())["CUES"]
width, height = layout["size"]
assert (width, height) == (1920, 1080)
assert layout["renderSize"] == [2 * width, 2 * height]
assert layout["schema"] == 1 and layout["alpha"] == "premultiplied"
rects = layout["rects"]


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def xy(point):
    assert point.keys() == {"x", "y"}
    assert all(number(x) and 0 <= x <= 1 for x in point.values())
    return point["x"], point["y"]


def box(name):
    r = rects[name]
    assert r.keys() == set("xywh")
    assert all(number(v) for v in r.values())
    assert 0 <= r["x"] < r["x"] + r["w"] <= 1.0000001
    assert 0 <= r["y"] < r["y"] + r["h"] <= 1.0000001
    coords = [r[k] * n for k, n in zip("xywh", (width, height, width, height))]
    assert all(abs(v - round(v)) < 0.001 for v in coords)
    return tuple(map(round, coords))


for name in rects:
    box(name)
for p in layout["points"].values():
    xy(p)
for name in ("stage", "top_fascia", "lower_fascia", "vfd", "clock", "display", "source", "volume"):
    box(name)

sizes = {k: box(v)[2:] for k, v in layout["plates"].items()}
sizes["lut_tungsten"] = (256, 1)
assert {p.stem for p in assets.glob("*.png")} == set(sizes)
for name, expected in sizes.items():
    data = (assets / (name + ".png")).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">IIBB", data[16:26]) == (*expected, 8, 6), name
    assert b"Silverface-Alpha\0premultiplied" in data, name

for name in ("reels", "meters"):
    assert set(layout[name]) == {"L", "R"}
    for device in layout[name].values():
        x, y = xy(device["pivot"])
        b = rects[device["rect"]]
        assert b["x"] < x < b["x"] + b["w"] and b["y"] < y < b["y"] + b["h"]
        if name == "reels":
            assert 0 < device["core"] < device["full"] < device["radius"]
            xy(device["guide"])
        else:
            assert device["minAngle"] == -45 and device["maxAngle"] == 45
            assert math.isclose(device["reference"], -45 + 90 * 10 ** (-3 / 20), abs_tol=0.0001)
            for key in ("pointer", "channel", "percentLabel", "unit", "clip", "vu"):
                box(device[key])
xy(layout["knob"]["pivot"])
box(layout["knob"]["rect"])
assert [b["id"] for b in layout["buttons"]] == [
    "prev",
    "rew",
    "play",
    "pause",
    "stop",
    "ff",
    "next",
]
for b in layout["buttons"]:
    for state in ("up", "down"):
        assert layout["plates"][b["id"] + "_" + state] == b["rect"]
        for key in ("text", "symbol", "led"):
            box(b[state][key])
    box(b["hit"])
assert [s["id"] for s in layout["source"]] == ["auto", "aud", "mpv"]
for s in layout["source"]:
    xy(s["pivot"])
    box(s["hit"])
    assert all("source_" + s["id"] + suffix in sizes for suffix in ("", "_down"))
for label in layout["labels"]:
    box(label["rect"])
    assert label["text"] and 0 < label["px"] < 1

assert set(cues) == {
    "idle",
    "playing_audacious",
    "playing_mpv",
    "paused",
    "seeking_ff",
    "peak_clip",
}
for name, c in cues.items():
    assert c["player"] in {"none", "audacious", "mpv"}
    assert c["source"] in {"auto", "aud", "mpv"}
    assert c["transport"] in {"stop", "play", "pause", "ff", "rew"}
    assert all(isinstance(c[k], str) for k in ("artist", "title"))
    assert all(number(c[k]) for k in ("position", "duration", "marquee", "volume"))
    assert 0 <= c["position"] <= c["duration"] and c["marquee"] >= 0 and 0 <= c["volume"] <= 1
    assert all(type(c[k]) is list and len(c[k]) == 2 for k in ("levels", "clips", "angles"))
    assert all(number(v) and 0 <= v <= 1 for v in c["levels"])
    assert all(type(v) is bool for v in c["clips"])
    assert all(number(v) for v in c["angles"])
    assert any(c["clips"]) == (name == "peak_clip")
print(f"{len(sizes)} textures, {len(rects)} projected rectangles and {len(cues)} cues verified")
