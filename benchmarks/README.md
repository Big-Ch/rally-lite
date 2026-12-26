# Rally under rain · H100 reference run

**One H100 was allocated for 24 min 41 s (0.411 GPU-hours)** to produce 240 frames at 1280 × 720. The finished clip runs for 10 s at 24 fps, with 48 kHz stereo audio. This measurement comes from the original experiment that informed the public pipeline. The packaged CLI has not been timed as part of this run.

## What the clock covers

The run used Blender 4.5.17 LTS, Cycles CUDA, an H100 80 GB, 22 render threads, a pre-existing CUDA cache, persistent scene data and GPU denoising. Separate CPU jobs handled scene preparation, sound synthesis, video encoding and validation. Those jobs fall outside the GPU allocation.

| Interval | Seconds |
|---|---:|
| GPU assignment to container start | 41.00 |
| Six trial frames, including the first render | 59.22 |
| All 240 final frames, including PNG writes | 1,361.72 |
| Remaining container time, including Blender startup | 19.05 |
| **Assignment to container exit** | **1,481.00** |

The recorded allocation uses whole seconds. Individual intervals are rounded independently. The final frame loop alone used **0.378 GPU-hours**, averaging **5.674 s/frame** with a median of **5.656 s**.

## Matched frames

Both profiles used adaptive sampling with a minimum of four samples and a noise threshold of 0.12. The six trial frames ran first. We excluded the first pair (frame 495) from this comparison because the first trial included initialization. Its time still counts toward the allocation. The remaining five pairs cover frames 550, 589, 596, 650 and 710.

| Profile | Sample cap | Motion blur | Mean time per matched frame |
|---|---:|---|---:|
| Trial | 16 | On | 8.843 s |
| Final | 10 | Off | 5.818 s |

The ratio of the two means gives a **34.21% reduction in frame time** across these five pairs. The sample cap and motion blur changed together. The fixed run order and small sample also limit what we can infer about either setting in isolation. Only the final profile ran for all 240 frames.

## Where frame time went

Cycles reported its first sample at **3.109 s** on average. From that marker to render completion, including denoising, it took **1.196 s**. The remaining **1.369 s** includes frame changes and file output. These are elapsed times from Blender log markers and the Python frame timer. They do not measure GPU utilization. Investigating scene updates before sampling is a promising next test.

## Upstream context

The [NVIDIA report](https://github.com/NVlabs/nanolize/blob/main/nano-code2video/harness/docs/RESULTS.md#rally-a-40-second-take-in-rain) lists 91.33 GPU-hours for 40 s at 3840 × 2160. At uniform cost, 10 s would represent **22.83 GPU-hours**. That is a linear extrapolation of the full take. NVIDIA did not separately time this excerpt in the cited result.

This experiment uses frames 481–720 of the [rally scene](https://github.com/NVlabs/nanolize/tree/code2video-rally), one ninth as many pixels per frame, a simplified forest and road, reduced water detail and a different sampling and color pipeline. The budgets describe different outputs. They cannot establish a speedup at equal quality.

## Recompute the figures

From the repository root, run the following command with Python 3.9 or newer. It requires only the standard library and does not render anything.

```sh
python3 benchmarks/summarize.py
```

[frames.csv](frames.csv) lists source frame numbers, final wall time, three timing intervals and the six trial times. The timer starts before the frame change and stops after the PNG is committed. The file commit time in milliseconds is already included in the total. Empty trial cells indicate frames rendered only in the final profile. [run.json](run.json) contains allocation durations, decoded output metadata and upstream reference values. [summarize.py](summarize.py) validates frame coverage, interval totals and clip duration before printing JSON.

## Packaged pipeline check

A separate test exercised the public CLI with the pinned upstream code on Linux. CPU preparation produced the full scene and sound from a fresh working directory. Two Blender sessions then rendered frames 589–590 and extended the range to 589–591 on a single H100. The first two frames were reused. The final journal contained three distinct frame records, and the encoded clip decoded to three frames with audio (0.125 s).

```bash
python3 rally.py prepare --work smoke --threads 8
python3 rally.py render --work smoke --frames 589:590 --profile fast --threads 22
python3 rally.py all --work smoke --frames 589:591 --profile fast --threads 22 --offline
python3 rally.py report --work smoke
```

This test used 95 seconds of GPU allocation (0.0264 GPU-hours) including two Blender launches. It is separate from the 1,481-second reference run above. The packaged encoder also decoded a full ten-second movie assembled from the original 240 PNGs and newly synthesized audio. The three-frame timing should not be projected to a full render, since startup dominates this check.
