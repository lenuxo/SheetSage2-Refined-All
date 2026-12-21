# ss2 · 本地歌曲分析

在本地从音频提取节拍、小节、调性、主旋律、曲式、和弦和 137 类风格分数。[PRD 与字段说明](PRD.md) 中列出了任务依赖和各字段的计算口径。

当前已完成 Phase 5.5。用 `ss2 analyze` 从音频生成时间轴，加 `--enrich` 可同时生成逐小节和弦、段落统计与重复进行。已有结果可直接用 `ss2 query` 查询，无需重新加载模型。

| 想了解的内容 | 文档 |
|---|---|
| 音频分析、模型来源和 JSON 字段 | [基础 PRD](PRD.md) · [整曲性能与内存实测](PHASE4.md) |
| 和声、旋律与段落分析 | [编曲分析规则](PHASE5_PRD.md) · [实测结果](PHASE5_REPORT.md) |
| 脚本与 Agent 调用 | [CLI 契约](PHASE5_5_PRD.md) · [验收记录](PHASE5_5_REPORT.md) · [Agent Skill](skills/ss2/SKILL.md) |

## 快速开始

首次安装请为权重预留约 3 GB，另需依赖安装空间。需要 uv、Python 3.11 或 3.12、curl，建议安装 FFmpeg 处理 M4A 等格式。已测试 macOS arm64、Python 3.12.7、Torch 和 Torchaudio 2.11.0。

```sh
git clone https://github.com/lenuxo/SheetSage2-Refined-All.git
cd SheetSage2-Refined-All
uv sync --locked
uv run ss2 models download
uv run ss2 doctor
uv run --offline ss2 "歌曲.mp3" --offline
```

已克隆仓库时，从项目根目录执行 `uv sync --locked` 即可同步环境。旧版 `song-analyze` 命令已更名为 `ss2`。已有权重时可跳过下载。第一个 --offline 约束 uv，第二个约束模型下载。也可直接运行 .venv/bin/ss2。省略应用的 --offline 时，按需从 Hugging Face 下载缺失的模型包。模型目录按 `--models-dir`、`SONG_MODELS`、用户配置、源码仓库已有的 models/、用户缓存的顺序选择，与调用目录无关。下载时验证大小与 SHA-256，平时只检查大小。用 `ss2 models verify` 校验，必要时用 `ss2 models download` 修复。音频不会上传。

```sh
uv run ss2 analyze "./音乐目录" --offline --device mps
uv run ss2 a.wav b.flac --tasks genres,chords --out-dir results
uv run ss2 a.wav --engine baseline --device cpu
```

- 默认使用 shared 和 CPU。MPS 加速编码器和和弦网络的前端卷积，频谱处理、任务头及和弦解码在 CPU 上执行。MPS 不可用时显式报错。CUDA 入口保留，尚未实测。
- tasks 可取 beats、keys、sections、melody、chords、genres，以英文逗号分隔，默认全部。和弦依赖调性和节拍，调性与曲式依赖节拍。只运行一个独立任务时直接调用上游单任务接口。
- 默认在调用目录的 outputs/ 下按歌曲名保存 analysis.json。来源或参数不同可能追加摘要，脚本应读取返回的实际路径。批量部分成功退出码为 9。
- JSON 中时间以秒计，主旋律 pitch 为 MIDI 音高，track 0 为人声、1 为器乐。调性和速度可能随时间改变。BPM 根据模型拍点估算，不做半速或倍速纠正。genres 分数相互独立，不能按占比解释。metadata.seconds 仅统计单曲分析时间，不含模型加载、FFmpeg 转换和写盘。JSON 包含本地绝对路径，对外分享前注意检查。

### 用合成音频试跑

在项目根目录完成安装和模型下载后，执行以下命令生成 16 秒样例，查询曲风前三名及前两小节的和弦。示例假设首次使用该输出目录，若遇到同名文件，请按分析命令返回的实际路径查询。

```sh
uv run --offline python tests/fixture.py demo.wav
uv run --offline ss2 analyze demo.wav --offline --enrich --json
uv run --offline ss2 query outputs/demo/analysis.json --fields genres --top 3 --json
uv run --offline ss2 query outputs/demo/enriched.json --bars 1-2 --fields number,symbols --json
```

## 子命令

在项目根目录执行 `source .venv/bin/activate` 后可直接使用以下命令。未激活环境时，在命令前加 `uv run`。

```sh
ss2 song.mp3                  # 默认全量分析
ss2 analyze song.mp3          # 同上
ss2 chords song.mp3           # 和弦，包含调性和节拍
ss2 genres song.mp3           # 137 类曲风评分
ss2 melody song.mp3           # 主旋律音符
ss2 beats song.mp3            # 节拍、BPM、拍号
ss2 keys song.mp3             # 调性和节拍
ss2 sections song.mp3         # 曲式和节拍
ss2 analyze song.mp3 --tasks chords,genres
ss2 enrich outputs/song/analysis.json  # 读取 JSON 进行深度分析
ss2 doctor                    # 运行环境与本地权重
ss2 models download           # 下载模型
ss2 --version
ss2 --help
ss2 chords --help
```

单项命令可接多个文件或目录，支持 `--device`、`--offline`、`--profile`、`--engine`、`--out-dir`。组合分析用 `ss2 analyze` 或默认简写加 `--tasks`。路径与命令重名时写成 `ss2 ./genres`。同一首歌切换任务会保留可复用的结果。

## Phase 5.5 · Agent 调用

[完整 PRD](PHASE5_5_PRD.md) · [验收记录](PHASE5_5_REPORT.md) · [Agent Skill](skills/ss2/SKILL.md)

直接执行 `ss2` 或 `ss2 help` 查看总览，各级支持 `-h` 和 `--help`。可从任意工作目录执行已安装的命令或虚拟环境中入口的绝对路径。

```sh
ss2 help query
ss2 help models verify
ss2 version --json
ss2 config show --json
ss2 doctor --tasks chords,genres --json
ss2 models list --json
ss2 models status --tasks genres --json
ss2 models verify --json
ss2 analyze "歌曲.mp3" --offline --enrich --json
mkdir -p outputs
ss2 analyze "音乐目录" --offline --enrich --jsonl --progress > outputs/results.jsonl
```

`config get` 和 `config set` 支持 models-dir、device、offline。例如 `ss2 config set offline true` 持久启用离线，单次允许联网可用 `--online`。可用 `SS2_CONFIG` 指定配置文件。doctor、status、verify 均不下载。

单曲 `--json` 返回 success、exit_code、files、summary 和 cache 等字段。目录或多输入返回 results、total、succeeded、failed。大批量可用 `--jsonl` 逐首读取。日志与进度走 stderr，`--quiet` 抑制常规输出，`--verbose` 显示诊断。机器协议版本为 cli_schema_version，错误详情见 error.code、message、retryable。

|退出码|含义|
|---|---|
|0 / 1|成功 / 未分类错误或多种原因全部失败|
|2 / 3|参数错误 / 输入无效|
|4 / 5|模型异常 / 设备不可用|
|6 / 7 / 8|解码 / 推理 / 写出失败|
|9|部分成功，逐项检查失败记录|

下列变量分别取自返回的 `files.analysis` 和 `files.enriched`。query 只读，字段使用点路径。段落编号从 1 开始，小节区间含两端，秒区间左闭右开，返回与区间重叠的事件。筛选段落或小节后字段相对每一行。

```sh
ss2 query "$ANALYSIS" --fields genres --top 3 --json
ss2 query "$ANALYSIS" --start 30 --end 60 --fields chords --json
ss2 query "$ENRICHED" --section chorus --section-index 1 --fields start,end,roman_numerals --json
ss2 query "$ENRICHED" --bars 18-20 --fields number,symbols --json
```

默认 `--reuse` 校验来源、内容指纹、设备、引擎、算法及模型版本后复用，缺少任务时补算相关依赖。`--skip-existing` 在完整命中时标记 skipped。`--force` 重算已保存与请求任务的并集。旧版无指纹结果保留，另建目录。原始分析更新时关联的旧衍生结果归档为 enriched.previous-摘要.json，指定 `--enrich` 可同时生成新版。避免多个进程同时写同一目标。

## 第五阶段 · 从已有结果分析编曲

```sh
uv run --offline ss2 enrich outputs/demo/analysis.json
uv run --offline ss2 enrich outputs/bench/cpu/1 --out-dir outputs/phase5
uv run --offline ss2 enrich outputs/demo/analysis.json --top 8 --threshold 0.35
```

`enrich` 只读分析 JSON，不加载 Torch、音频或模型。可一次传多个文件或递归处理目录。默认在原文件旁写 `enriched.json`，指定输出目录时按来源父目录名分组。同一输入重跑会更新衍生文件。部分任务输入也能处理，缺失项见 `source.missing`。分享结果前请检查本地路径。

- 看每小节弹什么，可读 `bars[].symbols`。完整时间片、级数、转位低音在 `bars[].chords`。小节内外都用秒，精确和弦时间轴保留首小节之前的事件。数字级数中 `5(7)` 代表五级七和弦，`6m` 代表六级小和弦。罗马数字按当前调式标记，低音另见 bass 和 symbol。
- 看段落差异，可读 `sections` 和 `structure`。主旋律含人声与器乐，分轨统计见 `melody.tracks`，未落入模型段落的音符另计。速度同时给出原始拍点口径和按拍号分母折算的 `rhythm.quarter_note`。
- 找反复出现的和声，可读 `harmony.common` 与 `harmony.repeated`。前者匹配内置模板，后者按覆盖的和弦数列出前 20 种。位置为起始小节、段落及秒区间。不同模式可能共享同一段音乐，不应累加次数。
- 英文原标签与中文展示名见 `genres.all`。排名和阈值筛选独立，默认取前 5 名并另列分数至少为 0.5 的标签。

详见[第五阶段 PRD](PHASE5_PRD.md)和[两首歌的测试记录](PHASE5_REPORT.md)。

## 验证

```sh
uv run python -m unittest discover -s tests -v
SONG_INTEGRATION=1 uv run python -m unittest discover -s tests -v
# 已按下文生成 CPU 和 MPS 两组基准结果时，可运行全部测试
SONG_INTEGRATION=1 SONG_BENCH_DIR=outputs/bench uv run python -m unittest discover -s tests -v
```

集成测试运行真实模型，将窗口临时缩为 7 秒，在 16 秒片段上检查三段拼接和尾窗。原始上游窗口为 300 秒。测试音频为 120 BPM、4/4、C–G–Am–F 合成乐段。识别结果为 119.93 BPM、C 大调、4/4，32 拍、32 个音符、8 段和弦、1 个曲式段、137 个风格分数。全任务单窗口 CPU 基线调用编码器 4 次，共享模式 1 次，除运行信息外输出相同。

## 整曲性能与内存检查

更新旧环境时先执行 `uv sync --locked` 安装新增的 psutil。正常分析不启用采样。使用以下命令在 JSON 中附带性能记录，或连续跑同一批音频。

```sh
uv run --offline ss2 --offline --profile --force --device mps "歌曲.mp3"
uv run --offline python scripts/benchmark.py --device cpu --repeat 2 "短歌.mp3" "长歌.mp3"
uv run --offline python scripts/benchmark.py --device mps --repeat 2 "短歌.mp3" "长歌.mp3"
SONG_BENCH_DIR=outputs/bench uv run --offline python -m unittest discover -s tests -p test_recordings.py
```

- `metadata.profile` 中的 load 是进程首次创建分析器的开销，批量时会重复展示。song 包括读取音频和分析。frames 包含 encoder 及逐帧任务头，keys、sections、melody、genres 记录各自的后处理，chords 包括独立网络和解码。嵌套时间不可直接求和。
- `peak_rss_mib` 和 `end_rss_mib` 统计整个进程在该阶段的驻留内存，包括文件映射页。MPS 另记 `peak_mps_driver_mib`、`end_mps_driver_mib`。这些指标口径不同，不应相加。采样间隔约 50 毫秒，瞬时峰值可能漏采。各阶段开始与结束也采样，子阶段有时会捕获父阶段错过的峰值。
- 基准脚本在同一进程中复用模型，按设备和轮次分开保存结果，逐曲检查后续轮次与第一轮的非 metadata 字段是否一致。终端另外显示操作系统记录的进程峰值。使用 macOS 或 Linux 运行，设备之间请顺序测速。
- 真实歌曲测试记录见 [第四阶段验收](PHASE4.md)。完整音频和逐曲分析结果仅保存在本机。

## 来源和许可

vendor 目录包含 anime-song 的 [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined)、[Tsumugi-Genres](https://github.com/anime-song/Tsumugi-Genres)、[Tsumugi-Chords](https://github.com/anime-song/Tsumugi-Chords)。提交号见 PRD，各自的 MIT 声明保存在对应包下。适配改动包括编码器频谱入口、窗口回调、旋律输出解码、曲风特征注入和和弦波形注入。三个模型的权重均按上游 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 仅供非商业用途，快照编号在 src/song_analyzer/models.py。统一使用 SheetSage2 v0.5.2 的调性解码，短转调可能与原版 Chords 不同。
