# SheetSage2-Refined-All

[English](README.md) · **简体中文**

`ss2` 是一款本地音乐分析命令行工具。它能从录音生成带时间轴的 JSON，帮你查看每小节的和弦、比较歌曲各段落的编排。音频始终留在本机。

## 上游项目

本项目整合了 [anime-song](https://github.com/anime-song) 的三个项目，并增加了共享编码器、批量处理、增量缓存和结果查询功能。

| 上游项目 | 提供的功能 | 源码许可 |
|---|---|---|
| [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined) | 节拍、小节首拍、拍号、调性、主旋律与曲式 | [MIT](vendor/sheetsage2_refined/LICENSE) |
| [Tsumugi-Genres](https://github.com/anime-song/Tsumugi-Genres) | 137 类曲风的独立评分 | [MIT](vendor/tsumugi_genres/LICENSE) |
| [Tsumugi-Chords](https://github.com/anime-song/Tsumugi-Chords) | 和弦时间轴、根音、和弦性质与低音 | [MIT](vendor/tsumugi_chords/LICENSE) |

适配后的源码保留各自的 MIT 声明。模型权重单独下载，采用 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 许可，**仅供非商业用途**。

## 快速开始

需要 Python 3.11 或 3.12、uv 和 curl。模型权重约占 3 GB，另需依赖安装空间。建议安装 FFmpeg 以处理 M4A 等格式。

```sh
git clone https://github.com/lenuxo/SheetSage2-Refined-All.git
cd SheetSage2-Refined-All
uv sync --locked
uv run ss2 models download
uv run ss2 doctor
```

将 `song.mp3` 替换为你的音频文件。以下命令会离线分析歌曲，再查询前四小节的和弦。

```sh
uv run --offline ss2 analyze song.mp3 --offline --enrich
uv run --offline ss2 query outputs/song/enriched.json --bars 1-4 --fields number,symbols --json
```

- `analysis.json` 包含音乐事件时间轴和曲风评分。
- `enriched.json` 提供逐小节和弦、段落摘要和重复和声进行。

结果保存在当前目录的 `outputs/` 下。遇到同名文件时，请以命令返回的实际路径为准。分享结果前请检查其中的本地绝对路径。

## 更多示例

以下命令分别用于提取和弦、批量分析目录并按文件逐行输出 JSON、查看命令帮助。

```sh
uv run ss2 chords song.mp3
uv run ss2 analyze ./music --tasks chords,genres --jsonl
uv run ss2 --help
```

默认使用 CPU。支持 MPS 的 Mac 可添加 `--device mps` 启用加速。命令行帮助、诊断信息和摘要均使用英文。可用 `uv run ss2 help query` 查看指定命令的帮助。文件路径和歌名保留原文，深度分析结果中的 `name_zh` 字段保留曲风中文译名。

## 延伸阅读

- [分析字段与上游源码版本](docs/specs/audio-analysis.md) · [模型快照](src/song_analyzer/models.py)
- [编曲分析规则](docs/specs/arrangement.md) · [性能实测](docs/reports/performance.md)
- [命令、缓存与退出码](docs/specs/cli.md) · [Agent Skill](skills/ss2/SKILL.md)

[查看全部设计文档和验收报告](docs/README.md)
