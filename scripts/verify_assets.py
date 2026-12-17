#!/usr/bin/env python3
"""Quantitative registration checks and opaque inspection prints."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080


def rect(a, key):
    t = a["rects"][key]
    v = [t[k] * d for k, d in zip("xywh", (W, H, W, H))]
    assert max(abs(i - round(i)) for i in v) < 0.001, key
    x, y, w, h = map(round, v)
    assert w > 0 and h > 0 and 0 <= x < x + w <= W and 0 <= y < y + h <= H, key
    return x, y, w, h


def point(p):
    return p["x"] * W, p["y"] * H


def over(pix, background):
    # Do not let a general PNG reader apply alpha a second time.
    p = pix.astype(np.uint16)
    out = p[:, :, :3] + ((255 - p[:, :, 3:]) * np.asarray(background, dtype=np.uint16) + 127) // 255
    assert out.max() <= 255
    return out.astype("uint8")


def load(plates, k, w, h):
    i = Image.open(plates / (k + ".png"))
    assert i.mode == "RGBA" and i.size == (w, h), (k, i.mode, i.size, w, h)
    assert i.info.get("Silverface-Alpha") == "premultiplied", k
    ar = np.asarray(i)
    assert np.all(ar[:, :, :3] <= ar[:, :, 3:]), k
    assert ar[:, :, 3].max() >= 96, k
    return ar


def alpha_registration(pixels, top_left, pivot, radius, key):
    y, x = np.nonzero(pixels[:, :, 3] >= 128)
    bounds = (x.min(), y.min(), x.max() + 1, y.max() + 1)
    cx, cy = point(pivot)
    expected = (
        cx - top_left[0] - radius,
        cy - top_left[1] - radius,
        cx - top_left[0] + radius,
        cy - top_left[1] + radius,
    )
    err = max(abs(p - q) for p, q in zip(bounds, expected))
    assert err <= 1.01, (key, bounds, expected)
    return float(round(err, 3))


def validate(a, base, draft):
    assert a["schema"] == 1 and a["size"] == [W, H]
    assert a["renderSize"] == ([W, H] if draft else [W * 2, H * 2])
    assert a["alpha"] == "premultiplied"
    for k in a["rects"]:
        rect(a, k)
    for k, p in a["points"].items():
        assert all(0 <= c <= 1 for c in p.values()), k
    keys = [b["id"] for b in a["buttons"]]
    assert keys == ["prev", "rew", "play", "pause", "stop", "ff", "next"]
    assert [m["id"] for m in a["source"]] == ["auto", "aud", "mpv"]
    assert len(a["counter"]) == 4
    images = {}
    edges = 0
    for k, v in a["plates"].items():
        _, _, w, h = rect(a, v)
        p = load(base, k, w, h)
        images[k] = p
        partial = (p[:, :, 3] > 0) & (p[:, :, 3] < 255)
        edge = p[partial]
        if edge.size:
            # Exact reconstruction from opposite mattes must recover alpha
            # and the associated foreground to within byte quantization.
            edges += len(edge)
            x = edge[:, None, :]
            c = over(x, (0, 255, 255)).astype(int)
            m = over(x, (255, 0, 255)).astype(int)
            assert np.all((m - c)[:, :, 0] == 255 - x[:, :, 3]), k
            assert np.all(c[:, :, 0] == x[:, :, 0]) and np.all(m[:, :, 1] == x[:, :, 1]), k
    assert edges > 5000 and images["back"][:, :, 3].min() == 255
    lut = load(base, "lut_tungsten", 256, 1)
    assert np.all(np.diff(lut[0, :, :3].astype(int), axis=0) >= 0)
    assert np.array_equal(images["pack_mask"][:, :, 0], images["pack"][:, :, 3])
    errors = {}
    for hand, reel in a["reels"].items():
        top = rect(a, reel["rect"])
        errors["reel_" + hand] = alpha_registration(
            images["reel"], top, reel["pivot"], reel["radius"] * W, hand
        )
        assert 0 < reel["core"] < reel["full"] < reel["radius"]
        core, full = reel["core"] * W, reel["full"] * W
        assert np.all(
            images["pack_mask"][
                top[3] // 2, top[2] // 2 + math.ceil(core) : top[2] // 2 + math.floor(full), 3
            ]
            > 225
        )
        assert np.all(images["pack_mask"][top[3] // 2, top[2] // 2, 3:] == 0)
        m = a["meters"][hand]
        assert (m["minAngle"], m["maxAngle"]) == (-45, 45)
        x, y, w, h = rect(a, m["rect"])
        px, py = point(m["pivot"])
        for angle in range(-45, 46):
            ax = px + m["radius"] * W * math.sin(math.radians(angle))
            ay = py - m["radius"] * W * math.cos(math.radians(angle))
            assert x < ax < x + w and y < ay < y + h
        tx, ty, _, _ = rect(a, m["pointer"])
        needle = images["needle"][:, :, 3]
        hy, hx = np.nonzero(needle > 125)
        assert abs(np.median(hx) + 0.5 + tx - px) < 0.51
        assert abs(hy.min() + ty - (py - m["radius"] * W)) < 2
        assert needle[round(py - ty), round(px - tx)] > 240
        assert len(m["marks"]) == 11 and len(m["percent"]) == 6
        for mark in m["marks"]:
            u, v = point(mark["point"])
            assert abs(math.degrees(math.atan2(u - px, py - v)) - mark["angle"]) < 0.002
            assert x + 10 < u < x + w - 10 and y + 14 < v < y + h - 10
        assert images["normal_" + hand][h // 2, w // 2, 2] > 245
        assert images["rough_" + hand][h // 2, w // 2, 0] in range(1, 245)
    knob = a["knob"]
    errors["volume"] = alpha_registration(
        images["volume_up"], rect(a, knob["rect"]), knob["pivot"], knob["radius"] * W, "volume"
    )
    end = 0
    for btn in a["buttons"]:
        x, y, w, h = rect(a, btn["hit"])
        bx, by, bw, bh = rect(a, btn["rect"])
        assert end <= x and bx <= x and x + w <= bx + bw and by <= y and y + h <= by + bh
        end = x + w
        assert not np.array_equal(images[btn["id"] + "_up"], images[btn["id"] + "_down"])
        for state in ("up", "down"):
            for key in btn[state].values():
                left, t, u, v = rect(a, key)
                assert bx <= left and left + u <= bx + bw and by <= t and t + v <= by + bh
    assert all(k in images for k in ("source_auto", "source_aud", "source_mpv", "volume_down"))
    return images, {
        "plates": len(images),
        "partial_alpha_pixels": edges,
        "silhouette_error_px": errors,
        "projection_rectangles": len(a["rects"]),
    }


def contact(images, bg, path):
    width, height = 318, 200
    font = ImageFont.truetype("DejaVuSansMono.ttf", 13)
    im = Image.new("RGB", (width * 5, height * math.ceil(len(images) / 5)), (23, 25, 29))
    d = ImageDraw.Draw(im)
    for i, (name, rgba) in enumerate(images.items()):
        x = i % 5 * width
        y = i // 5 * height
        d.rectangle((x + 2, y + 2, x + width - 3, y + height - 25), fill=bg)
        item = Image.fromarray(over(rgba, bg))
        item.thumbnail((width - 14, height - 34), Image.Resampling.LANCZOS)
        im.paste(item, (x + (width - item.width) // 2, y + (height - 22 - item.height) // 2))
        d.text(
            (x + 11, y + height - 20),
            f"{name}   {rgba.shape[1]} × {rgba.shape[0]}",
            fill="#f7f4ed",
            font=font,
        )
    im.save(path)


def wireframe(a, images, path):
    bg = images["back"][:, :, :3].copy()

    def paste(name, k=None):
        x, y, w, h = rect(a, k or a["plates"][name])
        bg[y : y + h, x : x + w] = over(images[name], bg[y : y + h, x : x + w])

    for side in "LR":
        k = a["reels"][side]["rect"]
        paste("rear_" + side)
        paste("pack", k)
        paste("reel", k)
        paste("scale_" + side)
        paste("needle", a["meters"][side]["pointer"])
        paste("bearing_" + side)
    for b in a["buttons"]:
        paste(b["id"] + "_up")
    paste("volume_up")
    paste("source_auto")
    img = Image.fromarray((bg * 0.66).astype("uint8"))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("DejaVuSansMono.ttf", 13)

    def box(k, col):
        x, y, w, h = rect(a, k)
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=col)

    def center(m):
        x, y = point(m["pivot"])
        d.line((x - 14, y, x + 14, y), fill="#ff586e", width=2)
        d.line((x, y - 14, x, y + 14), fill="#ff586e", width=2)
        d.text(
            (x + 12, y + 12),
            f"{x:.1f}  {y:.1f}",
            font=font,
            fill="white",
            stroke_width=2,
            stroke_fill="black",
        )
        return x, y

    def circle(x, y, r):
        d.ellipse((x - r, y - r, x + r, y + r), outline="#29ffff", width=1)

    for m in [*a["reels"].values(), a["knob"]]:
        box(m["rect"], "#ffe45d")
        x, y = center(m)
        for name in ("radius", "core", "full"):
            if name in m:
                circle(x, y, m[name] * W)
    for m in a["meters"].values():
        box(m["rect"], "#ffe45d")
        box(m["clip"], "#84ff96")
        x, y = center(m)
        for theta in (-45, 0, m["reference"], 45):
            angle = math.radians(theta)
            d.line(
                (
                    x,
                    y,
                    x + math.sin(angle) * m["radius"] * W,
                    y - math.cos(angle) * m["radius"] * W,
                ),
                fill="#39fff6",
                width=1,
            )
        for v in m["marks"]:
            circle(*point(v["point"]), 3)
    for b in a["buttons"]:
        box(b["rect"], "#ffe45d")
        box(b["hit"], "#88ff8a")
        box(b["up"]["led"], "#5bffff")
    for k in ("vfd", "clock", "display", "source", "lamp_aud", "lamp_mpv", *a["counter"]):
        box(k, "#90ff8a")
    for v in a["source"]:
        box(v["hit"], "#30fff2")
    img.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", action="store_true")
    draft = parser.parse_args().draft
    dest = ROOT / ".cache" / "draft-check" if draft else ROOT / "qa"
    dest.mkdir(exist_ok=True, parents=True)
    base = ROOT / ".cache" / "preview-assets" if draft else ROOT / "assets"
    a = json.loads((base / "anchors.json").read_text())
    data, report = validate(a, base, draft)
    for rgb, name in [((85, 85, 85), "gray"), ((0, 255, 255), "cyan"), ((255, 0, 255), "magenta")]:
        contact(data, rgb, dest / f"contact_{name}.png")
    wireframe(a, data, dest / "anchors_overlay.png")
    (dest / "assets.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)
