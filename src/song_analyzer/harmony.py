"""Key-relative chord spelling and progression searches on timed chord changes."""

from bisect import bisect_right
from collections import defaultdict
from itertools import pairwise

SCALES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
    "phrygian_dominant": (0, 1, 4, 5, 7, 8, 10),
}
NATURAL = dict(zip("CDEFGAB", SCALES["major"]))
ROMAN = "I II III IV V VI VII".split()
COMMON = {
    "major": [
        "I V vi IV",
        "vi IV I V",
        "ii V I",
        "I IV V I",
        "IV V iii vi",
        "I vi IV V",
        "I IV I V",
        "I V IV I",
        "IV I V vi",
        "IV V I",
        "I vi ii V",
        "I V vi iii IV I IV V",
    ],
    "minor": [
        "i VI III VII",
        "i VII VI V",
        "i VII VI VII",
        "i III VII VI",
        "i VI VII i",
        "iv V i",
        "i iv v i",
    ],
}


def degree(key, root, quality):
    """Return numeric, roman and reduced symbols. Accidentals are relative to the mode."""
    tonic, _, mode = (key or "").partition(":")
    if (
        root is None
        or mode not in SCALES
        or tonic[:1] not in NATURAL
        or tonic[1:] not in ("", "#", "b")
    ):
        return None, None, None
    offset = NATURAL[tonic[0]] + {"": 0, "#": 1, "b": -1}[tonic[1:]]
    pc = (root - offset) % 12
    scale = SCALES[mode]
    index = min(range(7), key=lambda i: (abs(pc - scale[i]), -i))
    accidental = {0: "", 1: "#", -1: "b"}[pc - scale[index]]
    q = quality or ""
    numeral = ROMAN[index]
    if q.startswith("m7-5"):
        base, suffix = numeral.lower() + "ø", "7" + q[4:]
    elif q.startswith("m"):
        base, suffix = numeral.lower(), q[1:]
    elif q.startswith("dim"):
        base, suffix = numeral.lower() + "°", q[3:]
    elif q.startswith("aug"):
        base, suffix = numeral + "+", q[3:]
    elif "sus" in q or q in ("5", "-5"):
        base, suffix = numeral + q, ""
    else:
        base, suffix = numeral, q
    return (
        accidental + str(index + 1) + (f"({q})" if q[:1].isdigit() else q),
        accidental + base + suffix,
        accidental + base,
    )


def keyed_chords(chords, keys):
    boundaries = sorted({k[t] for k in keys for t in ("start", "end")})
    starts = [k["start"] for k in keys]
    result = []
    for i, chord in enumerate(chords):
        start, end = chord["start"], chord["end"]
        cuts = [
            start,
            *boundaries[
                bisect_right(boundaries, start) : bisect_right(boundaries, end)
            ],
            end,
        ]
        for left, right in pairwise(cuts):
            if right <= left:
                continue
            j = bisect_right(starts, left) - 1
            key = keys[j]["key"] if j >= 0 and left < keys[j]["end"] else None
            numeric, roman, base = degree(key, chord["root"], chord["quality"])
            result.append(
                dict(
                    chord,
                    start=left,
                    end=right,
                    key=key,
                    degree=numeric,
                    roman=roman,
                    base=base,
                    source_index=chord.get("source_index", i),
                )
            )
    return result


def runs(chords):
    """Do not match across silence, uncovered time or modulation."""
    run = []
    for chord in chords:
        if run and (
            chord["key"] != run[-1]["key"]
            or chord["start"] != run[-1]["end"]
            or not chord["base"]
        ):
            yield run
            run = []
        if chord["base"]:
            if run and chord["base"] == run[-1]["base"]:
                run[-1]["end"] = chord["end"]
            else:
                run.append(chord.copy())
    if run:
        yield run


def progressions(chords, bars, sections):
    starts = [b["start"] for b in bars]
    section_starts = [s["start"] for s in sections]
    matches = defaultdict(list)
    for run in runs(chords):
        mode = run[0]["key"].split(":")[1]
        for i, first in enumerate(run):
            for n in range(3, min(8, len(run) - i) + 1):
                sequence = tuple(c["base"] for c in run[i : i + n])
                hits = matches[mode, sequence]
                t = first["start"]
                if hits and hits[-1]["end"] > t:
                    continue
                j = bisect_right(section_starts, t) - 1
                section = j + 1 if j >= 0 and t < sections[j]["end"] else None
                hits.append(
                    dict(
                        start=t,
                        end=run[i + n - 1]["end"],
                        bar=bisect_right(starts, t) or None,
                        section=section,
                        key=first["key"],
                    )
                )
    common, repeated = [], []
    for (mode, seq), hits in matches.items():
        item = dict(mode=mode, pattern=list(seq), count=len(hits), occurrences=hits)
        if " ".join(seq) in COMMON.get(mode, []):
            common.append(item)
        if len(hits) >= 2:
            repeated.append(item)

    def rank(item):
        return (
            -item["count"] * len(item["pattern"]),
            -len(item["pattern"]),
            item["occurrences"][0]["start"],
        )

    return {
        "repeated_total": len(repeated),
        "common": sorted(common, key=rank),
        "repeated": sorted(repeated, key=rank)[:20],
    }
