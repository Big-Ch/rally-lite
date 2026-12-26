"""Offline tests. Blender, CUDA, ffmpeg and the upstream checkout are not needed."""

import io
import json
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import movie
import rally
import sources
from benchmarks.summarize import summarize


class PipelineTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work = Path(d.name)

    def test_source_clock(self):
        self.assertEqual(movie.timings(movie.FULL), ("20.000000000", "10.000000000"))
        first, length = movie.timings(range(589, 592))
        self.assertAlmostEqual(float(first), 24.5)
        self.assertAlmostEqual(float(length), 3 / 24)
        self.assertNotEqual(
            movie.movie_path(self.work, range(589, 592)),
            movie.movie_path(self.work, movie.FULL),
        )

    def test_missing_middle_frame_never_starts_encoder(self):
        (self.work / "fx/sound").mkdir(parents=True)
        (self.work / "fx/sound/ambience.wav").touch()
        (self.work / "frames").mkdir()
        for index in (589, 591):
            (self.work / f"frames/{index:04d}.png").write_text("stub")
        with patch("movie.sp.run") as command:
            with self.assertRaisesRegex(FileNotFoundError, "590"):
                movie.encode(self.work, range(589, 592), 2)
            command.assert_not_called()

    def test_range_is_validated_before_any_work(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            rally.main(["all", "--work", str(self.work / "new"), "--frames", "481:721"])
        self.assertFalse((self.work / "new").exists())

    def test_offline_never_invokes_downloader(self):
        with patch("sources.subprocess.run") as run:
            with self.assertRaises(FileNotFoundError):
                sources.fetch(self.work, self.work / "cache", offline=True)
            run.assert_not_called()

    def test_no_mixing_inputs(self):
        (self.work / ".upstream").write_text("other release")
        with self.assertRaisesRegex(ValueError, "revision changed"):
            sources.fetch(self.work, self.work / "cache", offline=True)

    def test_archive_allowlist(self):
        archive = self.work / "input.tgz"
        prefix = "nanolize-" + sources.REVISION
        with tarfile.open(archive, "w:gz") as tar:
            for item in [
                "scene/build.py",
                "scene/sources.json",
                "scene/simulate.py",
                "post/sound/sound.py",
                "water/wet.py",
                "scene/assets/unused.py",
                "scene/../../outside.py",
                "other/ignore.py",
                "scene/file.blend",
            ]:
                tar.addfile(tarfile.TarInfo(prefix + "/" + item))
            link = tarfile.TarInfo(prefix + "/scene/linked.py")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            tar.addfile(link)
        dst = self.work / "out"
        sources.unpack(archive, dst)
        files = {str(x.relative_to(dst)) for x in dst.rglob("*") if x.is_file()}
        self.assertEqual(
            files,
            {
                "scene/build.py",
                "scene/sources.json",
                "scene/simulate.py",
                "post/sound/sound.py",
                "water/wet.py",
            },
        )
        self.assertFalse((self.work / "outside.py").exists())

    def test_exclusive_writer(self):
        with rally.exclusive(self.work):
            with self.assertRaisesRegex(RuntimeError, "Another run"):
                with rally.exclusive(self.work):
                    self.fail("lock acquired twice")

    def test_published_numbers(self):
        data = summarize()
        self.assertEqual((data["frames"], data["paired_frames"]), (240, 5))
        self.assertAlmostEqual(data["allocated_gpu_hours"], 1481 / 3600, places=6)
        self.assertEqual(data["paired_time_reduction_pct"], 34.21)

    def test_reused_pilot_does_not_add_gpu_hours_twice(self):
        pilot = {"frame": 589, "seconds": 9.0}
        (self.work / "profile.json").write_text(
            json.dumps({"mode": "auto", "samples": 16})
        )
        (self.work / "probes.jsonl").write_text(json.dumps(pilot))
        (self.work / "timing.jsonl").write_text(json.dumps(pilot))
        data = rally.report(self.work)
        self.assertEqual(data["reused_trials"], 1)
        self.assertEqual(data["render_loop_gpu_hours"], 0.0025)
        (self.work / "profile.json").write_text(
            json.dumps({"mode": "auto", "samples": 10})
        )
        self.assertEqual(rally.report(self.work)["render_loop_gpu_hours"], 0.005)

    def test_water_cache_needs_a_simulation(self):
        folder = self.work / "scene/wet/cache"
        folder.mkdir(parents=True)
        (folder / "wet_glass_test_hits.npz").write_text("impacts")
        with self.assertRaises(FileNotFoundError):
            rally.check_stage(self.work, ["water-cache"])
        (folder / "wet_glass_test.npz").write_text("simulation")
        rally.check_stage(self.work, ["water-cache"])

    def test_blender_cannot_open_scene_in_launch_directory(self):
        with self.assertRaisesRegex(ValueError, "absolute"):
            rally.blender_cmd("blender", 4, "glass.py", "cockpit.blend")
        actual = self.work / "cockpit.blend"
        command = rally.blender_cmd("blender", 4, "glass.py", actual)
        self.assertIn(actual, command)
        self.assertTrue(command[-1].is_absolute())
