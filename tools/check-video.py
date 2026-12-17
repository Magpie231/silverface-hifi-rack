#!/usr/bin/env python3
"""Measure both visible NAB flanges in every decoded frame, independent of Qt."""

import argparse
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("movie", nargs="?", default="qa/preview_60fps.mp4")
parser.add_argument("--report", default="qa/video.json")
args = parser.parse_args()
manifest = json.loads(Path("assets/anchors.json").read_text())
width, height = manifest["size"]
frames = 660
fps = 60


def require(test, message):
    if not test:
        raise SystemExit(message)


def probe():
    data = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_streams",
                "-show_entries",
                "packet=pts",
                "-of",
                "json",
                args.movie,
            ]
        )
    )
    (stream,) = data["streams"]
    require(
        (stream["width"], stream["height"]) == (width, height) == (1920, 1080),
        "Incorrect capture dimensions",
    )
    require(
        stream["codec_name"] == "h264" and stream["pix_fmt"] == "yuv420p", "Expected SDR AVC, 4:2:0"
    )
    require(
        (stream["color_space"], stream["color_range"]) == ("bt709", "tv"), "Missing SDR color tags"
    )
    require(
        Fraction(stream["avg_frame_rate"]) == Fraction(stream["r_frame_rate"]) == fps,
        "Expected constant 60 Hz",
    )
    pts = sorted(packet["pts"] for packet in data["packets"])
    base = Fraction(stream["time_base"])
    require(
        len(pts) == frames and all(p * base == Fraction(i, fps) for i, p in enumerate(pts)),
        "Unexpected frame count or PTS gap",
    )
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "frames": frames,
        "duration_seconds": frames / fps,
        "codec": "H.264",
        "format": "yuv420p",
    }


def color_error():
    # An invalid full/limited-range tag raises the black surround by ~16.
    # Only compare the static side cheeks and surround, outside both fascias.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            args.movie,
            "-vframes",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    decoded = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
    rgb = np.asarray(Image.open("assets/back.png").convert("RGB"), dtype=float)
    rects = manifest["rects"]
    border = round(min(rects[name]["x"] * width for name in ("top_fascia", "lower_fascia")))
    mask = np.ones((height, width), dtype=bool)
    mask[:, border:-border] = False
    error = np.mean(np.abs(decoded[mask] - rgb[mask]))
    require(error < 3.0, f"SDR frame mismatch, mean absolute RGB error of {error:.2f}/255")
    print(f"Static frame mean absolute RGB error {error:.2f}/255")
    return round(float(error), 4)


def rotation(reel):
    box = manifest["rects"][reel["rect"]]
    x, y = round(box["x"] * width), round(box["y"] * height)
    w, h = round(box["w"] * width), round(box["h"] * height)
    # Sample an annulus through the spokes. A subpixel parabola fitted to
    # the angular correlation peak resolves small braking reversals.
    n = 1440
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    r = np.arange(reel["core"] * width * 1.19, reel["radius"] * width * 0.85, 3)[:, None]
    xx = np.rint(reel["pivot"]["x"] * width - x - 0.5 + r * np.sin(t)).astype(int)
    yy = np.rint(reel["pivot"]["y"] * height - y - 0.5 - r * np.cos(t)).astype(int)
    profiles = []
    # exact=1 matters for odd crop origins in 4:2:0 video.
    with subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            args.movie,
            "-vf",
            f"crop={w}:{h}:{x}:{y}:exact=1,format=gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
    ) as decoder:
        while image := decoder.stdout.read(w * h):
            pixels = np.frombuffer(image, dtype=np.uint8).reshape(h, w)
            profiles.append(pixels[yy, xx].mean(axis=0))
        require(not decoder.wait() and len(profiles) == frames, "Incomplete decode")
    a = np.asarray(profiles)
    sig = np.fft.rfft(a - a.mean(axis=1, keepdims=True), axis=1)
    corr = np.fft.irfft(np.conj(sig[:-1]) * sig[1:], axis=1)
    k = corr.argmax(axis=1)
    ix = np.arange(len(k))
    u, v, w = corr[ix, k - 1], corr[ix, k], corr[ix, (k + 1) % n]
    require(np.all(2 * v > u + w), "No clear angular correlation peak")
    offset = (k + 0.5 * (u - w) / (u - 2 * v + w) + n // 2) % n - n // 2
    return -offset * 360 / n


def check(side):
    step = rotation(manifest["reels"][side])
    smooth = np.median(
        np.lib.stride_tricks.sliding_window_view(np.pad(step, 2, mode="edge"), 5), axis=-1
    )
    residual = abs(step - smooth)
    bad = np.flatnonzero(residual > np.maximum(0.3, abs(smooth) * 0.28))
    normal = np.median(step[50:170])
    wind = np.median(step[310:350])
    brakes = [step[186:250].min(), step[555:615].min()]
    require(1 < normal < 3 and wind > 5 * normal, f"{side}: wrong playback/wind speed")
    require(
        max(brakes) < -0.04 and np.median(step[-15:]) > 1, f"{side}: no braking reversal or restart"
    )
    require(
        np.min(step[205:265]) < 0.05 and np.median(step[405:525]) < 3,
        f"{side}: expected pause or return to normal playback",
    )
    print(
        f"{side}   normal {normal:.3f}°/frame   wind {wind:.3f}°/frame   "
        f"brake {min(brakes):.3f}°/frame   discontinuities {bad.tolist()}"
    )
    for i in bad[:5]:
        print(f"  step {i}: {step[i]:.3f}°, surrounding median {smooth[i]:.3f}°")
    return {
        "play_deg_per_frame": round(float(normal), 4),
        "wind_deg_per_frame": round(float(wind), 4),
        "brake_minima": [round(float(v), 4) for v in brakes],
        "largest_local_residual_deg": round(float(residual.max()), 4),
        "discontinuities": bad.tolist(),
    }


report = probe()
report["frame_rgb_mae"] = color_error()
report["reels"] = {side: check(side) for side in ("L", "R")}
require(
    all(not row["discontinuities"] for row in report["reels"].values()),
    "Visible reel cadence failure",
)
require(
    report["reels"]["L"]["play_deg_per_frame"] < report["reels"]["R"]["play_deg_per_frame"],
    "Wound radius must affect angular velocity",
)
Path(args.report).write_text(json.dumps(report, indent=2) + "\n")
print("Verified 660 frames and 659 consecutive steps on each reel")
