# 决策记录索引

ADR 按历史编号保留，不按重要程度搬迁。理解当前系统先读 [architecture](../architecture.md) 与相关 design；本目录用于追溯选择的背景、备选和代价。文档更新流程见 [维护规则](../documentation.md)。

## 怎样阅读

- 下列分组是影响范围和领域入口，不是重要性排名；系统边界的变化通常需要跨域讨论，领域规则同样具有约束力。
- 「已接受」是当时的决策状态，不代表所有原文条款今天仍有效，也不代表方向已全部实现。
- 部分修订明确到条款；未列修订不等于逐句验证了历史正文。当前 design 负责解释今日有效机制及已知限制。
- 历史施工与验收记录保留在原文，不再把 ADR 当持续增长的交付日志；新验收记录写入 Issue/PR。
- 编号按现存历史保留，0026 缺号不补排，不据此推断存在另一份决策。

## 系统边界

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0001：用 Lisp 风格 EDN 作为行为 DSL 的语法](0001-edn-as-dsl.md) | [dsl](../design/dsl.md) | 语法选择保留；「无 fn/def」由 ADR 0021 修订，语言核心路径由 ADR 0018 调整 |
| [ADR 0002：邮件是唯一通信通道](0002-mail-as-only-channel.md) | [mail](../design/mail.md) | 邮件投信契约由 ADR 0030 明确；ADR 0055 接受 Gitea 成果讨论例外（成果讨论与通知见 Gitea 设计） |
| [ADR 0003：机制与策略分离——注册表纯机制，策略集中于 Adam](0003-mechanism-vs-policy.md) | [infrastructure](../design/infrastructure.md)、[society-policy](0052-remove-reproduction-social-gates.md) | 机制/策略分离保留；旧资格政策求值面由 ADR 0052 删除 |
| [ADR 0005：SSE 而非 WebSocket](0005-sse-over-websocket.md) | [server-protocol](../design/server-protocol.md) | REST + SSE 通信选择 |
| [ADR 0018：DSL 抽取为独立包 tlosure](0018-dsl-extraction-tlosure.md) | [dsl](../design/dsl.md)、[bridge-api](../design/operations.md) | tlosure 语言核心独立于宿主 |
| [ADR 0019：tlon runtime / server / client 包级拆分](0019-runtime-server-client-split.md) | [infrastructure](../design/infrastructure.md)、[server-protocol](../design/server-protocol.md) | 包边界保留；facade 数量等历史快照以当前 architecture 为准 |
| [ADR 0020：Bridge API](0020-bridge-api.md) | [宿主操作](../design/operations.md) | 旧 stage/v1 桥接由 0046 替代 |

## 成员与演化

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0006：统一成员模型——一类成员 + 世代更替](0006-unified-member-model.md) | [unified-member-model](../design/unified-member-model.md)、[prototypes](../design/prototypes.md) | 统一成员与世代模型；人格边界由 ADR 0024 澄清，档案保留不排除人类显式治理删除 |
| [ADR 0014：环境-Agent 协同演化——代谢经济学与演化分层](0014-environment-agent-coevolution.md) | [prototypes](../design/prototypes.md)、[society-policy](0052-remove-reproduction-social-gates.md) | 保留用量审计与谱系；近亲拒绝和生育经济门槛由 ADR 0052 删除，其余含未实施方向 |
| [ADR 0024：主观身份与自组织社会——人格自主权、联系簿与 all@ 退役](0024-subjective-identity.md) | [identity](../design/identity.md)、[unified-member-model](../design/unified-member-model.md) | 主观身份、联系簿、人格自主权与 all@ 退役 |
| [ADR 0034：统一成员寻址黄页与信息边界](0034-member-address-directory.md) | [identity](../design/identity.md)、[mail](../design/mail.md) | 修订 ADR 0024 黄页范围：覆盖所有已登记且可投递成员，黄页公开，私有材料边界保留 |
| [ADR 0035：系统生成标识与行为化原型库](0035-generated-ids-and-behavior-prototypes.md) | [prototypes](../design/prototypes.md)、[identity](../design/identity.md) | 原型／新成员系统 ID、行为显示名，合并相同行为，移除职业暗示与旧参数 |
| [ADR 0036：首启初始社会](0036-initial-society.md) | [initial-society](../design/initial-society.md)、[identity](../design/identity.md) | 修订 ADR 0016 的空社会首启：首启人物播种；现为五人有向相生相克关系，已有实例不补种 |
| [ADR 0052：删除生育社会门槛与自动导师抄送](0052-remove-reproduction-social-gates.md) | [prototypes](../design/prototypes.md)、[unified-member-model](../design/unified-member-model.md) | 删除近亲、经济与资格门槛，保留资源硬限制和人工审批 |

## 运行时与上下文

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0043：以报社验证可返回结果的成员程序](0043-newspaper-member-workflow.md) | [runtime](../design/runtime.md)、[dsl](../design/dsl.md)、[bridge-api](../design/operations.md) | 效果在调用边界返回实际结果；私有状态、冻结程序与重放，报社随包示例 |
| [ADR 0042：统一成员规则与会话效果](0042-unified-member-rule-execution.md) | [runtime](../design/runtime.md)、[dsl](../design/dsl.md) | 删除规则分类和顶层 loop；效果求值与恢复由 ADR 0043 扩展 |
| [ADR 0041：管理员四态操作与提前唤醒](0041-admin-scheduling-controls.md) | [agent-scheduling-states](../design/agent-scheduling-states.md) | 管理员可提前唤醒、排空后等待或定时睡眠；死亡仍不可恢复 |
| [ADR 0040：未执行草稿与预算通知的事实边界](0040-unsent-drafts-and-budget-notices.md) | [runtime](../design/runtime.md) | 修订保留未执行草稿；预算通知仅依据真实工具回执 |
| [ADR 0039：成员四态调度与邮件工具解耦](0039-four-state-scheduling.md) | [agent-scheduling-states](../design/agent-scheduling-states.md) | active/waiting/sleeping/dead；独立结束、睡眠和退出工具 |
| [ADR 0007：Session 事件溯源——append-only 日志是 session 的唯一真相](0007-session-event-sourcing.md) | [runtime](../design/runtime.md) | 事件溯源保留；session 身份由 ADR 0028 修订，配方与执行来源由 ADR 0042 修订，JSONL 物理存储由 ADR 0032 替代 |
| [ADR 0008：上下文压力管理——存储不动，视图分级减压](0008-context-pressure.md) | [runtime](../design/runtime.md)、[memory](../design/memory.md) | 减压模型保留；anchor 由 ADR 0017、触发内容由 ADR 0042 按程序请求构造 |
| [ADR 0015：主动利用 LLM 前缀缓存——度量先行、稳定段靠前、显式断点](0015-prompt-caching.md) | [runtime](../design/runtime.md) | 前缀缓存与上下文排序选择 |
| [ADR 0023：Session 级 token 预算——会话循环的第二条停机线](0023-token-budget.md) | [runtime](../design/runtime.md) | 旧 Session 停机线由 0048、0049、0051 替代 |
| [ADR 0025：mail-history 两段式——冻结段 + 滑动段](0025-two-tier-mail-history.md) | [runtime](../design/runtime.md) | 历史会话视图；现行上下文由模块组合 |
| [ADR 0027：终止回复只发给人类触发者](0027-termination-reply-human-only.md) | [runtime](../design/runtime.md) | 历史会话终止回复；现行行动循环使用 ADR 0048 的显式发信 |
| [ADR 0028：收件箱驱动的单 session 模型](0028-inbox-driven-single-session.md) | [runtime](../design/runtime.md)、[mail](../design/mail.md) | 持久邮箱保留；单 Agent Session 由 ADR 0049 替代 |
| [ADR 0032：SQLite session journal——事件与生命周期元数据同一事实存储](0032-sqlite-session-journal.md) | [runtime](../design/runtime.md)、[memory](../design/memory.md) | SQLite journal 曾替代 JSONL；现行程序历史由 ADR 0049 统一到 Program Run |

## 通信与记忆

[ADR 0055：Tlon 托管 Gitea 与成员软件协作](0055-managed-gitea-collaboration.md)：项目治理、通知与平台验证边界见 [Gitea 软件协作](../design/gitea-collaboration.md)。

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0009：Working Memory 退役——session journal 是唯一交互真相](0009-working-memory-retirement.md) | [memory](../design/memory.md)、[runtime](../design/runtime.md) | Working Memory 退役保留；摘要管线由 ADR 0017 部分替代，journal 存储由 ADR 0032 修订 |
| [ADR 0017：记忆系统重设计——claim 模型 + 向量检索 + JIT 注入，整体替换旧 episodic 记忆](0017-claim-based-memory.md) | [memory](../design/memory.md)、[runtime](../design/runtime.md) | Claim 与自动检索属于已退役实现，现行长期记忆为普通私有笔记 |
| [ADR 0029：成员转发走 forwardMail 工具](0029-forwardmail-tool.md) | [mail](../design/mail.md) | 转发归因、线程及引用选择保留；规则范围由 ADR 0042 修订，失败通知由 ADR 0030 修订 |
| [ADR 0030：SQLite 邮局与明确的投信契约](0030-sqlite-post-office.md) | [mail](../design/mail.md) | SQLite 邮局、事务提交与明确回执；保留当时的验收记录，便于查证 |

## 行为与扩展

[ADR 0044：统一宿主操作](0044-unified-operations.md)记录双入口与共享定义的取舍。当前实现见[宿主操作](../design/operations.md)。

宿主操作已统一到 Operation，Capability 与复合操作由 ADR 0045 删除。成员工作程序见 [ADR 0046](0046-programmable-workflows.md) 与 [实施计划](https://github.com/rika-moe/TlonImpact/blob/59db2713/docs/design/programmable-workflows-plan.md)；旧操作计划保留历史证据。

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0037：动态工作方式与长期行动习惯](0037-adaptive-working-methods.md) | [prototypes](../design/prototypes.md) | 远期方向；动态上下文与流程自主调整尚未实施 |
| [ADR 0010：Skill 能力——开放标准 SKILL.md，三层目录，DSL `(skills)` section，模型自读正文](0010-skills.md) | [skills](../design/skills.md) | Skill 发现与渐进加载选择；当前正文访问限制见 design |
| [ADR 0011：DSL 语义演进锚定 SCI 兼容子集（为 JVM 迁移铺路）](0011-sci-compatible-subset.md) | [dsl](../design/dsl.md) | SCI 语义锚定方向；函数能力按 ADR 0021 扩展，不表示已迁移 JVM |
| [ADR 0054：EDN 解析与 JSON 编码的有限规模契约](0054-tlosure-resource-limits.md) | [dsl](../design/dsl.md) | 保留整数键与共享引用，独立于 fuel 的规模硬上限 |
| [ADR 0021：tlosure 完整函数能力——defn / 闭包 / 变长参数 / 递归 / 一等函数](0021-tlosure-full-functions.md) | [dsl](../design/dsl.md)、[bridge-api](../design/operations.md) | 完整函数能力；2026-10-30 修订集合函数与注册表函数的一等值语义；替代旧的无定义能力及动作位置可枚举保证 |

## 接入与模型

| 决策 | 当前设计 | 有效范围与修订关系 |
|---|---|---|
| [ADR 0012：引入 LiteLLM 作为 LLM 传输层 + provider 预设（方案 B）](0012-litellm-llm-provider.md) | [infrastructure](../design/infrastructure.md) | LiteLLM 传输层保留；进程级 LLM 配置由 ADR 0016 替代，成员字段见配置参考 |
| [ADR 0033：本地单人 WebUI 身份与浏览器来源边界](0033-local-webui-identity.md) | [server-protocol](../design/server-protocol.md)、[webui](../design/webui.md) | 实例持久身份、同源 API、回环限定；替代旧共享 token 方案，关闭 #144 跨域入口 |
| [ADR 0016：LLM 配置成员级化——删除进程级 LLM_* 设置](0016-member-level-llm-config.md) | [infrastructure](../design/infrastructure.md)、[webui](../design/webui.md) | 成员级模型配置；首启播种条款由 ADR 0036 修订 |
| [ADR 0031：WebUI 邮箱同步、线程展示与人类已读管理](0031-webui-mail-consistency.md) | [webui](../design/webui.md)、[server-protocol](../design/server-protocol.md)、[mail](../design/mail.md) | 客户端同步及已读管理；保留当时的验收记录，便于查证 |

[ADR 0045：删除 Capability](0045-remove-capabilities.md)：删除复合操作、提案审批及管理界面，保留宿主 Operation 与现有 Behavior。

[ADR 0046：以模块函数统一成员工作程序](0046-programmable-workflows.md)：已实施；module、完整模型/工具交互、单一恢复权威与 stage 退役，见[目标设计](../design/runtime.md)。

[ADR 0047：私人资料通过普通 workspace 文件访问](0047-workspace-contact-files.md)：CONTACTS.md 按需读取，所有成员均可直接操作自己的 workspace，删除联系人专用工具与系统提示全文注入。

[ADR 0056：删除执行等级，改用 Docker 布尔开关](0056-docker-enabled-switch.md)：以默认启用的 `docker.enabled` 替代历史执行等级；启用即完整 Docker userland，禁用仍保留自己的 workspace 文件能力，旧字段不兼容。

[ADR 0048：行动循环显式工具结束与独立模型预算](0048-action-loop-and-model-budgets.md)：发信与结束必须使用工具，内部文本不得触发隐式交付；移除原型 512 限制，单次输出上限与程序总预算分离。

[ADR 0049：退役 Agent Session，统一 Program Run](0049-retire-agent-session.md)：删除旧历史兼容，历史、记忆溯源与额度统一 run，保留 client session。

[ADR 0050：模型请求与普通工具分别采用超时策略](0050-model-operation-timeouts.md)：模型使用模型期限，普通工具使用工具期限，均服从当前执行域截止时间，保留未知结果与恢复语义。

[ADR 0051：按模型能力与执行资源决定单次输出](0051-model-output-capability.md)：删除统一单次输出配置，按模型能力、剩余上下文和 run 预算决定输出；成功按可靠实际用量结算。

[ADR 0053：Windows 完全便携发行版](0053-portable-windows-distribution.md)：已接受并实施，Windows 10/11 干净实机验收待完成；ZIP 解压启动，程序及全部 Tlon 数据位于同一目录，浏览器界面与托盘生命周期，保留数据的手动升级；发行包与实机验收另行记录。
