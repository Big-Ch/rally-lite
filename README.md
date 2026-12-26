# Rally Lite

Render the ford crossing from [NVlabs’ Code2Video Rally](https://github.com/NVlabs/nanolize/tree/code2video-rally) on one CUDA GPU. This independent Blender pipeline keeps the in-car camera, suspension, windshield water, wiper and sound in sync. It builds a smaller forest around the part of the route you actually see.

**10 seconds · 1280 × 720 · 24 fps · stereo · 0.411 GPU-hours** in the reference run on one H100 80 GB. That includes startup and six trial frames. CPU preparation and encoding ran separately.

![Five warm frames averaged 8.843 seconds with blur and 5.818 seconds without it at a lower sample cap. The 10 second clip used 0.411 GPU-hours.](benchmarks/timing.svg)

[Measured results and raw timings](benchmarks/) · [Original NVIDIA demo](https://nanolize.github.io/nanolize-rally/) · [Русская инструкция](README.ru.md)

The 34.2% figure compares two settings of **this pipeline** on the same five frames. It combines a lower sample cap with disabling motion blur. The [upstream 4K production run](https://github.com/NVlabs/nanolize/blob/main/nano-code2video/harness/docs/RESULTS.md#rally-a-40-second-take-in-rain) has different assets, lighting, resolution and quality settings. Its cost provides historical context. A controlled comparison would require matching those settings.

## Quick start

Use Linux, Python 3.9+, curl, the [official Blender 4.5 LTS Linux build](https://download.blender.org/release/Blender4.5/) with its bundled Python 3.11, and FFmpeg with libx264 and AAC. Install ffprobe for additional stream checks. Rendering requires one CUDA device. The reference environment used Blender 4.5.17 LTS. No Python packages need to be installed.

Point `BLENDER_HOME` at the directory containing the Blender executable and its `4.5` directory, or put that executable on PATH.

```bash
git clone https://github.com/Big-Ch/rally-lite.git
cd rally-lite
export BLENDER_HOME=/opt/blender-4.5.17-linux-x64
export CUDA_VISIBLE_DEVICES=0

# Test the water impact first. Reuse those frames in the full take.
python3 rally.py all --work run --frames 589:591 --profile fast
python3 rally.py all --work run --profile fast
```

Open `run/rally.mp4`. The first command produces `run/rally-0589-0591.mp4`. Even the three-frame test needs the vehicle and rain simulation, so the first CPU build takes time. Use separate stages on rented hardware to keep that time off the GPU clock.

## Pay for the GPU only while rendering

Mount the same persistent work directory at the same path on each host. Keep the run files in their own directory. Only the first stage needs network access, and it can run before the compute jobs.

```bash
# CPU host with Internet access
python3 rally.py fetch --work run

# CPU host with Blender
python3 rally.py prepare --work run --offline --threads 8

# GPU host with Blender. Use auto to repeat the reference selection policy.
CUDA_VISIBLE_DEVICES=0 python3 rally.py render --work run --profile auto --threads 22

# CPU host with FFmpeg. The encoder checks the temporary file before replacing the MP4.
python3 rally.py encode --work run
python3 rally.py check --work run
```

- `fetch` downloads a [pinned NVlabs snapshot](https://github.com/NVlabs/nanolize/tree/ca020d34cd4eb42bf7c956b8b2e1a465afeca25d) and the Inter and JetBrains Mono archives. It extracts the simulation, scene, water and sound code plus required fonts. The original outdoor asset library is skipped. See [input sources](THIRD_PARTY.md).
- `prepare` runs the 480 Hz vehicle simulation, then builds the cockpit, water cache and sound in parallel. It bakes the wet windshield and adds the procedural road and forest to `run/rally.blend`.
- `render` holds the scene in a single Blender process, uses CUDA and GPU denoising, and saves PNGs and timing data after each frame. To reuse CUDA compilation across jobs, point `CUDA_CACHE_PATH` at a persistent private directory.
- `encode` uses source frame numbers to seek the matching stereo audio. `check` decodes the whole result and verifies the frame count and presence of both streams. With ffprobe it also checks codecs, dimensions, rate, start times and durations.

For an offline cluster, copy the populated `.rally-cache/` to an accessible location and pass `--cache /path/to/cache --offline` to `prepare`. Use only trusted archives and work directories. The workflow executes upstream Python code.

## Choose a profile

| Profile | Sample cap | Motion blur | Use |
|---|---:|---|---|
| `fast` (default) | 10 | Off | Reproduce the settings of the final 240 frames without paying for the pilot |
| `quality` | 16 | On | Smoother motion in passing trees and along the wiper |
| `auto` | 10 or 16 | Chosen from timings | Time up to six trial frames and choose once per work directory |

Auto probes source frames 495, 550, 589, 596, 650 and 710 at the quality settings, even if the requested range is smaller. It excludes the first timing for warm-up. Above 6.15 s/frame the cap drops to 10. At 7.25 s/frame or more it also disables blur. If all warm trials exceed 9 seconds it stops probing after three frames. Matching probes can be reused in the final pass. These thresholds reflect one experiment. Set a job time limit separately if you need a hard budget.

## Resume or inspect a run

Repeat the same command with the **same profile and work directory**. You can extend a short render to the full shot. The range is inclusive, from 481 through 720, which corresponds to 20–30 seconds of the original take. Pass the same `--frames FIRST:LAST` to render, encode and check when working on a subset. Only one process should write to a run directory.

Use a **new work directory** after changing profiles, source code, scene parameters, or input assets. Reuse the download cache. The pipeline trusts completed stage markers and does not detect arbitrary edits to the scene.

| File in the run directory | Contents |
|---|---|
| `profile.json` | Selected sample cap, blur flag, resolution and optional trial mean |
| `timing.jsonl` | One timing per completed final frame |
| `probes.jsonl` | Trial timings for auto mode |
| `logs/` | Stage logs, with earlier attempts retained under timestamped names |
| `frames/`, `fx/sound/ambience.wav` | Inputs for re-editing without another GPU pass |

Run `python3 rally.py report --work run` for your own frame timings. The report counts reused trial frames once. It measures the render loop. Use scheduler timestamps to include GPU startup and idle time in the allocation total.

## What changes visually

The car follows the original ground profile. The scene includes roughly 498 m of track with room beyond the camera path. The exterior uses linked meshes and distance-based haze. The dashboard textures are smaller, the water film is coarser, and AgX replaces the original EXR grading workflow. With blur off the roadside looks sharper and can flicker during fast motion. The supported scope is the ten-second rain excerpt.

## Verify the benchmark without a GPU

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/summarize.py
```

The [benchmark data](benchmarks/frames.csv) come from the original experiment used to design this CLI. The time to produce your own run depends on host CPU, card, caches, storage and selected settings. The repository contains the independent integration, procedural exterior, tests and measurements. It does not bundle the NVIDIA scene, demo footage or rendered outputs.
