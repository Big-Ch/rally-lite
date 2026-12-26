"""Exercise Cycles policy and checkpointing without Blender or a GPU."""

import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from blender import render


class RendererTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(work.name)
        scene = SimpleNamespace(cycles=SimpleNamespace(), render=SimpleNamespace())
        self.bpy = SimpleNamespace(context=SimpleNamespace(scene=scene))
        self.calls = []
        self.seconds = 5
        stub = patch.object(render, "render", self.fake_render)
        stub.start()
        self.addCleanup(stub.stop)
        quiet = patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    def fake_render(self, bpy, frame, path):
        self.calls.append(frame)
        path.write_text("completed")
        return {
            "frame": frame,
            "seconds": self.seconds,
            "spp": bpy.context.scene.cycles.samples,
        }

    def test_range_and_auto_thresholds(self):
        self.assertEqual(len(render.requested_frames("481:720")), 240)
        self.assertEqual(list(render.requested_frames("495:495")), [495])
        for invalid in ("480:481", "720:721", "500:499", "1:2:3"):
            with self.assertRaises(ValueError):
                render.requested_frames(invalid)
        for seconds, samples, blur in [
            (6.15, 16, True),
            (6.16, 10, True),
            (7.25, 10, False),
        ]:
            cfg = render.settings("auto", seconds)
            self.assertEqual((cfg["samples"], cfg["motion_blur"]), (samples, blur))

    def test_extend_and_repair_without_duplicate_records(self):
        cfg = render.select_profile(self.bpy, "fast")
        render.run_pass(self.bpy, [495], cfg)
        render.run_pass(self.bpy, [494, 495], cfg)
        Path("frames/0495.png").unlink()
        render.run_pass(self.bpy, [494, 495], cfg)
        self.assertEqual(self.calls, [495, 494, 495])
        self.assertEqual(len(Path("timing.jsonl").read_text().splitlines()), 2)
        with self.assertRaises(ValueError):
            render.select_profile(self.bpy, "quality")

    def test_resume_partial_pilot_exclude_cold_start_and_reuse(self):
        self.seconds = 30
        render.run_pass(self.bpy, [495], render.settings("quality"), pilot=True)
        with self.assertRaises(ValueError):
            render.select_profile(self.bpy, "fast")
        self.seconds = 5
        cfg = render.select_profile(self.bpy, "auto")
        self.assertEqual(cfg["pilot_avg"], 5)
        render.run_pass(self.bpy, [495], cfg)
        self.assertTrue(render.complete(Path("frames/0495.png")))
        self.assertEqual(self.calls, list(render.PROBES))

    def test_slow_pilot_stops_early_and_rerenders_at_ten_samples(self):
        self.seconds = 10
        cfg = render.select_profile(self.bpy, "auto")
        render.run_pass(self.bpy, [495], cfg)
        self.assertEqual(self.calls, [495, 550, 589, 495])
        self.assertEqual(render.load_rows(Path("timing.jsonl"))[495]["spp"], 10)
        self.assertFalse(self.bpy.context.scene.render.use_motion_blur)
