#!/usr/bin/env python3
"""Convert isolated Cycles RGBA64 plates to Qt-native associated RGBA8.

The PNG container normally assumes straight alpha. These particular files are
texture data: QImage::reinterpretAsFormat in the provider is the matching
decoder. Never send them through a second premultiply or a stock PNG viewer
to assess the edges. See verify_assets.py for correct compositing.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, PngImagePlugin
from PyQt6.QtGui import QImage

ROOT = Path(__file__).resolve().parents[1]


def rgba64(path, w, h):
    q = QImage(str(path))
    if q.isNull() or q.width() != w or q.height() != h or q.depth() != 64:
        raise ValueError(
            f"{path}: expected {w}×{h} RGBA64; got {q.width()}×{q.height()} {q.format()}"
        )
    q = q.convertToFormat(QImage.Format.Format_RGBA64)
    return (
        np.frombuffer(q.constBits().asstring(q.sizeInBytes()), dtype=np.uint16)
        .reshape(h, w, 4)
        .astype(np.float32)
        / 65535.0
    )


def resample(x, size):
    return np.asarray(Image.fromarray(x).resize(size, Image.Resampling.LANCZOS))


def srgb(linear):
    return np.where(
        linear <= 0.0031308,
        12.92 * linear,
        1.055 * np.power(np.maximum(0, linear), 1 / 2.4) - 0.055,
    )


def linear(s):
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def u8(values):
    return np.rint(np.clip(values, 0, 1) * 255).astype("uint8")


def downsample(data, w, h, raw=False):
    # Lanczos in linear light on coverage-weighted planes. Unassociate
    # *only* for the transfer function, then associate in display space
    # as required by Qt Quick's 8-bit SDR render target.
    alpha = data[:, :, 3]
    a = np.clip(resample(alpha, (w, h)), 0, 1)
    result = np.empty((h, w, 4), dtype=np.uint8)
    result[:, :, 3] = u8(a)
    for i in range(3):
        channel = data[:, :, i]
        if not raw:
            channel = linear(channel)
        premul = resample(channel * alpha, (w, h))
        v = np.clip(premul / np.maximum(a, 1e-7), 0, 1)
        result[:, :, i] = u8(a * (v if raw else srgb(v)))
    return result


def save(file, rgba):
    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("Silverface-Alpha", "premultiplied")
    Image.fromarray(rgba).save(file, pnginfo=pnginfo, compress_level=9)


def white_mask(a):
    return np.repeat(a[:, :, None], 4, axis=2)


def filament_lut():
    # Planck radiator sampled in linear display primaries. Increasing the
    # filament current raises temperature and intensity. Use a shoulder to
    # preserve colour separation at full drive.
    t = np.linspace(0, 1, 256)
    k = 1710 + 1290 * t**0.47
    wave = np.array([622, 545, 463]) * 1e-9
    spectrum = 1 / (wave**5 * np.expm1(0.01438776877 / (wave * k[:, None])))
    chroma = spectrum / spectrum[:, 0:1]
    radiance = chroma * t[:, None] ** 1.23 * np.array([2.93, 2.06, 1.16])
    display = srgb(1 - np.exp(-radiance))
    return np.column_stack((u8(display), np.full(256, 255, dtype="uint8")))[None, :, :]


def process(args):
    src = ROOT / ".cache" / ("draft" if args.draft else "cycles")
    dest = ROOT / ".cache" / "preview-assets" if args.draft else ROOT / "assets"
    dest.mkdir(parents=True, exist_ok=True)
    anchors = json.loads((src / "anchors.json").read_text())
    W, H = anchors["size"]
    factor = 1 if args.draft else 2
    for name, key in anchors["plates"].items():
        if args.only and name not in args.only.split(","):
            continue
        r = anchors["rects"][key]
        w, h = round(r["w"] * W), round(r["h"] * H)
        data = rgba64(src / (name + ".png"), w * factor, h * factor)
        raw = name.startswith(("normal_", "rough_"))
        pixels = downsample(data, w, h, raw)
        if name == "reel" and not args.draft:
            # Application icon is an ordinary straight-alpha PNG for KDE.
            icon = downsample(data, 256, 256)
            icon[:, :, :3] = u8(icon[:, :, :3].astype(float) / np.maximum(1, icon[:, :, 3:]))
            Image.fromarray(icon).save(ROOT / "tools" / "silverface.png")
        del data
        if name == "shadow":
            a = Image.fromarray(pixels[:, :, 3]).filter(ImageFilter.GaussianBlur(1.36))
            pixels = white_mask(np.asarray(a))
        if name == "pack":
            save(dest / "pack_mask.png", white_mask(pixels[:, :, 3]))
        if name == "filament":
            # Use the actual lens radiance, not a synthetic dot. Optical
            # scattering is a blend of narrow and wide point-spread passes.
            a = Image.fromarray(pixels[:, :, 0])
            soft = np.asarray(a.filter(ImageFilter.GaussianBlur(2.05)))
            wide = np.asarray(a.filter(ImageFilter.GaussianBlur(4.35)))
            values = 0.62 * np.asarray(a) + 0.33 * soft + 0.59 * wide
            pixels = white_mask(np.rint(values.clip(0, 255)).astype("uint8"))
        save(dest / (name + ".png"), pixels)
        print(name, w, h, flush=True)
    save(dest / "lut_tungsten.png", filament_lut())
    anchors["plates"]["pack_mask"] = anchors["plates"]["pack"]
    anchors["alpha"] = "premultiplied"
    anchors["renderSize"] = [W * factor, H * factor]
    (dest / "anchors.json").write_text(json.dumps(anchors, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="subset of changed plates")
    parser.add_argument(
        "--draft", action="store_true", help="write only to the ignored preview directory"
    )
    process(parser.parse_args())
