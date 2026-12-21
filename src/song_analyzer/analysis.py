"""Batch inference and reuse of compatible results, loaded on demand."""

import hashlib
import json
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .models import REVISIONS, repositories, ensure
from .protocol import Failure, write_json
from .tasks import expand, TASKS
from .query import read


@contextmanager
def readable(path):
    import soundfile as sf

    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        sf.info(path)
    except sf.LibsndfileError:
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "decoded.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file",
                    "-i",
                    str(path.resolve()),
                    "-vn",
                    "-c:a",
                    "pcm_f32le",
                    str(wav),
                ],
                check=True,
            )
            yield wav
    else:
        yield path


def identity(audio, settings, engine):
    try:
        with audio.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as exc:
        raise Failure(3, exc) from exc
    return dict(
        sha256=sha, device=settings["device"], engine=engine, algorithm="ss2-heads-v1"
    )


def locate(root, path, signature):
    stem = path.stem if path.stem not in (".", "..") else "audio"
    key = json.dumps([str(path), signature], sort_keys=True).encode()
    suffix = hashlib.sha256(key).hexdigest()[:12]
    for index in range(100):
        name = stem if not index else f"{stem}-{suffix}"
        if index > 1:
            name += f"-{index}"
        target = root / name / "analysis.json"
        if not target.exists():
            return target, None
        try:
            previous = read(target)
            meta = previous["metadata"]
            tasks = set(meta["tasks"])
            if (
                previous["audio"]["path"] == str(path)
                and meta["signature"] == signature
                and tasks
                and tasks <= TASKS
                and expand(tasks) == tasks
                and isinstance(previous["summary"], dict)
                and isinstance(previous["audio"]["duration"], (int, float))
                and all(
                    isinstance(previous[t], list) for t in TASKS | {"bars", "downbeats"}
                )
                and all(isinstance(g, dict) and "name" in g for g in previous["genres"])
                and meta["models"] == {r: REVISIONS[r] for r in repositories(tasks)}
            ):
                return target, previous
        except (KeyError, TypeError, Failure):
            continue
    raise Failure(
        8,
        f"Incompatible results already exist. Choose another --out-dir. Left {target} unchanged.",
    )


def save(root, result):
    """Save a caller-provided result, preserving files from other sources."""
    audio = result["audio"]
    stem = Path(audio["filename"]).stem
    if stem in (".", ".."):
        stem = "audio"
    target = root / stem / "analysis.json"
    if (
        target.exists()
        and json.loads(target.read_text(encoding="utf-8")).get("audio", {}).get("path")
        != audio["path"]
    ):
        suffix = hashlib.sha256(audio["path"].encode()).hexdigest()[:12]
        target = root / f"{stem}-{suffix}" / "analysis.json"
    return write_json(target, result)


def persist(target, result):
    # Keep the previous derivative recoverable if the source is about to change.
    derivative = target.with_name("enriched.json")
    backup = None
    try:
        if derivative.is_file():
            old = read(derivative)
            if old.get("source", {}).get("path") == str(target):
                digest = hashlib.sha256(derivative.read_bytes()).hexdigest()[:12]
                backup = derivative.with_name(f"enriched.previous-{digest}.json")
                if backup.exists() and backup.read_bytes() != derivative.read_bytes():
                    raise Failure(8, f"Backup already exists at {backup}.")
                derivative.replace(backup)
        write_json(target, result)
    except (OSError, ValueError, Failure) as exc:
        if backup and backup.exists() and not derivative.exists():
            backup.replace(derivative)
        raise Failure(8, exc) from exc
    return backup


def summary(result):
    tasks = result["metadata"]["tasks"]
    return dict(
        result["summary"],
        duration=result["audio"]["duration"],
        genres=[g["name"] for g in result["genres"][:5]],
        **{
            name: len(result[key]) if task in tasks else None
            for name, key, task in [
                ("notes", "melody", "melody"),
                ("chords", "chords", "chords"),
                ("sections", "sections", "sections"),
                ("bars", "bars", "beats"),
            ]
        },
    )


class Batch:
    def __init__(self, args, settings):
        self.args = args
        self.settings = settings
        self.analyzer = None

    def load(self, tasks):
        if self.analyzer is not None and self.analyzer.tasks == tasks:
            return self.analyzer
        self.analyzer = None
        device = self.settings["device"]
        import torch

        if (device == "mps" and not torch.backends.mps.is_available()) or (
            device == "cuda" and not torch.cuda.is_available()
        ):
            raise Failure(5, f"Device {device} is unavailable. Try --device cpu.")
        root = self.settings["models-dir"]
        try:
            for repo in repositories(tasks):
                ensure(repo, self.settings["offline"], root, quiet=self.args.quiet)
            from .pipeline import Analyzer

            self.analyzer = Analyzer(
                tasks,
                device,
                self.args.engine,
                offline=True,
                profile=self.args.profile,
                models_dir=root,
            )
        except (
            OSError,
            ValueError,
            subprocess.CalledProcessError,
            RuntimeError,
        ) as exc:
            raise Failure(4, exc, models_dir=root) from exc
        return self.analyzer

    def analyze(self, path):
        args = self.args
        signature = identity(path, self.settings, args.engine)
        target, old = locate(
            (args.out_dir or Path("outputs")).resolve(), path, signature
        )
        requested = expand(args.tasks)
        existing = set(old["metadata"]["tasks"]) if old else set()
        compute = existing | requested if args.force else expand(requested - existing)
        files = {"analysis": str(target)}
        result = old
        if compute:
            try:
                with readable(path) as audio:
                    analyzer = self.load(compute)
                    try:
                        result = analyzer.analyze(audio, path)
                    except Exception as exc:
                        raise Failure(7, exc) from exc
            except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
                raise Failure(6, exc) from exc
            meta = result["metadata"]
            meta["signature"] = signature
            if existing - compute:
                from .pipeline import summarize

                for task in existing - compute:
                    result[task] = old[task]
                if "beats" in existing - compute:
                    for key in ("downbeats", "bars"):
                        result[key] = old[key]
                if "chords" in existing - compute:
                    meta["chord_stem_device"] = old["metadata"].get("chord_stem_device")
                meta["tasks"] = sorted(existing | compute)
                meta["models"].update(old["metadata"]["models"])
                summarize(result)
            backup = persist(target, result)
            if backup:
                files["previous_enriched"] = str(backup)
        cache = dict(
            hit=not compute,
            skipped=bool(args.skip_existing and not compute),
            requested_tasks=sorted(args.tasks),
            reused_tasks=sorted(existing - compute),
            computed_tasks=sorted(compute),
        )
        return (
            result,
            target,
            dict(
                files=files,
                device=signature["device"],
                tasks=sorted(requested),
                stored_tasks=result["metadata"]["tasks"],
                summary=summary(result),
                cache=cache,
            ),
        )
