#!/usr/bin/env python3
"""Assemble guarded Cycles borders before any filtering or quantization."""

import json
from pathlib import Path

from PyQt6.QtGui import QImage, QPainter

out = Path(__file__).resolve().parents[1] / ".cache" / "cycles"
tiles = out / "tiles"
plan = json.loads((tiles / "plan.json").read_text())
expected = {(c * 960, r * 720) for c in range(4) for r in range(3)}
canvas = QImage(3840, 2160, QImage.Format.Format_RGBA64)
p = QPainter(canvas)
p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
for tile in plan:
    expected.remove(tuple(tile["position"]))
    image = QImage(str(tiles / tile["file"]))
    assert [image.width(), image.height()] == tile["size"] and image.depth() == 64
    assert tile["crop"][2:] == [960, 720]
    p.drawImage(*tile["position"], image.copy(*tile["crop"]))
p.end()
assert not expected and canvas.save(str(out / "back.png"))
print("back.png · 3840 × 2160 · RGBA64")
