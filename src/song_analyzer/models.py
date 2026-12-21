"""Pinned model snapshots. Only download files used by the independent heads."""

import hashlib
import json
import os
import sys
import shutil
from .settings import resolve
from .protocol import Failure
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


def folder(repo, models_dir=None):
    return Path(models_dir or resolve()["models-dir"]) / repo / REVISIONS[repo]


def repositories(tasks):
    return [SHEET] + [
        repo for task, repo in (("genres", GENRES), ("chords", CHORDS)) if task in tasks
    ]


def valid(path, size, digest, verify):
    if not path.is_file() or path.stat().st_size != size:
        return False
    if not verify:
        return True
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def ensure(repo, offline=False, models_dir=None, *, verify=False, quiet=False):
    manifest = json.loads(Path(__file__).with_name("weights.json").read_text())
    for name in [*FILES[repo], "config.json"]:
        path = folder(repo, models_dir) / name
        size, digest = manifest[f"{repo}/{name}"]
        if valid(path, size, digest, verify):
            continue
        if offline:
            raise FileNotFoundError(
                f"Missing or invalid model file {path}. Run ss2 models download."
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        url = (
            f"https://huggingface.co/anime-song/{repo}/resolve/{REVISIONS[repo]}/{name}"
        )
        if not quiet:
            print(f"Downloading {repo}/{name}", file=sys.stderr, flush=True)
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
                raise ValueError(f"Model verification failed for {name}.")
            # Replace only after verifying the complete download.
            os.replace(tmp, path)
    return folder(repo, models_dir)


def check(args, settings):
    action = getattr(args, "action", "status")
    root = settings["models-dir"]
    manifest = json.loads(Path(__file__).with_name("weights.json").read_text())
    models = []
    for repo in repositories(args.tasks):
        path = folder(repo, root)
        item = dict(name=repo, revision=REVISIONS[repo], path=str(path))
        if action == "download":
            try:
                ensure(repo, settings["offline"], root, verify=True, quiet=args.quiet)
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                raise Failure(4, exc, models_dir=root) from exc
        if action != "list":
            bad = [
                name
                for name in [*FILES[repo], "config.json"]
                if not valid(
                    path / name, *manifest[f"{repo}/{name}"], action == "verify"
                )
            ]
            item.update(ready=not bad, missing_or_invalid=bad)
        models.append(item)
    result = dict(
        models_dir=root, models_source=settings["models_source"], models=models
    )
    if action == "list":
        return result
    result["ready"] = all(m["ready"] for m in models)
    if args.command == "doctor":
        try:
            import torch
        except (ImportError, OSError) as exc:
            raise Failure(
                1, exc, ready=False, **{k: v for k, v in result.items() if k != "ready"}
            ) from exc
        devices = dict(
            cpu=True,
            mps=torch.backends.mps.is_available(),
            cuda=torch.cuda.is_available(),
        )
        result.update(
            python=sys.version.split()[0],
            torch=str(torch.__version__),
            devices=devices,
            device=settings["device"],
            recommended_device=next(d for d in ("cuda", "mps", "cpu") if devices[d]),
            dependencies={k: shutil.which(k) for k in ("ffmpeg", "curl")},
            offline=settings["offline"],
        )
        if not devices[settings["device"]]:
            result["ready"] = False
            raise Failure(5, f"Device {settings['device']} is unavailable.", **result)
    if not result["ready"]:
        raise Failure(
            4,
            "Model files are missing or invalid. Check the model directory or run ss2 models download.",
            **result,
        )
    return result
