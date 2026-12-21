# Phase 5.5 PRD · SS2 的 Agent CLI

## 1. 目标和边界

在第五阶段编曲分析和第六阶段导出之间，交付可被人和 Agent 从任意目录调用的 ss2。用户可以先诊断、再分析、再按需查询。Agent 无需解析中文日志、拼接猜测文件名、重复推理或把整首歌的音符送入上下文。保留人类可读输出、既有 ss2 音频简写、六个单项任务、分析数据 1.x 及独立 enrich。不恢复旧入口。不涉及训练、网页、MIDI 或远程服务。

## 2. 命令契约

| 优先级 | 命令 | 行为 |
|---|---|---|
| P0 | ss2、help、help 命令 [子命令]、-h、--help | 展示对应层级用法、选项、示例和错误提示。无需模型和 Torch。每一级支持 -h/--help |
| P0 | analyze 文件或目录 [--tasks ...] | 一次接受多个路径，目录递归，稳定排序，重复路径去重。默认全部任务。显式路径优先用于消除歧义 |
| P0 | beats / keys / chords / sections / melody / genres | 单项快捷方式。和弦补调性及节拍，曲式和调性补节拍。与 analyze 共用推理选项 |
| P0 | enrich 分析文件或目录 | 沿用 --top、--threshold、--out-dir。仅读取 JSON，不需权重 |
| P0 | doctor [--tasks ...] [--device ...] | 报告环境、版本、工具、缓存来源、模型状态、设备及 ready，按请求判断就绪。缺少无关模型或可选解码工具不阻断 |
| P0 | query 单个结果文件 | 从 analysis.json 或 enriched.json 选择字段、段落、小节、时间范围及前 N 项。只读，不推理 |
| P1 | analyze 或单项命令加 --enrich | 原始结果成功后直接深度分析，返回两个实际路径。后处理失败保留原始结果并报告其路径 |
| P1 | config show / get 键 / set 键 值 | 管理 models-dir、device、offline。持久化前验证类型和路径。不写全局环境变量 |
| P1 | models list / status / verify / download | 列固定版本、检查文件大小、核对 SHA-256、下载或修复。支持按 --tasks 限制依赖，download --offline 仅本地检查 |
| P1 | version、--version | 输出 CLI 版本。机器协议和音乐数据版本分别标记 |

示例工作流

```sh
ss2 help query
ss2 doctor --tasks chords,sections --json
ss2 analyze "song.mp3" --offline --enrich --json
ss2 query /absolute/enriched.json --section chorus --section-index 1 --fields chord_progression,roman_numerals --json
ss2 query /absolute/enriched.json --bars 18-25 --fields symbols --json
ss2 query /absolute/analysis.json --start 30 --end 60 --fields chords,melody --json
```

## 3. P0 机器协议和错误处理

- 默认面向人类。--json 令 stdout 仅有一个 UTF-8 JSON 文档。单条任务直接返回对象，批量返回 results 和统计，包含失败项。--jsonl 用于逐文件输出并及时刷新。互斥参数报错。--quiet 抑制常规进度，--verbose 输出诊断，--progress 显示逐项进度，均通过 stderr。帮助和版本也可机器读取。
- 每条结果有 cli_schema_version、command、success。分析还返回 input、files（绝对路径）、实际设备、任务、summary、cache 和 elapsed_seconds。摘要含时长、BPM、调性、拍号、前五风格及计数。完整事件保存在文件中。query 返回 data，诊断返回 ready 和逐项状态。
- error 对象含稳定 code、可读 message、retryable，必要时提供 suggested_device。0 成功，1 未分类或多种失败，2 INVALID_ARGUMENT，3 INVALID_INPUT，4 MODEL_ERROR，5 DEVICE_UNAVAILABLE，6 DECODE_ERROR，7 INFERENCE_ERROR，8 OUTPUT_ERROR，9 PARTIAL_FAILURE。全部失败且原因相同返回对应码。脚本以 code 判断。单文件失败不阻断其他输入。
- 未知首词不再当作额外音频推理。允许已有路径、显式路径和已知音频扩展名的简写。疑似拼错子命令时给近似建议并在读音频、下载和写盘前退出。命令同名文件使用 ./ 或显式 analyze。

## 4. P0 查询规则

--fields 使用逗号分隔点路径，禁止执行表达式。默认只返回摘要或可用字段。--section 筛选同名段落，--section-index 从 1 开始。--bars N 或 N-M 为闭区间。段落和小节筛选互斥，字段相对选中行。--start、--end 使用秒和左闭右开区间，按时间点或重叠事件过滤，保留原事件时间。--top 为正整数并在过滤后限制列表。不存在的字段、无效区间或不支持的组合明确报错，合法空匹配返回空列表。原始数据缺少衍生字段时提示 enrich。

## 5. 模型位置与配置

运行参数 --models-dir 优先于 SONG_MODELS，再到用户配置、由已安装源码确认的仓库现有 models、系统用户缓存。拒绝根据调用目录猜测模型位置，不自动迁移或复制已有权重。兼容原仓库手动下载的模型。默认输出仍相对调用目录，--out-dir 显式覆盖。配置文件位于用户配置目录，可用 SS2_CONFIG 单独指定。默认 CPU、shared、允许按需下载。--offline 严禁模型联网，--online 显式覆盖离线配置。只有 config set 写配置。doctor 和 status 不主动下载，verify 对照随包清单校验。模型操作不影响 query、enrich、help 和 version。

## 6. 结果保护、复用与增量

- 以目标目录、音频来源、内容 SHA-256、引擎、设备、推理规则版本和任务相关模型快照判断可复用性。与文件名相同无关。缓存命中无需加载模型，返回 requested_tasks、reused_tasks、computed_tasks，文件中保留已有任务全集。增量时复用已算任务，必要的底层依赖允许随新任务重算，报告实际计算项。
- 默认智能复用，可明确 --reuse。--force 跳过命中并重算所需范围，避免丢失其他已有任务。--skip-existing 仅跳过已验证且覆盖请求的结果，不能用过期结果冒充命中。未带指纹的旧文件、来源/输入/参数不同或损坏的文件不静默覆盖，分配隔离路径。写入原子替换，原始分析更新时隔离旧衍生文件，避免误关联。并发写同一路径不在首版保证范围。
- 计算失败不得破坏原文件。完整数据不写入 stdout，禁止在一次缓存查询中隐式重跑音频。自动下载仅在需要推理且允许联网时发生。

## 7. 交付、验证和回退

1. 保留已有命令兼容测试。补充帮助树、未知命令、错误码、路径优先级、模型损坏、批量部分失败、缓存失效/补算、原子写入及 query 测试。检查 JSON 可解析，JSONL 逐行可解析。
2. 用第四阶段两首完整音频《蓝莲花》《杀死那个石家庄人》离线执行 analyze --enrich。对照原始分析的时间轴和计数，验证查询副歌、小节、时间、风格，重复运行及子任务不破坏全量文件。测试跨目录、中文空格、缺权重、混合失败及拼错命令。原测试结果只读。
3. 同步 README 和 skills/ss2/SKILL.md，保留无硬编码路径、无定位脚本的发现方式。说明配置、退出码、查询范围和限制。
4. 回退时可继续读取原始 1.x JSON，忽略新增元数据。对照测试用独立输出目录。保留旧结果和用户已有设置。不改变模型与音乐识别算法。
