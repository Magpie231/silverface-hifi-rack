#!/usr/bin/env python3
"""Measure the final presented pixels independently of the QML transform."""

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1]
a = json.loads((root / "assets/anchors.json").read_text())
cues = json.loads((root / "assets/cues.json").read_text())["CUES"]
w, h = a["size"]


def rect(key):
    t = a["rects"][key]
    x, y, b, c = [round(t[k] * d) for k, d in zip("xywh", (w, h, w, h))]
    return np.s_[y : y + c, x : x + b]


def line_test(y, m, level):
    # At each point along the shaft compare the darkness to nearby paper.
    # A median rejects ink, glass reflections and scale strokes crossing it.
    theta = math.radians(m["minAngle"] + level * (m["maxAngle"] - m["minAngle"]))
    direction = np.array([math.sin(theta), -math.cos(theta)])
    normal = np.array([math.cos(theta), math.sin(theta)])
    pivot = np.array([m["pivot"]["x"] * w, m["pivot"]["y"] * h])
    offsets = np.arange(-7, 7.01, 0.25)
    points = (
        pivot
        + np.arange(33, 157)[:, None, None] * direction
        + offsets[None, :, None] * normal
        - 0.5
    )
    ix, iy = np.moveaxis(np.rint(points).astype(int), -1, 0)
    darkness = np.median(y[iy, ix], axis=0)
    baseline = np.median(darkness[np.abs(offsets) > 5])
    contrast = baseline - darkness.min()
    assert contrast > 64, (level, "low needle contrast", contrast)
    black = offsets[darkness < (baseline - 0.59 * contrast)]
    assert black.size and np.ptp(black) <= 4
    error = abs(float((black[0] + black[-1]) / 2))
    assert error < 1.1, (level, "needle offset", error)
    return error


def inspect(name, cue):
    file = root / "qa" / (name + ".png")
    im = Image.open(file)
    assert im.format == "PNG" and im.size == (1920, 1080)
    rgb = np.asarray(im.convert("RGB")).astype(np.float32)
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    assert luma.std() > 38
    assert luma[rect("vfd")].max() > 115
    timer = rgb[rect("clock")]
    assert np.count_nonzero((timer[:, :, 0] > 210) & (timer[:, :, 2] < 146)) > 340
    result = {"sha256": hashlib.sha256(file.read_bytes()).hexdigest(), "width": w, "height": h}
    for i, hand in enumerate("LR"):
        m = a["meters"][hand]
        pointer = line_test(luma, m, cue["levels"][i])
        lamp = rgb[rect(m["clip"])]
        red = int(np.count_nonzero((lamp[:, :, 0] > 210) & (lamp[:, :, 1] < 99)))
        assert (red >= 23) == cue["clips"][i], (name, hand, "peak lamp", red)
        glass = rgb[rect(m["rect"])]
        clipped = float(np.mean(glass.max(axis=-1) >= 254))
        assert clipped < 0.001, (name, hand, "overexposed meter", clipped)
        result[hand] = {
            "needle_error_px": pointer,
            "red_peak_pixels": red,
            "saturated_meter_fraction": round(clipped, 6),
        }
    for k, label in [("aud", "audacious"), ("mpv", "mpv")]:
        intensity = float(np.median(luma[rect("lamp_" + k)]))
        assert (intensity > 115) == (cue["player"] == label), (name, k, intensity)
    return result


one = sys.argv[1] if len(sys.argv) > 1 else "all"
results = {n: inspect(n, cue) for n, cue in cues.items() if one == "all" or n == one}
assert results and len({x["sha256"] for x in results.values()}) == len(results)
if one == "all":
    (root / "qa/stills.json").write_text(json.dumps(results, indent=2) + "\n")
print("Frame checks passed for", ", ".join(results))
