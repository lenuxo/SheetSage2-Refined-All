"""Pinned model snapshots. Only download files used by the independent heads."""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

SHEET = "SheetSage2-Refined"
GENRES = "Tsumugi-Genres"
CHORDS = "Tsumugi-Chords"
REVISIONS = {
    SHEET: "5e9c494941b8c0bb322d9f17f365a6f886d5e562",
    GENRES: "670f0beb5cf8d48c22bb9c493c46d29339cd9314",
    CHORDS: "a6731e1eea7353773188421702ff67049a84ce7a",
}
FILES = {
    SHEET: ["sheetsage2/model.safetensors"]
    + [
        f"heads/{name}.safetensors"
        for name in (
            "beat-v7u",
            "melody-m4",
            "key-k10",
            "chord-detail-c3",
            "section-s3",
        )
    ],
    GENRES: ["genres.safetensors"],
    CHORDS: ["chord-model.safetensors", "semi_tables.npz", "chord_lm.npz"],
}


def folder(repo):
    return Path(os.getenv("SONG_MODELS", "models")) / repo / REVISIONS[repo]


def ensure(repo, offline=False):
    manifest = json.loads(Path(__file__).with_name("weights.json").read_text())
    for name in [*FILES[repo], "config.json"]:
        path = folder(repo) / name
        size, digest = manifest[f"{repo}/{name}"]
        if path.is_file() and path.stat().st_size == size:
            continue
        if offline:
            raise FileNotFoundError(f"缺少 {path}，请执行 song-analyze models download")
        path.parent.mkdir(parents=True, exist_ok=True)
        url = (
            f"https://huggingface.co/anime-song/{repo}/resolve/{REVISIONS[repo]}/{name}"
        )
        print(f"下载 {repo}/{name}", flush=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as stage:
            tmp = Path(stage) / "weights"
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--connect-timeout",
                    "20",
                    "-o",
                    str(tmp),
                    url,
                ],
                check=True,
            )
            with tmp.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if tmp.stat().st_size != size or actual != digest:
                raise ValueError(f"模型文件校验失败 {name}")
            # Replace only after verifying the complete download.
            os.replace(tmp, path)
    return folder(repo)
