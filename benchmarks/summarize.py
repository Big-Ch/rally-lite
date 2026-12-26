"""Recompute the published reference figures from the two adjacent data files."""

import csv
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBE_ORDER = (495, 550, 589, 596, 650, 710)
PHASES = ("setup_s", "sample_to_finish_s", "other_s")


def read_frames(path):
    frames = {}
    with path.open(newline="", encoding="utf-8") as stream:
        for record in csv.DictReader(stream):
            frame = int(record.pop("frame"))
            if frame in frames:
                raise ValueError(f"Repeated frame {frame}")
            row = {k: float(v) for k, v in record.items() if v != ""}
            if any(x < 0 or not math.isfinite(x) for x in row.values()):
                raise ValueError(f"Invalid timing for frame {frame}")
            if not math.isclose(
                sum(row[k] for k in PHASES), row["fast_s"], abs_tol=0.00015
            ):
                raise ValueError(f"Phase durations disagree for frame {frame}")
            frames[frame] = row
    if set(frames) != set(range(481, 721)):
        raise ValueError("Expected exactly frames 481 through 720")
    if {n for n, row in frames.items() if "probe_s" in row} != set(PROBE_ORDER):
        raise ValueError("Unexpected probe coverage")
    return frames


def summarize(folder=HERE):
    frames = read_frames(folder / "frames.csv")
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    video = run["output"]
    if video["frames"] != len(frames) or not (
        len(frames) / video["fps"] == video["video_s"] == video["audio_s"]
    ):
        raise ValueError("The recorded output is inconsistent with the frame range")

    times = [row["fast_s"] for row in frames.values()]
    render = math.fsum(times)
    pilot = math.fsum(frames[n]["probe_s"] for n in PROBE_ORDER)
    # The first probe paid for initialization. Keep it in the allocation total.
    paired = [frames[n] for n in PROBE_ORDER[1:]]
    slow = statistics.mean(row["probe_s"] for row in paired)
    fast = statistics.mean(row["fast_s"] for row in paired)
    startup = run["allocated_s"] - run["container_s"]
    residual = run["container_s"] - render - pilot
    if min(startup, residual) < 0:
        raise ValueError("Frame timings exceed the recorded allocation")
    reference = run["nvidia_reference"]
    return {
        "frames": len(frames),
        "allocated_gpu_hours": round(run["gpu_count"] * run["allocated_s"] / 3600, 6),
        "final_frames_gpu_hours": round(run["gpu_count"] * render / 3600, 6),
        "startup_s": startup,
        "probes_s": round(pilot, 4),
        "final_frames_s": render,
        "other_container_s": round(residual, 4),
        "mean_frame_s": round(statistics.mean(times), 6),
        "median_frame_s": statistics.median(times),
        "mean_phases_s": {
            key: round(statistics.mean(row[key] for row in frames.values()), 6)
            for key in PHASES
        },
        "median_commit_ms": round(
            statistics.median(row["commit_ms"] for row in frames.values()), 3
        ),
        "paired_frames": len(paired),
        "paired_probe_mean_s": slow,
        "paired_final_mean_s": fast,
        "paired_time_reduction_pct": round(100 * (1 - fast / slow), 2),
        "nvidia_prorated_gpu_hours": (
            reference["gpu_hours"] * video["video_s"] / reference["duration_s"]
        ),
    }


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2))
