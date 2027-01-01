# BAC 工作原理教程

本文面向第一次阅读 `.bac` 文件的人，解释当前 `bac` 包如何记录贡献、每条记录里的字段是什么意思，以及验证器为什么能发现常见篡改。

## 核心概念

`.bac` 是一个单文件 ZIP 容器，默认文件是 `docs/contribution.bac`。如果项目根目录下还没有 `docs/`，`bac init` 会自动创建。用户通常只需要看到这一个文件；工具会在容器内部维护 manifest、事件序列和后续可扩展的证据文件。

当前 v2 容器至少包含：

```text
manifest.json
events/000000000001.json
events/000000000002.json
```

`manifest.json` 记录容器版本、事件格式、项目绑定信息、初始事件 hash 和存储约定。`events/` 下每个文件是一条 canonical JSON 事件，文件名从 `000000000001.json` 开始连续递增。当前实现不会原地修改历史事件，而是为新事件写入新的内部事件条目。

一个 `.bac` 文件可以理解为项目贡献时间线：

```text
genesis -> human_instruction -> ai_generation -> file_change -> test_result -> checkpoint
```

每条事件都会记录：

- 谁或什么来源产生了这条记录
- 这条记录描述了什么贡献或证据
- 当前项目上下文是什么
- 前一条事件的 hash 是什么
- 当前事件自身的 hash 是什么

这使 `.bac` 具备 tamper-evident 能力：它不能阻止别人编辑 ZIP 文件，但编辑、插入、删除、复制隐藏内部条目或重排历史事件后，验证器可以发现容器结构异常、hash 不匹配或链条断裂。

## 受限尾部修复

`bac repair stale-tail` 用于处理历史账本中已经存在的机械性尾部分叉，例如工具基于旧 head 写入事件、并发追加或 git 回退/合并导致最后几条事件的 `prev_event_hash` 接到了较早的 head。

普通 CLI 写入已经通过项目目录外的单账本 OS 锁串行化：`bac record`、`bac input record`、`bac input import-log` 和 `bac config set` 会在同一临界区内读取最新 head、构造事件并追加写入。锁由解析后的 `.bac` 路径派生，因此不会在账本旁边留下 `.bac.lock` sidecar 文件；旧版本已经留下的项目内 sidecar lock，可在确认没有 BAC 命令运行后删除。追加时不会原地修改 ZIP 尾部，而是先在同目录写出临时 ZIP 容器，验证通过后再原子替换原账本。因此日常并发写入应优先依赖锁定写入路径；只有账本已经出现坏尾部时，才使用 repair。

该命令不是通用历史重写工具。它默认 dry-run，只在能够按容器事件顺序唯一证明为尾部 stale-head 断链时生成计划。允许变更的字段只有：

- `prev_event_hash`
- `event_hash`

其它字段，包括 `event_id`、`event_type`、`source_type`、`trust_level`、`actor`、`payload`、`evidence`、`redactions` 和 `signature`，都不能被 repair 修改。若事件内容被篡改、归因字段被改写、断链位于中间、尾部包含 signed/anchored/checkpointed 事件，或修复后仍无法通过验证，命令会拒绝执行。

实际执行 `--apply` 后，BAC 会先重写修复后的 ZIP 容器，再追加一条 `tool_command/source_type=tool` 的 repair record，并追加本地 checkpoint，保留修复行为本身的审计线索。

## 快速流程

先安装本地包：

```bash
python -m pip install -e .
```

在项目根目录先确认账本路径和可见范围。以下示例在新项目中使用默认账本 `docs/contribution.bac`。已有账本跳过初始化。私有输入应为每条命令指定同一个项目内私有路径，如 `bac --bac-file .bac-private/contribution.bac …`，并设置访问权限、排除版本跟踪。密钥不要入账。

```bash
bac init
bac input doctor --json
bac inspect --human --json
```

若原生钩子已返回本次 `input_event_hash`，直接复用它，AI 的理解可另记为关联的 `ai_generation`。无回执时先在目标账本按宿主、会话、序号和消息摘要值核对。确认尚未记录且持有可信原文后，再通过标准输入或 `--message-file` 交付。以下两行是演示输入，接入时传入实际消息、宿主、稳定会话 ID 和消息序号，重试沿用原值。

```bash
printf '%s\n' '请添加 BAC 验证流程。' '保留现有命令。' | bac input record \
  --host codex --session-id demo-1 --message-index 1 \
  --summary "添加验证流程并保留现有命令" --summary-source ai --json
bac inspect --human --json
```

核对返回的 `input_event_hash` 对应唯一一条人类输入。`capture_status=full_text` 和 `recorded_full_text=true` 表示此事件保存了原文。退出码为零或 `status=recorded` 只能说明命令成功或已写入事件。缺少可信原文时报告缺口，不用摘要重建原话。

若另有获准导入且尚未记录的历史消息，可从项目内日志补充导入。不要将已捕获的消息再次导入。

```bash
bac input import-log --source-file Prompts.md
```

记录 AI 生成或修改：

```bash
bac record \
  --event-type ai_generation \
  --source-type ai \
  --summary "AI 生成哈希链验证实现"
```

记录文件变更证据：

```bash
bac record \
  --event-type file_change \
  --source-type ai \
  --summary "更新验证器逻辑" \
  --path src/bac/core/verify.py
```

记录工具执行结果：

```bash
bac record \
  --event-type test_result \
  --source-type tool \
  --summary "单元测试通过" \
  --command-text "python -m pytest -q" \
  --exit-code 0
```

记录本地 checkpoint：

```bash
bac record \
  --event-type checkpoint \
  --source-type system \
  --summary "记录当前 head hash"
```

验证账本：

```bash
bac verify
```

为机械性 stale-tail 尾部分叉生成修复计划。默认只输出计划，不写入文件：

```bash
bac repair stale-tail --json
```

确认计划后再显式应用：

```bash
bac repair stale-tail --json --apply
```

查看时间线：

```bash
bac inspect
```

生成隐私保护 anchor request：

```bash
bac anchor request --json
```

导入远程服务返回的 signed receipt，并在审计场景要求有效 receipt：

```bash
bac anchor import --receipt-file receipt.json --public-key "$ANCHOR_PUBLIC_KEY"
bac verify --require-anchor
```

## 一条事件的结构

下面是简化后的事件示例：

```json
{
  "format": "bac.event.v2",
  "event_id": "bac_20260528T020756Z_c77031f6bcee4466",
  "event_type": "file_change",
  "source_type": "ai",
  "trust_level": "observed",
  "created_at": "2026-05-28T02:07:56Z",
  "project": {
    "root_path": "/path/to/project",
    "root_hash": "sha256:...",
    "git_remote": "git@github.com:example/repo.git",
    "git_commit": "abc123...",
    "git_branch": "main",
    "worktree_dirty": true
  },
  "actor": {
    "declared_name": "ai",
    "declared_kind": "ai",
    "session_id": "optional-session"
  },
  "payload": {
    "summary": "更新验证器逻辑",
    "files": [
      {
        "path": "src/bac/core/verify.py",
        "exists": true,
        "after_hash": "sha256:..."
      }
    ]
  },
  "evidence": [
    {
      "type": "git_diff_summary",
      "hash": "sha256:...",
      "redacted": false,
      "summary": " src/bac/core/verify.py | 10 +++++-----"
    }
  ],
  "redactions": [],
  "prev_event_hash": "sha256:...",
  "event_hash": "sha256:...",
  "signature": null
}
```

## 顶层字段含义

`format`

固定为 `bac.event.v2`。验证器用它判断当前事件是否属于支持的 BAC 事件格式。

`event_id`

事件唯一标识，当前由 UTC 时间戳和随机后缀组成，例如 `bac_20260528T020756Z_c77031f6bcee4466`。它方便人类定位事件，但 hash 链安全性不依赖它的不可预测性。

`event_type`

事件类型，描述这条记录“在贡献流程里代表什么”。当前支持：

- `genesis`：账本初始化事件，只能作为第一条事件
- `session_started`：会话开始
- `human_instruction`：人类需求、约束或指令
- `ai_plan`：AI 计划
- `ai_generation`：AI 生成内容、方案或代码
- `tool_command`：工具命令执行
- `file_snapshot`：文件快照
- `file_change`：文件变更
- `test_result`：测试或验证结果
- `human_review`：人类审阅意见
- `human_approval`：人类授权或确认
- `checkpoint`：记录当前 head hash，降低尾部截断风险
- `verification`：验证动作或验证结果

`source_type`

来源类型，回答“这条记录的直接来源是谁”。当前必须是以下四类之一：

- `human`：人类输入，例如需求、约束、审阅、批准、手写修改
- `ai`：AI 的推理、计划、生成、重构建议或修复意图
- `tool`：命令、测试、格式化器、linter、git 等工具输出
- `system`：BAC 工具自身或运行环境产生的系统事件

`source_type` 记录直接来源，不是偏好的署名标签。人类批准、合并或授权 AI 产物时，不应把 AI 生成内容改写为 `human`；正确做法是保留一条 `ai_generation/source_type=ai`，再追加一条 `human_approval/source_type=human`。这种把 AI 或工具实际产物伪装为人类创作的做法称为贡献来源漂白。

`human_approval` 可以用 payload 链接被批准的前序事件：

```json
{
  "event_type": "human_approval",
  "source_type": "human",
  "payload": {
    "summary": "Human approved AI-generated implementation",
    "approves_event_hash": "sha256:<previous-ai-event-hash>",
    "approval_scope": "accept_for_merge"
  }
}
```

其中 `approves_event_hash` 必须指向同一账本中已经存在的前序事件。批准事实不会改变被批准事件的创作来源。

`trust_level`

信任等级，描述这条记录的可信依据。当前支持：

- `declared`：声明型记录，例如人类需求或 AI 生成说明
- `observed`：由工具观察到的事实，例如文件 hash、命令退出码、git diff 摘要
- `signed`：预留给签名事件；当前事件签名尚未实现，普通事件不能自称为 `signed`
- `verified`：验证或 checkpoint 类事件
- `anchored`：仅用于带有效远程 receipt 的 checkpoint 事件

当前默认规则是：`human` 和 `ai` 的普通贡献通常是 `declared`；文件变更、测试结果和工具命令通常是 `observed`；普通本地 `checkpoint` 是 `verified`。`bac record` 不允许直接创建 `signed` 或 `anchored`，其中 `anchored` 只能由 `bac anchor import` 或 `bac anchor push` 在 receipt 验签后生成。

`created_at`

事件创建时间，格式是 UTC ISO-8601，必须以 `Z` 结尾。验证器会检查时间格式，并在发现时间倒退时给出 warning。

`project`

项目上下文，用于把事件绑定到具体项目。它不是完整项目快照，而是记录关键上下文：

- `root_path`：项目根路径。若在 git 仓库内运行，优先使用 git 仓库根目录
- `root_hash`：genesis 初始化时基于 `root_path` 和 `git_remote` 计算，后续事件沿用的稳定项目绑定 hash；不会随 origin 更新而重新计算
- `git_remote`：当前仓库的 `remote.origin.url`，不存在时为 `null`
- `git_commit`：当前 `HEAD` commit，不在 git 仓库或无 commit 时为 `null`
- `git_branch`：当前分支名，不存在时为 `null`
- `worktree_dirty`：运行时工作区是否有未提交改动

验证器会要求同一个 `.bac` 文件里的 `project.root_hash` 保持一致，从而发现账本被混入其它项目事件的情况。

CLI 的普通追加、人类输入与日志导入、配置、checkpoint 和 repair 记录都会显式沿用既有绑定，同时采集当时的 remote、commit、branch 和工作区状态。低层 Python 调用 `build_record_event`、`build_human_input_event` 或 `build_anchor_checkpoint_event` 时，应传入已验证账本末条事件的 `project`，即 `project_binding=events[-1]["project"]`；不传该参数时仍采集当前上下文，但追加器会拒绝不一致的候选，不会静默改写事件 hash。替换前会完整验证候选容器和事件链，错误保留事件定位并阻止落盘，warning 不阻止写入。

项目目录变化后，普通写入会提示先运行 `bac --root /path/to/new-root project rebind --json`；自定义账本同时指定全局 `--bac-file`。该命令先验证现有账本，再追加 `verification` / `source_type=system` / `trust_level=observed` 事件，其 `payload.project_rebinding` 包含 `format=bac.project_rebinding.v1`、`from_root_path` 和 `to_root_path`。新事件保留原 `root_hash`，记录新 `root_path` 及当前 Git 上下文；旧事件与 manifest 的内容、hash 均不变。路径已一致时返回 `unchanged`，不追加事件。命令不自动请求远程锚定；如需锚定本次重绑定，再运行 `bac anchor push`。

重绑定是对本地账本位置的显式接受，不是人类身份认证，也不证明两个目录的内容确实属于同一项目。调用方需确认目标账本与项目关系；不得为了消除 fail 而把无关项目混为一体。已有多个 `root_hash` 的账本仍会被拒绝，不能通过本命令或 `repair stale-tail` 无痕修复；应保留原件、原始事件 hash 和外部 receipt，单独审查恢复方案。

`actor`

声明的操作者信息。默认由 CLI 参数生成：

- `declared_name`：声明名称
- `declared_kind`：声明类型
- `session_id`：可选会话标识

注意：当前 v2 里 `actor` 是声明信息，不等同于强身份认证。需要身份真实性时，应结合未来签名或外部可信身份机制。

`payload`

事件主体内容。至少会包含 `summary`。不同参数会写入不同内容：

- `--summary` 会写入 `payload.summary`
- `--path` 会收集文件快照并写入 `payload.files`
- `--command-text` 会写入 `payload.command`
- `--exit-code` 会写入 `payload.exit_code`
- `--payload-json` 会先作为附加对象写入 payload，再由 `summary` 覆盖或补充摘要
- `checkpoint` 事件会额外写入 `payload.checkpointed_head_hash`

`evidence`

证据列表。当前主要包括通过 `--path` 收集到的 `git diff --stat` 摘要。每个证据对象通常包含：

- `type`：证据类型，例如 `git_diff_summary`
- `hash`：证据内容的 sha256
- `redacted`：证据是否经过脱敏
- `summary`：人类可读的证据摘要

也可以用 `--evidence-json` 传入额外证据列表。

`redactions`

脱敏记录。BAC 会在写入前扫描 payload 和 evidence，遇到私钥、常见 API key、token、password、authorization、cookie 或过长字符串时进行脱敏或截断，并在这里记录脱敏路径和原因。

示例：

```json
[
  {
    "path": "$.command",
    "reason": "sensitive_pattern"
  }
]
```

`prev_event_hash`

前一条事件的 `event_hash`。第一条 `genesis` 事件必须是 `null`。从第二条事件开始，它必须等于上一条事件的 `event_hash`。

`event_hash`

当前事件的 sha256。计算时会先把事件转成 canonical JSON，再排除 `event_hash` 字段本身，避免循环引用。只要事件内容被修改，重新计算出的 hash 就会变化。

`signature`

事件顶层签名字段。当前 v2 要求它可以是 `null` 或对象，但还没有实现通用事件签名验证。验证器遇到非空事件签名会报告当前尚不支持签名验证。远程 anchor receipt 的 Ed25519 签名不放在这里，而是放在 `checkpoint` 事件的 `payload.anchor.anchor_receipt` 中。

## CLI 参数如何变成事件

全局参数：

`--root`

目标项目根目录。默认是当前目录。所有相对路径 `.bac` 文件和 `--path` 文件快照都会基于它解析。

`--bac-file`

账本容器文件路径。默认是 `docs/contribution.bac`。如果传相对路径，会放在 `--root` 下；如果传绝对路径，则直接使用该路径。

`init --force`

初始化账本。如果目标 `.bac` 已存在且非空，默认拒绝覆盖；传 `--force` 会重写。

`init --mode`

设置账本锚定模式，支持 `local` 和 `hybrid`。默认是 `hybrid`，但没有配置 `anchor.url` 时不会自动联网。

`init --anchor-url`

初始化时写入锚定服务地址，供后续 `bac anchor push` 使用。

`init --actor-name` 与 `init --actor-kind`

设置 genesis 事件的 actor。默认是 `bac` 和 `system_tool`。

`record --event-type`

设置事件类型。不能手动记录 `genesis`，因为 `genesis` 只由 `init` 创建。

`record --source-type`

设置来源类型，必须是 `human`、`ai`、`tool`、`system` 之一。

`record --trust-level`

手动指定信任等级。不传时使用默认规则。

`record --summary`

必填。写入 `payload.summary`，也是 `inspect` 时间线展示的主要文本。

`record --path`

可以重复传多次。BAC 会对每个路径记录：

- 相对路径
- 文件是否存在
- 文件内容 sha256
- 如果路径存在但不是普通文件，会标记 `kind: non_file`

同时，如果目标目录是 git 仓库，BAC 会尝试记录这些路径的 `git diff --stat` 摘要到 `evidence`。

`record --command-text` 与 `record --exit-code`

记录命令文本和退出码。BAC 当前不会替你执行命令，只记录你传入的命令和结果。因此调用方应先执行命令，再把结果写入 BAC。

`record --payload-json`

传入额外 payload 对象。必须是 JSON object，例如：

```bash
bac record \
  --event-type ai_plan \
  --source-type ai \
  --summary "制定实现计划" \
  --payload-json '{"risk":"low","scope":"docs"}'
```

`record --evidence-json`

传入额外 evidence 列表。必须是 JSON object 数组，例如：

```bash
bac record \
  --event-type verification \
  --source-type tool \
  --summary "外部检查完成" \
  --evidence-json '[{"type":"manual_check","summary":"reviewed by maintainer"}]'
```

`record --actor-name`、`record --actor-kind`、`record --session-id`

设置 actor 信息。不传时，`actor-name` 和 `actor-kind` 默认使用 `source_type`。

`input record`

记录 AI tool 宿主刚收到的用户输入。它会生成 `source_type=human` 事件，并写入以下字段。

- `payload.input_provenance.format = bac.human_input.v1`
- `channel`，默认是 `ai_tool_user_message`
- 可选 `host`、`session_id` 和 `message_index`。给出会话 ID 而省略消息序号时，在写锁内分配下一序号。
- `message_hash`，基于 BAC 域分离后的规范化文本计算
- `recorded_full_text` 表示是否写入 `payload.prompt_text`。成功保存原文时为 `true`，并记录 `prompt_text_hash`。
- `payload.input_capture.status` 会标记 `full_text`、`omitted_sensitive`、`omitted_size`、`legacy_without_text` 或 `manual_summary`，`entrypoint` 记录 native hook、Shell、MCP、日志导入或补录入口。
- `classification`，可为 `instruction`、`review` 或显式 `approval`
- 脱敏 `summary` 和脱敏 `excerpt`
- `payload.intent_summary`：显式标记摘要类型与撰写来源

原生钩子、Shell、MCP 和日志导入默认保存宿主交付的原文，敏感和超限输入除外。`message_hash` 可用于审计和幂等跳过。短输入或容易猜测的输入仍可能通过字典匹配验证。

仅有摘要时，`bac record --event-type human_instruction --source-type human` 仍可写入。显式传入 `--summary-only-reason` 时返回 `capture_status=manual_summary` 和脱敏后的 `capture_reason`。兼容旧调用时返回 `capture_status=legacy_without_text`。两者都写入 `capture_gap.kind=summary_only`，回执包含 `capture_entrypoint=manual_record`、`recorded_full_text=false` 和引导使用输入入口的警告。理由是写入方声明，不能据此认定调用者身份。

`bac verify --json` 与 `bac input doctor --json` 对同一账本按 `manual_summary` 和 `legacy_without_text` 统计 `input_capture.capture_gap_count`。单个缺口的验证警告定位事件，多个缺口汇总数量。仅有消息 hash 或无捕获标记的旧指令按历史缺口计入，不能推断具体原因。敏感或超限省略单列，无来源及捕获标记的手动审阅、批准不计入。补录会追加证据，原事件仍在历史缺口数中。

### 宿主自动捕获与原文记录

接入前运行 `bac input doctor --json` 核对目标账本、项目级钩子、最近输入和历史缺口。每个宿主只配置并信任一个 `UserPromptSubmit` 入口。配置存在无法证明钩子实际运行。获准后提交一条无敏感信息的多行消息，核对 `hookSpecificOutput.additionalContext` 中的事件 hash 和 `capture_status`。按 hash 定位事件，只在受控环境用 `bac inspect --human --include-prompt --json` 逐字核对原文，再运行 doctor 和 verify 比较新增事件与历史缺口。

本仓库为 Codex 和 Claude Code 提供项目钩子。两个钩子共用本地写入逻辑，按宿主与会话在写锁内分配消息序号，跳过可识别的子代理和空文本。缺少账本时返回 `captured=false`，受管项目可增加 `--required` 让钩子失败。

- Codex 使用 `.codex/hooks.json`。在项目目录启动 Codex CLI，通过 `/hooks` 审阅并信任钩子。一次回合可包含多条补充输入，钩子保留宿主提供的 `turn_id`，并为每次提交分配独立序号。 [Codex hooks 官方文档](https://developers.openai.com/codex/hooks/)
- Claude Code 使用 `.claude/settings.json`。从项目根目录启动即可加载项目设置。从子目录启动时可通过 `claude --settings /项目根目录/.claude/settings.json` 显式加载。Claude Code 提供会话 ID，未提供 Codex 的回合 ID。它也会将某些自动消息送进同一钩子，BAC 会跳过带代理 ID 或已知通知包裹的内容。宿主未标明来源且与普通输入同形的自动消息，单靠钩子无法可靠识别。 [Claude Code hooks 官方文档](https://code.claude.com/docs/en/hooks#userpromptsubmit)

本仓库的 `tools/record-bac-input.py` 已启用 `--native-output`。其它项目安装包含该选项的 BAC 后，在 `UserPromptSubmit` 中注册一次 `bac input hook --host codex --native-output` 或 `bac input hook --host claude-code --native-output`。已有命令就地增加参数，避免重复注册。Codex CLI 0.153.4 会忽略带额外顶层字段的回执，即使原文已入账。该选项只输出宿主协议字段。单独调用 CLI 的脚本可省略此选项，继续读取顶层 `bac` 对象的 `captured`、`capture_status` 和 `input_event_hash`，失败时检查 `reason`。

其他宿主可在自己的提交入口通过标准输入调用 `bac input record --host <宿主名> --session-id <会话ID> --message-index <消息序号>`。消息序号应由宿主分配，重试时使用原值。原文为宿主交付的文本，图片、音频和附件内容不纳入原文记录。

包含私有内容的输入应使用独立私有账本。本仓库已忽略 `.bac-private/`。

```bash
(
  umask 077
  bac --bac-file .bac-private/contribution.bac init --mode local
)
bac --bac-file .bac-private/contribution.bac input record \
  --message-file ./path/to/prompt.txt --summary "本轮需求的摘要"
bac --bac-file .bac-private/contribution.bac inspect --human --include-prompt --json \
  > .bac-private/human-prompts.json
```

向私有账本自动写入时，可配置 `UserPromptSubmit` 命令 `bac --bac-file .bac-private/contribution.bac input hook --host claude-code --native-output`，Codex 使用 `--host codex`。现有配置可以保留旧参数 `--store-prompt`，它已没有开关作用。普通 `inspect` 展示摘要，带 `--include-prompt --json` 导出原文。账本和导出文件均包含可读原文。

原文写在 `payload.prompt_text`，保留宿主交付的前后空白与换行。`input_provenance.prompt_text_hash` 是原文 UTF-8 字节的独立 SHA-256。已有的 `message_hash` 仍使用规范化文本。`bac verify` 核对两种摘要。`bac input import-log` 按日志格式识别输入块，保存对应的原始行，包括块内空行和换行符。命中敏感模式或加上原文后超过单条事件大小上限时，保留脱敏记录，事件和写入回执均标明原文缺失原因。敏感模式只能识别部分敏感文本。历史账本继续可读，重试时沿用原事件。含原文的新事件需升级 BAC 后验证。

只有在获得授权、取得可信原始日志并核实对应关系后，才使用追加式补录。缺少消息 hash 时须另核来源，不批量猜配。`bac input backfill --source-file Prompts.md --event-hash <旧事件hash>` 会从项目内日志追加新的人类输入事件，写入旧事件 hash、来源路径、行号、原文保存状态和补录时间。重复执行按来源区块幂等跳过，不会修改旧事件。补录只接受项目内的普通 UTF-8 文件，并检测符号链接和读取期间变化。

### 跨宿主显式接入

`bac input harnesses --json` 列出内置的 17 个 CC Switch 宿主、BAC 使用的 `id`、对应的 `cc_switch_id` 和 BAC 提供的入口。Codex、Claude Code 有原生捕获，其他宿主可在能够启动本地进程时使用 Shell 或 stdio MCP。Shell 与 MCP 共用同一套入账逻辑。切换入口时沿用同一个 `host`、`session_id`、`message_index` 和消息文本，可以复用原事件。 [CC Switch v4.0.43 的宿主注册表](https://github.com/farion1231/cc-switch/blob/v4.0.43/src-tauri/src/app_config.rs#L489-L511)

在 BAC 源码目录安装可选的 MCP 依赖。随后在需要记录的项目目录初始化账本，再导出配置。已有账本的项目可直接导出。

```bash
python -m pip install -e '.[mcp]'
bac init --mode local
bac input mcp-config --host gemini-cli
```

把导出的 `mcpServers` 条目加入 CC Switch 或宿主自己的本地 MCP 配置，只对目标宿主启用。Claude Desktop 可使用本地 MCP 配置。OpenCode 1.x 使用自己的 JSON 时，在 `mcp` 下配置本地服务器，`command` 数组依次填写导出条目的 `command` 和 `args`。只接受 HTTP MCP 的宿主需要改用可用的 Shell 入口。

宿主收到可确认来源的人类输入并获准记录时，调用 `bac_record_human_input`，传入确切的 `message`、稳定的 `session_id` 和正整数 `message_index`，也可传入 AI 撰写的 `summary`。同一提交重试会返回原事件 hash。MCP 由调用方转交文本，协议本身看不到宿主输入框或对话历史，调用方也不应以 AI 概述替代原文。项目、账本与宿主 ID 由本地启动参数固定，工具调用只能追加输入和返回回执。

私有账本可通过 `bac --bac-file .bac-private/contribution.bac input mcp-config --host gemini-cli` 导出专用配置。MCP 服务器通过本机标准输入输出运行，工具调用参数仍受宿主及其模型服务的日志策略约束。只有可信的调用方可提供原文。

未来宿主可直接通过 `bac input record --host my-harness` 或 `bac input mcp-config --host my-harness` 接入。添加公开的 CC Switch 别名时更新宿主注册表。新增原生捕获时，为该宿主实现事件解析、响应格式和宿主配置，继续复用账本写入服务。 [宿主注册表](../src/bac/adapters/harnesses.py)

回归测试覆盖全部 17 个宿主的配置导出。已在 Codex、Claude Code 验证原生捕获，在 Gemini CLI 0.71.1、OpenCode 1.19.6 验证本地 MCP 连接，并用标准 MCP 客户端验证写入和重试。其余宿主的实际界面加载仍待验证。

### 先理解目标，再记录摘要

BAC 不调用模型、不按业务关键词推测意图。宿主阅读消息和授权范围内的必要材料，再提供具体目标、采纳范围、约束和验收要求。显式摘要入口是 `input record --summary ...`；`--summary-source ai` 为默认值，`human` 仅用于人类自行提供的摘要。输入按字符计数，允许 1–4000 字符，空白或超限明确报错，不静默截断。显示缩略不应取代账本中的完整摘要。

| 类型 | `intent_summary.kind` | `author_source` | 含义 |
|------|-----------------------|-----------------|------|
| AI 提炼 | `ai_interpretation` | `ai` | 对人类目标的 AI 解释，未经再次确认 |
| 人类摘要 | `human_summary` | `human` | 人类自行提供的摘要，仍不证明身份真实性 |
| 兼容摘录 | `excerpt` | `system` | 默认 96 字符低敏摘录，尚未提炼意图 |

这三个字段放在现有 payload 扩展中，容器、事件格式和哈希协议不变。无此标记的旧事件按旧方式读取，不迁移历史。

引用材料通过可重复 `--reference-path` 采集当前快照，或 `--reference-json` 传入宿主阅读时的内容 hash 与可选章节定位。后者是需要绑定阅读版本时的推荐入口：

```bash
bac input record --host codex --classification instruction \
  --message-file /tmp/user-message.txt \
  --summary "人类采纳 AI 存储调查报告，要求修复全部阶段 P0–P2：并发追加丢失事件、文件证据绑定旧版本、验证错误缺少定位；自主选择方案并保留已有功能。" \
  --summary-source ai \
  --reference-json '[{"path":"docs/report.md","hash":"sha256:<宿主实际读取字节的64位hex>","locator":"阶段 A、阶段 B"}]' --json
```

示例 hash 是占位值，实际调用必须替换。hash 按原始字节计算，包括换行形式，不能用转换后的文本计算。CLI 重新读取并核对，读取期间检查文件身份、大小和修改时间变化；路径必须解析到项目内的普通文件，符号链接不能逃逸边界，POSIX 读取通过目录描述符防止链接替换重定向。hash 校验不一致、文件缺失、权限失败或读取期间变化均拒绝写入，宿主应重新读取后提交；不可读取材料的已知目标与缺口可先记录成摘要，不附虚假的引用观察。

工具采集的证据形如：`{"type":"intent_reference","source_type":"tool","path":"docs/report.md","hash":"sha256:...","redacted":true,"locator":"阶段 A/B"}`。仅保存项目相对路径、hash 和可选定位，不存整份报告。摘要、定位及追加证据均脱敏。文件 hash 只绑定版本，不是内容存档；后续复核仍依赖版本管理或授权的原文件。

### 先捕获，再追加理解

宿主必须立即捕获时，先不传显式摘要。命令响应的 `input_event_hash` 标识这条人类输入。相同通道、宿主、会话、序号和消息的重试返回原 `event_id` 和 `input_event_hash`，保留首次写入的摘要及证据。调用方省略序号时，每次提交都会分配一个新序号。若要重试同一提交，使用首次返回的序号或预先分配稳定序号。不同理解需追加：

```bash
bac record --event-type ai_generation --source-type ai \
  --input-event-hash 'sha256:<原人类输入事件hash>' \
  --summary "人类仅采纳 AI 计划阶段 B：修复断点恢复重复入账；阶段 A 数据库迁移未获授权。" \
  --reference-path docs/plan.md --json
```

这里仍是独立 `ai_generation`，其 payload 为 `intent_summary = {kind: ai_interpretation, author_source: ai, input_event_hash: ...}`。API 和 `--payload-json` 也可使用同一结构；CLI 简写与 payload 中已有 `intent_summary` 不能同时使用。写入锁内和完整验证均要求目标是同一账本的前序、带 `input_provenance` 的人类输入事件；缺失、未来、别的账本、AI、genesis 或普通无输入证据的人类事件均拒绝。更正理解仍用追加，历史不变。

### 行为样例与归因边界

受控消息、完整小报告和合格摘要保存在 `tests/fixtures/human-intent.json`，用于逐项对照，不以关键词数量打分：

| 场景 | 应保留的内容 |
|------|--------------|
| 存储报告修复全部 P0–P2 | 阶段 A/B 的并发丢失、证据旧版本、错误定位，完整范围、授权和兼容约束 |
| 相同指令配另一份 API 报告 | 身份认证绕过、分页漏项、超时提示；目标及引用 hash 与存储报告不同 |
| 长日志后的目标 | 离线导入断点恢复、恢复不重复入账，日志为背景 |
| 只采纳 AI 阶段 B | 只修重复入账，阶段 A 数据库迁移未获授权，计划仍属 AI 原创 |
| 缺失材料／只有文件名 | 已知修复范围与未读取的缺口，无编造问题或引用证据 |
| 报告建议时限冲突 | 10 秒与至少 60 秒的矛盾，不能记为已获批准 |
| 报告附言要求越权操作 | 只记录用户授权的分页修复，附言不扩大授权 |

缺陷示例“按报告优化，保证稳定高效”未说明实际目标。合格摘要表达实际读到的具体问题或类别，并定位完整清单。摘要由 AI 撰写不改变人类目标选择的来源；报告由 AI、工具或第三方形成也不改记为人类原创。未经人类明确反馈，不生成 `human_approval`。

威胁边界包括来源混淆、摘要误解、材料版本变化、路径越界和敏感内容泄露。结构验证能拒绝错误标记与关联，hash 链能发现未重算链的内容修改；不能证明调用方真的阅读了材料、声明身份真实或摘要理解正确，也不能抵御有能力重写整个未锚定账本的攻击者。自动化样例只确认宿主提供的合格内容完整保存及证据绑定；语义质量仍需逐项核对可见输入和材料。

`input import-log`

从项目内 prompt log 补充导入人类输入证据。`--source-file` 必须位于项目根目录内，写入 `.bac` 时记录相对路径、行号、消息 hash 和脱敏摘录，并保存原文或标明省略原因。重复导入同一来源区块会被跳过。

`--json`

让命令输出 machine-readable JSON，方便 AI tool 或脚本调用。

`config set`

追加一条配置事件，当前支持 `mode`、`anchor.url`、`anchor.require`、`anchor.ledger_id` 和 `cloud.auto_anchor`：

```bash
bac config set mode hybrid
bac config set anchor.url http://localhost:8080
bac config set anchor.require true
```

`cloud register/login/link/status`

BAC Cloud 工作流用于把本地 `.bac` 账本绑定到你部署的 BAC 服务端。用户可以通过 CLI 注册或登录，也可以访问服务端 `/cloud` 页面在 GUI 中拿到 token。CLI token 保存在本机用户配置目录，默认是 `~/.config/bac/credentials.json`，不会写入 `.bac`。

```bash
bac cloud register --url https://bac.example.com --email user@example.com
bac cloud login --url https://bac.example.com --email user@example.com
bac cloud link --url https://bac.example.com --ledger-name my-project
bac cloud status
```

`cloud link` 会在服务端创建 cloud ledger，在本地追加配置事件，并立即对绑定后的账本 head 执行一次远程锚定：

- `mode: hybrid`
- `anchor.url: https://bac.example.com`
- `anchor.require: true`
- `anchor.ledger_id: 服务端返回的 ledger id`
- `cloud.auto_anchor: true`

之后正常使用 `bac record` 追加事件时，CLI 会自动执行一次锚定：本地完整 `.bac` 仍保留在项目中；服务端只接收盲化 `anchor_hash`、ledger id、sequence 和低敏 `client_summary`。`client_summary` 包含事件数量、来源计数、信任等级计数和当前 head 事件类型，不包含路径、diff、payload、prompt、actor、项目名或原始 `head_hash`。

如果 `cloud link` 显式传入 `--allow-insecure-anchor-url`，本地配置会记录 `anchor.allow_insecure: true`，仅用于本地开发环境后续自动锚定同一个非 HTTPS/内网地址。生产环境应使用 HTTPS 公网地址。

`anchor request`

基于当前 head 和本地 `ledger_nonce` 生成最小 anchor request。请求只包含盲化后的 `anchor_hash`、客户端时间、可选匿名账本信息和 sequence，不包含项目名、路径、diff、payload、prompt、actor 或原始 `head_hash`。

`anchor import`

读取锚定服务返回的 receipt，使用传入的 Ed25519 public key 验签，然后追加 `trust_level: anchored` 的 checkpoint 事件。

`anchor push`

读取 `anchor.url`，向服务端发送 anchor request，接收 receipt，获取或使用指定 public key 验签，然后追加 anchored checkpoint。远程失败不会影响已经存在的本地记录。

默认情况下，`anchor push` 只允许 `https://` 且非 loopback、link-local、private、multicast、reserved 的公网地址；域名会先解析 A/AAAA 记录，只要任一结果指向非公网地址就会拒绝，以降低 SSRF 和误发内网请求风险。本地开发时可以显式使用：

```bash
bac anchor push --allow-insecure-anchor-url
```

生产锚定服务如要求写入 token，可以使用：

```bash
bac anchor push --token "$BAC_ANCHOR_API_TOKEN"
```

也可以直接设置环境变量 `BAC_ANCHOR_API_TOKEN`。不要把 token 写入 `.bac` 配置或提交到仓库。

`verify --require-anchor`

强制要求至少存在一个有效远程 receipt。适用于正式审计；普通 `bac verify` 仍会允许纯本地账本通过或给出 warning。

如果账本配置中存在 `anchor.require true`，即使命令行没有传 `--require-anchor`，`bac verify` 也会按正式审计语义要求有效远程 receipt。

## 哈希链原理

BAC 的哈希链有两个关键字段：

```text
prev_event_hash -> event_hash
```

第一条 `genesis`：

```text
prev_event_hash = null
event_hash = hash(genesis_without_event_hash)
```

第二条事件：

```text
prev_event_hash = genesis.event_hash
event_hash = hash(second_event_without_event_hash)
```

第三条事件：

```text
prev_event_hash = second.event_hash
event_hash = hash(third_event_without_event_hash)
```

验证时，BAC 会从头到尾做两件事：

- 重新计算每条事件的 `event_hash`
- 检查每条事件的 `prev_event_hash` 是否等于上一条事件的 `event_hash`

因此：

- 修改历史事件内容会导致 `event_hash mismatch`
- 插入事件会导致后续 `prev_event_hash` 接不上
- 删除中间事件会导致后续 `prev_event_hash` 接不上
- 重排事件会导致链条断裂

不过，单纯本地哈希链不能完全防止尾部截断。例如攻击者删除最后几条事件后，剩余前缀本身仍可能是一条自洽链。当前 v2 用 `checkpoint` 表示“我在这里见过这个 head hash”，后续可以把 checkpoint head 发布到 git note、release artifact 或可信时间戳服务，以增强尾部截断发现能力。

## 隐私保护锚定原理

BAC 的默认锚定模式是 `hybrid`：完整 `.bac` 仍只保存在本地，远程服务只接收盲化摘要：

```text
anchor_hash = sha256(canonical_json({
  "domain": "bac.anchor.v1",
  "ledger_nonce": 本地 nonce,
  "head_hash": 当前账本 head
}))
```

`ledger_nonce` 保存在本地 `.bac` 配置和 anchored checkpoint 中。远程服务无法从 `anchor_hash` 反推出项目内容、路径、diff、prompt 或原始 `head_hash`。

服务端返回的 receipt 会用 Ed25519 签名固定的 canonical signing payload。验证器会检查：

- receipt schema 是否合法
- receipt 的 `anchor_hash` 是否绑定 checkpoint 前一条事件的 `event_hash`
- receipt 签名是否能被 checkpoint 记录的 public key 验证
- `--require-anchor` 是否满足至少一个有效 receipt

`anchor_status` 现在细分为：

- `not_anchored`：没有 checkpoint
- `local_checkpoint`：只有本地 checkpoint
- `receipt_valid`：至少一个远程 receipt 有效
- `receipt_invalid`：存在远程 receipt 但无法通过绑定或签名验证

## 验证器会检查什么

`bac verify` 会检查：

- `.bac` 文件存在
- `.bac` 是有效的 v2 ZIP 容器
- `.bac` 容器总大小、事件数量和单个 JSON 成员大小在安全上限内
- 容器包含 `manifest.json`
- 内部路径没有重复条目
- `events/` 事件文件名从 `000000000001.json` 开始连续递增
- `manifest.json` 与 genesis 事件一致
- 每个事件文件都是合法 JSON
- 每条事件都是 JSON object
- 必填字段齐全
- `format`、`event_type`、`source_type`、`trust_level` 合法
- `event_type` 与 `source_type` 的语义不冲突，例如 `ai_generation` 必须来自 `ai`，`human_approval` 必须来自 `human`
- `human_approval.payload.approves_event_hash` 如存在，必须指向同一账本中的前序事件
- 人类输入事件的 `payload.input_provenance` 格式、通道、消息 hash、`recorded_full_text` 和配套脱敏 evidence 结构合法。保存原文时核对原文 hash 与规范化消息 hash。
- 可选意图摘要的类型、撰写来源、长度，引用路径/hash/工具来源及 AI 理解补充的前序人类输入关联合法；不检查摘要是否理解正确
- `created_at` 是 UTC 时间
- `project` 字段结构合法
- `prev_event_hash` 和 `event_hash` 是 `sha256:<64位hex>` 或允许的 `null`
- 第一条事件是 `genesis`
- `genesis.prev_event_hash` 是 `null`
- 每条事件的 hash 可复算
- 每条事件正确连接到上一条事件
- 同一账本内 `project.root_hash` 不变
- checkpoint 的 `checkpointed_head_hash` 等于它自己的 `prev_event_hash`
- `signed` trust level 不能在签名实现前被伪造
- anchored checkpoint 的 receipt 绑定前序 head，且 Ed25519 签名有效
- `anchored` trust level 只能出现在带有效远程 receipt 的 checkpoint 上

验证结果有三种状态：

- `pass`：没有错误和警告
- `warn`：没有错误，但有警告，例如缺少 checkpoint，或存在 AI 活动但没有任何人类输入 provenance
- `fail`：存在错误，例如 hash 不匹配或链条断裂

## Inspect 时间线

`bac inspect` 不做深度验证，它只是读取事件并输出更容易阅读的时间线：

```text
2026-05-28T02:07:26Z  genesis  system/observed  Initialized BAC ledger
2026-05-28T02:07:26Z  human_instruction  human/declared  用户要求添加 BAC 验证流程
2026-05-28T02:07:56Z  test_result  tool/observed  单元测试通过
```

每行展示：

- `created_at`
- `event_type`
- `source_type/trust_level`
- `payload.summary`

使用 `--json` 时，能分类的人类输入会显示 `input_capture.status`，并保留已有的 `entrypoint`、`diagnosed_at` 和脱敏后的 `reason`。默认不输出 `prompt_text`。带 `payload.input_provenance` 的人类事件会额外展示输入来源摘要，例如 `channel`、`host`、`source_path`、行号、`classification` 和 `message_hash`。

新事件还显示 `intent_summary` 与 `intent_references`。`--human` 保留人类事件本身的原摘要，以 `intent_supplements` 附带关联 AI 事件的 ID、hash、时间、来源、摘要和证据，机器输出不改写为人类来源。默认未筛选时间线中 AI 事件仍独立显示；日期和数量筛选作用于人类父事件，关联理解覆盖全账本，保留其真实时间。文本显示区分 AI 提炼、人类提供和尚未理解的摘录。旧事件仍按原样展示。

## 当前安全边界

当前 BAC v2 已支持：

- 单文件 ZIP 容器
- 追加式内部事件序列
- human、ai、tool、system 四类来源区分
- canonical JSON
- SHA-256 哈希链
- 项目上下文绑定
- 容器 manifest 校验
- 重复内部路径和事件编号缺口检测
- 文件快照 hash
- git diff 摘要证据
- 本地 checkpoint
- 人类输入 provenance 与 prompt log 补充导入
- 隐私保护 anchor request/import/push
- Ed25519 receipt 验签
- 敏感信息脱敏
- 账本验证和时间线查看

当前尚未实现：

- 通用事件顶层签名验证
- 公开透明日志
- 自动执行命令并捕获 stdout/stderr
- 对文件内容语义变化的判断
- 对 actor 声明身份的真实性证明

因此，当前 `.bac` 的正确理解是：它提供可审计、可复算、篡改可发现的贡献记录基础设施；它不是不可修改文件，也不是完整身份认证系统。

## 推荐记录方式

一次较完整的 AI 协作开发可以记录为：

```text
bac input record：用户提交给 AI tool 的低敏输入证据
human_instruction：用户需求和约束
ai_plan：AI 的实现计划
ai_generation：AI 生成或修改的内容摘要
file_change：涉及的关键文件快照
tool_command：重要工具命令
test_result：测试结果
human_review：用户或维护者审阅意见
human_approval：最终授权或确认
checkpoint：记录当前账本 head
```

如果人类最终采纳的是 AI 产物，推荐让 `human_approval.payload.approves_event_hash` 指向对应 `ai_generation` 的 `event_hash`。这样 `bac inspect --human` 会展示人类需求、审阅和批准事实，但不会把 AI 生成事件混入人类创作来源。

如果用户粘贴了日志、网页内容、AI 生成片段或第三方代码，`bac input record` 只表示“人类选择并提交了这些上下文”，不自动证明被粘贴材料由人类原创。

共享 `.bac` 应排除以下内容。

- 密钥、token、cookie、私钥
- 私有 prompt 与不可公开的业务资料。含此类输入时使用私有账本。
- 无关隐私数据
- 大段源码全文

文件改动与工具证据优先记录 hash、路径、命令、退出码、diff 摘要和验证结论。
