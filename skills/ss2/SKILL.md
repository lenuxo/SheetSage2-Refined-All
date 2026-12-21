---
name: ss2
description: Use the local ss2 CLI to analyze individual songs or audio directories for tempo, meter, key, chords, melody, structure, and genres. Query existing JSON results or derive chord degrees, repeated progressions, pitch ranges, and section statistics. Use this skill to locate ss2 and check its environment and model weights.
---

# SS2 local song analysis

Identify whether the user supplied audio, a directory, or existing results. Prefer `ss2 query` for follow-up questions. If an existing analysis contains enough data, use `enrich` to derive additional results without audio, model downloads, or Torch inference.

## Locate ss2 from any working directory

Resolve relative input and output paths against the caller's original working directory. A clone can have any name or location. Avoid assumptions about the current directory, the machine's folder layout, or the skill's installation depth.

1. **Check the user's location first**, if supplied. Otherwise, check PATH with `command -v ss2` on macOS/Linux or `Get-Command ss2 -CommandType Application -ErrorAction SilentlyContinue` in PowerShell. Run the trusted candidate with `--help` to confirm it offers song analysis and the required commands. A working global installation is sufficient.
2. **If the command is unavailable**, look for clues in the conversation, open projects, active virtual environment, or user-provided workspace. A bundled skill may belong to a checkout, while a standalone skill can be installed elsewhere. Confirm a checkout by finding both `ss2 = "song_analyzer.cli:main"` in `pyproject.toml` and `src/song_analyzer/cli.py`. Avoid full-disk searches and lists of guessed install paths.
3. **If you find only a checkout**, call its confirmed root `ROOT`. Check for `.venv/bin/ss2` or `.venv\Scripts\ss2.exe` on Windows. If setup is needed and dependency installation is authorized, use `(cd "$ROOT" && uv sync --locked)` when uv and uv.lock are available. Add `--offline` for offline setup. Verify the entry point and leave the global PATH unchanged.
4. **If the location is still unknown or ambiguous**, ask the user for the absolute path to the ss2 executable or the directory where they cloned the project. Verify their answer before proceeding. Do not clone a new copy or replace another program named ss2 on your own.

In the examples, `CLI` is the verified absolute path to the executable. Keep the caller's working directory when running ss2. In PowerShell, invoke it with `& $CLI`.

## Check help and choose the shortest workflow

Use `"$CLI" help`, `"$CLI" help query`, or `"$CLI" help models verify`. Each level supports `-h` and `--help`. Recent versions support `"$CLI" version --json`. Follow the installed version's help if a command is missing. Do not switch versions automatically.

Prefer `--json` and parse only stdout. Logs and progress go to stderr. Choose the commands needed for the request and quote absolute paths. Set `ANALYSIS` and `ENRICHED` from the returned `files.analysis` and `files.enriched` or from files supplied by the user. Never guess output filenames.

### Existing results

Query only the relevant fields. Run `enrich` when the requested derived data is missing. Both operations work without model weights.

```sh
"$CLI" query "$ANALYSIS" --fields summary,genres --top 5 --json
"$CLI" query "$ANALYSIS" --start 30 --end 60 --fields chords --json
"$CLI" enrich "$ANALYSIS" --json
"$CLI" query "$ENRICHED" --section chorus --section-index 1 --fields start,end,chord_progression,roman_numerals --json
"$CLI" query "$ENRICHED" --bars 18-25 --fields number,symbols --json
"$CLI" query "$ENRICHED" --fields harmony.common,melody.tracks.vocal --top 3 --json
```

Use dotted field paths. After filtering by section or bar, fields are relative to each row. Bar numbers and occurrences of a section label start at 1. Bar ranges include both endpoints. Time ranges in seconds include the start and exclude the end. Overlapping events retain their original timestamps.

If no section matches, report that the model detected no matching section. Check `missing` in the enriched result and compute only the additional tasks needed.

### Audio inference

Set `AUDIO` to the audio file, `DIR` to the batch input directory, and `OUT` to the output directory.

```sh
"$CLI" config show --json
"$CLI" doctor --tasks chords,sections --json
"$CLI" analyze "$AUDIO" --offline --enrich --out-dir "$OUT" --json
"$CLI" genres "$AUDIO" --offline --out-dir "$OUT" --json
"$CLI" analyze "$DIR" --tasks chords,sections --offline --enrich --out-dir "$OUT" --jsonl --progress
```

- **Tasks.** Use `beats`, `keys`, `chords`, `sections`, `melody`, or `genres` individually. Combine tasks with `analyze --tasks`. The default runs all tasks. Chorus chords require `chords,sections`. Include `melody` for pitch ranges by section. Chords automatically include keys and beats. Keys and sections include beats.
- **Environment.** On first use or after a failure, run `doctor` for the relevant tasks. Check `models_dir` and `models_source`. Resolution proceeds from `--models-dir` to `SONG_MODELS`, user configuration, existing weights in the source checkout, then the user cache. Prefer a per-call `--models-dir` for a user-supplied location.
- **Weights and devices.** Check existing caches first. Use `models status` for availability and `models verify` for checksums. Only when downloads are allowed, run `"$CLI" models download --tasks chords,sections --json` with the appropriate tasks. For offline requests, always pass `--offline` to audio analysis and avoid network access. The weights total about 3 GB and use the CC BY-NC 4.0 license. CPU is the default. Use `--device mps` or `--device cuda` according to availability and user preferences.
- **Reuse.** The same input and output directory allow compatible results to be reused. Inspect `cache.hit`, `cache.computed_tasks`, `cache.reused_tasks`, and `stored_tasks`. A cache hit can work offline even without local weights. Avoid `--force` for ordinary follow-ups. For a fresh benchmark, `--force --profile` recomputes both stored and requested tasks. Use a separate `--out-dir` for independent comparisons.

## Verify results and recover from errors

- For a single file, inspect `success`, `files`, and `summary`. For queries, read `data`. For directories or multiple inputs, read `results` with `--json` or process `--jsonl` one line per unique input. Batch exit code 9 means partial success. Retry only failed items.
- Check `error.code`. Consult help for invalid arguments, verify paths for input errors, and check caches for model errors. If a device is unavailable, follow the user's preferences when considering `error.suggested_device`. Check the audio and FFmpeg for decoding errors and directory permissions for write errors. If post-processing failed but `files.analysis` exists, resolve the issue and run `enrich` separately.
- Report the relevant findings and actual file paths. Genre scores are independent. Distinguish vocal and instrumental melody tracks. BPM is based on detected beats. Use `rhythm.quarter_note` to compare tempos across different beat units. Explain relevant limitations of model estimates. Results contain local paths, so keep them local unless the user requests sharing.
