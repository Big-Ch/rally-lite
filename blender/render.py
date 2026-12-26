"""Render the ford in one Blender process, using the run directory as the checkpoint."""

import fcntl
import json
import os
from pathlib import Path
import shutil
from statistics import mean
import time

PROBES = (495, 550, 589, 596, 650, 710)
PROFILE = Path("profile.json")
FRAMES = Path("frames")
PILOT = Path("probes")


def requested_frames(spec):
    first, last = map(int, spec.split(":"))
    if not 481 <= first <= last <= 720:
        raise ValueError("RALLY_FRAMES must be an inclusive range inside 481:720")
    return range(first, last + 1)


def settings(mode, pilot_avg=None):
    if mode == "auto":
        samples = 10 if pilot_avg > 6.15 else 16
        blur = pilot_avg < 7.25
    elif mode == "fast":
        samples, blur = 10, False
    elif mode == "quality":
        samples, blur = 16, True
    else:
        raise ValueError("RALLY_PROFILE must be fast, quality or auto")
    return dict(
        mode=mode, samples=samples, motion_blur=blur, x=1280, y=720, pilot_avg=pilot_avg
    )


def configure(bpy, scene, threads):
    if (scene.frame_start, scene.frame_end, scene.render.fps) != (481, 720, 24):
        raise ValueError("Expected the 24 fps rally.blend scene, frames 481 to 720")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "CUDA"
    prefs.get_devices()
    cards = [d for d in prefs.devices if d.type == "CUDA"]
    if len(cards) != 1:
        raise RuntimeError("Expose exactly one CUDA GPU, e.g. CUDA_VISIBLE_DEVICES=0")
    for device in prefs.devices:
        device.use = device.type == "CUDA"
    print("DEVICES", cards[0].name, flush=True)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = threads
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_percentage = 100
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = True
    scene.cycles.use_light_tree = False
    # Distant haze is a camera effect. Do not sample the forest as a light source.
    objects = bpy.data.collections["Ford | glen"].objects
    for mesh in {o.data for o in objects if o.type == "MESH"}:
        for material in mesh.materials:
            if material:
                material.cycles.emission_sampling = "NONE"


def commit(temp, final):
    with temp.open("rb") as file:
        os.fsync(file.fileno())
    os.replace(temp, final)
    fd = os.open(final.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_text(path, content):
    temp = path.with_suffix(".tmp")
    temp.write_text(content, encoding="utf-8")
    commit(temp, path)


def load_rows(path):
    if not path.exists():
        return {}
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["frame"]: row for row in rows}


def image(folder, frame):
    return folder / f"{frame:04}.png"


def complete(path):
    return path.is_file() and path.stat().st_size > 0


def render(bpy, frame, final):
    scene = bpy.context.scene
    temp = final.with_name(f".render-{final.name}")
    start = time.monotonic()
    scene.frame_set(frame)
    scene.render.filepath = str(temp.resolve())
    if "FINISHED" not in bpy.ops.render.render(write_still=True) or not complete(temp):
        raise RuntimeError(f"Render failed at frame {frame}")
    saved = time.monotonic()
    commit(temp, final)
    end = time.monotonic()
    return dict(
        frame=frame,
        camera=scene.camera.name,
        seconds=round(end - start, 4),
        commit_ms=round(1000 * (end - saved), 2),
        spp=scene.cycles.samples,
        width=scene.render.resolution_x,
        height=scene.render.resolution_y,
    )


def run_pass(bpy, order, cfg, *, pilot=False):
    scene = bpy.context.scene
    scene.cycles.samples = cfg["samples"]
    scene.render.use_motion_blur = cfg["motion_blur"]
    scene.render.resolution_x, scene.render.resolution_y = cfg["x"], cfg["y"]
    folder, log = (
        (PILOT, Path("probes.jsonl")) if pilot else (FRAMES, Path("timing.jsonl"))
    )
    folder.mkdir(exist_ok=True)
    rows = load_rows(log)
    reuse = not pilot and cfg["mode"] == "auto" and cfg["samples"] == 16
    probes = load_rows(Path("probes.jsonl")) if reuse else {}
    timings = []
    for n, frame in enumerate(order, 1):
        final = image(folder, frame)
        if frame not in rows or not complete(final):
            if frame in probes and complete(image(PILOT, frame)):
                temp = final.with_suffix(".tmp")
                shutil.copyfile(image(PILOT, frame), temp)
                commit(temp, final)
                rows[frame] = probes[frame]
            else:
                rows[frame] = render(bpy, frame, final)
            # Only 240 records. Replace the entire journal atomically so a crash
            # between the PNG and the journal costs at most one extra render.
            write_text(log, "".join(json.dumps(row) + "\n" for row in rows.values()))
        timings.append(rows[frame]["seconds"])
        if pilot or n == 1 or n % 24 == 0 or n == len(order):
            average = mean(timings[1:] or timings)
            print(
                "PILOT" if pilot else "PROGRESS",
                n,
                "source",
                frame,
                "seconds",
                timings[-1],
                "average",
                round(average, 3),
                "left_s",
                round((len(order) - n) * average),
                flush=True,
            )
        if pilot and len(timings) >= 3 and min(timings[1:]) > 9:
            break
    return timings


def select_profile(bpy, mode):
    if PROFILE.exists():
        cfg = json.loads(PROFILE.read_text(encoding="utf-8"))
        if cfg.get("mode") != mode or cfg != settings(mode, cfg.get("pilot_avg")):
            raise ValueError(
                "Profile changed. Start a new run directory to switch profiles."
            )
        return cfg
    if Path("timing.jsonl").exists() or any(FRAMES.glob("*.png")):
        raise ValueError(
            "Found untracked frames or timings. Start a new run directory."
        )

    average = None
    if mode == "auto":
        timings = run_pass(bpy, PROBES, settings("quality"), pilot=True)
        average = mean(timings[1:])  # Exclude CUDA warm-up and initial scene setup.
    elif Path("probes.jsonl").exists() or any(PILOT.glob("*.png")):
        raise ValueError("Unfinished auto run. Resume with RALLY_PROFILE=auto.")
    cfg = settings(mode, average)
    write_text(PROFILE, json.dumps(cfg, indent=2) + "\n")
    return cfg


def main():
    import bpy

    mode = os.environ.get("RALLY_PROFILE", "fast")
    frames = requested_frames(os.environ.get("RALLY_FRAMES", "481:720"))
    threads = int(os.environ.get("RALLY_THREADS", "22"))
    if threads < 1:
        raise ValueError("RALLY_THREADS must be positive")
    with Path(".render.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        configure(bpy, bpy.context.scene, threads)
        cfg = select_profile(bpy, mode)
        print("PROFILE", cfg, flush=True)
        order = [f for f in PROBES if f in frames] + [
            f for f in frames if f not in PROBES
        ]
        run_pass(bpy, order, cfg)
        print("COMPLETE_FRAMES", len(order), flush=True)


if __name__ == "__main__":
    main()
