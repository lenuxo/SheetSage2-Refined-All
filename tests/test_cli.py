import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from song_analyzer.cli import parse_args
from song_analyzer.tasks import TASKS


class CommandTests(unittest.TestCase):
    def test_default_and_explicit(self):
        paths = ["a.mp3", "音乐目录", "--offline", "--profile"]
        self.assertEqual(parse_args(paths), parse_args(["analyze", *paths]))
        self.assertEqual(parse_args(paths).tasks, TASKS)
        args = parse_args(["--tasks", "genres,chords", "a.mp3"])
        self.assertEqual(args.tasks, {"genres", "chords"})
        self.assertEqual(parse_args(["./genres"]).command, "analyze")

    def test_single_tasks(self):
        for name in TASKS:
            with self.subTest(name=name):
                args = parse_args([name, "a.mp3", "b.wav", "--device", "mps"])
                self.assertEqual(args.inputs, ["a.mp3", "b.wav"])
                self.assertEqual(args.tasks, {name})
                self.assertEqual(args.device, "mps")

    def test_management(self):
        self.assertEqual(parse_args(["doctor"]).command, "doctor")
        self.assertTrue(parse_args(["models", "download", "--offline"]).offline)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_invalid(self):
        for argv in [
            ["genres"],
            ["genres", "a.wav", "--tasks", "keys"],
            ["models", "bad"],
            ["a.wav", "--tasks", "bad"],
        ]:
            with (
                self.subTest(argv=argv),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as ctx,
            ):
                parse_args(argv)
            self.assertEqual(ctx.exception.code, 2)
