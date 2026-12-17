#!/usr/bin/env python3
"""Compare every antialiased edge against the original 16-bit Cycles samples.

This is a second implementation, using FFmpeg for the PNG decoder and an
explicit double-precision 12 by 12 Lanczos kernel in place of Qt and Pillow.
It catches accidental straight alpha, double premultiplication and black
matte contamination. Run after a 2× production render and process_plates.py.
"""

import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1]
source = root / ".cache" / "cycles"
assets = root / "assets"


def filtered_axis(index, size):
    # Output center i lies halfway between source samples 2i and 2i+1.
    j = 2 * index[:, None] + np.arange(-5, 7)
    p = (j - 2 * index[:, None] - 0.5) / 2
    weights = np.sinc(p) * np.sinc(p / 3)
    weights[(j < 0) | (j >= size)] = 0
    weights /= weights.sum(axis=1, keepdims=True)
    return np.clip(j, 0, size - 1), weights


def reference(high, yy, xx, raw):
    iy, wy = filtered_axis(yy, high.shape[0])
    ix, wx = filtered_axis(xx, high.shape[1])
    tile = high[iy[:, :, None], ix[:, None, :]].astype(np.float64) / 65535.0
    color, alpha = tile[..., :3], tile[..., 3:]
    if not raw:
        color = np.where(color <= 0.04045, color / 12.92, ((color + 0.055) / 1.055) ** 2.4)
    weighted = alpha * wy[:, :, None, None] * wx[:, None, :, None]
    coverage = np.clip(weighted.sum(axis=(1, 2)), 0, 1)
    linear = (weighted * color).sum(axis=(1, 2)) / np.maximum(1e-7, coverage)
    linear = np.clip(linear, 0, 1)
    if not raw:
        linear = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.rint(255 * np.hstack((linear * coverage, coverage)))


def inspect(name):
    plate = np.asarray(Image.open(assets / f"{name}.png"))
    h, w, _ = plate.shape
    y, x = np.nonzero((plate[:, :, 3] > 0) & (plate[:, :, 3] < 255))
    if not len(x):
        return 0, 0, 0
    if name in ("shadow", "filament", "pack_mask"):
        # Optical spread and coverage masks are authored as white with
        # associated alpha. A black fringe would violate this identity.
        assert np.all(plate[:, :, :3] == plate[:, :, 3:]), name
        return 0, len(y), 0
    rgba = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            source / f"{name}.png",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgba64le",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    high = np.frombuffer(rgba, dtype="<u2").reshape(2 * h, 2 * w, 4)
    worst = 0
    for begin in range(0, len(x), 768):
        yy, xx = y[begin : begin + 768], x[begin : begin + 768]
        expected = reference(high, yy, xx, name.startswith(("normal_", "rough_")))
        delta = int(np.abs(expected - plate[yy, xx]).max())
        if delta > 1:
            raise ValueError(f"{name} has {delta} levels of error on a translucent edge")
        worst = max(worst, delta)
    return len(y), 0, worst


def verify():
    layout = json.loads((assets / "anchors.json").read_text())
    assert layout["renderSize"] == [3840, 2160]
    rows = [inspect(name) for name in layout["plates"]]
    report = {
        "reference": "RGBA64 Cycles, independent 12 × 12 Lanczos and sRGB transfer",
        "reconstructed_partial_pixels": sum(v for v, _, _ in rows),
        "white_mask_partial_pixels": sum(v for _, v, _ in rows),
        "maximum_rgba_error_8bit": max(v for _, _, v in rows),
    }
    edge_count = json.loads((root / "qa/assets.json").read_text())["partial_alpha_pixels"]
    assert (
        edge_count == report["reconstructed_partial_pixels"] + report["white_mask_partial_pixels"]
    )
    (root / "qa/edges.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(report)


if __name__ == "__main__":
    verify()
