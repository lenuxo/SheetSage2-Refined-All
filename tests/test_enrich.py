import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from song_analyzer.cli import main
from song_analyzer.enrich import enrich
from song_analyzer.genres_zh import LABELS
from song_analyzer.harmony import degree


def song(**kwargs):
    return dict(
        schema_version="1.0", audio=dict(filename="曲.mp3", duration=8), **kwargs
    )


def chord(start, end, root=0, q="", symbol="C"):
    return dict(start=start, end=end, root=root, quality=q, symbol=symbol, bass=root)


class EnrichTests(unittest.TestCase):
    def test_degrees(self):
        self.assertEqual(degree("Eb:major", 10, "7")[:2], ("5(7)", "V7"))
        self.assertEqual(degree("B:minor", 2, "")[1], "III")
        self.assertEqual(degree("B:minor", 11, "m7")[1], "i7")
        self.assertEqual(degree("C:major", 10, "")[1], "bVII")
        self.assertEqual(degree("C:major", 7, "sus4")[1], "Vsus4")
        self.assertEqual(degree("C:major", 11, "m7-5")[1], "viiø7")
        self.assertEqual(degree("C:major", 11, "dim7")[1], "vii°7")
        self.assertEqual(degree("C:major", 0, "aug")[1], "I+")
        self.assertIsNone(degree("D:unknown", 2, "")[1])

    def test_modulation_and_bar_clipping(self):
        c = chord(0, 6, symbol="C/E")
        c["bass"] = 4
        data = song(
            bars=[dict(start=1), dict(start=4)],
            keys=[
                dict(start=0, end=3, key="C:major"),
                dict(start=3, end=8, key="G:major"),
            ],
            chords=[chord(6, 8, None, None, "N"), c],
        )
        result = enrich(data)
        self.assertEqual([c["roman"] for c in result["chords"]], ["I", "IV", None])
        self.assertEqual(result["chords"][0]["source_index"], 1)
        self.assertEqual(result["chords"][0]["start"], 0)
        self.assertEqual(result["bars"][0]["chords"][0]["start"], 1)
        self.assertEqual(result["bars"][1]["chords"][0]["bass"], 4)
        self.assertEqual(result["bars"][1]["symbols"], ["C/E", "N"])

    def test_progressions(self):
        data = song(
            keys=[dict(key="C:major", start=0, end=8)],
            chords=[
                chord(i, i + 1, *v)
                for i, v in enumerate(
                    [(0, "", "C"), (7, "7", "G7"), (9, "m", "Am"), (5, "", "F")] * 2
                )
            ],
        )
        d = enrich(data)
        self.assertEqual(
            [x["degree"] for x in d["chords"][:4]], ["1", "5(7)", "6m", "4"]
        )
        hit = d["harmony"]["common"][0]
        self.assertEqual(hit["pattern"], ["I", "V", "vi", "IV"])
        self.assertEqual(hit["count"], 2)
        self.assertIn(hit, d["harmony"]["repeated"])
        data["chords"][1] = chord(1, 2, None, None, "N")
        data["chords"][5]["start"] = 5.5
        self.assertFalse(
            any(
                x["pattern"] == hit["pattern"]
                for x in enrich(data)["harmony"]["common"]
            )
        )

    def test_partial_and_invalid(self):
        d = enrich(song(chords=[chord(0, 2)]))
        self.assertIsNone(d["chords"][0]["roman"])
        self.assertIsNone(d["melody"]["lowest"])
        self.assertIsNone(d["rhythm"]["bpm"])
        self.assertIn("keys", d["source"]["missing"])
        with self.assertRaises(ValueError):
            enrich(song(beats=[float("nan")]))
        with self.assertRaises(ValueError):
            enrich(song(melody=[dict(start=1, end=2, pitch=140)]))
        with self.assertRaises(ValueError):
            enrich(dict(song(beats=[]), schema_version="2.0"))

    def test_sections_motion_and_tempo(self):
        d = enrich(
            song(
                beats=[i / 2 for i in range(17)],
                melody=[
                    dict(start=t, end=t + 0.6, pitch=p, track=0)
                    for t, p in [(0, 60), (3.5, 62), (4, 62), (6, 55)]
                ],
                sections=[
                    dict(start=0, end=4, label="chorus"),
                    dict(start=4, end=8, label="chorus"),
                ],
            )
        )
        self.assertEqual(d["melody"]["lowest"]["name"], "G3")
        self.assertEqual(d["melody"]["range_semitones"], 7)
        self.assertEqual(d["melody"]["intervals"], {"2": 1, "0": 1, "-7": 1})
        for k in ("up", "same", "down", "step", "leap"):
            self.assertEqual(d["melody"]["motion"][k]["count"], 1)
        self.assertEqual(d["structure"]["first_chorus"], 0)
        self.assertEqual(d["structure"]["by_label"]["chorus"]["ratio"], 1)
        self.assertEqual(d["sections"][1]["index"], 2)
        for s in d["sections"]:
            self.assertEqual(s["melody"]["note_count"], 2)
            self.assertEqual(s["rhythm"]["bpm"], 120)
            self.assertEqual(s["rhythm"]["coefficient_of_variation"], 0)

    def test_mixed_beat_units(self):
        d = enrich(
            song(
                beats=[0, 0.25, 0.5, 0.75, 1, 1.5, 2],
                bars=[dict(start=0, unit=8), dict(start=1, unit=4)],
            )
        )
        self.assertEqual([b["bpm"] for b in d["bars"]], [240, 120])
        self.assertEqual([b["quarter_note_bpm"] for b in d["bars"]], [120, 120])
        self.assertEqual(d["rhythm"]["quarter_note"]["bpm_std"], 0)

    def test_genres(self):
        self.assertEqual(len(LABELS), 137)
        result = enrich(
            song(
                genres=[
                    dict(id=1, name="other", score=0.2),
                    dict(id=13, name="rock", score=0.5),
                ]
            ),
            top=1,
        )
        g = result["genres"]
        self.assertEqual(g["top"], g["selected"])
        self.assertEqual(g["top"][0]["name_zh"], "摇滚")
        self.assertEqual(g["all"][1]["name_zh"], "other")

    def test_batch_and_offline(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()),
        ):
            root = Path(tmp)
            files = [root / key / "same" / "analysis.json" for key in ("bad", "a", "b")]
            for file in files:
                file.parent.mkdir(parents=True)
                file.write_text(json.dumps(song(beats=[0, 1])))
            files[0].write_text("{")
            argv = ["enrich", str(root), str(files[1]), "--out-dir", str(root / "out")]
            self.assertEqual(main(argv), 9)
            outputs = list((root / "out").glob("*/enriched.json"))
            self.assertEqual(len(outputs), 2)
            before = [p.read_bytes() for p in outputs]
            self.assertEqual(main(argv), 9)
            self.assertEqual(before, [p.read_bytes() for p in outputs])
            with self.assertRaises(SystemExit):
                main(["enrich", str(root), "--threshold", "1.2"])
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    'import sys;from song_analyzer.cli import main;assert main(sys.argv[1:])==0;assert "torch" not in sys.modules',
                    "enrich",
                    str(files[1]),
                ],
                check=True,
                capture_output=True,
            )
            self.assertTrue(files[1].with_name("enriched.json").exists())


@unittest.skipUnless(os.getenv("SONG_BENCH_DIR"), "requires phase four recordings")
class RealEnrichTests(unittest.TestCase):
    def test_cpu_mps(self):
        base = Path(os.environ["SONG_BENCH_DIR"])
        files = list((base / "cpu" / "1").glob("*/analysis.json"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(song=path.parent.name):
                digest = hashlib.sha256(path.read_bytes()).digest()
                raw = json.loads(path.read_text())
                cpu = enrich(raw)
                gpu = enrich(
                    json.loads(
                        (base / "mps" / "1" / path.parent.name / path.name).read_text()
                    )
                )
                self.assertEqual(len(cpu["bars"]), len(raw["bars"]))
                self.assertEqual(len(cpu["sections"]), len(raw["sections"]))
                self.assertEqual(cpu["melody"]["note_count"], len(raw["melody"]))
                self.assertEqual(
                    sum(s["melody"]["note_count"] for s in cpu["sections"])
                    + cpu["structure"]["unassigned_note_count"],
                    len(raw["melody"]),
                )
                self.assertEqual({g["name"] for g in cpu["genres"]["all"]}, set(LABELS))
                for key in cpu.keys() - {"genres"}:
                    self.assertTrue(cpu[key] == gpu[key], key)
                first = cpu["bars"][0]["start"]
                self.assertAlmostEqual(
                    sum(
                        c["end"] - c["start"] for b in cpu["bars"] for c in b["chords"]
                    ),
                    sum(
                        max(0, c["end"] - max(first, c["start"])) for c in raw["chords"]
                    ),
                )
                for bar in cpu["bars"]:
                    self.assertTrue(
                        all(
                            bar["start"] <= c["start"] < c["end"] <= bar["end"]
                            for c in bar["chords"]
                        )
                    )
                if raw["audio"]["duration"] > 300:
                    self.assertTrue(
                        any(c["end"] > 300 for b in cpu["bars"] for c in b["chords"])
                    )
                self.assertEqual(digest, hashlib.sha256(path.read_bytes()).digest())
