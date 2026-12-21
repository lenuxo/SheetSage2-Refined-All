import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import soundfile as sf
import torch

from .models import FILES, ensure
from .pipeline import Analyzer, TASKS

EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".aiff", ".aac", ".opus"}


@contextmanager
def readable(path):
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


def save(root, result):
    audio = result["audio"]
    stem = Path(audio["filename"]).stem
    if stem in (".", ".."):
        stem = "audio"
    target = root / stem / "analysis.json"
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous.get("audio", {}).get("path") != audio["path"]:
            suffix = hashlib.sha256(audio["path"].encode()).hexdigest()[:12]
            target = root / f"{stem}-{suffix}" / "analysis.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
        default=lambda x: x.item(),
    )
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(text.encode("utf-8"))
    os.replace(tmp.name, target)
    return target


def doctor():
    print(
        "Python",
        sys.version.split()[0],
        "Torch",
        torch.__version__,
        "MPS",
        torch.backends.mps.is_available(),
        "CUDA",
        torch.cuda.is_available(),
    )
    print("FFmpeg", shutil.which("ffmpeg"), "curl", shutil.which("curl"))
    for repo in FILES:
        try:
            print(repo, "OK", ensure(repo, True))
        except FileNotFoundError as exc:
            print(exc)


def main():
    parser = argparse.ArgumentParser(
        description="本地歌曲分析 | doctor | models download"
    )
    parser.add_argument("inputs", nargs="+", help="文件、目录或管理命令")
    parser.add_argument(
        "--tasks",
        default=",".join(sorted(TASKS)),
        help="逗号分隔 " + ", ".join(sorted(TASKS)),
    )
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=Path("outputs"))
    parser.add_argument("--device", choices=["cpu", "mps", "cuda"], default="cpu")
    parser.add_argument("--engine", choices=["baseline", "shared"], default="shared")
    args = parser.parse_args()
    if args.inputs == ["doctor"]:
        return doctor()
    tasks = set(args.tasks.split(","))
    if tasks - TASKS:
        parser.error(f"未知任务 {tasks - TASKS}")
    try:
        if args.inputs == ["models", "download"]:
            for repo in FILES:
                print(ensure(repo, args.offline))
            return 0
        if args.device == "mps" and not torch.backends.mps.is_available():
            raise RuntimeError("MPS 不可用，请检查运行环境或使用 --device cpu")
        if args.device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA 不可用，请使用 --device cpu")
        analyzer = None
        failed = False
        for source in map(Path, args.inputs):
            paths = (
                sorted(
                    p
                    for p in source.rglob("*")
                    if p.is_file() and p.suffix.lower() in EXTENSIONS
                )
                if source.is_dir()
                else [source]
            )
            if not paths:
                print(f"{source} 未找到音频", file=sys.stderr)
                failed = True
            for path in paths:
                try:
                    with readable(path) as audio:
                        if analyzer is None:
                            analyzer = Analyzer(
                                tasks, args.device, args.engine, args.offline
                            )
                        result = analyzer.analyze(audio, path)
                    target = save(args.out_dir, result)
                    tags = ", ".join(g["name"] for g in result["genres"][:5])
                    summary = result["summary"]
                    details = []
                    if summary["bpm"]:
                        details.append(f"{summary['bpm']} BPM")
                    details.extend([summary["key"], summary["time_signature"], tags])
                    print(
                        path,
                        " · ".join(filter(None, details)),
                        f"{result['metadata']['seconds']}s",
                        target,
                    )
                except subprocess.CalledProcessError as exc:
                    print(
                        f"{path} {exc.cmd[0]} 执行失败，退出码 {exc.returncode}",
                        file=sys.stderr,
                    )
                    failed = True
                except Exception as exc:
                    print(f"{path} 分析失败 {exc}", file=sys.stderr)
                    failed = True
        return int(failed)
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 1
