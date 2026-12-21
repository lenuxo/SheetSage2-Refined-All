"""ss2 terminal entry point. Inference dependencies are loaded only on a cache miss."""

import sys
import time
from pathlib import Path
from .arguments import EXTENSIONS, VERSION, parse_args
from .analysis import Batch, readable as readable, save as save
from .enrich import enrich, write_result
from .models import check
from .protocol import Failure, emit, envelope
from .query import query, read
from .settings import configure, resolve


def inputs(args):
    seen = set()
    for src in map(Path, args.inputs):
        if src.is_dir():
            files = sorted(
                p
                for p in src.rglob("*")
                if p.is_file()
                and (
                    p.name == "analysis.json"
                    if args.command == "enrich"
                    else p.suffix.lower() in EXTENSIONS
                )
            )
        else:
            files = [src]
        for p in files or [src]:
            path = p.resolve()
            if path not in seen:
                seen.add(path)
                yield path


def process(path, args, batch):
    if not path.is_file():
        raise Failure(
            3, f"Input not found or directory contains no matching files: {path}"
        )
    if batch:
        data, source, details = batch.analyze(path)
        if not args.enrich:
            return details
    else:
        source = path
        data = read(path)
        details = {"files": {"analysis": str(path)}}
    try:
        enriched = enrich(
            data, str(source), getattr(args, "top", 5), getattr(args, "threshold", 0.5)
        )
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise Failure(3, exc, **details) from exc
    try:
        target = write_result(source, enriched, None if batch else args.out_dir)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise Failure(8, exc, **details) from exc
    details["files"]["enriched"] = str(target.resolve())
    m = enriched["melody"]
    patterns = enriched["harmony"]["repeated"]
    details.setdefault("summary", {}).update(
        range=f"{m['lowest']['name']}–{m['highest']['name']}"
        if m["note_count"]
        else None,
        repeat=("–".join(patterns[0]["pattern"]) + f" × {patterns[0]['count']}")
        if patterns
        else None,
        bars=len(enriched["bars"]),
        sections=len(enriched["sections"]),
    )
    details["missing"] = enriched["source"]["missing"]
    return details


def run_files(args):
    batch = None if args.command == "enrich" else Batch(args, resolve(args))
    records = []
    codes = set()
    count = ok = 0
    for path in inputs(args):
        count += 1
        if (args.progress or args.verbose) and not args.quiet:
            print(f"[{count}] {path}", file=sys.stderr, flush=True)
        start = time.perf_counter()
        try:
            payload = process(path, args, batch)
            status = 0
            ok += 1
        except Failure as exc:
            status, payload = exc.status, exc.payload()
        except Exception as exc:
            status, payload = 1, Failure(1, exc).payload()
        codes.add(status)
        record = envelope(
            args.command,
            status,
            input=str(path),
            elapsed_seconds=round(time.perf_counter() - start, 4),
            **payload,
        )
        if args.verbose:
            print(f"{status=} cache={payload.get('cache')}", file=sys.stderr)
        if args.json:
            records.append(record)
        else:
            emit(record, args.jsonl, args.quiet)
    status = next(iter(codes)) if len(codes) == 1 else (9 if ok else 1)
    if args.json:
        if count == 1 and len(args.inputs) == 1 and not Path(args.inputs[0]).is_dir():
            emit(records[0], True)
        else:
            fields = dict(results=records, total=count, succeeded=ok, failed=count - ok)
            if status:
                fields.update(
                    Failure(
                        status, f"Failed to process {count - ok} of {count} inputs."
                    ).payload()
                )
            emit(envelope(args.command, status, **fields), True)
    return status


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    machine = bool({"--json", "--jsonl"} & set(argv))
    command = next((a for a in argv if not a.startswith("-")), "ss2")
    try:
        args = parse_args(argv, cli=True)
        command = args.command
        if hasattr(args, "action"):
            command += " " + args.action
        if hasattr(args, "inputs"):
            return run_files(args)
        if command == "help":
            payload = dict(help=args.help)
        elif command == "version":
            payload = dict(version=VERSION)
        elif command == "query":
            payload = query(args)
        elif args.command == "config":
            payload = configure(args)
        else:
            payload = check(args, resolve(args))
        if command == "doctor":
            payload["version"] = VERSION
        emit(envelope(command, **payload), machine, args.quiet)
        return 0
    except Failure as exc:
        status, details = exc.status, exc.payload()
    except (OSError, TypeError, ValueError, KeyError, IndexError) as exc:
        status, details = 3, Failure(3, exc).payload()
    except Exception as exc:
        status, details = 1, Failure(1, exc).payload()
    if command == "doctor":
        details["version"] = VERSION
    emit(envelope(command, status, **details), machine)
    return status
