# Tlon 文档地图

新开发者从 [architecture](architecture.md) 开始，再读自己负责领域的设计说明。无需先看完决策记录。目标与价值判断见 [vision](vision.md)，文档归属和更新流程见 [开发文档维护规则](documentation.md)。

## 按问题找文档

| 想了解什么 | 入口 |
|---|---|
| 系统想实现什么、接下来往哪走 | [vision](vision.md) |
| 系统概念、跨域约束、各包和进程的职责，以及数据由谁管理 | [architecture](architecture.md) |
| 当前某个领域如何工作、必须遵守哪些规则 | 下方领域设计 |
| 某次选择的背景、备选与代价 | [决策索引](decisions/README.md) |
| 字段、格式、接口和配置的准确写法 | 下方参考文档 |
| 如何启动或完成一个具体任务 | 下方操作指南 |
| P5 升级、旧原型处置与行为变化 | [P5 发布说明](releases/p5.md) |

architecture 区分规范与当前实现；design 解释各领域当前怎么工作；ADR 保留历史理由。已接受但未实现的方向单独标注，不能当作当前能力。目录中的文件只表示内容归属；未经复核，不能保证每句话都与代码一致。

## 领域设计

下面是阅读分组，不是新的软件分层。每条规则在负责该领域的文档里完整说明。其他文档引用这条规则，并说明本领域怎么遵守。

| 分组 | 文档 | 负责的问题 |
|---|---|---|
| 成员与演化 | [统一成员模型](design/unified-member-model.md) | 成员、原型与生命周期的基本关系 |
| 成员与演化 | [身份](design/identity.md) | 客观寻址、人格、联系簿与社会身份 |
| 成员与演化 | [原型](design/prototypes.md) | 提案、准入、实例化、spawn 与谱系 |
| 行为与执行 | [DSL](design/dsl.md) | 行为表达、语言安全与规则权威 |
| 行为与执行 | [运行时](design/runtime.md) | 唤醒、模块入口、ProgramStore、历史回读与效果执行 |
| 行为与执行 | [基础设施](design/infrastructure.md) | 装配、EventBus、路径、配置与进程级观测 |
| 行为与执行 | [执行装置](design/execution-device.md) | Docker 开关、容器、文件和代码执行边界 |
| 通信与知识 | [邮件](design/mail.md) | 地址、邮局事务、邮箱、线程与已读语义 |
| 通信与知识 | [Gitea 软件协作](design/gitea-collaboration.md) | 托管服务、成员身份、项目授权、通知和验证边界 |
| 通信与知识 | [记忆](design/memory.md) | 原始执行记录、可选私有笔记与工作上下文的边界 |
| 治理与扩展 | [社会资格政策退役](decisions/0052-remove-reproduction-social-gates.md) | 历史限制及其替代关系 |
| 治理与扩展 | [演武场](design/arena.md) | 隔离评估、语料、报告与审批边界 |
| 治理与扩展 | [Skills](design/skills.md) | SKILL.md 发现、索引、正文读取与信任边界 |
| 人类接入 | [服务端协议](design/server-protocol.md) | REST/SSE、客户端会话、通知与同步契约 |
| 人类接入 | [WebUI](design/webui.md) | 页面状态、邮箱同步、线程展示与管理交互 |
| 成员与演化 | [初始社会](design/initial-society.md) | 首启播种和实例边界 |
| 行为与执行 | [四态调度](design/agent-scheduling-states.md) | 状态转换、持久化与排空 |
| 行为与执行 | [宿主操作](design/operations.md) | DSL 与模型共用的执行契约 |
| 行为与执行 | [调用恢复](design/invocation-recovery.md) | 持久回执、未知结果与恢复 |
| 行为与执行 | [执行作用域](design/execution-scope.md) | 共享额度、期限与写入 |
| 人类接入 | [Windows 适配](design/windows-support.md) | 原生文件边界、生命周期与发布验收 |

## 参考文档与操作指南

| 文档 | 内容 |
|---|---|
| [tlosure-reference](reference/tlosure-reference.md) | EDN 语法、求值器、fuel、特殊形式与通用词汇 |
| [dsl-reference](reference/dsl-reference.md) | v2 Behavior、事件入口、领域词汇与宿主契约 |
| [config-reference](reference/config-reference.md) | agent.yaml、环境变量、人格配置与私有工作目录 |
| [tools-reference](reference/tools-reference.md) | 工具参数与语义 |
| [operations-reference](reference/operations-reference.md) | 共享操作契约、双入口、宿主领域与调用恢复 |
| [api-reference](reference/api-reference.md) | REST/SSE 端点、字段、错误与事件 |
| [快速开始](guides/quickstart.md) | 安装、启动、创建成员与发信 |
| [Windows 便携版](guides/windows-portable.md) | 解压、启动、备份和升级 |
| [模块程序指南](guides/writing-a-module-program.md) | 编写、调用与验证模块工作程序 |
| [integration-tests](guides/integration-tests.md) | 最小成员集成测试与完整社会验收边界 |
| [writing-a-prototype](guides/writing-a-prototype.md) | Agent 统一作者入口：完整示例、校验、提案与运行验收 |

## 验收记录

- [Agent 原型作者入口真实模型验收（2026-10-31）](validation/prototype-authoring-2026-10-31.md)：模型读取资料、生成双模块包、校验提交与隔离运行的证据及边界。

## 维护约定

- 中文叙述；代码标识符、EDN 关键字和 API 字段保持原文。
- 代码引用用文件路径与符号名，不依赖漂移的行号；本地相对链接应可解析。
- 新增或调整文档先明确职责并登记入口。改变当前设计时同步更新架构、设计和参考文档，历史取舍通过 ADR 追溯。
- 参考文档只描述已经实现的内容；已完成施工记录保留在原 ADR 或 Issue/PR 的历史上下文，不继续累加到当前 design。
- reference 中生成的清单通过 `gen_reference_docs.py --check` 检查是否与生成结果一致。统一质量门为 `scripts/check_all.sh`；文档链接和跨文档语义仍需复核。
