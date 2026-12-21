"""Small stable envelopes for the terminal protocol, independent of music data."""

import json
import os
import sys
import tempfile
from pathlib import Path

CODES = [
    "OK",
    "RUNTIME_ERROR",
    "INVALID_ARGUMENT",
    "INVALID_INPUT",
    "MODEL_ERROR",
    "DEVICE_UNAVAILABLE",
    "DECODE_ERROR",
    "INFERENCE_ERROR",
    "OUTPUT_ERROR",
    "PARTIAL_FAILURE",
]


class Failure(Exception):
    def __init__(self, status, message, **context):
        super().__init__(str(message))
        self.status = status
        self.context = context

    def payload(self):
        error = dict(
            code=CODES[self.status], message=str(self), retryable=self.status == 5
        )
        if self.status == 5:
            error["suggested_device"] = "cpu"
        return dict(self.context, error=error)


def envelope(command, status=0, **data):
    return dict(
        cli_schema_version="1.0",
        command=command,
        success=status == 0,
        exit_code=status,
        **data,
    )


def emit(record, machine, quiet=False):
    if machine:
        print(json.dumps(record, ensure_ascii=False, allow_nan=False), flush=True)
        return
    if "error" in record:
        print(record.get("input", ""), record["error"]["message"], file=sys.stderr)
        if not quiet and "models_dir" in record:
            print("Model directory", record["models_dir"], file=sys.stderr)
            for model in record.get("models", []):
                if model.get("missing_or_invalid"):
                    print(model["name"], *model["missing_or_invalid"], file=sys.stderr)
    elif not quiet:
        if "help" in record:
            print(record["help"], end="")
        elif record["command"] == "version":
            print("ss2", record["version"])
        elif "files" in record and "summary" in record:
            s = record["summary"]
            parts = [
                f"{s['bpm']} BPM" if s.get("bpm") else None,
                s.get("key"),
                s.get("time_signature"),
                ", ".join(s.get("genres", [])),
                s.get("range"),
                s.get("repeat"),
            ]
            for key, label in (
                ("chords", "chord segment"),
                ("melody", "note"),
                ("sections", "section"),
            ):
                if key == record["command"] or (
                    record["command"] == "enrich" and key == "sections"
                ):
                    count = s["notes" if key == "melody" else key]
                    if count is not None:
                        parts.append(f"{count} {label}" + ("" if count == 1 else "s"))
            print(
                record["input"],
                " · ".join(filter(None, parts)),
                f"{record['elapsed_seconds']}s",
                *record["files"].values(),
                flush=True,
            )
        else:
            print(
                json.dumps(
                    {
                        k: v
                        for k, v in record.items()
                        if k
                        not in ("cli_schema_version", "success", "command", "exit_code")
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )


def write_json(target, data):
    text = json.dumps(
        data, indent=2, ensure_ascii=False, allow_nan=False, default=lambda v: v.item()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        staged.write_text(text + "\n", encoding="utf-8")
        os.replace(staged, target)
    return target
