"""Fetch the pinned third-party inputs into a private run directory."""

import json
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

REVISION = "ca020d34cd4eb42bf7c956b8b2e1a465afeca25d"
SOURCE_URL = "https://codeload.github.com/NVlabs/nanolize/tar.gz/" + REVISION
FONTS = {
    "Inter-4.1.zip": "https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip",
    "JetBrainsMono-2.304.zip": "https://github.com/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip",
}


def cached(url, dest, offline):
    if dest.is_file() and dest.stat().st_size:
        return dest
    if offline:
        raise FileNotFoundError(f"Missing offline input: {dest}")
    print(f"Downloading {url}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        temp = Path(td) / "download"
        subprocess.run(
            [
                "curl",
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--proto",
                "=https",
                "--retry",
                "3",
                "--max-time",
                "300",
                "--output",
                str(temp),
                url,
            ],
            check=True,
        )
        temp.replace(dest)
    return dest


def unpack(archive, dest):
    # Copy regular source and configuration files only. No extractall, symlinks,
    # prebuilt scenes, external models, demo stills, or arbitrary output paths.
    with tarfile.open(archive, mode="r:gz") as bundle:
        for item in bundle:
            parts = PurePosixPath(item.name).parts
            if (
                not item.isfile()
                or len(parts) < 3
                or parts[0] != f"nanolize-{REVISION}"
            ):
                continue
            if ".." in parts or "assets" in parts or "\\" in item.name:
                continue
            if parts[1] not in {"scene", "water"} and parts[1:3] != ("post", "sound"):
                continue
            path = dest.joinpath(*parts[1:])
            if path.suffix not in {".py", ".json", ".jsonl", ".npy", ".npz"}:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(item) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out)
    for rel in (
        "scene/build.py",
        "scene/sources.json",
        "scene/simulate.py",
        "water/wet.py",
        "post/sound/sound.py",
    ):
        if not (dest / rel).is_file():
            raise ValueError(f"Expected {rel} in {archive}")


def install_fonts(scene, cache, offline):
    assets = scene / "assets"
    assets.mkdir()
    info = json.loads((scene / "sources.json").read_text())
    (assets / "index.json").write_text(json.dumps(info["index"]))
    for file, url in FONTS.items():
        with zipfile.ZipFile(cached(url, cache / file, offline)) as archive:
            for row in info["fonts"]:
                if row["url"] != url:
                    continue
                rel = PurePosixPath(row["path"])
                if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != "fonts":
                    raise ValueError(f"Unsafe font path: {rel}")
                dest = assets / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(row["member"]) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
    if not all((assets / row["path"]).is_file() for row in info["fonts"]):
        raise ValueError("Missing fonts or license files")


def fetch(work, cache, offline=False):
    marker = work / ".upstream"
    if marker.is_file():
        if marker.read_text().strip() != REVISION:
            raise ValueError(
                "Upstream revision changed. Select a fresh --work directory."
            )
        return
    if any(
        (work / key).exists()
        for key in ("scene", "water", "post", "rally.blend", "frames")
    ):
        raise ValueError(
            "Untracked inputs in run directory. Pick a new --work directory."
        )
    archive = cached(SOURCE_URL, cache / f"rally-{REVISION}.tar.gz", offline)
    with tempfile.TemporaryDirectory(dir=work) as td:
        tmp = Path(td)
        unpack(archive, tmp)
        install_fonts(tmp / "scene", cache, offline)
        for name in ("scene", "water", "post"):
            (tmp / name).rename(work / name)
    marker.write_text(REVISION + "\n")
