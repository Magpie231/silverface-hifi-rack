#!/usr/bin/env python3
"""Opt-in test of our own dedicated Qt surface on physical HDMI-A-1 only."""

import json
import subprocess as sp
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1]
base = [root / "build/silverface-hifi-rack", "--output", "HDMI-A-1"]
before = sp.check_output(["kscreen-doctor", "-o"])
if sp.call(["systemctl", "--user", "is-active", "--quiet", "silverface-hifi-rack.service"]) == 0:
    raise SystemExit("Stop the active Silverface service before showing the HDMI test pattern.")
with tempfile.TemporaryDirectory() as tmp:
    frame = Path(tmp) / "rack.png"
    trace = Path(tmp) / "trace.jsonl"
    sp.run([*base, "--cue", "playing_audacious", "--snapshot", frame], timeout=10, check=True)
    ref = np.asarray(Image.open(root / "qa/playing_audacious.png").convert("RGB"), dtype=float)
    got = np.asarray(Image.open(frame).convert("RGB"))
    assert ref.shape == got.shape == (1080, 1920, 3)
    difference = np.abs(ref - got)
    assert not np.any(difference), f"{np.count_nonzero(difference)} mismatched channel samples"
    print("Physical and headless stage captures match pixel for pixel", flush=True)
    process = sp.Popen([*base, "--demo", "--diagnostics", trace])
    try:
        process.wait(timeout=14)
        raise SystemExit("Rack closed unexpectedly during HDMI timing test")
    except sp.TimeoutExpired:
        process.terminate()
        assert process.wait(timeout=5) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    rows = [json.loads(row) for row in trace.read_text().splitlines()]
    rows = [row for row in rows if row["wall"] >= 1.0]
    span = rows[-1]["wall"] - rows[0]["wall"]
    swaps = rows[-1]["swaps"] - rows[0]["swaps"]
    fps = swaps / span
    assert span > 11 and 59 <= fps <= 61, (span, swaps, fps)
    assert min(np.diff([row["swaps"] for row in rows])) > 0
    assert all(row["node"] == 0 and row["pid"] == 0 for row in rows)
    assert sp.check_output(["kscreen-doctor", "-o"]) == before
    result = {
        "output": "HDMI-A-1",
        "size": [1920, 1080],
        "reference_pixels_equal": True,
        "elapsed_seconds": round(span, 5),
        "qt_frame_swaps": swaps,
        "swaps_per_second": round(fps, 3),
        "kscreen_unchanged": True,
    }
    print(result)
    (root / "qa/hdmi.json").write_text(json.dumps(result, indent=2) + "\n")
