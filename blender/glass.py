"""Bake lenses, rivulets and mud only for our 240 frames plus handles."""

import sys
import time
from pathlib import Path
import bpy as B

root = Path.cwd()
sys.path.insert(0, str(root / "scene"))
import build as kit
import settings
import region_glass as win
import wet

settings.for_build(kit.load_json("contracts.json")[0], ["weather=rain"])
win.WARM_S = 6.0
win.MIN_MM = 1.35
orig = wet.pane


def pane(*a, **kw):
    kw.update(detail=0.56, skin_mm=6.5)
    return orig(*a, **kw)


wet.pane = pane
t = time.monotonic()
print("WATER started", flush=True)
if win.water(frames=(478, 723)) is None:
    raise RuntimeError("Expected a rainy scene")
print("WATER done", round(time.monotonic() - t, 2), flush=True)
B.ops.wm.save_as_mainfile(filepath=str(root / "wet.blend"), compress=False)
