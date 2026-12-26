"""Mux a contiguous range against the same 24 fps clock as the simulation."""

import json
import shutil
import subprocess as sp

FPS = 24
FULL = range(481, 721)


def movie_path(work, frames):
    name = "rally" if frames == FULL else f"rally-{frames.start:04d}-{frames[-1]:04d}"
    return work / (name + ".mp4")


def timings(frames):
    return f"{(frames.start - 1) / FPS:.9f}", f"{len(frames) / FPS:.9f}"


def check(path, frames):
    # Progress from an actual decode works on hosts that ship a standalone ffmpeg.
    result = sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-progress",
            "pipe:1",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-f",
            "null",
            "-",
        ],
        text=True,
        stdout=sp.PIPE,
        check=True,
    )
    final = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
    )
    if int(final.get("frame", -1)) != len(frames) or final.get("progress") != "end":
        raise ValueError(
            f"Expected {len(frames)} decoded frames and both streams in {path}"
        )
    if shutil.which("ffprobe"):
        streams = json.loads(
            sp.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
            )
        )["streams"]
        video, audio = streams
        if (
            video["codec_name"],
            video["width"],
            video["height"],
            video["r_frame_rate"],
        ) != ("h264", 1280, 720, "24/1"):
            raise ValueError("Expected 1280x720 H.264 at 24 fps")
        if (audio["codec_name"], audio["channels"], audio["sample_rate"]) != (
            "aac",
            2,
            "48000",
        ):
            raise ValueError("Expected 48 kHz stereo AAC")
        for stream in streams:
            if (
                abs(float(stream["duration"]) - len(frames) / FPS) > 0.025
                or abs(float(stream["start_time"])) > 0.025
            ):
                raise ValueError(f"Unexpected stream duration or start in {path}")
    print(
        f"Decoded {len(frames)} frames and audio ({len(frames) / FPS:.3f} s)",
        flush=True,
    )


def encode(work, frames, threads):
    wav = work / "fx/sound/ambience.wav"
    if not wav.is_file():
        raise FileNotFoundError(f"No sound at {wav}. Run prepare first.")
    for f in frames:
        frame = work / "frames" / f"{f:04d}.png"
        if not frame.is_file() or not frame.stat().st_size:
            raise FileNotFoundError(
                f"Frame {f} missing. Resume render before encoding."
            )
    start, duration = timings(frames)
    target = movie_path(work, frames)
    tmp = target.with_suffix(".tmp.mp4")
    sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-y",
            "-framerate",
            str(FPS),
            "-start_number",
            str(frames.start),
            "-i",
            work / "frames/%04d.png",
            "-ss",
            start,
            "-t",
            duration,
            "-i",
            wav,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-threads",
            str(threads),
            "-t",
            duration,
            "-movflags",
            "+faststart",
            tmp,
        ],
        check=True,
    )
    check(tmp, frames)
    tmp.replace(target)
    print(f"Saved {target}", flush=True)
