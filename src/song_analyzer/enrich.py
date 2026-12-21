"""Offline postprocessing of ss2 analysis.json. No inference dependencies."""

import hashlib
import json
import math
import os
import tempfile
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from statistics import mean, median, pstdev

from .genres_zh import LABELS
from .harmony import keyed_chords, progressions

NOTES = "C C# D D# E F F# G G# A A# B".split()
FIELDS = ("beats", "bars", "keys", "chords", "sections", "melody", "genres")


def rounded(value):
    return round(value, 6)


def note(midi):
    return {"midi": midi, "name": NOTES[midi % 12] + str(midi // 12 - 1)}


def pitch_stats(notes):
    pitches = [n["pitch"] for n in notes]
    return dict(
        note_count=len(notes),
        lowest=note(min(pitches)) if pitches else None,
        highest=note(max(pitches)) if pitches else None,
        range_semitones=max(pitches) - min(pitches) if pitches else None,
        mean_midi=rounded(mean(pitches)) if pitches else None,
    )


def melody(notes):
    intervals = Counter(b["pitch"] - a["pitch"] for a, b in pairwise(notes))
    total = sum(intervals.values())
    counts = {
        "up": sum(v for k, v in intervals.items() if k > 0),
        "down": sum(v for k, v in intervals.items() if k < 0),
        "same": intervals[0],
        "step": sum(v for k, v in intervals.items() if 1 <= abs(k) <= 2),
        "leap": sum(v for k, v in intervals.items() if abs(k) >= 3),
    }
    return dict(
        **pitch_stats(notes),
        tracks={
            name: pitch_stats([n for n in notes if n.get("track") == track])
            for track, name in enumerate(("vocal", "instrumental"))
        },
        interval_count=total,
        intervals={str(k): v for k, v in sorted(intervals.items())},
        motion={
            k: dict(count=v, ratio=rounded(v / total) if total else None)
            for k, v in counts.items()
        },
    )


def rhythm(gaps):
    speeds = [60 / x for x in gaps]
    std = pstdev(speeds) if len(speeds) >= 2 else None
    return dict(
        interval_count=len(gaps),
        bpm=round(60 / median(gaps), 2) if gaps else None,
        bpm_min=round(min(speeds), 2) if speeds else None,
        bpm_max=round(max(speeds), 2) if speeds else None,
        bpm_std=rounded(std) if std is not None else None,
        coefficient_of_variation=rounded(std / mean(speeds))
        if std is not None
        else None,
    )


def clips(events, start, end):
    for e in events:
        if e["start"] >= end:
            break
        if e["end"] > start:
            yield dict(e, start=max(start, e["start"]), end=min(end, e["end"]))


def dominant(events, field, start, end):
    durations = Counter()
    for e in clips(events, start, end):
        if e.get(field):
            durations[e[field]] += e["end"] - e["start"]
    return max(durations, key=durations.get, default=None)


def number(v):
    if type(v) not in (float, int) or not math.isfinite(v):
        raise ValueError(f"Invalid numeric value {v!r}")
    return v


def normalized(data):
    if not isinstance(data, dict) or not str(data.get("schema_version", "")).startswith(
        "1."
    ):
        raise ValueError("Expected an original analysis with schema_version 1.x.")
    if not any(field in data for field in FIELDS):
        raise ValueError("The analysis contains no task fields.")
    duration = number(data["audio"]["duration"])
    if (
        duration <= 0
        or not isinstance(data["audio"]["filename"], str)
        or not data["audio"]["filename"]
    ):
        raise ValueError("Invalid audio duration or filename.")
    result = {}
    for field in FIELDS:
        rows = data.get(field, [])
        if not isinstance(rows, list):
            raise ValueError(f"{field} must be an array.")
        if field == "beats":
            result[field] = sorted({t for t in map(number, rows) if 0 <= t <= duration})
            continue
        if field == "genres":
            for g in rows:
                if not 0 <= number(g["score"]) <= 1 or not isinstance(g["name"], str):
                    raise ValueError("Invalid genre name or score.")
            result[field] = sorted(rows, key=lambda g: -g["score"])
            continue
        clean = []
        for index, row in enumerate(rows):
            start = max(0, number(row["start"]))
            if field == "bars":
                if start < duration:
                    clean.append(dict(row, start=start))
                continue
            end = min(duration, number(row["end"]))
            if end <= start:
                continue
            if field == "melody" and (
                type(row["pitch"]) is not int or not 0 <= row["pitch"] <= 127
            ):
                raise ValueError("MIDI pitch is out of range.")
            if (
                field == "chords"
                and row["root"] is not None
                and (type(row["root"]) is not int or not 0 <= row["root"] < 12)
            ):
                raise ValueError("Chord root is out of range.")
            if field == "chords":
                row = dict(row, source_index=index)
            clean.append(dict(row, start=start, end=end))
        result[field] = sorted(clean, key=lambda x: x["start"])
        if field == "bars" and len({b["start"] for b in clean}) != len(clean):
            raise ValueError("Duplicate bar start time.")
        if field in ("keys", "sections", "chords") and any(
            a["end"] > b["start"] for a, b in pairwise(result[field])
        ):
            raise ValueError(f"Overlapping intervals in {field}.")
    return result


def enrich(data, source="", top=5, threshold=0.5):
    if top < 1 or not 0 <= threshold <= 1:
        raise ValueError("Invalid genre count or score threshold.")
    rows = normalized(data)
    duration = data["audio"]["duration"]
    keys = rows["keys"]
    chords = keyed_chords(rows["chords"], keys)
    # Beat units can change inside a section. Convert each interval before aggregation.
    starts = [bar["start"] for bar in rows["bars"]]
    times, gaps, quarters = [], [], []
    for a, b in pairwise(rows["beats"]):
        midpoint = (a + b) / 2
        times.append(midpoint)
        gaps.append(b - a)
        i = bisect_right(starts, midpoint) - 1
        unit = rows["bars"][i].get("unit") if i >= 0 else None
        quarters.append(
            (b - a) * unit / 4 if unit in (1, 2, 4, 8, 16, 32, 64) else None
        )

    def local(start, end):
        span = slice(bisect_left(times, start), bisect_left(times, end))
        raw = rhythm(gaps[span])
        raw["quarter_note"] = rhythm([x for x in quarters[span] if x is not None])
        return raw

    bars = []
    for i, bar in enumerate(rows["bars"]):
        start = bar["start"]
        end = rows["bars"][i + 1]["start"] if i + 1 < len(rows["bars"]) else duration
        fragments = list(clips(chords, start, end))
        # Hide frame-grid spillover in the compact view only.
        display = [
            c["symbol"]
            for c in fragments
            if c["end"] - c["start"] >= 0.04 or (c["start"] > start and c["end"] < end)
        ]
        speed = local(start, end)
        bars.append(
            dict(
                bar,
                number=i + 1,
                end=end,
                key=dominant(keys, "key", start, end),
                bpm=speed["bpm"],
                quarter_note_bpm=speed["quarter_note"]["bpm"],
                chords=fragments,
                symbols=display or [c["symbol"] for c in fragments],
            )
        )
    sections = []
    totals = defaultdict(lambda: dict(count=0, duration=0))
    for i, section in enumerate(rows["sections"], 1):
        start, end, label = section["start"], section["end"], section["label"]
        entry = totals[label]
        entry["count"] += 1
        entry["duration"] += end - start
        own = [b["number"] for b in bars if start <= b["start"] < end]
        progression = list(clips(chords, start, end))
        notes = [n for n in rows["melody"] if start <= n["start"] < end]
        sections.append(
            dict(
                number=i,
                label=label,
                index=entry["count"],
                start=start,
                end=end,
                duration=rounded(end - start),
                ratio=rounded((end - start) / duration),
                model_bars=section.get("bars"),
                bar_count=len(own),
                bar_numbers=own,
                key=dominant(keys, "key", start, end),
                meter=dominant(bars, "meter", start, end),
                rhythm=local(start, end),
                melody=melody(notes),
                chord_progression=[c["symbol"] for c in progression],
                roman_numerals=[c["roman"] for c in progression],
                degrees=[c["degree"] for c in progression],
            )
        )
    covered = sum(t["duration"] for t in totals.values())
    for item in totals.values():
        item["ratio"] = rounded(item["duration"] / duration)
        item["duration"] = rounded(item["duration"])
    tags = [dict(g, name_zh=LABELS.get(g["name"], g["name"])) for g in rows["genres"]]
    return dict(
        schema_version="1.0",
        source=dict(
            path=source,
            schema_version=data["schema_version"],
            missing=[field for field in FIELDS if not rows[field]],
        ),
        audio=data["audio"],
        bars=bars,
        chords=chords,
        sections=sections,
        structure=dict(
            sequence=[s["label"] for s in sections],
            by_label=dict(totals),
            unassigned_note_count=len(rows["melody"])
            - sum(s["melody"]["note_count"] for s in sections),
            covered_seconds=rounded(covered),
            uncovered_seconds=rounded(duration - covered),
            first_chorus=next(
                (s["start"] for s in sections if s["label"] == "chorus"), None
            ),
        ),
        melody=melody(rows["melody"]),
        rhythm=local(0, duration),
        harmony=progressions(chords, bars, sections),
        genres=dict(
            all=tags,
            top=tags[:top],
            threshold=threshold,
            selected=[g for g in tags if g["score"] >= threshold],
        ),
    )


def write_result(path, result, root):
    folder = path.parent if root is None else root / (path.parent.name or path.stem)
    target = folder / "enriched.json"
    source = str(path)
    if (
        target.exists()
        and json.loads(target.read_text(encoding="utf-8")).get("source", {}).get("path")
        != source
    ):
        suffix = hashlib.sha256(source.encode()).hexdigest()[:12]
        target = (
            folder.parent / f"{folder.name}-{suffix}" / "enriched.json"
            if root is not None
            else folder / f"enriched-{suffix}.json"
        )
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if (
            previous.get("source", {}).get("path") != source
            or "harmony" not in previous
        ):
            raise ValueError(f"Output file is already in use: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp) / target.name
        staging.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        os.replace(staging, target)
    return target


def reject_constant(token):
    raise ValueError(f"Invalid JSON number {token}")
