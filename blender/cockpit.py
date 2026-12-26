"""Adapt the NVlabs code2video-rally onboard rig for a short lightweight rain pass."""

import os
import sys
import time
import importlib
from pathlib import Path
import bpy as B

root = Path.cwd()
sys.path.insert(0, str(root / "scene"))
import build as kit
import settings
import base
import channels

contract, error = kit.load_json("contracts.json")
settings.for_build(contract, ["weather=rain"])
B.ops.wm.read_factory_settings(use_empty=True)
t0 = time.monotonic()


def tag(*values):
    print("RALLY", round(time.monotonic() - t0, 2), *values, flush=True)


tag("base")
base.build_base()
s = B.context.scene
for coll in list(B.data.collections):
    if coll.name.startswith("PROXY_"):
        kit.drop_collection(coll.name)
import region_glass as win

win.WARM_S = 6.0
win.MIN_MM = 1.35
win._frames_wanted = lambda: (478, 723)
if os.getenv("RALLY_BUILD_WATER") == "1":
    tag("drop simulation")
    win.water_drops(win.make_pane())
    tag("cached simulation")
else:
    os.environ["RAIN_ONLY"] = "spray,wave,mud"
    os.environ["LOOK_AB"] = "noair"
    from fitout import panels

    # The small dashboard occupies only a fraction of a 720p frame.
    panels.MIN_CAP_PX = 13
    panels.MAX_SIDE = 1536
    # Use explicit font paths from this run, independent of any shared asset library.
    panels.FACES = {k: str(root / "scene/assets" / v) for k, v in panels.FACES.items()}
    # Bake the windshield separately, once the driver's camera has its motion keys.
    win.water = lambda: None
    for key in ("shell", "dash", "wheel", "driver", "glass", "rain"):
        tag("building", key)
        importlib.import_module("region_" + key).build()
        tag(key, "scene objects", len(s.objects))
    import motion
    import cams
    import look
    import shot_s1

    motion.apply()
    cams.apply()
    base.setup_shot("S1")
    bound = channels.bind_shot(contract, "S1", "scene/data")
    tag("channel binding", list(bound["bound"]), bound["errors"], bound["waiting"])
    if bound["errors"] or not {"car", "mount", "wiper", "steer"}.issubset(
        bound["bound"]
    ):
        raise RuntimeError(f"Missing vehicle animation channels: {bound!r}")
    look.apply()
    shot_s1._balance(s)
    shot_s1._lights(s)
    s.use_nodes = False
    s.render.use_compositing = False
    s.render.use_sequencer = False
    s.camera.data.lens = 19.25
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    s.view_settings.exposure = 1.55
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = (
        1280,
        720,
        100,
    )
    s.frame_start, s.frame_end = 481, 720
    s.frame_set(481)
    tag("save cockpit")
    B.ops.wm.save_as_mainfile(filepath=str(root / "cockpit.blend"), compress=False)
    tag("cockpit saved")
