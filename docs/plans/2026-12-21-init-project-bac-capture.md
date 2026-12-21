# init-project BAC 输入捕获闭环实施计划

## 通俗解释：究竟发生了什么

- **一句话说明：** `init-project` 当前只把 BAC 账本建好并写入一般性贡献规则，没有把“每条用户消息先进入账本”配置成项目可执行的日常流程。
- **生活类比或具体场景：** 这像交付了一本空白登记簿和一句“请认真登记”，却没有在入口放登记员，也没有告诉值班人员每次接待后要留下完整凭条。项目开始工作后，AI 很容易只写自己的总结。
- **对应到本问题：** 登记簿是 `docs/contribution.bac`，登记员是 Codex／Claude Code hook，值班流程是生成的 `AGENTS.md` 和 `CLAUDE.md`，完整凭条是 `bac input record` 保存的原始 prompt。
- **改变前后：** 现在初始化后只有 genesis 事件，通用模板没有输入捕获命令。改进后，初始化会检查可用宿主，安全合并支持的 hook，生成明确的捕获协议，执行 smoke test，并在不支持自动捕获时给出显式接入说明。

## 专业判断：问题在哪里

- **当前现象：** `init-project/SKILL.md` 只要求检查 BAC 包、初始化或验证账本。`scripts/generate.py` 的 `setup_bac_contribution` 只执行 `bac init` 或 `bac verify`。`templates/AGENTS.md.template` 的贡献记录段落只说明记录来源和隐私边界，没有规定先捕获原始 prompt。
- **影响范围：** 所有使用 `init-project` 新建或补齐指令的项目。即使安装了 BAC，宿主没有 hook 或 AI 没有收到具体命令时，项目仍会产生摘要-only 人类事件或缺少人类事件。
- **已知原因或待验证假设：**
  - 已确认 Skill 生成逻辑不会创建 `.codex/hooks.json` 或 `.claude/settings.json`。
  - 已确认模板的“不要记录完整私有提示词”没有说明私有账本例外，容易让 AI 把隐私要求误解为放弃原文捕获。
  - 需要确认目标宿主是否允许项目级 hook、当前 BAC 命令是否在 PATH、已有 hook JSON 是否包含用户自定义内容。这些条件决定初始化时是自动合并、提示手动接入，还是只生成协议说明。

## 要达到什么目标

- **完成后的变化：**
  - `init-project` 生成的项目指令能让 AI 理解输入捕获先于摘要和实现。
  - 初始化脚本能在安全边界内发现并配置 Codex、Claude Code 的原生入口，保留用户已有 hook。
  - 不支持原生 hook 的宿主会得到 Shell 或 stdio MCP 的明确命令和稳定参数要求。
  - 初始化输出能说明账本路径、捕获模式、已安装宿主、失败原因、smoke test 结果和后续修复动作。
  - `--disable-bac` 会同时关闭账本初始化和输入捕获配置，并在生成文档中明确说明重新启用方式。
- **不在本次处理范围：**
  - 不修改 Codex、Claude Code 或其它宿主本体。
  - 不把所有项目强制绑定到某一个宿主。
  - 不把完整私有 Prompt 写入公共账本、Git、Skill 日志或任务工作区。
  - 不用生成的摘要替代原文 hash，也不为历史缺失事件伪造原始时间。
  - 不改变 `AGENTS.md` 是通用规则唯一维护源的约定。

## 改进方向

### 把 BAC 输入捕获写入生成的项目协议

在 `templates/AGENTS.md.template` 增加独立的输入捕获小节，并由 `generate.py` 按 BAC 开关生成内容。规则需要按实际动作描述以下顺序。

1. 宿主收到用户消息后，先通过 hook 或 `bac input record` 记录原始文本。
2. 记录回执中的 `input_event_hash` 用于关联 AI 理解，不把 AI 摘要当作人类原文。
3. 只有在需要理解材料时才追加 `ai_generation` 摘要，引用文件用 `--reference-json` 绑定实际读取字节的 hash。
4. 未收到原始输入或捕获回执时，明确记录缺口，不以模型概述冒充原文。
5. 私有或敏感输入使用用户指定的私有 BAC 文件。命中敏感模式或大小限制时，接受脱敏省略状态并保留原因。
6. `bac inspect --human --include-prompt --json` 仅用于受控导出，普通 inspect 继续只展示摘要和 provenance。

README 模板的 AI 辅助开发部分增加“输入捕获状态”说明，包括 Codex／Claude Code hook、Shell、MCP、私有账本和 `bac input doctor`。生成的 CHANGELOG 在启用 BAC 时记录初始化行为，在关闭 BAC 时记录关闭状态。

对普通用户而言，项目规则会告诉 AI 每次应该先登记哪一条信息，以及登记失败时该如何说明。

### 增加捕获模式配置和安全参数

在 `init-project/config.yaml:bac_contribution` 增加配置项，建议包括以下内容。

- `input_capture_enabled_by_default: true`
- `input_capture_mode: auto`
- `native_hosts: [codex, claude-code]`
- `private_bac_file: .bac-private/contribution.bac`
- `run_capture_smoke_test: true`

命令行增加明确的覆盖参数，例如 `--disable-bac-input-capture` 和 `--bac-input-capture-mode auto|manual|off`。`--disable-bac` 继续是总开关，优先级高于输入捕获配置。

`auto` 模式只配置当前项目范围内的原生宿主，并在无法确认宿主时生成手动接入说明。`manual` 模式不改宿主配置，只生成命令和协议。`off` 模式不配置 hook，也不在生成的文档中要求运行时捕获，必须显示关闭原因。

参数的最终名称需要在实现前固定，并在 `SKILL.md`、`config.yaml`、命令帮助、README 和测试中保持一致。

对普通用户而言，默认模式可以减少漏记，手动模式仍适合有严格宿主治理的团队。

### 安全合并宿主 hook 配置

在 `scripts/generate.py` 中加入独立的 JSON 合并函数，处理 `.codex/hooks.json` 和 `.claude/settings.json`。

- 只允许读取和写入项目目录内的目标文件。
- 已有 JSON 无法解析时停止修改并报告路径，不覆盖用户配置。
- 只在 `UserPromptSubmit` 阶段追加 BAC 命令，保留其它 hook 顺序和内容。
- 通过命令规范化和稳定标识去重，重复执行初始化不会追加重复 hook。
- 写入采用同目录临时文件、权限继承和原子替换。
- 命令使用项目实际 BAC 入口和指定 `--bac-file`，避免把默认账本误写到别处。
- 私有账本路径必须经过项目内路径校验，并建议使用受限权限。
- 输出中只显示相对路径、宿主和状态，不显示环境变量、用户目录、Cookie 或令牌。

如果宿主配置文件不存在，`auto` 模式可创建最小配置。若项目负责人选择不创建宿主配置，则输出可复制的手动片段，并把捕获状态标为 `manual_required`。

对普通用户而言，原有自定义 hook 会被保留，BAC 只增加一条可识别、可重复运行的捕获动作。

### 让初始化流程可验证，而不是只报告“已启用”

在 `setup_bac_contribution` 完成账本初始化或验证后，调用源码提供的 `bac input doctor --json`。若源码计划尚未实现 doctor，则在过渡阶段执行等价的本地检查，包括账本验证、宿主配置解析、BAC 命令可执行性和临时消息捕获。

smoke test 不能把测试 prompt 写入正式账本。建议使用临时项目和临时 BAC 文件，构造一条含换行的合成消息，验证以下结果后删除临时产物。

- 事件来源为 `human`。
- `recorded_full_text` 为 `true`，或敏感／大小限制导致的省略有明确 reason。
- 原文 hash 与输入字节一致。
- 重试返回同一 event hash，不重复追加。
- `bac verify` 通过。

正式项目只在 smoke test 通过后输出 `capture_ready`。失败时初始化流程应停止，提示 `--disable-bac` 只用于负责人明确关闭，不能把失败伪装成成功。

对普通用户而言，初始化完成意味着至少有一条真实的捕获路径经过验证。

### 修订 Skill 自身的说明和合并策略

更新 `/Volumes/2T01/Cache/.codex/skills/init-project/SKILL.md` 的以下内容。

- 在 BAC 贡献记录中区分账本初始化、运行时输入捕获、AI 理解附言和工具证据。
- 把“不得记录完整私有提示词”改成按账本边界处理，公共账本脱敏，私有账本可按授权保存原文，密钥和凭据始终禁止写入。
- 在自动模式流程中加入宿主检测、hook 合并、输入捕获 smoke test 和失败状态。
- 在交付检查中加入 `bac input doctor`、`recorded_full_text`、hook 幂等和私有路径检查。
- 在智能合并策略中说明已有 hook、用户自定义贡献章节和自定义 BAC 文件必须保留。
- 在失败与恢复中说明配置损坏、命令不可执行、hook 未加载和 smoke test 失败的处理方式。

Skill 版本按 `config.yaml:skill_info.version` 更新，并同步 Skill 变更日志。不要直接修改用户已安装的 Skill 副本，正式改动应在 Skill 源目录的受控变更中完成。

## 实施范围与顺序

1. 先在源码计划提供的 `input doctor`、hook 配置检查和捕获状态字段稳定后，固定 Skill 的配置项和命令接口。
2. 再修改 `config.yaml`、`SKILL.md`、AGENTS／README／CHANGELOG 模板，确保生成规则完整表达运行时协议。
3. 接着实现 `generate.py` 的捕获模式解析、hook 安全合并、doctor 调用、smoke test 和失败输出。
4. 最后运行初始化脚本回归，验证新项目、已有项目、已有自定义 hook、关闭 BAC 和损坏配置五类场景。

## 技术补充

### 生成结果的最小状态模型

建议让脚本在 JSON 输出中增加以下字段。字段命名可以在实现阶段统一，但状态必须可机器解析。

```json
{
  "bac": {
    "enabled": true,
    "file": "docs/contribution.bac",
    "input_capture": {
      "mode": "auto",
      "status": "capture_ready",
      "hosts": [
        {"id": "codex", "status": "configured"},
        {"id": "claude-code", "status": "manual_required"}
      ],
      "smoke_test": "passed"
    }
  }
}
```

`status` 至少区分 `capture_ready`、`manual_required`、`disabled`、`failed`。失败状态必须对应非零退出码，除非用户显式选择关闭 BAC。

### 模板中的推荐命令

生成文档应使用项目内相对路径和用户实际选择的 BAC 文件。例如：

```bash
bac --root . --bac-file docs/contribution.bac input record \
  --host codex --session-id "$SESSION_ID" \
  --message-index "$MESSAGE_INDEX" --message-file ./path/to/user-message.txt
```

AI 摘要应通过独立的 `bac record --event-type ai_generation --source-type ai --input-event-hash ...` 追加。文档必须说明这个 hash 关联的是前一条人类输入，不是摘要本身。

### 测试文件建议

- `scripts/test_console_encoding.py` 增加捕获模式输出和中文状态测试。
- 新增 `scripts/test_bac_capture.py`，覆盖配置合并、路径边界、命令缺失、smoke test、关闭模式和重试幂等。
- 使用临时目录，不读取用户级 hook、环境文件、密钥目录或完整会话日志。
- 对已有 JSON hook 做保留性断言，确保用户自定义条目、顺序和非 BAC 字段不丢失。

## 如何确认完成

- 对空目录运行 `python3 init-project/scripts/generate.py --auto`，确认 BAC 账本、文档、捕获协议、hook 状态和 smoke test 输出完整。
- 对已有 `AGENTS.md`、`CLAUDE.md`、README、CHANGELOG 和自定义 hook 运行普通模式与 `--overwrite`，确认自定义内容保留，BAC 捕获规则只新增或更新标准块。
- 运行 `--disable-bac`，确认不创建账本、不安装 hook、不运行输入 smoke test，生成文档明确标记关闭状态。
- 运行 `--bac-file docs/audit/contribution.bac` 和私有账本配置，确认所有命令都使用相同的项目内路径，路径越界被拒绝。
- 对破损 JSON hook、不可执行 BAC 命令、缺失 Python、缺失 MCP 依赖和 hook 未加载分别验证失败输出，确认失败不会产生半配置或假成功。
- 重新运行生成脚本，确认 hook 不重复、账本不覆盖、历史事件不改写。
- 对生成项目执行 `bac input doctor --json`、`bac verify --json` 和至少一条 hook 或 Shell 输入记录，确认结果与脚本报告一致。
- 运行 Skill 自身的编码回归和新增捕获回归。

```bash
python3 /Volumes/2T01/Cache/.codex/skills/init-project/scripts/test_console_encoding.py
python3 -m pytest /Volumes/2T01/Cache/.codex/skills/init-project/scripts/test_bac_capture.py -q
```

- 检查 `AGENTS.md`、README、CHANGELOG、`SKILL.md` 和 `config.yaml` 的版本、参数、默认状态、隐私边界和失败语义一致。

## 风险与待确认事项

- 自动创建宿主配置会改变项目行为，默认模式、显式 opt-out 和已有配置合并规则需要在实现前固定。
- 某些宿主只在项目根目录启动时加载配置。脚本应报告“配置已写入”和“宿主实际加载”两个状态，不能把前者当成后者。
- `bac` 命令可能位于虚拟环境或用户 PATH。生成配置应使用可验证的入口，并在命令不可用时停在可诊断状态。
- 私有账本可以保存授权的原始输入，但密钥、令牌、Cookie、身份信息和不必要的隐私仍然禁止写入。
- 计划依赖源码先提供稳定的 `input doctor` 接口。若源码实现延期，Skill 只能使用有限的本地检查，并需把降级状态写入输出。
