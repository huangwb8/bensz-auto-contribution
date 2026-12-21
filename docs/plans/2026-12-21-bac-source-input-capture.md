# BAC 源码输入捕获闭环实施计划

## 通俗解释：究竟发生了什么

- **一句话说明：** BAC 已经具备保存原始用户消息的能力，但只有消息真正经过 `bac input record` 或原生宿主 hook 时才会保存，普通摘要命令和没有接入 hook 的宿主仍然会产生看似完整、实际缺少原文的账本。
- **生活类比或具体场景：** 账本像快递签收系统。`bac input record` 是在包裹进入仓库时扫描完整面单，`bac record --summary` 只是事后手写一句“收到一个包裹”。前者能复核原始内容，后者只能证明有人写过摘要。
- **对应到本问题：** 用户输入是包裹，宿主输入框是收件窗口，BAC 事件是仓库记录，原始 prompt hash 是面单校验码，AI 摘要是工作人员的备注。
- **改变前后：** 现在没有 hook 或误用通用 `record` 时，摘要-only 事件可以通过验证。改进后，输入捕获入口会报告状态，摘要-only 人类指令会被明确标记为捕获缺口，混合账本会显示缺口统计，原始文本能够从已接入入口稳定进入账本。

## 专业判断：问题在哪里

- **当前现象：** `src/bac/service/event_builder.py` 已在 `attach_original_prompt` 中保存原文、原文 hash、敏感省略原因和事件大小省略原因。`src/bac/service/human_input.py` 已经把原生 hook、Shell、MCP 和日志导入统一到同一写入服务。现有测试覆盖这些路径。
- **影响范围：** Codex、Claude Code 以外的宿主依赖显式转交。未加载项目 hook、未初始化账本或 AI 只调用 `bac record --event-type human_instruction` 时，用户输入可能只留下摘要，甚至完全没有人类输入事件。
- **已知原因或待验证假设：**
  - 已确认的源码缺口是通用 `record` 允许没有 `input_provenance` 的 `human_instruction`，验证器只在整个账本完全没有输入 provenance 时给出漏记警告。
  - 已确认的集成缺口是 hook 缺失账本时静默返回，当前命令没有统一的输入捕获诊断入口。
  - 需要在实现阶段核对 Codex VS Code 通道是否能稳定加载项目级 hook。若宿主没有提供原始消息事件，BAC 只能显示“未接入”并引导显式记录，不能凭摘要补造原文。

## 要达到什么目标

- **完成后的变化：**
  - 所有人类输入事件都能区分完整原文、敏感内容省略、大小限制省略、历史摘要-only 和未经过输入入口的手工事件。
  - AI 工具能在开始工作前检查 BAC 输入捕获状态，并得到可操作的修复建议。
  - 原生 hook、Shell、MCP 和日志导入继续复用同一套追加、幂等、hash 和脱敏逻辑。
  - `bac verify` 能发现摘要-only 人类指令和混合账本中的输入捕获缺口，同时保留人工批准等有意的手工事件语义。
- **不在本次处理范围：**
  - 不从最终代码 diff 推断遗漏的用户输入。
  - 不把 AI 摘要提升为人类原文或人类确认。
  - 不改变 BAC v2 ZIP 容器、hash chain、anchor 协议或四类来源定义。
  - 不把图片、音频和附件内容冒充为宿主交付的文本 prompt。

## 改进方向

### 建立单一的人类输入入口和捕获状态

为 `bac input` 增加可诊断的捕获状态能力，建议提供 `bac input doctor --json`。它检查账本是否存在且可验证、当前 BAC 版本、配置的 BAC 文件、宿主 ID、项目级 Codex／Claude hook 是否存在并包含 BAC 命令、输入事件最近一次写入时间，以及是否存在待处理的摘要-only 人类指令。

`bac input record` 继续作为原始输入的唯一主入口。回执增加稳定的 `capture_status` 字段，明确 `full_text`、`omitted_sensitive`、`omitted_size` 和 `legacy_without_text`。原有 `recorded_full_text` 与 omission reason 继续保留，避免破坏已有调用方。

对普通用户而言，这相当于在仓库门口增加一块状态牌。使用 AI 前可以知道原始输入是否真的进入账本。

受影响的文件包括 `src/bac/adapters/cli.py`、`src/bac/service/human_input.py`、`src/bac/adapters/harnesses.py`、相关 CLI 帮助文本和 `docs/bac-tutorial.md`。

### 约束摘要-only 人类指令并扩大验证覆盖

保留显式人工批准、人工审阅和历史兼容事件的手工写入能力，同时为没有 `input_provenance` 的 `human_instruction` 增加明确的 `capture_gap` 标记或验证 warning。实现时先确定兼容策略，推荐如下。

- 新建的 `human_instruction` 若来自通用 `bac record`，默认输出弃用 warning，并要求调用方显式传入 `--summary-only-reason` 才能继续。
- `human_review` 和 `human_approval` 继续允许手工命令，因为它们可能表达在本机完成的审阅或授权动作。它们仍应通过独立事件记录，不能替代输入捕获。
- 已有历史事件不重写。验证器按事件时间和字段统计完整输入、合法省略、历史摘要-only 和未标记人类指令，并把摘要-only 作为 warning 呈现。

`src/bac/core/verify.py`、`src/bac/core/intent.py` 和 `src/bac/core/schema.py` 负责规则与字段校验。`src/bac/report/inspect.py` 增加输入捕获状态、缺失原因和关联 AI 补充的机器可读字段。

对普通用户而言，系统会明确告诉他某条记录只是摘要，并保留继续工作的能力。

### 修复 hook 的失败可见性和宿主接入检查

调整 `src/bac/adapters/cli.py:_cmd_input_hook` 的缺失账本行为。默认模式应返回结构化的未捕获状态和可读诊断，不能把“未写入”伪装成成功。是否阻断宿主交互由配置决定。推荐提供 `--required` 选项或账本配置项，让受管项目可以选择阻断，普通项目可以选择提醒后继续。

统一 hook 配置检查逻辑，识别命令重复、路径越界、命令使用错误 BAC 文件和 JSON 配置损坏。Codex、Claude Code 保持现有 payload 解析与通知格式。其它宿主继续使用 Shell 或 MCP 显式提交原文。

对普通用户而言，未启用自动捕获时会看到明确的修复动作，而不是事后才发现账本少了一条消息。

### 为历史摘要-only 事件提供可审计补录

增加一个受限的补录路径，建议使用 `bac input import-log` 的扩展参数或独立的 `bac input backfill`。它只能追加新事件，不能原地修改旧事件。补录事件需要记录旧事件 hash、原始来源路径、行号、消息 hash、原文保存状态和补录时间。

补录时继续执行项目路径限制、符号链接保护、读取期间变化检测、敏感模式检测和事件大小限制。相同来源区块重复执行应保持幂等。补录结果需要把原历史摘要事件与新输入事件关联，便于查看器和审计工具解释“旧记录为什么没有原文”。

对普通用户而言，手头仍有 `Prompts.md` 或聊天导出时，可以补齐证据，同时保留历史没有原文这一事实。

## 实施范围与顺序

1. 先在服务层定义输入捕获状态和摘要-only 事件规则，保持现有字段兼容，并补充定向失败测试。
2. 再实现 `bac input doctor`、hook 失败可见性和混合账本验证 warning，让接入缺口能在写入前后被发现。
3. 接着实现受限历史补录和 inspect 输出，确保补录仍是追加式事件，不覆盖历史。
4. 最后更新 CLI、README、中文 README、教程、CHANGELOG 和宿主接入示例，说明原文、摘要、敏感省略和人工事件的区别。

## 技术补充

### 建议的数据字段

保持现有字段，并在需要时增加以下低敏字段。

```json
{
  "input_capture": {
    "status": "full_text",
    "entrypoint": "native_hook",
    "host": "codex",
    "diagnosed_at": "2026-12-21T00:00:00Z"
  }
}
```

`status` 只允许有限枚举，例如 `full_text`、`omitted_sensitive`、`omitted_size`、`legacy_without_text`、`manual_summary`。原文仍只放在现有 `payload.prompt_text`，密钥、Cookie、访问令牌和私有凭据不写入账本。

### 关键接口约定

- `bac input doctor --json` 不追加事件，返回检查项、状态、错误和修复建议。
- `bac input record` 保持原有幂等键和重试语义，新增状态字段不改变旧字段。
- `bac input hook` 失败时返回非成功状态或明确的 `captured=false`，不得输出原始 prompt。
- `bac verify` 把结构错误放在 `errors`，把捕获不完整放在 `warnings`，让现有自动化仍能区分账本损坏与接入不足。

## 如何确认完成

- 新建临时项目，初始化 BAC，分别通过 `input record`、Codex hook、Claude hook、Shell、MCP 和日志导入写入消息，检查原文、hash、幂等和来源字段。
- 通过通用 `record human_instruction` 产生摘要-only 事件，确认默认行为、显式兼容开关和 `verify` warning 符合约定。
- 在同一账本混合完整原文、敏感省略、大小省略、历史摘要-only 和手工 approval，确认统计不误报 approval，也能指出 instruction 缺口。
- 在未初始化账本、损坏 hook JSON、错误 BAC 路径和不同项目根目录下运行 `input doctor` 与 hook，确认不会静默报告成功。
- 使用含敏感模式、超大文本、CRLF、前后空白和重复消息的 fixtures，确认脱敏、大小边界、原文 hash 和重试行为稳定。
- 运行定向测试与全量测试。

```bash
python -m pytest tests/test_input_hooks.py tests/test_harness_integration.py tests/test_intent_summary.py -q
python -m pytest -q
bac --root <project> input doctor --json
bac --root <project> verify --json
```

- 检查 `docs/bac-tutorial.md`、README、README.zh-CN 和 CHANGELOG 对新状态字段、失败行为和隐私边界的描述一致。
- 在 Codex 与 Claude Code 的真实项目窗口分别完成一次 hook 可见性验收。若当前宿主仍不提供原始消息事件，验收结果标记为未接入，并保留 Shell／MCP 的替代路径。

## 风险与待确认事项

- Codex VS Code 通道是否加载项目级 hook 需要真实宿主检查，源码测试不能代替 IDE 可见性验收。
- 摘要-only 规则会影响已有脚本。实现前应决定采用默认 warning 还是显式兼容开关，并在 CHANGELOG 标注迁移方式。
- `input doctor` 读取宿主配置时必须限制在项目范围，不能读取用户级凭据或私有环境文件。
- 历史补录只能证明后来找到了一份原始材料，不能把补录时间伪装成原始提交时间。
- 所有输入捕获能力仍是 tamper-evident 过程证据，不能证明每个现实动作都已经发生并被记录。
