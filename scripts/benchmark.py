"""Run local audio repeatedly in one process and validate outputs, offline."""

import argparse
import json
import resource
import sys
from pathlib import Path

from song_analyzer.cli import readable, save
from song_analyzer.pipeline import Analyzer, TASKS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--device", choices=["cpu", "mps"], default="cpu")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, default=Path("outputs/bench"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    model = Analyzer(TASKS, args.device, "shared", offline=True, profile=True)
    for run in range(args.repeat):
        for path in args.files:
            with readable(path) as audio:
                result = model.analyze(audio, path)
            meta = result["metadata"]
            stats = meta["profile"]["song"]
            target = save(args.out_dir / args.device / str(run + 1), result)
            print(
                json.dumps(
                    dict(
                        run=run + 1,
                        file=path.name,
                        device=args.device,
                        seconds=meta["seconds"],
                        calls=meta["encoder_calls"],
                        rss_after_mib=model.profile.rss(),
                        peak_rss_mib=stats["peak_rss_mib"],
                        driver_peak_mib=stats.get("peak_mps_driver_mib"),
                    ),
                    ensure_ascii=False,
                ),
                flush=True,
            )
            if run:
                reference = json.loads(
                    (
                        args.out_dir
                        / args.device
                        / "1"
                        / target.parent.name
                        / target.name
                    ).read_text()
                )
                candidate = json.loads(target.read_text())
                changed = [
                    k
                    for k in reference
                    if k != "metadata" and reference[k] != candidate[k]
                ]
                if changed:
                    raise RuntimeError(f"{path}: changed outputs {changed}")
            del result
        maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(
            "Process peak RSS MiB",
            round(maximum / (2**20 if sys.platform == "darwin" else 1024), 2),
            flush=True,
        )


if __name__ == "__main__":
    main()
