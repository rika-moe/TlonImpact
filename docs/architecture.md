# Tlon 系统架构


本文是当前系统的入口：先说明各领域共同遵守的规则，再介绍当前的系统结构和各部分如何协作。各领域自己的规则和机制详见相应的设计文档；历史选择见 [历史决策快照](https://github.com/rika-moe/TlonImpact/tree/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions)，文档维护规则见 [documentation.md](documentation.md)。

## 系统概念

Tlon 让一组成员通过邮件协作，人类也以成员身份收发邮件。原型提供成员的行为规则，由宿主负责运行。每个成员执行同一种事件程序，条件、传统循环和模型会话按需组合，不形成不同的成员或规则类别。

| 概念 | 含义与边界 | 领域设计 |
|---|---|---|
| 成员 | 有地址、行为与生命周期的个体；运行状态与主观身份分开 | [统一成员模型](design/unified-member-model.md)、[身份](design/identity.md) |
| 原型 | 可以提出和评审，获准后可用于创建成员并定义其行为；不等于成员档案 | [原型](design/prototypes.md) |
| 行为 spec | 成员规则的权威描述，不包含模型配置、人格、记忆等全部输入 | [DSL](design/dsl.md) |
| 邮件与邮箱 | 成员间通信及每个收件人的持久收件记录 | [邮件](design/mail.md) |
| Program run / turn | run 是一次有持久记录的执行，程序入口在开始时固定；turn 是普通对话函数的局部行动循环，client session 仅属于客户端连接 | [运行时](design/runtime.md) |
| 长期笔记 | 成员通过普通文件工具按需维护的私有文件；不自动读取、提炼或注入 | [记忆](design/memory.md) |
| 工作上下文 | Lisp 程序组装的模型消息，run 内只追加，run 结束时的摘要可供后续 run 使用 | [工作流程](design/runtime.md) |

## 系统约束

以下规则约束跨领域协作。变更这些规则须先讨论并同步相关领域设计；实现类名、默认值和技术选型在下一节描述，不自动成为永久规则。

1. **依赖单向、公开边界明确。** tlosure 不依赖 tlon；runtime 不依赖 server/launcher；serving 通过 runtime 的公开 facade 调用领域功能。工具通过注入端口使用上层能力，不反向 import 调用方。具体包边界见下表。
2. **邮件承担成员收件与唤醒。** 成员可在 Gitea issue/PR 讨论成果，符合路由规则的事件由[通知桥接](design/gitea-collaboration.md)转成邮件。邮件与进程内事件是不同通道：EventBus 通知内部事实和生命周期意图，不能替代成员投信。显式注入的服务、facade 和查询端口可以直接调用，不存在「所有方法调用都必须改成事件」的要求。
3. **机制与策略分离。** 宿主掌握 IO、调度、预算执行和准入检查；策略通过行为 spec、社会政策等明确入口使用机制，不能绕过宿主的执行边界。每个策略入口都有自己的使用规则和权限，不能任意修改。
4. **规则权威与派生状态分开。** 成员规则由 spec 定义。唤醒资格等属性由规则推导，不能另存一份供单独修改。模型、执行授权、人格与记忆各有自己的归属，不能从「spec 权威」推出成员可自行改写这些配置。
5. **外部效果由宿主执行。** DSL 在操作调用处把操作经异步边界交给共享的 OperationExecutor。操作返回结果后，DSL 继续求值。纯条件只能执行纯计算，不能读取外部服务。注册表读取也是普通只读 Operation，其采样结果进入调用回执。具体契约见 [共享操作](reference/operations-reference.md)。
6. **持久事实先于通知。** 投信必须经过邮局；成功提交后发布通知，即使通知失败，已提交的邮件仍然保留。邮箱是待处理邮件的持久依据，唤醒信号不是第二份队列；漏掉通知后的恢复回到持久邮箱。
7. **成员模型统一，行为演化经过准入。** 所有规则统一执行普通程序，会话只是一种可组合的效果。成员不能直接修改自身或他人的行为规则；行为提案通过原型审批后，才能用来创建新成员。休眠、退休、删除是不同操作，自动排空或停止不会隐式删除档案，人类的显式治理删除另有入口。
8. **依赖显式，装配无环。** 实例依赖经构造器或明确的装配参数传入；业务组件不能依赖隐藏的 runtime 单例。runtime 和 serving 各自组装组件、清理资源。
9. **业务状态按 runtime 隔离。** 路径、注册表、邮箱等实例状态由显式的 `TlonPaths` 和依赖对象限定。进程级观测设施是已知例外，不能据此宣称所有观测数据也完全隔离。
10. **访问权限由宿主控制。** 对成员私有数据和执行能力的访问经过明确的工具、路径与授权边界；提案和评估结果不会自动授权生产执行。具体隔离保证及现有缺口见执行装置、能力和演武场 design。

## 包边界的取舍

语言核心可独立使用，宿主只负责成员、权限和领域效果。服务端经领域接口装配 runtime，将传输、浏览器会话和通知留在 serving 层；CLI 只负责启动与生命周期编排。这样调整 HTTP 或客户端时不会把协议状态引入成员执行，也可以独立验证运行时。路径和实例状态由入口注入，避免同进程多个实例共享隐含全局状态。

历史来源：[语言核心拆分](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0018-dsl-extraction-tlosure.md)、[运行时与服务端拆分](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0019-runtime-server-client-split.md)。

### 已采纳的运行时拆包边界

运行时继续由一个 `tlon-impact` wheel 分发。下表是分阶段实施的目标，当前可导入的包见下一节。

| 目标包 | 状态或行为的归属 | 允许的项目内依赖 |
|---|---|---|
| `tlon_foundation` | 路径、锁、事件总线、执行作用域、日志与追踪 | 无 |
| `tlon_operations` | 操作定义、执行、调用记录、恢复及通用 DSL 与工具适配 | foundation、tlosure |
| `tlon_mail` | 地址、邮箱、持久化、投递与收件人解析 | foundation |
| `tlon_sandbox` | 工作区、容器、shell 和执行结果 | foundation |
| `tlon_prototypes` | 模板、原型内容、草稿、谱系、评审与发布 | foundation、tlosure |
| `tlon_members` | 成员规格、创建、运行、调度、退役与恢复 | foundation、operations、mail、prototypes、tlosure |
| `tlon` | 对外 facade、应用装配、业务操作绑定与跨域集成 | 上述各包及 tlosure |

领域服务报告实际发生的结果。以文件写入为例，沙箱判断写入成功、拒绝或结果未知；操作绑定将其转换为执行协议，在结果未知时附上本次调用标识并禁止自动重试。操作执行器负责记录。成员装配决定提供哪些操作，运行循环消费注册表。

原型渲染和校验产出内容，成员创建负责写入成员状态。服务端通过 `tlon.api` 访问应用，启动所需的基础设施可直接引用。随各包迁移同步加入导入约束、wheel 和便携包验证。

## 当前实现：包与进程

当前常规部署是一个 asyncio 服务端进程（`tlon dream`），以 aiohttp 提供单端口 REST + SSE，并在 `/ui/` 托管 WebUI。当前维护的客户端是 WebUI。dream 在核心 HTTP 启动后，在后台确保实例专属的 Gitea 持久服务可用，退出时保留该服务；成员身份、授权执行和成果通知见 [Gitea 软件协作](design/gitea-collaboration.md)。默认监听 `127.0.0.1:8080`。这些都是当前的选择，改变仍需设计评估。

```text
               WebUI
                 │ REST + SSE
            tlon_server
                 │ domain facades
              tlon.api
                 │
   agents ── operations / organization / sandbox
                 │
       tlon_operations / tlon_foundation

   tlon ──使用──> tlosure（宿主无关语言核心）
   tlon_launcher 装配进程入口与客户端命令
```

包依赖的具体规则见 [pyproject.toml](../pyproject.toml) 的 import-linter 配置中；上图是职责概览，不替代完整依赖表。

| 包 | 职责与依赖边界 |
|---|---|
| `tlon_prototypes` | 原型源码、模板、内置资源、评审和渲染；由宿主装配程序校验器 |
| `tlosure` | EDN、求值、校验、通用词汇；不依赖 tlon |
| `tlon_foundation` | 路径、锁、执行作用域、事件和观测基础设施 |
| `tlon.base` | 成员配置和模型客户端 |
| `tlon_mail` | 邮局、邮箱、地址解析与投递状态 |
| `tlon.organization.messaging` | 人类与外部消息适配 |
| `tlon_sandbox` | 执行装置与资源监控；不依赖 agents/organization/tools |
| `tlon.operations` | 各项领域操作定义及服务绑定，不依赖 agents/server/launcher。见 [reference](reference/operations-reference.md) |
| `tlon_operations` | 共享操作执行器、恢复协议、DSL 与工具适配 |
| `tlon_members` | 成员程序执行、恢复、运行记录、调度存储与成员任务 |
| `tlon.agents` | 成员装配、注册与宿主操作绑定 |
| `tlon_prototypes.builtin` | 随包携带的原型数据，启动时播种；不是原型管理服务 |
| `tlon.api` | 当前有 members/mail/prototypes/observability/configs/events/arena 七个 facade 与 runtime 装配；不依赖 server/launcher |
| `tlon_server` | HTTP、客户端会话、通知、WebUI 托管；只能直接从 runtime 的 api/base 导入 |
| `tlon_launcher` | dream 命令；通过 server 和 base 装配，不直接调用 runtime 或 api |

## 当前实现：装配与生命周期

进程入口创建 `TlonPaths` 与 `Settings` 快照。[ServerApp](../src/tlon_server/serverapp.py) 初始化进程级 tracing/metrics，再调用 [build_runtime](../src/tlon/api/bootstrap.py)。runtime 装配包含初始化原型与技能、基础设施、邮局、注册表、退休服务、Adam 与通道适配器，并返回 facade。空数据目录首次启动时按清单创建预设成员；已有社会保留原有数据。

Adam 作为内置策略成员，持有同一个 `AgentRegistry`，通过共享 `LifecycleService` 查询 boot 候选并发布启停请求；宿主状态查询仍由 `RegistryQueries` 提供。Adam 不进入注册表的激活表和生命周期枚举，但会列入公开成员寻址目录。注册表的调度准入不要求成员配置存在；Adam 没有普通成员状态快照时不发布调度状态事件。

serving 侧在 facade 上装配客户端会话、通知服务、通讯录和 HTTP 服务；直到 `start()` 才打开监听端口。关闭时先停止 serving，再关闭 runtime 组件，最后结束进程级观测设施。详细顺序、异常清理及资源所有权见 [基础设施设计](design/infrastructure.md)。成员的启动与退休不是进程启停，见 [运行时](design/runtime.md) 和 [成员模型](design/unified-member-model.md)。

## 当前实现：一封邮件的协作链路

1. 人类客户端、agent 工具、DSL、周期任务及外部适配器通过各自入口调用同一个邮局。
2. 邮局校验收件人并提交邮件、收件归属和请求记录，随后发布变化通知。邮件提交成功与外部网关发送成功是两回事。
3. 注册表检查订阅与四态资格，成员按顺序处理事件，使用受理时固定的模块入口。
4. ProgramDriver 执行普通函数，Operation 回执和终态写入 ProgramStore；交互记录由只读投影提供。成员主动读取邮件并标记已读，接受 run 时不会标记邮件已读，也不会将任务标为完成。
5. 回信再次经过邮局。人类客户端通过 SSE 获得通知，通过邮箱接口读取已保存的邮件；断线恢复依靠快照补齐，不能只依赖实时流。
6. 成员自行决定是否通过文件工具查阅或更新私有笔记；完成 run 不会触发记忆模型调用或强制读写。

邮局事务见 [mail](design/mail.md)，唤醒、责任集、预算与 journal 见 [runtime](design/runtime.md)，客户端同步见 [server-protocol](design/server-protocol.md) 和 [webui](design/webui.md)。

## 数据所有权

下表说明各项数据以哪里为准，以及哪些记录由它生成。实际路径统一由 [TlonPaths](../src/tlon_foundation/paths.py) 构造，目录树与环境变量见 [配置参考](reference/config-reference.md)。

| 数据 | 当前归属 | 派生关系与边界 |
|---|---|---|
| 行为规则 | 成员 `behavior.tlon` | 解析为 MemberSpec；规则相关运行属性由它派生 |
| 模型与执行配置 | 成员 `agent.yaml` | 原型实例化可以生成初始配置；运行时授权不随成员自改 spec 提升 |
| 主观身份与联系簿 | 成员配置文件 | 与客观地址、行为约束分开；各文件写权限见 identity |
| 邮件、归属、已读、请求幂等 | 共享 `mail.sqlite3`，邮局负责写入 | Mailbox 提供成员的邮箱视图。SSE/EventBus 只负责发送通知 |
| 原始执行记录与运行结果 | 每成员 `program.sqlite3` | RunJournal 以只读方式提供模型、工具和生命周期记录；agent session 已退役，旧归档不读取、不迁移 |
| 根调用与操作回执 | 每成员 `program.sqlite3` 的 roots/invocations | DSL 与模型 Tool 共用；核对路径、参数、定义与构建指纹，state 与同次回执原子提交 |
| 长期笔记 | 成员 workspace 中的普通文件，建议 `memory/` | 成员按需使用文件工具维护；无 claims 存储、向量索引、自动提炼或提示词注入 |
| 工作上下文 | 执行时固定的模型请求与 run 返回值 | Lisp 程序决定沿用历史记录，还是在一个 run 结束时把摘要交给下一个 run；有损摘要不替代原始事实，也不自动成为长期笔记 |
| 原型与能力 | 受信库、staging 库 | 提案经准入后使用；评审和演武报告是证据，不自动批准 |
| 运行状态、指标、追踪 | runtime 状态与观测设施 | 是观测或派生结果，不能替代邮件和 journal 的权威事实 |

## 约束如何验证

| 规则 | 验证方式与范围 |
|---|---|
| 包依赖方向 | import-linter；检查 import 边界，不证明所有调用、注入和权限规则 |
| 模块初始化纯度与运行身份 | 静态校验、ProgramStore 冻结与回执测试 |
| runtime 业务隔离 | [多 runtime 集成测试](../src/tests/integration/test_multi_runtime.py)；不包括进程级观测设施完全隔离 |
| 数据与跨域行为契约 | 领域测试、集成测试、隔离 dream + HTTP 冒烟与文档复核 |

统一质量门为 `scripts/check_all.sh`。禁止 re-export 属于开发规范，由脚本检查；ruff、类型检查和测试也也由同一个脚本运行。自动检查覆盖不到的设计边界仍需评审，不能将「检查全绿」等同于所有架构声明均已被机器证明。

## 定义、流程与执行实例

Operation 是宿主操作的单一契约，DSLAdapter 与 OperationTool 共用执行器。Capability 与复合 Operation 已删除；Behavior、Prototype 和 Agent 的现有职责保持不变。

工作程序自行判断普通数据条件；读取时钟、模型、邮箱或状态是明确的宿主调用。模块初始化及社会策略只接受纯计算。

工具展示在一次运行中保持稳定，宿主冻结运行所用的工具契约，并在发出新效果时按当前领域规则检查授权。
