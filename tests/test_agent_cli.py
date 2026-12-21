import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from song_analyzer.cli import main
from song_analyzer.arguments import build
from song_analyzer.models import REVISIONS
from song_analyzer.analysis import Batch
from song_analyzer.tasks import TASKS


class AgentCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "中文 测试.wav"
        self.audio.write_bytes(b"fixture")
        self.out = self.root / "output"
        env = patch.dict(
            os.environ, SS2_CONFIG=str(self.root / "config.json"), SONG_MODELS=""
        )
        env.start()
        self.addCleanup(env.stop)

    def call(self, *args, rc=0):
        out, err = io.StringIO(), io.StringIO()
        mode = "--jsonl" if "--jsonl" in args else "--json"
        argv = [str(v) for v in args]
        if mode not in argv:
            argv.append(mode)
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main(argv), rc, (argv, out.getvalue(), err.getvalue()))
        self.err = err.getvalue()
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        if mode == "--jsonl":
            return rows
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["success"], rc == 0)
        self.assertEqual(rows[0]["exit_code"], rc)
        return rows[0]

    def test_all_help_paths(self):
        for topic in build(False):
            with self.subTest(topic=topic):
                help_text = self.call("help", *topic)["help"]
                self.assertIn("usage:", help_text)
                self.assertNotRegex(help_text, r"[㐀-鿿]")
                self.assertIn("usage:", self.call(*topic, "--help")["help"])
        self.assertEqual(self.call("--version"), self.call("version"))
        self.assertIn("query", self.call()["help"])
        self.call("help", "invalid", rc=2)

    def test_english_messages_preserve_filenames(self):
        from song_analyzer.protocol import emit

        missing = self.root / "不存在.wav"
        error = self.call("analyze", missing, rc=3)["error"]
        self.assertIn("Input not found", error["message"])
        self.assertIn(missing.name, error["message"])
        self.assertIn(
            "Did you mean 'genres'?", self.call("geners", rc=2)["error"]["message"]
        )
        for command, field, count, expected in [
            ("chords", "chords", 1, "1 chord segment"),
            ("melody", "notes", 2, "2 notes"),
            ("sections", "sections", 0, "0 sections"),
        ]:
            with self.subTest(command=command), redirect_stdout(io.StringIO()) as out:
                emit(
                    dict(
                        command=command,
                        input=str(self.audio),
                        files={},
                        summary={field: count},
                        elapsed_seconds=1,
                    ),
                    False,
                )
                self.assertIn(expected + " ", out.getvalue())
                self.assertIn(self.audio.name, out.getvalue())

    def test_errors_before_inference(self):
        with patch.object(Batch, "load") as load:
            self.assertIn(
                "genres", self.call("geners", self.audio, rc=2)["error"]["message"]
            )
            self.call("analyze", self.audio, "--tasks", "bad", rc=2)
            self.call("analyze", "--force", "--reuse", self.audio, rc=2)
            self.call("models", "invalid", rc=2)
            self.call("models", "invalid", "--help", rc=2)
            self.call("--version", "other", rc=2)
            self.call("geners", "--help", rc=2)
            self.call("--offline", "geners", self.audio, rc=2)
            self.call("analyze", self.root / "missing.wav", rc=3)
            load.assert_not_called()

    def test_model_corruption(self):
        from song_analyzer.models import SHEET, folder, FILES
        from song_analyzer import models

        manifest = json.loads(
            Path(models.__file__).with_name("weights.json").read_text()
        )
        dest = folder(SHEET, self.root) / "config.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x" * manifest[f"{SHEET}/config.json"][0])
        args = ["--tasks", "beats", "--models-dir", self.root]
        with patch.dict(FILES, {SHEET: []}):
            self.assertTrue(self.call("models", "status", *args)["ready"])
            self.assertFalse(self.call("models", "verify", *args, rc=4)["ready"])

    def test_settings_and_diagnostics(self):
        self.call("config", "set", "offline", "true")
        self.call("config", "set", "models-dir", self.root / "model")
        self.assertTrue(self.call("config", "get", "offline")["value"])
        self.assertEqual(
            self.call("config", "show")["config"]["models_source"], "config"
        )
        self.call("config", "set", "device", "bad", rc=2)
        with patch.dict(os.environ, SONG_MODELS=str(self.root / "env")):
            self.assertEqual(
                self.call("models", "list")["models_source"], "SONG_MODELS"
            )
            d = self.call("doctor", "--tasks", "beats", "--models-dir", self.root, rc=4)
            self.assertEqual(d["models_source"], "argument")
            self.assertFalse(d["ready"])
            self.assertTrue(d["offline"])
            self.assertEqual(len(d["models"]), 1)
            self.call("models", "download", rc=4)
            self.call("models", "verify", rc=4)
            with patch("torch.cuda.is_available", return_value=False):
                e = self.call("doctor", "--device", "cuda", rc=5)
                self.assertEqual(e["error"]["suggested_device"], "cpu")

    def test_project_query(self):
        src = self.root / "data.json"
        src.write_text(
            json.dumps(
                dict(
                    schema_version="1.0",
                    audio=dict(duration=10),
                    summary=dict(bpm=120),
                    beats=[0, 1, 2, 3],
                    bars=[dict(start=0), dict(start=5)],
                    chords=[dict(start=0, end=2), dict(start=2, end=3)],
                    sections=[dict(label="chorus", start=i, end=i + 1) for i in [0, 5]],
                )
            )
        )

        def query(*args):
            return self.call("query", src, *args)["data"]

        self.assertEqual(query("--fields", "summary.bpm")["summary.bpm"], 120)
        self.assertEqual(
            query("--section", "chorus", "--section-index", "2", "--fields", "start"),
            [{"start": 5}],
        )
        self.assertEqual(
            query("--bars", "1-2", "--fields", "number", "--top", "1"), [{"number": 1}]
        )
        self.assertEqual(
            query("--fields", "beats,chords", "--start", "2", "--end", "3"),
            dict(beats=[2], chords=[dict(start=2, end=3)]),
        )
        self.assertEqual(query("--section", "bridge"), [])
        for bad in [
            ("--bars", "3-1"),
            ("--section-index", "1"),
            ("--start", "nan"),
            ("--fields", "missing"),
            ("--top", "0"),
        ]:
            self.call("query", src, *bad, rc=2)

    @patch("song_analyzer.analysis.readable")
    def test_cache_and_partial_failure(self, readable):
        class Fake:
            def __init__(self, tasks):
                self.tasks = tasks

            def analyze(self, audio, path):
                return dict(
                    schema_version="1.0",
                    audio=dict(path=str(path), filename=path.name, duration=2),
                    metadata=dict(
                        tasks=sorted(self.tasks),
                        models={r: REVISIONS[r] for r in repositories(self.tasks)},
                    ),
                    bars=[],
                    downbeats=[],
                    summary={},
                    **{t: [] for t in TASKS},
                )

        from song_analyzer.models import repositories

        def analyze(cmd, *flags):
            return self.call(cmd, self.audio, "--out-dir", self.out, *flags)

        with patch.object(Batch, "load", side_effect=Fake) as load:
            first = analyze("genres", "--enrich")
            src = Path(first["files"]["analysis"])
            more = analyze("analyze")
            self.assertTrue(Path(more["files"]["previous_enriched"]).exists())
            self.assertFalse(src.with_name("enriched.json").exists())
            self.assertEqual(more["cache"]["reused_tasks"], ["genres"])
            self.assertNotIn("genres", more["cache"]["computed_tasks"])
            before = src.read_bytes()
            self.assertTrue(analyze("chords", "--skip-existing")["cache"]["skipped"])
            self.assertEqual(load.call_count, 2)
            self.assertEqual(before, src.read_bytes())
            self.assertEqual(set(analyze("genres", "--force")["stored_tasks"]), TASKS)
            snapshot = src.read_bytes()
            with patch(
                "song_analyzer.analysis.write_json", side_effect=OSError("full")
            ):
                self.call("genres", self.audio, "--force", "--out-dir", self.out, rc=8)
            self.assertEqual(snapshot, src.read_bytes())
            self.audio.write_bytes(b"changed")
            self.assertNotEqual(analyze("genres")["files"]["analysis"], str(src))
            self.assertTrue(src.is_file())
            items = self.call(
                "genres",
                self.audio,
                self.root / "none",
                "--out-dir",
                self.out,
                "--progress",
                "--jsonl",
                rc=9,
            )
            self.assertEqual([i["exit_code"] for i in items], [0, 3])
            self.assertIn("[2]", self.err)
            self.assertEqual(
                self.call(
                    "genres",
                    self.audio,
                    self.root / "none",
                    "--out-dir",
                    self.out,
                    rc=9,
                )["error"]["code"],
                "PARTIAL_FAILURE",
            )
