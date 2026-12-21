"""Validate stored full-song benchmark results without redistributing any audio."""

import json
import math
import os
import unittest
from pathlib import Path


@unittest.skipUnless(
    os.getenv("SONG_BENCH_DIR"), "requires CPU and MPS benchmark outputs"
)
class RecordingTests(unittest.TestCase):
    def test_recordings(self):
        root = Path(os.environ["SONG_BENCH_DIR"])
        files = list((root / "cpu" / "1").glob("*/analysis.json"))
        self.assertTrue(files, "missing CPU reference files")
        windows = set()
        for path in files:
            with self.subTest(song=path.parent.name):
                cpu = json.loads(path.read_text(encoding="utf-8"))
                gpu = json.loads(
                    (root / "mps" / "1" / path.parent.name / path.name).read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(cpu["audio"], gpu["audio"])
                duration = cpu["audio"]["duration"]
                expected = math.ceil(round(duration * 24000) / (300 * 24000))
                windows.add(expected)
                for data, device in [(cpu, "cpu"), (gpu, "mps")]:
                    meta = data["metadata"]
                    self.assertEqual(meta["device"], device)
                    self.assertEqual(meta["encoder_calls"], expected)
                    self.assertEqual(meta["profile"]["encoder"]["calls"], expected)
                    self.assertEqual(len(data["genres"]), 137)
                    self.assertTrue(all(0 <= g["score"] <= 1 for g in data["genres"]))
                    for name in ("beats", "downbeats"):
                        ticks = data[name]
                        self.assertTrue(ticks and ticks == sorted(set(ticks)))
                        self.assertTrue(0 <= ticks[0] <= ticks[-1] <= duration)
                    for name in ("keys", "sections", "chords", "melody"):
                        events = data[name]
                        self.assertTrue(events)
                        self.assertTrue(
                            all(0 <= i["start"] < i["end"] <= duration for i in events)
                        )
                        self.assertTrue(
                            all(
                                a["start"] <= b["start"]
                                for a, b in zip(events, events[1:])
                            )
                        )
                    self.assertAlmostEqual(
                        data["chords"][-1]["end"], duration, delta=0.041
                    )
                for name in cpu.keys() - {"metadata", "genres"}:
                    self.assertTrue(
                        cpu[name] == gpu[name], f"CPU/MPS difference in {name}"
                    )
                scores = {g["id"]: g["score"] for g in cpu["genres"]}
                self.assertEqual(
                    [g["id"] for g in cpu["genres"][:5]],
                    [g["id"] for g in gpu["genres"][:5]],
                )
                self.assertLessEqual(
                    max(abs(g["score"] - scores[g["id"]]) for g in gpu["genres"]), 0.01
                )
        self.assertIn(1, windows)
        self.assertGreater(max(windows), 1, "include a recording longer than 300 s")
