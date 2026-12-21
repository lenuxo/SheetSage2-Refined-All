# ss2 项目文档

[English README](../README.md) · [中文使用指南](../README.zh-CN.md)

| 主题 | 设计与字段说明 | 实测与验收 |
|---|---|---|
| 音频分析 | [模型来源、任务依赖与 analysis.json](specs/audio-analysis.md) | [整曲性能、内存与 CPU/MPS 对照](reports/performance.md) |
| 编曲分析 | [小节、和声进行与 enriched.json](specs/arrangement.md) | [两首歌曲的编曲分析](reports/arrangement.md) |
| 命令行与 Agent | [命令、缓存、查询与退出码](specs/cli.md) | [批处理、增量计算与错误处理](reports/cli.md) |

文档中的命令默认在仓库根目录执行。复测整曲分析时需自备音频，仓库不包含测试歌曲或历史分析结果。
