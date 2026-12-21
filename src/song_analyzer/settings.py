"""Per-user settings and deterministic model lookup, independent of caller cwd."""

import json
import os
import sys
from pathlib import Path
from .protocol import Failure, write_json

DEVICES = ("cpu", "mps", "cuda")
KEYS = ("models-dir", "device", "offline")


def config_file():
    if os.getenv("SS2_CONFIG"):
        return Path(os.environ["SS2_CONFIG"]).expanduser().resolve()
    base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    if sys.platform == "win32":
        base = Path(os.getenv("APPDATA") or Path.home() / "AppData/Roaming")
    return base / "ss2/config.json"


def default_models():
    existing = Path(__file__).resolve().parents[2] / "models"
    if (existing.parent / "pyproject.toml").is_file() and (
        existing / "SheetSage2-Refined"
    ).is_dir():
        return existing, "repository"
    base = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
    if sys.platform == "darwin":
        base = Path.home() / "Library/Caches"
    elif sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
    return base / "ss2/models", "user-cache"


def validate(key, value):
    if key == "device" and value in DEVICES:
        return value
    if key == "offline" and str(value).lower() in ("true", "false"):
        return str(value).lower() == "true"
    if key == "models-dir" and isinstance(value, str) and value.strip():
        path = Path(value).expanduser().resolve()
        if not path.exists() or path.is_dir():
            return str(path)
    raise Failure(
        2,
        f"Invalid setting {key}={value}. Use device=cpu/mps/cuda, offline=true/false or models-dir=PATH.",
    )


def load():
    path = config_file()
    try:
        values = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(values, dict):
            raise ValueError("Expected a JSON object.")
        return {k: validate(k, v) for k, v in values.items()}
    except (OSError, ValueError) as exc:
        raise Failure(3, f"Could not read configuration file {path}. {exc}") from exc


def resolve(args=None):
    saved = load()
    directory, origin = default_models()
    for name, value in (
        ("config", saved.get("models-dir")),
        ("SONG_MODELS", os.getenv("SONG_MODELS")),
        ("argument", getattr(args, "models_dir", None)),
    ):
        if value:
            directory, origin = Path(value).expanduser(), name
    return {
        "models-dir": str(directory.resolve()),
        "models_source": origin,
        "device": getattr(args, "device", None) or saved.get("device", "cpu"),
        "offline": saved.get("offline", False)
        if getattr(args, "offline", None) is None
        else args.offline,
    }


def configure(args):
    path = config_file()
    if args.action == "set":
        values = load()
        values[args.key] = validate(args.key, args.value)
        try:
            write_json(path, values)
        except OSError as exc:
            raise Failure(8, exc) from exc
    effective = resolve()
    if args.action == "show":
        return dict(config_file=str(path), config=effective)
    return dict(
        config_file=str(path),
        key=args.key,
        value=effective[args.key],
        stored=load().get(args.key),
    )
