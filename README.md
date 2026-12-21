# SheetSage2-Refined-All

**English** · [简体中文](README.zh-CN.md)

`ss2` is a command-line tool for analyzing music on your computer. Turn a recording into a JSON timeline, inspect the chords in each bar, or compare sections of a song. Audio stays on your machine.

## Upstream projects

This tool integrates three projects by [anime-song](https://github.com/anime-song) and adds a shared encoder, batch processing, incremental caching and queries over saved results.

| Upstream project | Contribution | Source license |
|---|---|---|
| [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined) | Beats, downbeats, meter, keys, melody and song sections | [MIT](vendor/sheetsage2_refined/LICENSE) |
| [Tsumugi-Genres](https://github.com/anime-song/Tsumugi-Genres) | Independent scores for 137 genre labels | [MIT](vendor/tsumugi_genres/LICENSE) |
| [Tsumugi-Chords](https://github.com/anime-song/Tsumugi-Chords) | Chord timing, roots, qualities and bass notes | [MIT](vendor/tsumugi_chords/LICENSE) |

The adapted source files retain their MIT notices. Model weights are downloaded separately and are licensed for **non-commercial use** under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).

## Quick start

Install Python 3.11 or 3.12, uv and curl. Allow about 3 GB for model weights, plus space for dependencies. FFmpeg is recommended for M4A and other formats.

```sh
git clone https://github.com/lenuxo/SheetSage2-Refined-All.git
cd SheetSage2-Refined-All
uv sync --locked
uv run ss2 models download
uv run ss2 doctor
```

Replace `song.mp3` with your audio file. These commands analyze the song offline and show the chords in the first four bars.

```sh
uv run --offline ss2 analyze song.mp3 --offline --enrich
uv run --offline ss2 query outputs/song/enriched.json --bars 1-4 --fields number,symbols --json
```

- `analysis.json` contains the timeline and genre scores.
- `enriched.json` adds chords by bar, section summaries and repeated chord progressions.

Results go to `outputs/` in the current directory. If names collide, use the paths printed by the command. Check for absolute local paths before sharing results.

## More examples

Extract chords, process a folder with one JSON record per file, or list all commands.

```sh
uv run ss2 chords song.mp3
uv run ss2 analyze ./music --tasks chords,genres --jsonl
uv run ss2 --help
```

The default engine runs on CPU. On supported Macs, add `--device mps` for acceleration. CLI help, diagnostics and summaries are in English. Use `uv run ss2 help query` for command-specific help. File paths and song titles retain their original text. Enriched genre data includes Chinese translations in `name_zh`.

## Further reading

- [Analysis fields and upstream revisions](docs/specs/audio-analysis.md) · [Model snapshots](src/song_analyzer/models.py)
- [Arrangement analysis](docs/specs/arrangement.md) · [Performance benchmarks](docs/reports/performance.md)
- [CLI, caching and exit codes](docs/specs/cli.md) · [Agent skill](skills/ss2/SKILL.md)

The [documentation index](docs/README.md) lists all specifications and test reports in Chinese.
