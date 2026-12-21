---
name: ss2
description: 用本机 ss2 命令分析本地音频或批量歌曲，提取 BPM、拍号、调性、和弦、主旋律、曲式和曲风，或从 analysis.json 计算小节级数、重复进行、音域和分段统计。适用于定位和使用该项目的 CLI、检查环境和权重。
---

# SS2 本地歌曲分析

先确定用户给的是音频、目录还是已有结果。已有分析结果时优先用 `ss2 query` 按需读取。已有足够的分析数据时优先用 `enrich`，无需音频、Torch 推理或模型下载。

## 从任意目录定位 CLI

先按调用时的工作目录解析用户给出的相对路径。仓库可以克隆到任意位置，也可以改名。不要根据当前目录名、某台机器的目录布局或 Skill 的安装层级推断仓库位置。

- **用户已指定位置**时优先验证该位置。否则先查 PATH。macOS/Linux 用 `command -v ss2`，PowerShell 用 `Get-Command ss2 -CommandType Application -ErrorAction SilentlyContinue`。运行可信候选的 `ss2 --help`，核实它提供歌曲分析命令及本次需要的子命令。全局命令可用时，无需为调用它额外寻找源码。
- **找不到可用命令**时，根据当前会话、已打开的项目、激活的虚拟环境或用户提供的工作区寻找线索。若 Skill 随源码一起提供，可检查它所属的项目。独立安装的 Skill 可能与源码完全分离。通过 `pyproject.toml` 中的 `ss2 = "song_analyzer.cli:main"` 和 `src/song_analyzer/cli.py` 确认仓库身份。不要遍历整块磁盘或枚举猜测的安装目录。
- **只有源码**时，将已确认的根目录记为 `ROOT`。检查该项目虚拟环境里的 `ss2`，例如 `.venv/bin/ss2` 或 Windows 的 `.venv\Scripts\ss2.exe`。若环境尚未配置且允许安装依赖，可在有 uv 和 uv.lock 的前提下运行 `(cd "$ROOT" && uv sync --locked)`，离线时加 `--offline`，然后验证入口。不修改全局 PATH。
- **仍无法定位或多个候选无法区分**时，直接问用户「请告诉我 ss2 可执行文件的绝对路径，或者你把项目克隆到了哪个目录？」收到答复后按上述方式验证，不自行克隆或替换同名程序。

下文 `CLI` 表示已验证的 ss2 可执行文件绝对路径。用 `"$CLI" --help` 或 `"$CLI" enrich --help` 核对安装版本支持的参数。运行时保持调用者的工作目录。

## 先看帮助，再选择最短流程

通过 `"$CLI" help` 查看入口，`"$CLI" help query` 和 `"$CLI" help models verify` 查看子命令，任意层级支持 `-h` 或 `--help`。新版本支持 `"$CLI" version --json`。如果本机版本缺少相应命令，按实际帮助使用已有功能，不自行切换安装版本。PowerShell 使用 `& $CLI` 调用。

优先使用 `--json`，只解析 stdout，日志和进度在 stderr。以下命令按需求选择，使用带引号的绝对路径。ANALYSIS、ENRICHED 取自上一步返回的 files.analysis、files.enriched 或用户给的实际文件。禁止猜结果文件名。

### 已有结果

查询和深度分析均无需模型。先查询已有结果，缺少衍生文件时才跑 enrich。只需小段信息时不要读整份 JSON。

```sh
"$CLI" query "$ANALYSIS" --fields summary,genres --top 5 --json
"$CLI" query "$ANALYSIS" --start 30 --end 60 --fields chords --json
"$CLI" enrich "$ANALYSIS" --json
"$CLI" query "$ENRICHED" --section chorus --section-index 1 --fields start,end,chord_progression,roman_numerals --json
"$CLI" query "$ENRICHED" --bars 18-25 --fields number,symbols --json
"$CLI" query "$ENRICHED" --fields harmony.common,melody.tracks.vocal --top 3 --json
```

字段用点路径。选段或小节后字段相对每一行。小节和同名段落编号从 1 开始，小节范围含两端。秒区间左闭右开，返回重叠事件的原始时间。查不到段落时说明识别结果为空。检查深度分析的 missing。部分任务缺失时只补需要的任务。

### 需要音频推理

```sh
"$CLI" config show --json
"$CLI" doctor --tasks chords,sections --json
"$CLI" analyze "$AUDIO" --offline --enrich --out-dir "$OUT" --json
"$CLI" genres "$AUDIO" --offline --out-dir "$OUT" --json
"$CLI" analyze "$DIR" --tasks chords,sections --offline --enrich --out-dir "$OUT" --jsonl --progress
```

- 单项可用 beats、keys、chords、sections、melody、genres。多个任务用 analyze --tasks 组合。副歌和弦至少要 chords,sections；要分段音域还需 melody。chords 自动补调性与节拍，keys 和 sections 补节拍。普通分析默认全部。
- 初次使用或故障时按实际任务运行 doctor。模型目录依次采用 --models-dir、SONG_MODELS、用户配置、已有源码仓库权重、用户缓存。查看 models_dir 和 models_source，不依赖当前目录。用户给了位置时优先单次传 --models-dir，避免无意改变持久配置。
- 权重缺失先确认已有缓存。诊断用 models status，完整校验用 models verify。仅在允许下载时执行 `"$CLI" models download --tasks chords,sections --json`，按需调整任务。若用户要求离线，分析始终带 --offline，不自动联网。权重约 3 GB，许可 CC BY-NC 4.0。设备默认 CPU，依用户选择和可用性使用 --device mps 或 cuda。
- 相同输入和输出目录自动复用有效任务。检查 cache.hit、computed_tasks、reused_tasks 及 stored_tasks。命中可直接使用，缺模型时也可尝试离线命中。不要为了普通追问加 --force。需重新实测时用 --force --profile，会重算原有和请求任务。独立对照用不同 --out-dir。

## 核验与恢复

- 单文件读取 success、files 和 summary，query 读取 data。多文件或目录的 --json 读取 results，--jsonl 逐行处理，去重后每个输入一条。批量退出 9 表示部分成功，只重试失败项。
- 检查 error.code。参数错误先查 help，输入错误核对路径，模型错误核实缓存，设备不可用时按用户偏好决定是否接受 suggested_device。解码错误检查音频和 FFmpeg，写入错误检查目录权限。若后处理失败且已有 files.analysis，修正后单独执行 enrich。
- 按问题返回关键结论和实际文件路径。风格分数相互独立，旋律区分人声与器乐。普通 BPM 基于拍点，跨拍值比较可查 rhythm.quarter_note。说明模型估计的局限。结果含本机路径，不主动外发。
