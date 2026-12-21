"""Help and parsing do not import any inference libraries."""

import argparse
import difflib
from pathlib import Path
from importlib.metadata import version
from .tasks import TASK_HELP, TASKS
from .settings import DEVICES, KEYS

EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".aiff", ".aac", ".opus"}
VERSION = version("song-analyzer")
AUDIO = {"analyze": "Analyze songs or run selected tasks", **TASK_HELP}
FLAGS = {"--json", "--jsonl", "--quiet", "--verbose", "--progress"}


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        if getattr(self, "machine", False):
            from .protocol import Failure

            raise Failure(2, message)
        super().error(message)


def build(machine):
    tree = {}
    root = Parser(
        prog="ss2",
        description="Analyze music locally. Running 'ss2 song.mp3' is equivalent to 'ss2 analyze song.mp3'.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples\n  ss2 analyze song.mp3 --enrich --json\n  ss2 help query\n  ss2 help models verify\n\nExit codes include 2 for invalid arguments and 9 for partial success. Use --json for error details.",
    )
    tree[()] = root

    def group(parent, dest):
        return parent.add_subparsers(dest=dest, required=True, metavar="COMMAND")

    def add(parent, name, desc, *parents, example=None):
        parser = parent.add_parser(name, help=desc, description=desc, epilog=example)
        tree[(*parents, name)] = parser
        return parser

    def selection(cmd):
        cmd.add_argument(
            "--tasks",
            help="Comma-separated tasks (default: all). Choose from "
            + ", ".join(TASK_HELP),
        )

    def models_dir(cmd):
        cmd.add_argument(
            "--models-dir",
            type=Path,
            help="Model directory. Overrides SONG_MODELS and user settings",
        )

    def network(cmd):
        mode = cmd.add_mutually_exclusive_group()
        mode.add_argument(
            "--offline",
            action="store_true",
            default=None,
            help="Use local weights only",
        )
        mode.add_argument(
            "--online",
            dest="offline",
            action="store_false",
            help="Allow model downloads as needed",
        )

    def device(cmd):
        cmd.add_argument(
            "--device",
            choices=DEVICES,
            help="Compute device (default: CPU unless configured)",
        )

    def inputs(cmd, kind):
        cmd.add_argument(
            "inputs", nargs="+", help=kind + " files or directories (one or more)"
        )
        cmd.add_argument(
            "--out-dir",
            type=Path,
            help="Output directory (default: outputs for audio, beside the input file for enrich)",
        )

    def tags(cmd):
        cmd.add_argument(
            "--top",
            type=int,
            default=5,
            help="Number of top genres in enriched results (default: 5)",
        )
        cmd.add_argument(
            "--threshold",
            type=float,
            default=0.5,
            help="Genre score threshold from 0 to 1 (default: 0.5)",
        )

    root.add_argument("--version", action="version", version=f"ss2 {VERSION}")
    commands = group(root, "command")
    add(
        commands, "help", "Show help for a command", example="ss2 help models verify"
    ).add_argument("topic", nargs="*")
    add(commands, "version", "Show the installed version", example="ss2 version --json")
    for name, desc in AUDIO.items():
        cmd = add(commands, name, desc, example=f"ss2 {name} song.mp3 --offline --json")
        inputs(cmd, "Audio")
        if name == "analyze":
            selection(cmd)
        models_dir(cmd)
        network(cmd)
        device(cmd)
        cmd.add_argument(
            "--profile",
            action="store_true",
            help="Record timing and memory usage. Add --force to rerun inference",
        )
        cmd.add_argument(
            "--engine",
            choices=("shared", "baseline"),
            default="shared",
            help="Inference engine (default: shared)",
        )
        cmd.add_argument(
            "--enrich", action="store_true", help="Also generate enriched.json"
        )
        cache = cmd.add_mutually_exclusive_group()
        for option, desc in [
            ("reuse", "Reuse matching results and compute missing tasks (default)"),
            ("force", "Recompute requested and previously saved tasks"),
            ("skip-existing", "Skip complete results and compute any missing tasks"),
        ]:
            cache.add_argument("--" + option, action="store_true", help=desc)
    cmd = add(
        commands,
        "enrich",
        "Generate enriched results from an existing analysis.json",
        example="ss2 enrich analysis.json --json",
    )
    inputs(cmd, "Analysis JSON")
    tags(cmd)
    cmd = add(
        commands,
        "query",
        "Query an analysis or enriched JSON file without modifying it",
        example="ss2 query enriched.json --section chorus --fields roman_numerals --json",
    )
    cmd.add_argument("file", type=Path, help="analysis.json or enriched.json")
    cmd.add_argument(
        "--fields",
        help="Comma-separated field paths such as summary.bpm,genres. For sections or bars, paths refer to each matching row",
    )
    group_by = cmd.add_mutually_exclusive_group()
    group_by.add_argument("--section", help="Section label, such as chorus")
    group_by.add_argument("--bars", help="Bar number or inclusive range, such as 18-25")
    cmd.add_argument(
        "--section-index",
        type=int,
        help="Occurrence of the selected section label, starting at 1",
    )
    cmd.add_argument("--start", type=float, help="Start time in seconds (inclusive)")
    cmd.add_argument("--end", type=float, help="End time in seconds (exclusive)")
    cmd.add_argument("--top", type=int, help="Limit the number of items in each list")
    cmd = add(
        commands,
        "doctor",
        "Check the environment, model weights and device for selected tasks",
        example="ss2 doctor --tasks genres --json",
    )
    selection(cmd)
    device(cmd)
    models_dir(cmd)
    models = group(
        add(commands, "models", "Manage model weights", example="ss2 models status"),
        "action",
    )
    for name, desc in {
        "list": "List models and revisions",
        "status": "Check for missing files and size mismatches",
        "verify": "Verify SHA-256 checksums",
        "download": "Download or repair model files",
    }.items():
        cmd = add(
            models,
            name,
            desc,
            "models",
            example=f"ss2 models {name} --tasks genres --json",
        )
        selection(cmd)
        models_dir(cmd)
        if name == "download":
            network(cmd)
    config = group(
        add(
            commands,
            "config",
            "View or change user settings",
            example="ss2 config show",
        ),
        "action",
    )
    for name, desc in {
        "show": "Show effective settings and their sources",
        "get": "Read one setting",
        "set": "Save a user setting",
    }.items():
        cmd = add(
            config,
            name,
            desc,
            "config",
            example={
                "set": "ss2 config set offline true",
                "get": "ss2 config get device",
                "show": "ss2 config show --json",
            }[name],
        )
        if name != "show":
            cmd.add_argument("key", choices=KEYS)
        if name == "set":
            cmd.add_argument(
                "value", help="Directory path, cpu/mps/cuda, or true/false"
            )
    for parser in tree.values():
        parser.machine = machine
        output = parser.add_mutually_exclusive_group()
        output.add_argument(
            "--json", action="store_true", help="Write one JSON document to stdout"
        )
        output.add_argument(
            "--jsonl", action="store_true", help="Write one JSON record per item"
        )
        logs = parser.add_mutually_exclusive_group()
        logs.add_argument(
            "--quiet", action="store_true", help="Suppress routine output"
        )
        logs.add_argument(
            "--verbose", action="store_true", help="Write diagnostics to stderr"
        )
        parser.add_argument(
            "--progress",
            action="store_true",
            help="Report progress for each input on stderr",
        )
    return tree


def parse_args(argv, *, cli=False):
    flags = set(argv) & FLAGS
    machine = bool(flags & {"--json", "--jsonl"})
    tree = build(machine)
    root = tree[()]
    args = [x for x in argv if x not in FLAGS]
    if {"--json", "--jsonl"} <= flags or {"--quiet", "--verbose"} <= flags:
        root.error("Use either --json or --jsonl, and either --quiet or --verbose.")
    if cli and args in (["version"], ["--version"]):
        return argparse.Namespace(command="version", json=machine, quiet=False)
    if cli and "--version" in args:
        root.error("Use --version on its own.")

    def validate_shortcut(word):
        if (
            Path(word).suffix.lower() in EXTENSIONS
            or "/" in word
            or "\\" in word
            or Path(word).exists()
        ):
            return
        near = difflib.get_close_matches(word, [p[0] for p in tree if len(p) == 1], n=1)
        hint = (
            f"Did you mean '{near[0]}'?" if near else "Run ss2 help to list commands."
        )
        root.error(f"Unknown command '{word}'. {hint}")

    if not args or args[0] == "help" or any(a in ("--help", "-h") for a in args):
        words = [a for a in args if a not in ("--help", "-h")]
        topic = ()
        if words and words[0] == "help":
            topic = tuple(words[1:]) if len(words) > 1 or len(args) == 1 else ("help",)
        elif words and (words[0],) in tree:
            topic = (words[0],)
            if words[0] in ("config", "models") and len(words) > 1:
                topic = tuple(words[:2])
        elif words:
            if not words[0].startswith("-"):
                validate_shortcut(words[0])
            topic = ("analyze",)
        if topic not in tree:
            root.error("Unknown help topic. Run ss2 help to list commands.")
        if cli:
            return argparse.Namespace(
                command="help",
                help=tree[topic].format_help(),
                json=machine,
                quiet=False,
            )
        tree[topic].print_help()
        raise SystemExit(0)
    implicit = (args[0],) not in tree and args[0] != "--version"
    if implicit and not args[0].startswith("-"):
        validate_shortcut(args[0])
    ns = root.parse_args(["analyze", *args] if implicit else args)
    if implicit and args[0].startswith("-"):
        validate_shortcut(ns.inputs[0])
    for flag in FLAGS:
        setattr(ns, flag[2:], flag in flags)
    if ns.command in TASKS:
        ns.tasks = {ns.command}
    elif hasattr(ns, "tasks"):
        ns.tasks = (
            TASKS.copy()
            if ns.tasks is None
            else {t.strip() for t in ns.tasks.split(",")}
        )
        if ns.tasks - TASKS:
            root.error(
                f"Unknown tasks {sorted(ns.tasks - TASKS)}. Choose from {', '.join(TASK_HELP)}."
            )
    if getattr(ns, "top", None) is not None and ns.top < 1:
        root.error("--top must be a positive integer.")
    if ns.command == "enrich" and not 0 <= ns.threshold <= 1:
        root.error("--threshold must be between 0 and 1.")
    return ns
