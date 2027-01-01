# Changelog

本文件记录项目重要变更，格式遵循 Keep a Changelog，并优先维护 `[Unreleased]`。

## [1.4.4] - 2027-01-01

### Fixed（修复）

- `bac record` 通过显式理由或兼容命令仅写入指令摘要时，回执均报告捕获状态、入口、未保存原文及操作提示。显式理由经脱敏返回。`inspect --json` 保留已有捕获信息，`verify` 警告与 `input doctor` 统计包含同一批历史缺口。
- 项目提交钩子使用 `--native-output`，让严格解析响应的 Codex 能收到事件 hash 与捕获状态。直接调用 CLI 仍默认保留顶层 `bac` 回执。`input doctor` 识别项目的 Python 钩子脚本。
- BAC Viewer 的中英文时间线和 Git 对比详情区分仅摘要、兼容写入、原因未知、敏感省略和超限省略。双语接入说明与教程更新为先核对账本和既有回执，再交付可信原文。历史事件保持原样。

### Changed（变更）

- 更新 Python 包和 BAC Anchor Server 至 `1.4.4`、BAC Viewer 至 `0.1.7`，同步 Marketplace 上传指南的目标版本；`0.1.6` 已于上一周期公开上架，本轮经人类确认递增。

## [1.4.3] - 2026-12-21

### Added（新增）

- 新增 `bac input doctor --json`、`bac input backfill` 和输入捕获状态字段，诊断项目级 hook、账本状态、最近输入及摘要-only 缺口，并以追加事件方式补录历史原文。

### Fixed（修复）

- native hook 在账本缺失或项目根不匹配时不再静默成功，返回 `captured=false` 的结构化状态；`bac verify` 和 `inspect` 现在区分完整原文、敏感／大小省略、历史摘要-only 与人工摘要记录。
- 通用 `record human_instruction` 保留兼容性并标记 `capture_gap`，推荐使用 `bac input record` 捕获宿主交付的原文。补录读取限制在项目目录，拒绝符号链接和读取期间变化。

## [1.4.2] - 2026-12-12

### Fixed（修复）

- BAC Viewer 从 VS Code 源代码管理的「图表」点击历史 `.bac` 改动时，改为使用单页 Git 变化视图，保留所选提交范围及已保存的原始提示词。新增图表真实点击回归，验证改动列表、提示词原文和两侧独立验证。

### Changed（变更）

- 更新 Python 包和 BAC Anchor Server 至 `1.4.2`、BAC Viewer 至 `0.1.6`，同步 Marketplace 上传指南与发布模板。

## [1.4.1] - 2026-12-05

### Added（新增）

- BAC Viewer 在 Git 对比和贡献时间线的人类事件详情中直接显示已保存的原始提示词，保留空白与换行，并在原文缺失时显示账本记录的原因。

### Changed（变更）

- 更新 Python 包和 BAC Anchor Server 至 `1.4.1`、BAC Viewer 至 `0.1.5`，同步双语插件说明、Marketplace 上传指南和发布模板。
- 补充桌面 Git 对比回归测试，覆盖原文空白、换行、纯文本渲染和历史事件缺少原文的提示。

### Security（安全）

- 更新 BAC Viewer 打包工具的 `minimatch` 版本，修复依赖审计报告的 glob 编译、转义和缓存问题。

## [1.4.0] - 2026-11-29

### Added（新增）

- 新增 Codex 和 Claude Code 的 `UserPromptSubmit` 项目钩子。统一使用 `bac input hook --host …` 自动捕获，保留 `bac input codex-hook` 兼容入口。两个宿主各自分配会话内消息序号，成功入账后返回事件 hash。Claude Code 无需 `turn_id`，并过滤可识别的代理和后台通知。
- 所有 BAC 人类输入入口统一保存原始 prompt，涵盖原生钩子、Shell、stdio MCP 和历史日志导入。原文保留空白与换行并使用独立 SHA-256 校验，摘要继续脱敏。可通过 `bac inspect --human --include-prompt --json` 导出原文，旧版配置中的 `--store-prompt` 仍可使用。
- 新增覆盖 CC Switch 17 个宿主的注册表、`bac input harnesses`、本地 stdio MCP 和 `bac input mcp-config`。新宿主可使用自定义 ID，通过 MCP 或 Shell 显式转交人类文本。原生钩子、Shell 和 MCP 共用入账与去重服务，MCP 依赖为可选项。

### Fixed（修复）

- `bac input record` 已提供会话 ID 但缺少序号时，自动分配下一序号，避免合并同一会话中独立提交的相同内容。提供固定会话和序号的重试继续复用原记录。

### Changed（变更）

- Python 包和 BAC Anchor Server 镜像更新至 `1.4.0`，GitHub Release 使用 `v1.4.0`，PyPI 通过本机直传。BAC Viewer 已采用目标版本 `0.1.4`，本次沿用该版本。
- 更新双语 README、接入教程、项目约定和发布模板，说明原文记录、私有账本和跨宿主配置。PyPI 构建工作流安装可选 MCP 依赖，运行相应集成测试。

## [1.3.9] - 2026-11-21

### Changed（变更）

- BAC Viewer 更新为 `0.1.4`，同步双语安装示例及 Marketplace 手动上传说明。
- VS Code 从源代码管理打开支持的 BAC Git 差异时，默认使用单页查看新增、删除、修改和重排。保留实际比较范围、完整目标时间线和验证，并可按需打开基线账本单独验证。删除事件可打开基线版本中的关联文件，重排事件显示变更前后的位置。补充桌面回归检查，覆盖单页比较、暂存区刷新、基线验证和受限工作区。

## [1.3.8] - 2026-11-14

### Fixed（修复）

- 修复新项目初始化后添加或修改 Git origin 导致 `project.root_hash changed within ledger`：所有内部追加入口沿用账本既有项目标识，并继续记录当前 Git 上下文，保留有效旧账本和历史 hash。
- 写入器在原子替换前完整验证候选容器与事件链，拒绝绑定漂移、非法来源、无效签名声明等错误；失败保留原文件，避免“写入成功后账本失效”。
- 修复运行时版本仍硬编码为 `1.3.6` 的问题：`bac.__version__` 与新账本的 `tool_version` 读取包元数据，以 `pyproject.toml` 为发布版本来源；未安装元数据的源码环境标记为 `0+unknown`。

### Added（新增）

- 新增 `bac project rebind`：目录迁移后显式追加系统来源的路径重绑定记录，保留旧事件与 manifest；普通跨目录写入明确拒绝，既有故障账本不自动改写。同步中英文 README、教程及项目绑定回归测试。

### Changed（变更）

- Python 包更新至 `1.3.8`，VS Code 插件保持用户指定的 `0.1.3`；从本地发布 PyPI 与 Docker Hub，GitHub Release 使用 `v1.3.8`，同步发布模板与验证产物。
- 扩展 VS Code Marketplace 网页更新教程，补充 Microsoft 账号与发布者选择、已有插件 Update 入口、macOS 文件定位、VSIX 身份与版本核对，以及上传提交、本机安装和商店公开状态的逐步确认。

## [1.3.7] - 2026-10-31

### Fixed（修复）

- 修复真实 SCM 自动化测试将后台 Webview 的非零布局尺寸误判为可见比较侧的问题，逐层核对嵌入 iframe 的可见性。
- 更新插件构建依赖链中的 Azure 身份库与 `qs`，并将 `@vscode/vsce` 的 `minimatch` 定向覆盖到已修复的 `11.0.1+`，修复依赖审计发现的高危与中危告警；该覆盖仅作用于打包工具。

### Added（新增）

- 新增多成员 BAC 合并优化计划：确认当前 v2 仅支持单账本追加与验证，提出保留原账本的团队集合格式、跨机器项目与成员映射、去重及分叉处理、集合完整验证、论文成果绑定报告和安全验收矩阵；计划待审核，尚未实现 merge。

### Changed（变更）

- Python 包更新至 `1.3.7`，VS Code 插件更新至 `0.1.3`；同步锁文件、双语安装示例与 Marketplace 人工上传说明，沿用本地 PyPI 和 DockerHub 发布流程。
- 同步 `Prompts.md` 中的版本发布模板，并保留多成员合并需求记录。

- VS Code 插件的源代码管理双侧比较默认只展示新增、删除、修改和顺序变化，显示共同历史隐藏数量，来源筛选按变化统计；保留完整时间线、逐侧完整快照验证与自动刷新，使用稳定 API 识别内置 Git 的暂存／工作区比较，无法明确关联的版本保留原阅读器。

- 补充 VS Code 插件双语安装说明与发布文档中的旧版本排查：源代码管理 Git 资源需 `0.1.2+`，分别核对 CLI 安装版本和窗口日志实际加载版本，并通过重新加载窗口、关闭失败标签后重开完成更新。

## [1.3.6] - 2026-10-04

### Added（新增）

- 实施 BAC 人类意图摘要优化计划：`input record` 支持显式摘要、AI／人类撰写来源和引用文件版本；`record --input-event-hash` 使用既有 AI 事件追加理解，`inspect --human` 保留原人类摘要并显示来源独立的理解补充。
- 新增 53 项意图摘要回归测试和 8 组受控语义样例，覆盖完整摘要、部分采纳、材料缺失／冲突、越权附言、输入去重、关联边界、引用版本变化、链接替换、脱敏、篡改和并发。完整 Python 回归通过：122 passed、4 subtests passed；项目内端到端验收账本验证为 `pass`。
- 新增 VS Code 源代码管理打开 BAC 的兼容性优化计划：基于插件源码、本机错误日志及 Git 差异入口定位非本地资源被拒绝的问题，规划 Git 版本只读加载、左右查看器、版本验证绑定及真实点击回归验收，实施与验收记录见该计划。

### Fixed（修复）

- 修复人类输入机械摘录被当作意图摘要的问题：默认摘录明确标记为尚未理解；显式摘要不沿用 96 字符截断，允许 1–4000 字符并对空白、超限或非法来源报错。
- 引用证据采集限制项目路径与符号链接边界，按实际字节分块 hash，检测读取期间文件变化并核对宿主读取 hash；写入和验证拒绝缺失、未来、跨账本及非人类输入的理解关联，保留原消息 hash、去重与旧账本兼容。
- 修复 VS Code 源代码管理打开 `.bac` 时拒绝 `git:` URI 的问题：按内置 Git 的 HEAD／暂存区／合并阶段语义读取受限原始 blob，绕过 textconv，并显示逐侧版本来源、独立状态和准确错误。
- 将历史侧关联文件导航与完整验证绑定到实际来源；报告保留资源 URI、快照摘要、事件数量与 head。内容更新使旧报告失效，无关 Git 状态不打断验证；修复 Git 重新启用后的监听对象更新与关闭释放。

### Changed（变更）

- 更新 `AGENTS.md`、中英文 README 和 BAC 集成教程，说明宿主先理解目标、摘要归因、引用版本与缺失材料处理；`CLAUDE.md` 保持引用，验证通过不代表摘要解释正确，不增加模型服务或协议迁移。
- 扩展查看器支持同一文档的多个只读面板；保持原有事件比较、JSON diff、代码 diff 和本地验证，新增缺失版本说明与中英文恢复提示。
- 补充独立 Git 仓库中的真实 SCM 点击、版本快照、更新竞态、合并阶段、路径和信任边界回归；同步插件双语说明，按 VS Code 1.90.0／1.140.0 验收与 VSIX 检查，插件版本更新为 `0.1.2`；修正 VSIX README 在单仓库子目录中的相对链接基址。

## [1.3.5] - 2026-10-03

### Fixed（修复）

- 更新插件 VSIX 打包工具至 `@vscode/vsce` 4，消除依赖审计中的 6 项高危告警；开发与打包要求 Node.js 22.12+。

### Changed（变更）

- Python 包更新至 `1.3.5`，VS Code 插件更新至 `0.1.1`；同步锁文件和安装示例，补充本地 PyPI 发布期间避免 Release 自动触发重复上传的流程。
- VS Code Marketplace 发布改为 AI 测试、打包与检查，人类在官方网页手动上传；确认上传提交成功后，AI 安装同一 VSIX 并核对本机与公开版本。移除自动浏览器上传要求，同步发布说明，`CLAUDE.md` 保持引用 `AGENTS.md`。
- VS Code 插件的 README、扩展名称、命令、设置及界面默认使用英文；新增中文 README 和持久化的 `bacViewer.language` 设置，用户可在面板主动选择简体中文。语言切换不翻译原始贡献摘要与验证证据，并保留搜索、来源筛选及所选事件。

## [1.3.3] - 2026-10-03

### Added（新增）

- 新增 VS Code Marketplace 发布说明，明确发布者身份、PAT 权限、新建 DevOps 组织的 Azure 订阅要求、全球 PAT 退役日期、已检查 VSIX 上传、商店结果验证和贡献记录要求。
- 新增 `softwares/vscode-plugin` 中的 VS Code BAC 只读查看器：四类来源时间线、事件详情与证据、HEAD／暂存区／工作区账本语义比较、事件 JSON 与关联代码原生 diff、BAC CLI 完整验证及文件变化后验证失效。
- 新增插件构建、VSIX 打包和独立 VS Code 界面测试，覆盖容器读取、历史变化、路径边界及实际交互，保存前后 JPG 截图。
- 新增 `docs/ideas/v18.md`：基于项目源码与完整 research-idea 流程，提出“局部闭包下的人机编程贡献反例历史与最低成本独立见证”方向；明确 certain answers/三值监测不是创新，给出 trust-root、强静态模板、narrow sidecar、4–6 周先导与止损边界。
- 新增 `docs/ideas/BAC_科研战略_v9_从证据边界到干预价值.md`：结合既有方案、BAC 1.3.2 源码与文献，优先研究不完整证据下来源主张的支持边界，保留真实人类干预价值为条件性后续路线；明确独立真值、强基线、停止规则及查新尚未完成的边界。
- 按用户指定路径新增 `ideas/BAC_科研战略_v7_干预价值验证计划.md`：以真实人类保障性干预的条件效应为主要问题，前置独立结果对照与可恢复分支验证，明确预算公平性、pilot 与确认性实验的分离、统计精度和停止规则；保留 v6 与既有计划，不表示实验已执行。

### Changed（变更）

- VS Code 插件打包文件名从插件版本自动生成；打包排除本机元数据和常见凭据目录。
- `AGENTS.md` 明确 VS Code 插件源码、界面、测试、构建脚本及包配置只能托管在 `softwares/vscode-plugin` 及子目录；`CLAUDE.md` 保持引用通用指令。
- 为 BAC 科研战略 v9 补充通俗导读：明确近期主攻 AI 编程过程证据审计，从测试执行与代码版本绑定切入，补充三个方向的区别、研究交付物、成对案例、指标释义与先导起步建议；新增内容为建议及示意，不代表已开展实验或重新完成查新。
- 加固 BAC Anchor Compose 部署：固定已核验镜像摘要，签名私钥改为只读 Compose secret，按服务最小注入环境变量，并将 PostgreSQL/Redis 隔离到 internal 后端网络。
- 服务端仅新增回环端口供 SSH 隧道联动验收；生产公网接入仍要求单独配置域名、反向代理与 TLS。
- 重构中英文 README 的叙事结构：先用协作场景解释 BAC 的用途与理念，再展开快速开始、格式、安全边界和开发细节，降低非专业读者的理解门槛。
- 重构 BAC 研究计划：将贡献边界恢复设为唯一主要问题，保留并降级机制、篡改检测、领域复制、反馈复盘、成本与隐私等次级问题，补充实验层级、执行顺序及预先登记的调整/停止规则。
- 为 BAC 研究计划补充真实生产项目观察层：加入授权目录只读盘点、独立真值重建、真实工作片段盲法回放、缺失机制分析和模拟主实验与生产证据的分离推断。
- 调整研究计划实验方案的章节顺序，将完整 S6 生产环境观察与嵌套回放置于 P1 及 S1–S5 支持性实验之后，并明确在阶段 F 最后执行；阶段 B 的生产只读盘点保持为实施前置。
- 扩展生产观察范围至坚果云 MyNotes，并在研究计划中登记 24 个 BAC 账本的实施路径索引；路径仅用于只读定位和复核，实施前需重新扫描。

## [1.3.2] - 2026-06-07

### Fixed（修复）

- 将 BAC 写入锁迁移到项目目录外的单账本 OS 锁，避免 `bac record` 等日常写入在 `.bac` 旁边留下 `.bac.lock` sidecar 文件，同时保留并发写入串行化保护。
- 更新中英文 README 与 `docs/bac-tutorial.md`：补充单账本 OS 锁说明，明确旧版本遗留的 sidecar lock 可在确认无 BAC 命令运行后删除。

## [1.3.1] - 2026-06-07

### Fixed（修复）

- 修正 BAC CLI 默认账本路径为 `docs/contribution.bac`；`bac init` 会在项目根目录自动创建缺失的 `docs/` 目录。

## [1.3.0] - 2026-06-07

### Fixed（修复）

- 加固 BAC v2 容器写入：追加事件不再使用 ZIP append 原地修改，而是在账本锁内重建同目录临时容器、校验通过后原子替换，降低多 agent 并发、进程中断或写入失败导致 ZIP central directory 尾部损坏的风险。
- `repair stale-tail` 复用统一的原子容器重写路径，避免 repair 写入与日常 append 写入的可靠性策略漂移。

## [1.2.7] - 2026-06-07

### Fixed（修复）

- 加固日常并发写入：普通 `bac record`、`bac input record`、`bac input import-log` 和 `bac config set` 会在账本锁内完成读取当前 head、构造事件和追加写入，避免两个进程基于同一旧 head 竞争导致第二条记录丢失或生成 stale-tail。
- `append_event` 新增同目录文件锁，并提供显式 `allow_stale_head_rebase` 选项；该选项只允许普通未签名、未锚定、非 checkpoint 事件自动重接到最新 head，且只改变 `prev_event_hash` 与派生 `event_hash`。

### Changed（变更）

- 更新中英文 README 与 `docs/bac-tutorial.md`：补充账本锁串行化写入说明，明确日常并发应优先依赖锁定写入路径，`repair stale-tail` 主要用于历史账本修复。

## [1.2.6] - 2026-06-06

### Added（新增）

- 新增 `bac repair stale-tail` 命令：默认 dry-run 输出可审计修复计划，`--apply` 仅在可唯一证明为机械性旧 head 尾部分叉时重接尾部 `prev_event_hash` 并重算派生 `event_hash`。
- 新增 `src/bac/service/repair.py` 模块：实现受限尾部修复逻辑，包括分叉检测、计划生成、原地修复写入、repair record 追加和本地 checkpoint。
- 修复应用后自动追加 `tool_command/source_type=tool` repair record 与本地 checkpoint，保留修复行为本身的审计证据。
- 新增 `bac repair stale-tail` 相关 CLI 入口、`--max-events`、`--apply`、`--json` 参数。
- 新增计划文档 `docs/plans/2026-06-06-stale-tail-repair-command.md`。

### Changed（变更）

- 更新中英文 README 与 `docs/bac-tutorial.md`：补充 `bac repair stale-tail` 用法说明和安全边界描述。

### Fixed（修复）

- 为历史上已存在的 stale-head 尾部分叉提供受限修复路径，同时拒绝内容篡改、归因字段变化、signed/anchored/checkpointed 尾部事件和非尾部断链，避免 repair 被用作贡献来源重写工具。

## [1.2.5] - 2026-06-06

### Fixed（修复）

- 加固 BAC 追加写入：`append_event` 现在会拒绝 `prev_event_hash` 不等于当前账本 head 的事件，避免并发、旧 head 或 git 回退合并场景生成分叉尾部。
- 修正验证事件来源策略：`verification` 事件允许由 `tool` 或 `system` 记录，避免工具执行的验证证据被误判为来源矛盾。

## [1.2.4] - 2026-06-02

### Added（新增）

- 新增人类输入记录主路径：`bac input record` 可在 AI tool 宿主收到用户消息时追加低敏 `source_type=human` 事件，记录 provenance、消息 hash、分类、脱敏摘要和 evidence，并支持幂等跳过重复消息。
- 新增 prompt log 补充导入：`bac input import-log --source-file Prompts.md` 可从项目内 Markdown prompt log 导入脱敏人类输入证据，重复导入会跳过已记录区块。
- `bac inspect --human --json` 新增 `input_provenance` 摘要输出，便于审计实时输入与补充导入来源。
- 新增贡献来源漂白防护说明：中英文 README 与教程明确“批准不等于创作来源”，并补充 `human_approval.payload.approves_event_hash` 示例。

### Changed（变更）

- 整理 BAC Anchor 部署目录职责：`docs/deploy` 仅保留可复制到服务器的 Compose 配置、环境变量示例和部署说明，部署/日志/备份/恢复辅助脚本迁移到 `tools/`。
- 扩展敏感信息脱敏规则，覆盖更多 token、JWT、URL query 凭证、邮箱和中文密钥字段，并对人类输入消息 hash 做 BAC 域分离。

### Fixed（修复）

- 修复 AI 编程会话中人类主动输入系统性漏记的问题：`bac verify` 会校验人类输入 provenance/evidence 结构，并在账本存在 AI 活动但没有人类输入 provenance 时给出 underrecording warning。
- 加固 BAC 事件归因语义验证：拒绝 `ai_generation/source_type=human`、`human_approval/source_type=ai` 等明显来源矛盾，校验 `human_approval.payload.approves_event_hash` 只能指向同一账本前序事件，并让 CLI 在写入前拒绝无效批准引用。

## [1.2.3] - 2026-05-31

### Added（新增）

- 新增 BAC Cloud 账号与项目账本绑定流程：服务端支持用户注册、登录、用户 token、cloud ledger 创建和 Web 登录页；CLI 新增 `bac cloud register/login/link/status`。
- 新增云端自动锚定：`bac cloud link` 会把本地 `.bac` 配置为 `hybrid`、启用 `anchor.require` 与 `cloud.auto_anchor`，后续 `bac record` 会自动向已绑定服务端提交盲化 anchor request 并写回 signed checkpoint。
- Anchor request 新增可选 `client_summary`，仅上传事件数量、来源/信任等级计数和当前 head 事件类型等低敏摘要，避免上传路径、diff、payload、prompt、actor 或原始 `head_hash`。

## [1.2.2] - 2026-05-31

### Added（新增）

- 新增 `bac inspect` 贡献提取过滤能力：支持 `--human` 快速提取人类贡献，并支持 `--source-type`、`--since`、`--until`、`--on` 按来源和 UTC 日期/时间范围筛选 `.bac` 事件。
- 新增 `docs/deploy` 服务器部署包：提供 BAC Anchor 的 Docker Compose、`.env.example`、部署/日志/备份/恢复脚本，默认使用 `npm_default` 网络和 `bac-anchor-app`、`bac-anchor-postgres`、`bac-anchor-redis` 容器命名。

### Changed（变更）

- 扩展 BAC Anchor Server 生产依赖：支持 PostgreSQL 作为持久化数据库，并在配置 `BAC_ANCHOR_REDIS_URL` 时使用 Redis 保存生产限流状态。
- 更新 PyPI 发布说明：补充基于本地 PyPI 配置的 twine 直传流程，覆盖不经过 GitHub Actions 的发布场景。

## [1.2.1] - 2026-05-31

### Added（新增）

- 新增 DockerHub 本地直推发布流程：提供 `tools/dockerhub-publish.sh` 与 `make dockerhub-publish`，仅构建并发布 `linux/amd64` 镜像，不经过 GitHub Actions；同步补充发布文档、README 入口和服务端说明。

### Changed（变更）

- 优化项目指令的计划文档语言规则：要求生成或维护 `docs/plans/` 计划时使用用户默认语言，并将现有计划文档正文统一翻译为简体中文。

### Fixed（修复）

- 加固 BAC 信任等级验证：拒绝伪造的 `signed` 与无有效 receipt 的 `anchored`，并让 `anchor.require` 配置在 `bac verify` 中默认生效。
- 加固 `.bac` 读取边界：对容器总大小、事件数量和单个 JSON 成员解压大小设置上限，降低恶意 ZIP/JSON 输入导致资源耗尽的风险。
- 加固锚定客户端和 reference server：`anchor push` 默认拒绝不安全 URL 和解析到内网的域名，支持通过参数或环境变量发送生产写入 token；生产模式要求 token 保护写入、管理页面和账本查询，并增加请求体限制、速率限制、旧 SQLite 迁移和 `ledger_id = null` 幂等处理。

## [1.2.0] - 2026-05-30

### Added（新增）

- 新增 private-anchor 客户端核心：支持盲化 `anchor_hash`、anchor request/receipt schema 校验、Ed25519 receipt 验签、anchored checkpoint 和 `verify --require-anchor`。
- 新增 CLI 锚定工作流：`bac init --mode/--anchor-url`、`bac config set/get`、`bac anchor request/import/push`，保持本地记录优先，远程失败不影响已有账本。
- 新增 `server/` reference anchor server：提供 FastAPI + SQLite + Ed25519 签名的 `/healthz`、public keys、anchor 创建、receipt 查询、ledger receipt 查询和只读 `/admin` 页面，并补充 Docker Compose 部署说明。
- 新增 `anchor` 与 `server` 可选依赖组，用于签名验签和自托管服务端。

### Changed（变更）

- 调整 private-anchor 实施计划：从单纯外部锚定协议升级为本地端与 `./server` 自托管服务端协同的完整路线，明确默认 `hybrid` 模式、可选 `local` 模式、Docker 部署、后台管理、服务端 API、密钥管理和隐私边界。
- 将 `anchor_status` 从单一 `anchored` 细分为 `not_anchored`、`local_checkpoint`、`receipt_valid` 和 `receipt_invalid`，更准确区分本地 checkpoint 与远程 signed receipt。

## [1.1.2] - 2026-05-30

### Added（新增）

- 新增 PyPI 发布流程：加入 GitHub Actions Trusted Publishing 工作流、发布指南和 README 入口，并补充 PyPI 元数据。

### Fixed（修复）

- 修正 README 与中文 README 抬头徽章：版本展示改为读取 GitHub 最新 tag，避免硬编码版本号与发布标签漂移；同时明确 `.bac` 格式徽章标签。

### Changed（变更）

- 根据 `init-project` 最新规范优化 `AGENTS.md`：补充 BAC 默认贡献记录约定、Single Source of Truth 维护规则，以及 `CLAUDE.md` 引用关系检查要求。
- 补充发布版本约束：执行发布任务时版本永远以用户明确指定值为准，并要求先同步 `pyproject.toml` 后再打 tag 与发布。

## [1.1.0] - 2026-05-29

### Added（新增）

- 新增中文 README 入口 `README.zh-CN.md`，与英文主 README 形成双语文档结构，便于中英文读者阅读项目定位、快速开始、格式说明和安全边界。
- 新增 MIT `LICENSE` 文件，使 README 许可证徽章与项目元数据指向一致。

### Changed（变更）

- 将 `.bac` 从 v1 JSON Lines 账本重构为 v2 单文件 ZIP 容器：内部包含 `manifest.json` 和连续编号的 `events/*.json` 事件条目，保持用户侧单文件体验，同时为后续 artifacts、checkpoint、签名和索引扩展预留空间。
- 将事件格式升级为 `bac.event.v2`，验证器新增 v2 容器检查，包括 ZIP 有效性、重复内部路径、事件编号缺口、manifest 与 genesis 一致性，以及原有哈希链和 checkpoint 验证。
- 将项目版本升级到 `2.0.0`。该版本不兼容未正式使用的 v1 JSON Lines `.bac` 文件。
- 更新 README 的产品定位说明，明确 BAC 是 AI-人类协作过程记录与辅助审计系统，不替代论文署名、作者贡献声明或最终学术责任判断。
- 将 README 调整为英文主文档，并参考 `bensz-channel` 的开源项目首页风格增加居中抬头、徽章、语言切换和 Star History 展示。

## [1.0.0] - 2026-05-28

### Added（新增）

- 明确项目定位为 `bensz auto contribution` 贡献归因与审计系统，核心产物为 `.bac` 文件。
- 补充 `.bac` 的初始设计边界：追加式事件、哈希链、签名、项目上下文绑定与篡改可发现。
- 新增 `.bac` 系统架构设计方案，说明轻核心、多适配器、事件模型、验证流程、威胁模型与 MVP 路线。
- 实现 BAC MVP：新增 Python CLI 与 library，支持 `bac init`、`bac record`、`bac verify`、`bac inspect`，以 JSON Lines 追加式事件账本记录贡献。
- 新增 canonical JSON、SHA-256 哈希链、项目上下文绑定、本地 checkpoint、敏感信息脱敏、贡献时间线展示和机器可读验证报告。
- 新增测试覆盖 canonicalization、哈希链验证、篡改检测、脱敏策略、checkpoint 和 CLI 端到端流程。
- 新增 BAC 工作原理教程，解释 `.bac` 事件字段、CLI 参数映射、哈希链验证机制和当前安全边界。

### Changed（变更）

- 将项目名、Python 发行包名、说明文档和工作区文件统一调整为 `bensz-auto-contribution`，使仓库命名与产品定位保持一致。
- 将初始化生成的通用项目说明替换为面向 AI tool 集成和人机贡献区分的项目指令。
- 更新 README，补充安装方式、CLI 使用示例、`.bac` 格式说明、MVP 安全边界和验证命令。

## [0.1.0] - 2026-05-26

### Added（新增）

- 初始化 AI 项目指令文件：生成 `AGENTS.md`、`CLAUDE.md`、`README.md` 与 `.gitignore`
- 配置项目工程原则、工作流和变更记录规范

### Changed（变更）

### Fixed（修复）

---

## 记录规则

- 必须记录影响项目行为、结构、工作流、工程原则、指令文件或关键配置的变更
- 记录应说明改了什么、为什么改，以及影响范围
- 版本号遵循 SemVer：bug fix 递增修订号，新功能递增次版本号，破坏性变更递增主版本号

```markdown
## [版本号] - YYYY-MM-DD

### Added（新增）
- 新增了 XXX：用途是 YYY

### Changed（变更）
- 修改了 XXX：原因是 YYY，影响是 ZZZ

### Fixed（修复）
- 修复了 XXX：表现是 YYY，修复方式是 ZZZ
```
