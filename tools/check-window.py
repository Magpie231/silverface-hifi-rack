#!/usr/bin/env python3
"""Run under tools/with-stage.sh only. No real Wayland outputs or user bus."""

import json
import os
import shutil
import signal
import subprocess as sp
import time
from pathlib import Path

import numpy as np
from PIL import Image

runtime = Path(os.environ["XDG_RUNTIME_DIR"])
if (
    str(runtime) != os.environ.get("SILVERFACE_PRIVATE_STAGE")
    or Path(os.environ["SWAYSOCK"]).parent != runtime
    or (runtime / os.environ["WAYLAND_DISPLAY"]).parent != runtime
    or "WAYLAND_SOCKET" in os.environ
    or os.environ["WLR_BACKENDS"] != "headless"
):
    raise SystemExit("Start with tools/with-stage.sh python3 tools/check-window.py")
os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/no-media-bus"
app = "build/silverface-hifi-rack"
cue = "playing_audacious"
checks = {}


def sway(*cmd):
    return json.loads(sp.check_output(["swaymsg", "-r", *cmd]))


def screen():
    file = runtime / "window.mkv"
    recorder = sp.Popen(
        [
            "wf-recorder",
            "-y",
            "-D",
            "-o",
            "HEADLESS-1",
            "-c",
            "libx264rgb",
            "-p",
            "crf=0",
            "-p",
            "preset=ultrafast",
            "-x",
            "bgr0",
            "-f",
            file,
        ],
        stdout=log,
        stderr=log,
    )
    time.sleep(0.65)
    recorder.send_signal(signal.SIGINT)
    assert recorder.wait(timeout=5) == 0
    raw = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            file,
            "-vframes",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return np.frombuffer(raw, dtype=np.uint8).reshape(1080, 1920, 3)


def find(node, pid):
    if node.get("pid") == pid:
        return node["rect"]
    for child in node["nodes"] + node["floating_nodes"]:
        if box := find(child, pid):
            return box
    return None


def size_test(pid, w, h):
    cmd = (
        f"[pid={pid}] floating enable, resize set width {w} px height {h} px, move position center"
    )
    assert all(r["success"] for r in sway(cmd))
    for _ in range(30):
        time.sleep(0.1)
        box = find(sway("-t", "get_tree"), pid)
        if box and box["width"] == w and box["height"] == h:
            break
    assert box and box["width"] == w and box["height"] == h, box
    time.sleep(0.18)
    x, y = box["x"], box["y"]
    frame = screen()[y : y + h, x : x + w].astype(float)
    content_h = w * 9 // 16
    pad = (h - content_h) // 2
    if pad:
        assert frame[:pad].max() == 0 and frame[-pad:].max() == 0
    actual = frame[pad : pad + content_h]
    ref = Image.open("qa/" + cue + ".png").convert("RGB")
    expected = np.asarray(ref.resize((w, content_h), Image.Resampling.LANCZOS))
    error = np.mean(abs(actual - expected))
    print(f"{w} × {h} preview   {w} × {content_h} rack   mean RGB deviation {error:.2f}")
    assert error < 6.0, "Preview is distorted, blank or incorrectly scaled"
    checks[f"{w}x{h}"] = {"content": [w, content_h], "mean_rgb_deviation": round(float(error), 3)}


def rejects(*args):
    result = sp.run([app, *args], timeout=4, capture_output=True, check=False)
    if result.returncode != 2:
        raise AssertionError((args, result.returncode, result.stderr))
    print("Rejected", *args)
    checks[" ".join(args)] = "rejected"


def check_escape(preview):
    cache = Path(".cache/wtype")
    keyboard = Path(shutil.which("wtype") or cache / "usr/bin/wtype")
    if not keyboard.exists():
        cache.mkdir(parents=True, exist_ok=True)
        sp.run(["apt-get", "download", "wtype"], cwd=cache, check=True)
        sp.run(["dpkg-deb", "-x", next(cache.glob("wtype_*.deb")), cache], check=True)

    def escape():
        # Give Qt time to bind the new virtual keyboard before the first key.
        sp.run([keyboard, "-s", "200", "-k", "Escape", "-s", "100"], timeout=4, check=True)

    layer = sp.Popen([app, "--output", "HEADLESS-1", "--demo"], stdout=log, stderr=log)
    try:
        time.sleep(0.8)
        assert preview.poll() is None and layer.poll() is None
        escape()
        assert preview.wait(timeout=3) == 0 and layer.poll() is None
        checks["escape_before_click"] = "only the focused preview closed"
        layout = json.loads(Path("assets/anchors.json").read_text())
        rect = layout["rects"]["top_fascia"]
        x = round((rect["x"] + rect["w"] / 2) * layout["size"][0])
        y = round((rect["y"] + rect["h"] / 2) * layout["size"][1])
        for action in (f"set {x} {y}", "press button1", "release button1"):
            assert sway(f"seat seat0 cursor {action}")[0]["success"]
        escape()
        assert layer.wait(timeout=3) == 0
        checks["escape_after_click"] = "dedicated rack closed"
        print("Escape closed only the focused window before and after one rack click")
    finally:
        if layer.poll() is None:
            layer.terminate()
            layer.wait(timeout=5)


with Path(".cache/window.log").open("w") as log:
    outputs = sway("-t", "get_outputs")
    if len(outputs) != 1 or outputs[0]["name"] != "HEADLESS-1":
        raise SystemExit("Expected only the private output")
    rejects("--output", "DP-1")
    rejects("--output", "MISSING")
    rejects("--windowed", "--output", "HEADLESS-1")
    rejects("--output", "HEADLESS-1", "--cue", "bad-name")
    rejects("--snapshot", "no-live-snapshot.png")
    preview = sp.Popen([app, "--windowed", "--cue", cue], stdout=log, stderr=log)
    try:
        for _ in range(80):
            if find(sway("-t", "get_tree"), preview.pid):
                break
            time.sleep(0.04)
        time.sleep(0.45)
        size_test(preview.pid, 960, 540)
        size_test(preview.pid, 1280, 800)
        check_escape(preview)
    finally:
        preview.terminate()
        preview.wait(timeout=5)
    # Give the private compositor an alternate output and verify the dedicated
    # layer closes on target removal instead of migrating to the second one.
    assert sway("create_output")[0]["success"]
    time.sleep(0.3)
    assert {o["name"] for o in sway("-t", "get_outputs")} == {"HEADLESS-1", "HEADLESS-2"}
    layer = sp.Popen([app, "--output", "HEADLESS-1", "--demo"], stdout=log, stderr=log)
    try:
        time.sleep(0.8)
        assert layer.poll() is None
        assert sway("output HEADLESS-1 disable")[0]["success"]
        assert layer.wait(timeout=3) == 0
        checks["output_removed"] = "closed"
        print("Dedicated layer closed after private output was removed")
    finally:
        if layer.poll() is None:
            layer.terminate()
            layer.wait(timeout=5)
    assert sway("output HEADLESS-2 mode 1280x720")[0]["success"]
    time.sleep(0.15)
    rejects("--output", "HEADLESS-2")
    Path("qa/window.json").write_text(json.dumps(checks, indent=2) + "\n")
