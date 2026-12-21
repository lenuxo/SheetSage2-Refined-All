# 本地歌曲分析工具 · 改造 PRD v1.0

已完成[整曲性能优化](../reports/performance.md)、[第五阶段编曲分析](arrangement.md)和 [Phase 5.5 的 Agent CLI](cli.md)。CLI、缓存、配置和错误处理以 Phase 5.5 为准。

## 1. 目标和边界

为在 Apple Silicon Mac 上做音乐研究、编曲或批量整理本地歌曲的用户提供一个入口。用户给出文件或目录，得到可读摘要和可被其他程序直接消费的带时间轴 JSON。歌曲始终留在本机。仅安装依赖和获取公开模型需要联网。

交付顺序为 P0 三个模型的 CPU 基线与统一输出，P1 共享编码器，P2 MPS 适配。每阶段保留前一阶段的可运行路径。暂不提供网页服务、训练、分轨、歌词识别、云端推理和完整自回归解码。HTML、MIDI、LAB、CSV 和交互式报告列入后续版本。

## 2. 固定输入和模型

| 来源 | 源码提交 | 用途 |
|---|---|---|
| [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined) | edb9e7562be134aac92d1eadf5bfe868453d9386 | 节拍、拍号、调性、主旋律、结构 |
| [Tsumugi-Chords](https://github.com/anime-song/Tsumugi-Chords) | 755b1e2a3838853c66321dfe29a5fc2c7bf0c325 | 和弦区间、根音、性质、低音与两种记谱 |
| [Tsumugi-Genres](https://github.com/anime-song/Tsumugi-Genres) | 9fa72bac126b1818db597bddc0c030c6bd8ed112 | 全曲 137 类独立分数 |

源码随项目保留 MIT 声明。权重按上游 CC BY-NC 4.0 单独缓存，不进 Git。固定模型快照并记录版本，预留约 3 GB 权重空间和依赖安装空间。统一 SheetSage2 v0.5.2，采用其调性最短 4 小节配置。Chords 原生依赖 v0.5.0，已核对五份相关权重一致，调性分段可能不同。基线和优化使用同一配置以隔离该差异。

## 3. 用户流程与命令契约

```sh
uv sync --locked
uv run ss2 --version
uv run ss2 models download
uv run ss2 doctor
uv run ss2 song.mp3 --device cpu --offline
uv run ss2 analyze ./music --tasks chords,genres --out-dir outputs
uv run ss2 song.wav --engine baseline --device cpu
uv run ss2 song.wav --engine shared --device mps
```

- 主命令为 `ss2`。直接传路径等价于 `ss2 analyze 路径`。单项子命令为 `chords`、`genres`、`melody`、`beats`、`keys`、`sections`。默认入口和 analyze 支持 `--tasks` 组合。所有分析命令共用输出格式和设备、性能采样、离线及批量选项。
- 输入为一个或多个本地文件或目录。目录递归、稳定排序，覆盖 WAV、FLAC、MP3、M4A、OGG、AIFF、AAC、Opus，必要时用 FFmpeg 解码。空目录和无法解码的文件明确报错。
- 默认全任务。可选 beats、keys、melody、sections、chords、genres。调性、结构、和弦自动补齐节拍，和弦自动补齐调性。显示实际运行的任务。批量顺序处理，同一进程复用模型。
- 首次分析允许自动下载，离线模式只读本地权重，缺失时指出路径和补救命令。doctor 无需联网，报告设备、版本、FFmpeg 和模型状态。
- 默认写 outputs/歌曲名/analysis.json。来源、内容指纹、设备、引擎、算法和模型版本兼容时，默认复用已有任务，补算缺失任务及依赖。写入采用原子替换。脚本从 `files.analysis` 读取实际路径。终端展示摘要、耗时与输出路径。单曲失败不影响后续文件，批量部分成功返回 9，全部失败返回相应错误码或 1。参数错误返回 2。
- 默认使用验证通过的共享引擎和 CPU。显式请求不可用设备须明确报错。MPS 仅在本机对照验证并测得收益后才考虑自动启用。保留 CUDA 显式选择。

## 4. 原始分析 JSON v1.0

下表描述 `analysis.json`。加 `--enrich` 后另写 [enriched.json](arrangement.md)。命令行 `--json` 返回的[执行结果](cli.md)使用独立的 `cli_schema_version`，通过 `files` 指向数据文件。

UTF-8，时间以音频起点为 0，单位秒，区间按起点排序，结束时间不含在内。禁止 NaN 和 Infinity。未运行或无结果的序列用空数组，缺失摘要用 null，通过 metadata.tasks 区分。新增可选字段向后兼容，破坏性调整提升主版本。

| 字段 | 内容与口径 |
|---|---|
| schema_version | 字符串 1.0 |
| audio | filename、来源路径、duration |
| summary | bpm 为 60 除以正拍间隔中位数，按模型拍点计数。key 为累计时长最长调性，time_signature 为最常见小节拍号 |
| beats、downbeats | 数值秒数组 |
| bars | start、beats、unit、meter，保留末尾不完整小节 |
| time_signatures、tempo_changes | 拍号变化点和逐小节速度估计，后者是测量值，微小波动不表示实际变速 |
| keys、sections | start、end、key 或 label、bars |
| melody | start、end、MIDI 音高及上游音符属性 |
| chords | start、end、symbol、label（Harte）、root、quality、bass，N 表示无和弦 |
| genres | id、name、score 降序，分数独立，不做总和归一化 |
| metadata | 已保存任务、设备、引擎、权重版本、缓存签名 signature、最近一次推理耗时 seconds、可选性能采样 profile |

## 5. 技术方案

P0 使用 uv 锁定 Python 依赖，保留三个上游包与版本记录。通过各任务原生接口取得参考输出。传入统一 beats、downbeats、keys 给和弦模型，避免再次预测。保留原始声道，SheetSage2 使用 24 kHz 单声道，Chords 使用 25.6 kHz 双声道。格式兼容转换写临时文件，结束即清理。

P1 在适配层共享同一个编码器和每个窗口的状态，提取节拍、旋律完整输出、调性所需基础和弦特征、曲式特征和曲风第 10、12、14、16 层。逐窗释放大张量，避免整曲缓存所有层。曲风聚合遵循上游按秒平均和尾窗截断。独立保留 Tsumugi 和弦网络。基线仍可选，便于回归。

P2 分别检测 MPS 构建和运行时可用性。优先加速编码器，保留 CPU 上的解码、Numba 及不兼容运算。记录实际设备分工。相同音频、模型、任务下测量预热后的耗时与差异。无可靠加速则保持 CPU 默认。

## 6. 验收与回滚

1. P0 用可复现的音乐片段完成真实 CPU 推理，六项任务有有效输出，137 个风格分数在 0 到 1 之间。验证离线再运行、单任务、批量、重名、坏文件和缺权重。单元测试覆盖 JSON 与摘要边界。合成片段只验证连通性，真实歌曲准确率需另行标注评测。
2. P1 同一输入对比基线，CPU 离散标签和时间一致，概率最大绝对误差不超过 1e-5。统计编码器调用次数，每个窗口一次。验证多窗口拼接和尾窗。差异超标可切回 baseline。
3. P2 在可用的 Mac 上比较 CPU 与 MPS。检查风格前五、主调、和弦与结构标签、节拍和旋律，记录最大分数偏差和耗时。若出现标签变化、时间偏移超过 40 ms 或曲风分数偏差超过 0.01，标为实验功能并记录差异。
4. 交付 README、锁文件、模型获取命令、测试和实测记录。长音频内存和速度以实测为准，短样本结果不外推。原生崩溃、内存耗尽、网络不可用等限制需记录。用户音频和生成结果不随代码分发。

## 7. 后续迭代

以稳定 JSON 为唯一导出源，依次增加 MIDI 主旋律、LAB 和弦、CSV 时间轴、可播放 HTML。需要额外评测的项目包括不同风格、转调、奇数拍、静音和超过五分钟歌曲。
