"""Help and parsing do not import any inference libraries."""

import argparse
import difflib
from pathlib import Path
from importlib.metadata import version
from .tasks import TASK_HELP, TASKS
from .settings import DEVICES, KEYS

EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".aiff", ".aac", ".opus"}
VERSION = version("song-analyzer")
AUDIO = {"analyze": "完整分析或指定多项任务", **TASK_HELP}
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
        description="本地歌曲分析。ss2 歌曲.mp3 等同于 ss2 analyze 歌曲.mp3。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例\n  ss2 analyze song.mp3 --enrich --json\n  ss2 help query\n  ss2 help models verify\n\n参数错误返回 2，批量部分成功返回 9。使用 --json 查看错误详情。",
    )
    tree[()] = root

    def group(parent, dest):
        return parent.add_subparsers(dest=dest, required=True, metavar="命令")

    def add(parent, name, desc, *parents, example=None):
        parser = parent.add_parser(name, help=desc, description=desc, epilog=example)
        tree[(*parents, name)] = parser
        return parser

    def selection(cmd):
        cmd.add_argument(
            "--tasks", help="逗号分隔，默认全部。可选 " + ", ".join(TASK_HELP)
        )

    def models_dir(cmd):
        cmd.add_argument(
            "--models-dir", type=Path, help="权重根目录，优先于 SONG_MODELS 及用户配置"
        )

    def network(cmd):
        mode = cmd.add_mutually_exclusive_group()
        mode.add_argument(
            "--offline", action="store_true", default=None, help="只读取本地权重"
        )
        mode.add_argument(
            "--online", dest="offline", action="store_false", help="允许按需下载权重"
        )

    def device(cmd):
        cmd.add_argument("--device", choices=DEVICES, help="计算设备，未配置时用 CPU")

    def inputs(cmd, kind):
        cmd.add_argument("inputs", nargs="+", help=kind + "文件或目录，可传多个")
        cmd.add_argument(
            "--out-dir",
            type=Path,
            help="输出根目录，音频默认 outputs，enrich 默认源文件旁",
        )

    def tags(cmd):
        cmd.add_argument(
            "--top", type=int, default=5, help="深度分析曲风排名数量，默认 5"
        )
        cmd.add_argument(
            "--threshold", type=float, default=0.5, help="深度分析风格分数阈值 0 到 1"
        )

    root.add_argument("--version", action="version", version=f"ss2 {VERSION}")
    commands = group(root, "command")
    add(
        commands, "help", "查看命令帮助", example="ss2 help models verify"
    ).add_argument("topic", nargs="*")
    add(commands, "version", "显示版本", example="ss2 version --json")
    for name, desc in AUDIO.items():
        cmd = add(commands, name, desc, example=f"ss2 {name} song.mp3 --offline --json")
        inputs(cmd, "音频")
        if name == "analyze":
            selection(cmd)
        models_dir(cmd)
        network(cmd)
        device(cmd)
        cmd.add_argument(
            "--profile", action="store_true", help="记录耗时和内存，复测请加 --force"
        )
        cmd.add_argument(
            "--engine",
            choices=("shared", "baseline"),
            default="shared",
            help="默认共享编码器",
        )
        cmd.add_argument("--enrich", action="store_true", help="同时生成 enriched.json")
        cache = cmd.add_mutually_exclusive_group()
        for option, desc in [
            ("reuse", "复用匹配结果，自动补齐缺项（默认）"),
            ("force", "重算请求和原有任务"),
            ("skip-existing", "跳过有效完整结果，不足时仍补齐"),
        ]:
            cache.add_argument("--" + option, action="store_true", help=desc)
    cmd = add(
        commands,
        "enrich",
        "从已有 analysis.json 生成深度分析",
        example="ss2 enrich analysis.json --json",
    )
    inputs(cmd, "分析 JSON")
    tags(cmd)
    cmd = add(
        commands,
        "query",
        "只读查询原始或衍生 JSON",
        example="ss2 query enriched.json --section chorus --fields roman_numerals --json",
    )
    cmd.add_argument("file", type=Path, help="analysis.json 或 enriched.json")
    cmd.add_argument(
        "--fields",
        help="逗号分隔点路径，如 summary.bpm,genres；按段落或小节筛选时相对每行",
    )
    group_by = cmd.add_mutually_exclusive_group()
    group_by.add_argument("--section", help="段落标签，例如 chorus")
    group_by.add_argument("--bars", help="小节编号或闭区间，例如 18-25")
    cmd.add_argument("--section-index", type=int, help="同名段落序号，从 1 开始")
    cmd.add_argument("--start", type=float, help="起始秒，包含")
    cmd.add_argument("--end", type=float, help="结束秒，不包含")
    cmd.add_argument("--top", type=int, help="限制列表数量")
    cmd = add(
        commands,
        "doctor",
        "按任务检查本机环境、权重和设备",
        example="ss2 doctor --tasks genres --json",
    )
    selection(cmd)
    device(cmd)
    models_dir(cmd)
    models = group(
        add(commands, "models", "管理模型权重", example="ss2 models status"), "action"
    )
    for name, desc in {
        "list": "列出模型和版本",
        "status": "检查文件是否齐全",
        "verify": "校验 SHA-256",
        "download": "下载或修复模型",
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
        add(commands, "config", "查看或保存用户配置", example="ss2 config show"),
        "action",
    )
    for name, desc in {
        "show": "显示生效配置及来源",
        "get": "读取一个配置项",
        "set": "持久化设置指定项",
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
            cmd.add_argument("value", help="目录、cpu/mps/cuda 或 true/false")
    for parser in tree.values():
        parser.machine = machine
        output = parser.add_mutually_exclusive_group()
        output.add_argument(
            "--json", action="store_true", help="stdout 输出一个 JSON 文档"
        )
        output.add_argument("--jsonl", action="store_true", help="每项一行 JSON")
        logs = parser.add_mutually_exclusive_group()
        logs.add_argument("--quiet", action="store_true", help="抑制常规文本")
        logs.add_argument("--verbose", action="store_true", help="向 stderr 输出诊断")
        parser.add_argument(
            "--progress", action="store_true", help="向 stderr 输出逐项进度"
        )
    return tree


def parse_args(argv, *, cli=False):
    flags = set(argv) & FLAGS
    machine = bool(flags & {"--json", "--jsonl"})
    tree = build(machine)
    root = tree[()]
    args = [x for x in argv if x not in FLAGS]
    if {"--json", "--jsonl"} <= flags or {"--quiet", "--verbose"} <= flags:
        root.error("输出选项互斥")
    if cli and args in (["version"], ["--version"]):
        return argparse.Namespace(command="version", json=machine, quiet=False)
    if cli and "--version" in args:
        root.error("--version 必须单独使用")

    def validate_shortcut(word):
        if (
            Path(word).suffix.lower() in EXTENSIONS
            or "/" in word
            or "\\" in word
            or Path(word).exists()
        ):
            return
        near = difflib.get_close_matches(word, [p[0] for p in tree if len(p) == 1], n=1)
        root.error(f"未知命令 {word}，请检查 {near[0] if near else 'ss2 help'}")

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
            root.error("未知帮助主题，运行 ss2 help")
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
                f"未知任务 {sorted(ns.tasks - TASKS)}，可选 {', '.join(TASK_HELP)}"
            )
    if getattr(ns, "top", None) is not None and ns.top < 1:
        root.error("--top 必须为正数")
    if ns.command == "enrich" and not 0 <= ns.threshold <= 1:
        root.error("--threshold 必须在 0 到 1 之间")
    return ns
