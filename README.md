# Song Analyzer

在本地从音频提取节拍、小节、调性、主旋律、曲式、和弦和 137 类风格分数。[PRD 与字段说明](PRD.md) 中列出了任务依赖和各字段的计算口径。

## 运行

在本项目根目录运行。需要 uv、Python 3.11 或 3.12、curl，建议安装 FFmpeg 处理 M4A 等格式。已测试 macOS arm64、Python 3.12.7、Torch 和 Torchaudio 2.11.0。

```sh
uv sync --locked
uv run song-analyze models download
uv run song-analyze doctor
uv run --offline song-analyze "歌曲.mp3" --offline
```

本机已配置好依赖和权重，可从最后一条开始。第一个 --offline 约束 uv，第二个约束模型下载。也可直接运行 .venv/bin/song-analyze。省略应用的 --offline 时，按需从 Hugging Face 下载缺失的模型包。默认缓存为当前目录的 models/，可以设置 SONG_MODELS 指向其他路径。下载时验证文件大小与 SHA-256，平时只检查大小。缓存损坏时移走对应文件再重新下载。音频不会上传。

```sh
uv run song-analyze "./音乐目录" --offline --device mps
uv run song-analyze a.wav b.flac --tasks genres,chords --out-dir results
uv run song-analyze a.wav --engine baseline --device cpu
```

- 默认使用 shared 和 CPU。MPS 加速卷积与 Transformer，频谱预处理、各任务头和和弦网络留在 CPU。MPS 不可用时显式报错。CUDA 入口保留，尚未实测。
- tasks 可取 beats、keys、sections、melody、chords、genres，以英文逗号分隔，默认全部。和弦依赖调性和节拍，调性与曲式依赖节拍。只运行一个独立任务时直接调用上游单任务接口。
- 每首歌生成 outputs/歌曲名/analysis.json，同一源文件重跑覆盖原结果，比较不同参数时请指定不同的 --out-dir。同名异源文件追加路径摘要。批次中某个文件失败会继续后续文件，最终返回 1。
- JSON 中时间以秒计，主旋律 pitch 为 MIDI 音高，track 0 为人声、1 为器乐。调性和速度可能随时间改变。BPM 根据模型拍点估算，不做半速或倍速纠正。genres 分数相互独立，不能按占比解释。metadata.seconds 仅统计单曲分析时间，不含模型加载、FFmpeg 转换和写盘。JSON 包含本地绝对路径，对外分享前注意检查。

## 验证

```sh
uv run python tests/fixture.py demo.wav
uv run song-analyze demo.wav --offline
uv run python -m unittest discover -s tests -v
SONG_INTEGRATION=1 uv run python -m unittest discover -s tests -v
```

集成测试运行真实模型，将窗口临时缩为 7 秒，在 16 秒片段上检查三段拼接和尾窗。原始上游窗口为 300 秒。测试音频为 120 BPM、4/4、C–G–Am–F 合成乐段。识别结果为 119.93 BPM、C 大调、4/4，32 拍、32 个音符、8 段和弦、1 个曲式段、137 个风格分数。全任务单窗口 CPU 基线调用编码器 4 次，共享模式 1 次，除运行信息外输出相同。

本机顺序运行共享模式，每段记录第二次的推理时间，64 秒样本由 16 秒片段重复四次。测速发生在合并两路音频读取之前。

| 音频 | CPU | MPS | 曲风分数最大绝对差 |
|---|---:|---:|---:|
| 16 秒 | 3.019 秒 | 2.273 秒 | 0.00000138 |
| 64 秒 | 10.579 秒 | 8.607 秒 | 0.00000319 |

两段的曲风前五名、主调、节拍、和弦、音符和结构一致。另测了中文同名 MP3 和 M4A、损坏文件、离线缺权重。合成音频验证流程和一致性，不能代表真实整曲准确率或长音频内存成本。

## 来源和许可

vendor 目录包含 anime-song 的 [SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined)、[Tsumugi-Genres](https://github.com/anime-song/Tsumugi-Genres)、[Tsumugi-Chords](https://github.com/anime-song/Tsumugi-Chords)。提交号见 PRD，各自的 MIT 声明保存在对应包下。适配改动包括编码器频谱入口、窗口回调、旋律输出解码、曲风特征注入和和弦波形注入。三个模型的权重均按上游 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 仅供非商业用途，快照编号在 src/song_analyzer/models.py。统一使用 SheetSage2 v0.5.2 的调性解码，短转调可能与原版 Chords 不同。
