import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from song_analyzer.cli import save
from song_analyzer.models import SHEET, ensure
from song_analyzer.pipeline import Analyzer, TASKS, bound_times, expand, summarize


class UnitTests(unittest.TestCase):
    def test_missing(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, SONG_MODELS=tmp),
        ):
            with self.assertRaisesRegex(FileNotFoundError, "models download"):
                ensure(SHEET, True)

    def test_summary(self):
        data = {k: [] for k in TASKS | {"downbeats", "bars"}}
        summarize(data)
        self.assertIsNone(data["summary"]["bpm"])
        data.update(
            beats=[-0.001, 0.5, 1],
            keys=[
                dict(start=0, end=1, key="a"),
                dict(start=1, end=2.5, key="b"),
                dict(start=2.5, end=3.5, key="a"),
            ],
        )
        bound_times(data, 3.5)
        summarize(data)
        self.assertEqual(data["summary"]["bpm"], 120)
        self.assertEqual(data["summary"]["key"], "a")
        self.assertEqual(expand({"chords"}), {"chords", "beats", "keys"})

    def test_collision(self):
        with tempfile.TemporaryDirectory() as tmp:

            def write(name):
                return save(Path(tmp), {"audio": {"filename": "歌.mp3", "path": name}})

            first, second = write("/1"), write("/2")
            self.assertNotEqual(first, second)
            self.assertEqual(second, write("/2"))
            self.assertEqual(json.loads(first.read_text())["audio"]["path"], "/1")


@unittest.skipUnless(os.environ.get("SONG_INTEGRATION"), "requires downloaded weights")
class InferenceTests(unittest.TestCase):
    def test_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "music.wav"
            subprocess.run(
                [sys.executable, str(Path(__file__).with_name("fixture.py")), str(p)],
                check=True,
            )
            model = Analyzer(TASKS, offline=True, profile=True)
            # Make the 16s fixture span three windows including a short last one.
            with patch("sheetsage2_refined.beats.WINDOW_SECONDS", 7):
                for engine, calls in [("baseline", 12), ("shared", 3)]:
                    model.engine = engine
                    result = model.analyze(p, p)
                    metadata = result.pop("metadata")
                    self.assertEqual(metadata["encoder_calls"], calls)
                    self.assertEqual(metadata["profile"]["encoder"]["calls"], calls)
                    self.assertEqual(metadata["profile"]["load"]["calls"], 1)
                    self.assertEqual(metadata["profile"]["song"]["calls"], 1)
                    self.assertTrue(all(result[k] for k in TASKS))
                    self.assertEqual(len(result["genres"]), 137)
                    self.assertTrue(all(0 <= x["score"] <= 1 for x in result["genres"]))
                    if engine == "baseline":
                        reference = result
                    else:
                        self.assertEqual(reference, result)
