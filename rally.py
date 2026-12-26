#!/usr/bin/env python3
"""Prepare on CPU, render on one CUDA device, and encode on CPU."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time

from blender.render import requested_frames
from sources import fetch, REVISION

ROOT = Path(__file__).resolve().parent
STAGES = ("fetch", "prepare", "render", "encode", "check", "report", "all")


@contextmanager
def exclusive(work):
    work.mkdir(exist_ok=True, parents=True)
    with (work / ".pipeline.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"Another run is using {work}") from exc
        yield


def require(path):
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"Missing or empty: {path}")
    return path


def blender_exe():
    exe = os.environ.get("BLENDER")
    if not exe and "BLENDER_HOME" in os.environ:
        exe = str(Path(os.environ["BLENDER_HOME"]) / "blender")
    path = shutil.which(exe or "blender")
    if not path:
        raise RuntimeError("Set BLENDER_HOME to the Linux Blender 4.5 LTS distribution")
    return Path(path).resolve()


def blender_cmd(exe, threads, script, scene=None):
    cmd = [exe, "-b", "--factory-startup", "--disable-autoexec", "-t", str(threads)]
    if scene:
        if not Path(scene).is_absolute():
            raise ValueError("Pass an absolute path to Blender")
        cmd.append(scene)
    return [*cmd, "--python-exit-code", "1", "-P", ROOT / "blender" / script]


def call(work, name, cmd, env, progress=False):
    log = work / "logs" / (name + ".log")
    log.parent.mkdir(exist_ok=True)
    print(f"Starting {name} (log: {log})", flush=True)
    t = time.monotonic()
    if log.exists():
        log.rename(log.with_name(f"{name}-{time.time_ns()}.log"))
    with log.open("w", encoding="utf-8") as out:
        with sp.Popen(
            cmd,
            cwd=work,
            env={**env, "PWD": str(work)},
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            text=True,
            errors="replace",
        ) as child:
            for line in child.stdout:
                out.write(line)
                if line.startswith(
                    (
                        "RALLY ",
                        "GLEN ",
                        "WATER ",
                        "DEVICES ",
                        "PILOT ",
                        "PROFILE ",
                        "PROGRESS ",
                        "COMPLETE_FRAMES ",
                    )
                ):
                    out.flush()
                    if progress:
                        print(line.rstrip(), flush=True)
    if child.returncode:
        with log.open(encoding="utf-8") as saved:
            tail = "".join(deque(saved, maxlen=15))
        raise RuntimeError(f"{name} failed ({child.returncode}). See {log}\n{tail}")
    print(f"{name} done in {time.monotonic() - t:.1f}s", flush=True)


def check_stage(work, outputs):
    for output in outputs:
        if output == "water-cache":
            files = [
                p
                for p in (work / "scene/wet/cache").glob("wet_glass_*.npz")
                if not p.name.endswith("_hits.npz")
            ]
            if not files:
                raise FileNotFoundError(
                    "Missing water cache under scene/wet/cache. Use a fresh --work."
                )
            require(files[0])
        else:
            require(work / output)


def prepare(args):
    w = args.work
    exe = blender_exe()
    python = require(
        Path(
            os.environ.get("BPYTHON", exe.parent / "4.5/python/bin/python3.11")
        ).resolve()
    )
    env = dict(
        os.environ,
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS=str(args.threads),
        PYTHONUNBUFFERED="1",
        PYTHONDONTWRITEBYTECODE="1",
        RALLY_DEVICE="CPU",
    )
    for key in ("RALLY_BUILD_WATER", "C2V_ASSETS", "RAIN_ONLY", "LOOK_AB"):
        env.pop(key, None)
    done = w / ".done"
    done.mkdir(exist_ok=True)

    def stage(name, cmd, outputs, extra=None):
        marker = done / name
        if marker.exists():
            check_stage(w, outputs)
            print(f"Reusing {name}", flush=True)
            return
        if (w / "profile.json").exists() or (w / "timing.jsonl").exists():
            raise RuntimeError(
                "Cannot rebuild a run with existing renders. Use a new --work."
            )
        call(w, name, cmd, {**env, **(extra or {})}, True)
        check_stage(w, outputs)
        marker.touch()

    stage(
        "simulation",
        [python, "scene/simulate.py"],
        ["scene/data/channels.npz", "scene/data/events.jsonl"],
    )

    def audio():
        stage(
            "sound",
            [
                python,
                "post/sound/sound.py",
                "scene/data/channels.npz",
                "fx",
                "--weather",
                "rainy",
            ],
            ["fx/sound/ambience.wav"],
        )

    def drops():
        stage(
            "drops",
            blender_cmd(exe, min(3, args.threads), "cockpit.py"),
            ["water-cache"],
            {"RALLY_BUILD_WATER": "1"},
        )

    def rig():
        stage(
            "cockpit",
            blender_cmd(exe, max(1, args.threads - 3), "cockpit.py"),
            ["cockpit.blend"],
        )

    with ThreadPoolExecutor(max_workers=min(args.threads, 3)) as pool:
        jobs = [pool.submit(fn) for fn in (drops, rig, audio)]
        for task in jobs:
            task.result()
    stage(
        "glass",
        blender_cmd(exe, args.threads, "glass.py", w / "cockpit.blend"),
        ["wet.blend"],
    )
    stage(
        "landscape",
        blender_cmd(exe, args.threads, "landscape.py", w / "wet.blend"),
        ["rally.blend"],
    )


def render(args):
    w = args.work
    require(w / "rally.blend")
    env = dict(
        os.environ,
        RALLY_PROFILE=args.profile,
        RALLY_THREADS=str(args.threads),
        RALLY_FRAMES=args.frames,
        RALLY_DEVICE="CUDA",
        OMP_NUM_THREADS=str(args.threads),
        OPENBLAS_NUM_THREADS="1",
        PYTHONUNBUFFERED="1",
    )
    call(
        w,
        "render",
        blender_cmd(blender_exe(), args.threads, "render.py", w / "rally.blend"),
        env,
        True,
    )


def report(work):
    from blender.render import load_rows

    profile = json.loads(require(work / "profile.json").read_text())
    rows = load_rows(require(work / "timing.jsonl"))
    pilot = load_rows(work / "probes.jsonl")
    reused = (
        pilot.keys() & rows.keys()
        if profile["mode"] == "auto" and profile["samples"] == 16
        else set()
    )
    if not rows:
        raise ValueError("No finished frames")
    final_s = sum(r["seconds"] for r in rows.values())
    extra_s = sum(r["seconds"] for k, r in pilot.items() if k not in reused)
    return {
        "profile": profile,
        "final_frames": len(rows),
        "trial_frames": len(pilot),
        "reused_trials": len(reused),
        "mean_final_seconds": round(final_s / len(rows), 4),
        "final_seconds": round(final_s, 4),
        "additional_trial_seconds": round(extra_s, 4),
        "render_loop_gpu_hours": round((final_s + extra_s) / 3600, 6),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument(
        "--work", type=Path, default=Path("run"), help="Persistent run directory"
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(".rally-cache"),
        help="Upstream archive cache",
    )
    parser.add_argument(
        "--offline", action="store_true", help="Do not download missing inputs"
    )
    parser.add_argument(
        "--profile", choices=("fast", "quality", "auto"), default="fast"
    )
    parser.add_argument(
        "--frames", default="481:720", help="Inclusive frame interval within 481:720"
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=min(
            22,
            len(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else os.cpu_count() or 4,
        ),
    )
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be positive")
    try:
        frames = requested_frames(args.frames)
    except ValueError:
        parser.error("--frames must be FIRST:LAST within 481:720")
    args.work = args.work.expanduser().resolve()
    args.cache = args.cache.expanduser().resolve()
    stages = ("prepare", "render", "encode") if args.stage == "all" else (args.stage,)
    with exclusive(args.work):
        if args.stage == "report":
            print(json.dumps(report(args.work), indent=2))
        if args.stage in ("prepare", "fetch", "all"):
            fetch(args.work, args.cache, args.offline)
            print(f"Upstream {REVISION} available in {args.work}", flush=True)
        if "prepare" in stages:
            prepare(args)
        if "render" in stages:
            render(args)
        if "encode" in stages or "check" in stages:
            from movie import encode, check, movie_path

            if "encode" in stages:
                encode(args.work, frames, args.threads)
            else:
                check(movie_path(args.work, frames), frames)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sp.CalledProcessError) as exc:
        sys.exit(f"rally-lite: {exc}")
