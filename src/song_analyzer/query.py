"""Read-only projections over raw and enriched song timelines."""

import math
import re
from .protocol import Failure
from .enrich import reject_constant
import json


def read(path):
    try:
        obj = json.loads(
            path.read_text(encoding="utf-8"), parse_constant=reject_constant
        )
        if (
            not isinstance(obj, dict)
            or not isinstance(obj.get("audio"), dict)
            or not str(obj.get("schema_version", "")).startswith("1.")
        ):
            raise ValueError(
                "Expected an analysis.json or enriched.json file with schema version 1.x."
            )
        return obj
    except (OSError, ValueError) as exc:
        raise Failure(3, exc) from exc


def field(obj, name):
    for part in name.split("."):
        if not isinstance(obj, dict) or part not in obj:
            raise Failure(
                2, f"Unknown field '{name}'. For derived fields, run ss2 enrich first."
            )
        obj = obj[part]
    return obj


def query(args):
    src = args.file.resolve()
    obj = read(src)
    start = args.start if args.start is not None else 0
    end = args.end if args.end is not None else math.inf
    timed = args.start is not None or args.end is not None
    if (
        not math.isfinite(start)
        or start < 0
        or end <= start
        or (args.end is not None and not math.isfinite(end))
    ):
        raise Failure(2, "Time range must satisfy 0 <= start < end.")
    if args.section_index is not None and (not args.section or args.section_index < 1):
        raise Failure(2, "--section-index requires --section and must be at least 1.")
    names = (
        [x.strip() for x in args.fields.split(",")] if args.fields is not None else []
    )
    if "" in names:
        raise Failure(2, "Field names cannot be empty.")

    def overlap(item):
        if isinstance(item, (float, int)):
            return start <= item < end
        if not isinstance(item, dict) or "start" not in item:
            raise Failure(2, "Time filters require a list of timestamped events.")
        if "end" not in item:
            return start <= item["start"] < end
        return item["start"] < end and item["end"] > start

    def timeline(name):
        items = field(obj, name)
        if name == "bars" and items and "end" not in items[0]:
            return [
                dict(
                    b,
                    number=i + 1,
                    end=items[i + 1]["start"]
                    if i + 1 < len(items)
                    else obj["audio"]["duration"],
                )
                for i, b in enumerate(items)
            ]
        return items

    if args.section is not None or args.bars is not None:
        if args.section is not None:
            rows = [s for s in timeline("sections") if s["label"] == args.section]
            if args.section_index:
                rows = rows[args.section_index - 1 : args.section_index]
        else:
            match = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?", args.bars)
            if not match:
                raise Failure(
                    2, "--bars expects a positive integer or a range such as 1-4."
                )
            first, last = int(match[1]), int(match[2] or match[1])
            if last < first:
                raise Failure(
                    2, "The last bar must be greater than or equal to the first."
                )
            rows = timeline("bars")[first - 1 : last]
        if timed:
            rows = [x for x in rows if overlap(x)]
        data = [
            {n: field(row, n) for n in names} if names else row
            for row in rows[: args.top]
        ]
    else:
        if not names:
            if timed:
                names = [
                    k
                    for k in (
                        "beats",
                        "downbeats",
                        "bars",
                        "keys",
                        "sections",
                        "chords",
                        "melody",
                    )
                    if isinstance(obj.get(k), list)
                ]
            elif "summary" in obj:
                names = ["summary"]
            else:
                names = ["audio", "structure", "rhythm", "genres.top"]
        data = {}
        for name in names:
            value = timeline(name) if timed and name == "bars" else field(obj, name)
            if timed:
                if not isinstance(value, list) or name in (
                    "genres",
                    "melody.intervals",
                ):
                    raise Failure(2, f"Field '{name}' does not support time filters.")
                value = [item for item in value if overlap(item)]
            data[name] = value[: args.top] if isinstance(value, list) else value
    return dict(input=str(src), data=data)
