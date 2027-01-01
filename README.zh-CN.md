<div align="center">

# 🧭 Bensz Auto Contribution

**面向人类—AI 软件协作的篡改可发现贡献记录器**

[![Release](https://img.shields.io/github/v/tag/huangwb8/bensz-auto-contribution?label=release&color=blue)](https://github.com/huangwb8/bensz-auto-contribution/tags)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![BAC Format](https://img.shields.io/badge/BAC_format-v2-7C3AED.svg)](docs/bac-tutorial.md)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[English](README.md) | [中文](README.zh-CN.md)

</div>

---

## BAC 是什么？

用 AI 编程工具做项目时，最终 diff 只能告诉我们“哪些行变了”，通常不能告诉我们“这些变化是怎样产生的”。需求可能来自人类，实现方案可能由 AI 提出，测试结果则来自工具。如果最后只剩一句“作者修改了这些代码”，协作过程里最有价值的上下文就丢失了。

**Bensz Auto Contribution（简称 BAC）** 是一个轻量命令行工具。它把这些上下文按发生顺序写进项目绑定的 `.bac` 文件：人类提出了什么、AI 生成或建议了什么、工具观察到了什么、文件实际变成了什么，以及人类何时审核或批准了结果。

**跨宿主兼容。** 同一个项目切换 Codex、Claude Code、Gemini CLI、OpenCode 等工具时，可以继续写入同一份 `.bac`。内置目录覆盖 CC Switch 的 17 个宿主。Codex 和 Claude Code 支持原生自动捕获，其余宿主可按自身能力使用本地 MCP 或 Shell 显式接入。新增宿主也可直接使用自定义 ID。 [接入方式与验证范围](docs/bac-tutorial.md#跨宿主显式接入)

可以把它理解成开发过程的“黑匣子”。它帮助团队在事后讲清楚过程、复核协作边界、发现记录被改动的痕迹；它不是作者裁判，也不替代机构或项目规则。

### 一分钟理解它的工作方式

```text
人类需求 → AI 方案/代码 → 文件变更 → 工具/测试证据 → 人类批准
```

每个箭头都会变成一条追加式事件。事件通过 hash 指向前一条记录，因此修改、删除或调换历史顺序会破坏链条。BAC 区分四类直接来源：

| 来源 | 含义 | 常见例子 |
| --- | --- | --- |
| `human` | 人类提供了意图或做出了决定 | 需求、约束、审阅、手写修改、批准 |
| `ai` | AI 生成或提出了工作 | 方案、代码草稿、重构、修复 |
| `tool` | 程序产生了可观察结果 | 命令输出、测试结果、diff 摘要 |
| `system` | BAC 自己记录的账本事件 | genesis、checkpoint、verification |

这里的来源表示“这条记录从哪里来”，不是把所有功劳粗暴地归给某一方。

## BAC 的理念

- **记录过程，不事后编故事。** 尽量在意图和证据产生时记录。
- **批准不等于创作。** 人类接受 AI 代码时，保留 `ai_generation`，再追加独立的 `human_approval`。
- **证据优先于声明。** 文件 hash、diff、命令退出码和测试结果，比未经核验的“已完成”更有用。
- **忠实保存输入。** BAC 保存原始 prompt 与独立的原文 hash，并对摘要和摘录脱敏。
- **诚实描述安全性。** BAC 是 tamper-evident（篡改可发现），不是 tamper-proof（绝对防篡改）。有写权限的人仍可能重写本地文件，但这种重写更容易被验证器识别；可选的签名远程 receipt 能进一步检查尾部截断。
- **人类始终在回路中。** 账本支持复核和争议重建，但不替代项目政策、机构规则或人的判断。

## 它适合什么场景？

只要一个成果由人类和 AI 共同完成，BAC 就能帮助保留过程上下文：

- **软件开发：** 把需求、生成代码、文件变更和测试证据串起来。
- **科研与写作：** 区分草稿、人类修改、工具检查和最终批准。
- **团队协作：** 复原谁做了什么决定、哪些内容由 AI 提出、哪些结果确实被工具观察到。

无论在哪种场景，规则都一样：记录每一步的来源和证据，不要从最终文档倒推所有权。

## 五分钟快速开始

### 环境与安装

- Python 3.10+
- 核心 CLI 无第三方依赖，MCP 接入使用可选的 `mcp` 扩展

```bash
python -m pip install bensz-auto-contribution
# 或在源码目录中：
python -m pip install -e .
```

### 初始化并记录一次协作

先核实目标账本的可见范围。以下示例在新项目根目录使用默认账本 `docs/contribution.bac`。私有输入应为每条命令加上全局选项 `--bac-file .bac-private/contribution.bac`，限制访问并排除版本跟踪。密钥不要入账。

```bash
# 已有账本跳过初始化
bac init
bac input doctor --json
bac inspect --human --json

# 仅在确认尚未记录时交付原文。接入时换成真实消息和宿主标识
printf '%s\n' '请实现哈希链验证器。' '保留现有命令。' | bac input record \
  --host codex --session-id demo-1 --message-index 1 \
  --summary "实现验证器并保留现有命令" --summary-source ai --json

# 分开记录 AI 工作和工具观察
bac record --event-type ai_generation --source-type ai \
  --summary "实现哈希链验证器"
bac record --event-type test_result --source-type tool \
  --summary "单元测试通过" \
  --command-text "python -m pytest -q" --exit-code 0

# 验证并查看时间线
bac verify
bac inspect
```

本仓库提供 Codex 和 Claude Code 的 `UserPromptSubmit` 项目钩子。Codex 首次使用时在 `/hooks` 中审阅并信任 BAC 钩子，也可捕获回合中的补充输入。Claude Code 从项目根目录启动时读取 `.claude/settings.json`。其他宿主可在收到用户消息时调用 `bac input record --host <宿主名>`。`Prompts.md` 导入适合历史补录或交叉核验。详见 [宿主接入与原文记录](docs/bac-tutorial.md#宿主自动捕获与原文记录)。

每个宿主只启用一个提交钩子。本仓库脚本已使用 `--native-output` 兼容严格解析回执的宿主。直接接入 Codex 时使用 `bac input hook --host codex --native-output`。配置存在无法证明捕获成功。用一条获准的非敏感多行消息验证，在 `bac inspect --human --json` 中按回执 `hookSpecificOutput.additionalContext` 中的 hash 定位唯一事件。已有钩子回执时复用该 hash 追加 AI 理解。无回执时先按宿主、会话、消息序号及消息摘要值核对，确认未入账且原文可信后才显式提交。重试复用相同标识和原文。

检查 `capture_status=full_text`，Shell 回执还应有 `recorded_full_text=true`。原生钩子找不到账本会返回 `captured=false`，可用 `--required` 使钩子失败。通用 `bac record` 仅写入指令摘要时即使成功也会警告，并返回 `recorded_full_text=false`。`bac verify --json` 和 `bac input doctor --json` 均统计历史与显式摘要缺口。缺少原文时如实报告，取得授权及可核对的原始日志后才用 `bac input backfill` 追加证据。

使用本地 MCP 时，在项目根目录运行以下命令，将导出的 JSON 添加到宿主或 CC Switch 的 MCP 配置。

```bash
python -m pip install -e '.[mcp]'
bac input harnesses --json
bac input mcp-config --host gemini-cli
```

原生钩子、Shell、stdio MCP 和日志导入默认保存原文。仅在受控环境用 `bac inspect --human --include-prompt --json` 导出原文。含私有内容的输入应写入私有账本。命中敏感模式或超出事件大小上限时，账本会记录原文缺失的原因。

宿主应先阅读授权范围内的必要材料，提炼具体目标、采纳范围、关键约束和验收要求，通过 `--summary "..." --summary-source ai` 保存；人类自行提供的摘要使用 `human`。显式摘要支持 1–4000 字符，经脱敏保存，不静默截断。不传摘要时仍立即捕获输入，但标明“摘录，尚未提炼意图”。

通过 `--reference-json '[{"path":"docs/report.md","hash":"sha256:<64位hex>","locator":"阶段 A/B"}]'` 绑定宿主实际读取的字节。`--reference-path docs/report.md` 只采集当前文件快照；需检测阅读后版本变化时使用带 hash 的入口。文件缺失或变化会明确失败，不生成虚假证据。必须先捕获输入时，可随后追加理解：

```bash
# 使用响应中的 input_event_hash。以相同会话和消息序号重试时也返回原值。
bac record --event-type ai_generation --source-type ai \
  --input-event-hash 'sha256:<原人类输入事件hash>' \
  --summary "人类要求修复报告全部阶段的并发丢失事件、证据版本漂移、错误缺少定位；自主选择方案并保留已有功能。"
bac inspect --human --json
```

人类时间线保留原输入，并附带来源独立的 AI 理解。采纳报告不等于人类原创报告，AI 摘要也不等于人类再次确认；验证通过仅说明结构和哈希链有效，不能证明理解正确。详见[宿主集成与行为样例](docs/bac-tutorial.md#先理解目标再记录摘要)。

所有命令都支持 `--root`（指定目标项目）和 `--bac-file`（指定自定义账本路径）。`init`、`record`、`input`、`verify`、`repair`、`inspect` 还支持 `--json`，便于 AI tool 和自动化流程调用。

## `.bac` 文件里有什么？

默认文件是一个基于 ZIP 的 v2 容器，但用户通常只需维护这一个文件：

```text
docs/contribution.bac
├── manifest.json
└── events/
    ├── 000000000001.json
    └── 000000000002.json
```

`manifest.json` 保存项目绑定和存储约定；每条事件是 canonical JSON，包含：

- 事件类型、直接来源、信任等级和时间戳；
- 项目上下文（根目录绑定、git commit/branch、工作区状态）；
- 描述工作内容的 payload（摘要、命令或文件快照）；
- 文件 hash、diff 摘要、退出码、测试结果等 evidence；
- `prev_event_hash` 与 `event_hash`，共同形成可验证哈希链。

验证器会检查 ZIP 结构、重复路径、事件编号连续性、manifest/genesis 一致性、来源语义和重算后的哈希链。字段级示例见 [BAC 工作原理教程](docs/bac-tutorial.md)。

## 常见工作流

### 查看人类贡献

```bash
bac inspect --human
bac inspect --source-type human --since 2026-05-01 --until 2026-05-31 --json
```

只写日期时按 UTC 自然日解释；需要精确边界时传 ISO-8601 时间戳。人类批准 AI 工作时，应追加指向前序 AI 事件的 `human_approval`；BAC 不会因此把 AI 生成改写成人类创作。

### Checkpoint、修复与并发写入

```bash
bac record --event-type checkpoint --source-type system --summary "记录当前 head hash"
bac repair stale-tail --json              # 只生成计划
bac repair stale-tail --json --apply      # 审阅计划后再应用
```

日常写入使用单账本 OS 锁，在锁内读取最新 head、重建临时容器、验证后原子替换，保护并发 `bac record`。`repair stale-tail` 是严格受限的维护命令：只允许修复机械性尾部分叉，拒绝内容/归因修改、signed 或 anchored 事件、checkpoint 以及非尾部断链。

### 项目绑定与目录迁移

账本沿用 genesis 中的 `project.root_hash` 作为稳定绑定。添加、修改或移除 Git `origin` 只更新事件上下文，不改变该标识。写入器在替换前完整验证候选容器与事件链；校验出错时保留原文件。

项目移动或复制到新目录后，先显式接受新位置，再继续记录：

```bash
bac --root /path/to/moved-project project rebind --json
```

自定义账本路径需同时传入原有全局参数 `--bac-file`。重绑定会追加 `source_type=system` 的 `verification` 事件，记录旧路径和新路径，保留 genesis、manifest 及全部历史事件 hash；它记录显式本地操作，不证明项目所有权或身份真实性。普通写入遇到目录不一致会被拒绝。已混入不同 root_hash 的故障账本仍会校验失败，升级或重绑定不会修复其历史；应保留原件并单独审查恢复方案，`repair stale-tail` 也不适用于此类故障。

### 可选的隐私保护锚定

`bac init` 默认是本地优先的 `hybrid` 模式。请求只发送盲化 `anchor_hash`（可选低敏 client summary），不上传 `.bac` 内容、路径、diff、prompt、actor、项目名或原始 head hash。

```bash
bac anchor request --json
bac anchor import --receipt-file receipt.json --public-key "$ANCHOR_PUBLIC_KEY"
bac verify --require-anchor
```

自托管 reference server：

```bash
docker compose -f server/docker-compose.yml up --build
```

`bac cloud register/login/link/status` 提供可选的面向用户流程。token 保存在本机用户配置中，不写入 `.bac`；生产锚定写入要求安全 HTTPS 和 token。

## 安全边界：它能证明什么，不能证明什么？

BAC 能发现事件内容被编辑、事件缺失或重排、重复 ZIP 成员、哈希链断裂、checkpoint 不一致和常见的来源漂白模式。它不能保证现实中的每个动作都被记录，也不能阻止有写权限的人重写账本，更不能单独裁定作者、版权或责任。远程签名 receipt 只能证明某个盲化 head 在服务端时间点存在，不能证明历史记录完整无缺。

因此，`.bac` 应被理解为**带有明确边界、可复核的过程证据**，而不是不可质疑的真相来源。

## 新用户常问

**需要记录每一次按键吗？** 不需要。记录有意义的阶段即可：意图、AI 工作、文件证据、工具结果和批准。AI tool 宿主可以自动记录最早的人类输入事件。

**初始化前发生的工作还能还原吗？** 只能依赖手头仍保留的证据。prompt log 或导入的笔记可以帮助补录，但事后记录天然弱于当时记录。

**`.bac` 是作者证明或法律凭证吗？** 不是。它是可复核的过程记录；作者归属和责任仍由机构、期刊、合同和相关人员决定。

**验证失败怎么办？** 先阅读验证报告。如果只是机械性尾部分叉，可用 `bac repair stale-tail` 生成受限的 dry-run 计划；涉及内容或归因重写时，命令会拒绝执行。

## VS Code 查看器

在 VS Code 中点击 `.bac`，可阅读贡献时间线、筛选四类来源、比较 HEAD／暂存区／工作区账本变化，并跳转到关联代码 diff。完整验证复用 BAC CLI，查看与 Git 比较无需 Python。插件源码和安装说明见 [softwares/vscode-plugin](softwares/vscode-plugin/README.md)。

## 开发与测试

```bash
python -m pytest -q
python -m unittest discover -s tests -v
python -m pip install --upgrade build twine
python -m build
python -m twine check dist/*
```

测试覆盖 canonicalization、v2 容器、哈希链、篡改检测、脱敏、checkpoint、私有 anchor receipt、服务端流程和 CLI 端到端行为。发布流程见 [PyPI 发布](docs/pypi-release.md) 与 [DockerHub 发布](docs/dockerhub-release.md)。

## 仓库导航

```text
src/bac/       CLI、事件模型、存储、验证、锚定、报告
tests/         客户端与端到端测试
server/        可选的 reference anchor server
docs/          BAC 教程、发布指南和计划
softwares/vscode-plugin/  VS Code BAC 查看器、界面、测试和构建配置
```

## 参与贡献

欢迎围绕 `.bac` 格式、威胁模型、AI tool 适配器、验证逻辑、签名/时间戳和开发者体验提交 issue 或 pull request。修改归因逻辑时请保持边界准确：BAC 记录过程与证据，不宣称不可修改的最终归属。

## 许可证

MIT License
