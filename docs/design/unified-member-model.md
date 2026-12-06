# 统一成员模型（Unified Member Model）

本文定义成员、行为和原型的关系，以及成员生命周期与自主权边界。原型的写入、审批和 spawn 机制见 [prototypes.md](prototypes.md)，身份与人格见 [identity.md](identity.md)，程序执行见 [runtime.md](runtime.md)。历史来源是 [原 ADR 0006](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0006-unified-member-model.md)、[原 ADR 0024](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0024-subjective-identity.md) 与 [原 ADR 0030](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0030-sqlite-post-office.md)。

## 概念与关系

| 概念 | 当前含义 |
|---|---|
| DSL / MemberSpec | 受限 EDN 行为语言及其加载模型；成员规则落在 `config/behavior.tlon` |
| Prototype | 纯数据出生定义：行为、元数据、可选教训与评审记录；不包含成员人格或运行状态 |
| Member | 持久身份、行为副本、人格、记忆、邮箱和 workspace，以及按需装配的 `MemberRuntime` |
| Agent | 代码与接口中对成员的称呼，不表示另一种成员类型 |

所有成员都从 Behavior 声明的事件进入同一种模块程序。模型调用由程序按需组合。spawn 出生的成员和手工创建的成员使用同一套运行体系，来源字段只用于审计。

原型和成员是两个对象：实例化时，原型的行为被冻结拷贝进成员目录，后续原型修订不影响既有成员。原型元数据可以编辑，原型也可以由人显式删除——「成员历史保留」的策略不意味着原型库也不可删除。

## 领域约束

### 行为演化走世代更替

成员不能改写自己或他人的 `behavior.tlon`。行为更新只有一条路：「新原型提案 → 审批 → 派生新成员」，成员不能通过修改自己的 spec 在运行中更新行为。这样既能避免运行中的会话读到新旧混合的版本，也让每次行为变更都有据可查。

Behavior 声明事件入口和运行约束。条件分支、上下文和动作由普通模块函数表达。人格、模型部署配置和执行装置的运行权限不归 spec 管，仍由各自领域的配置和执行检查约束。

人格与行为分开：`IDENTITY.md` / `SOUL.md` 是成员可自主修改的叙事，`RULES.md` 由人类维护。记忆与人格可以随个体经历变化；不可自改的是行为规则，不是成员全部数据。

### 保留历史与显式治理

自动空闲排空只释放运行实例，成员仍可由符合 spec 的新邮件唤醒。经 exit-agent 或管理 API 的主动终止则是永久死亡：拒收新信、不再启动，历史保留。两者都不隐式删除成员档案。

人类治理有独立的显式删除通道（`DELETE /admin/config/agents/{agent_id}`）。因此保留策略应理解为「自动生命周期不删除」，不能表述成「任何情况下永不删除」。

将人格与可执行行为分开，让成员能在同一身份内根据经历调整自我叙事。行为程序经过原型审批并用于派生新成员，避免运行中更换行为造成运行读到混合版本，也保留可核对的来源链。成员的出生来源、背书与用量属于事实和审计数据，资源约束由宿主以显式硬限制实施。这样可避免把亲缘变成资格或将导师隐式加入私人通信。旧实例的 `policy.tlon` 由用户保管，运行时停止读取该文件。

历史来源：[统一成员与世代更替](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0006-unified-member-model.md)、[历史演化政策](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0014-environment-agent-coevolution.md)、[资格门槛与自动抄送退役](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0052-remove-reproduction-social-gates.md)。

## 当前生命周期

成员对外有 active、waiting、sleeping、dead 四种状态。active 涵盖 LLM 调用、工具执行和结果等待；waiting 表示可被符合规则的邮件激活；sleeping 在持久化的 UTC 期限之前不处理邮件；dead 拒收新信，但保留历史。等待工具结果属于 active。实例的装卸和启动属于诊断信息，不应显示为额外的调度状态。

finish-turn 结束自己本次工作；sleep-until 定时睡眠；exit-agent 自我退出。普通成员没有管理他人状态的工具。管理员可以请求排空后终止，也可提前唤醒定时睡眠的成员。完整的状态转换、持久化和竞争契约见 [agent-scheduling-states.md](agent-scheduling-states.md) 和 [原 ADR 0039](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0039-four-state-scheduling.md)。

### 统一装配与按需加载

装配由 `assemble_member_services` 统一组织，根据配置和信任状态准备服务；模型调用和容器启动都是按需发生的。程序调不调用模型，不影响装配方式和权限模型。`docker.enabled=false` 不创建执行装置，启用且 Docker 可用时注册 Shell 工具，见 [execution-device](execution-device.md)。

### 经验传到下一代

成员自己维护的私有笔记可以作为提案素材。普通函数 tlon.authoring/draft 接收任务和经验，用文件工具读取作者资料，经模型编写、program-check 校验和修订后返回完整的模块候选；调用方再用 prototype-write 把它写入 staging，并记录父原型和变更说明。整个过程不会直接更新成员自身。

永久退休只会触发 `RetirementCeremony` 清点未完成任务、待回复邮件和已有笔记的文件路径；它不读笔记正文，也不以退休成员的身份调用模型。成员可以在普通程序里显式整理教训，经原型审核后作为 `LESSONS.md` 随包传递，实例化时落进新成员的 `config/LESSONS.md`。这不是跨成员任意读取私有笔记，原型也不会携带完整知识库。

## 成员工具与通信边界

所有成员都可以调用 `member-spawn` 和 `prototype-write`，出生来源和背书不影响这两项操作的使用资格。普通程序和模型工具走同一套宿主检查：派生仍限于 trusted 原型并受固定资源配额约束，提案仍要完整校验和人类审批。详见 [原型与预算](prototypes.md) 和 [原 ADR 0052](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0052-remove-reproduction-social-gates.md)。

发信只使用显式的 `to` / `cc`，不会因为 `spawned_by` 自动抄送创建者。来源和背书只是审计事实，不构成工具资格或通信访问权。普通成员的状态工具只绑定自己；终止他人的操作只在人类管理端提供。DSL 的生命周期请求仍会验证发起主体。

## 当前默认生命周期政策：Adam

Adam 是内置 `MemberRuntime`，使用同一种规则程序与注册表查询端口，不进入普通 agent 生命周期注册表，但列入成员寻址黄页。其内置程序目前不请求模型，按五条规则选择性响应：

| 事实 | 当前响应 |
|---|---|
| boot | 为声明 boot 规则且未运行的候选成员请求启动 |
| agent-idle | 请求回收；注册表卸载等待实例，逻辑状态仍为等待 |
| agent-noisy | 请求熔断回收等待实例；监控器按 sender 冷却，避免重复事实 |
| agent-spawned | 给新成员发欢迎信，介绍联系簿、寻址黄页和通信惯例 |
| 寄给 Adam 的邮件 | 固定确认收讫，排除 postmaster 系统邮件避免回信循环 |

wake-on-mail 由注册表按 spec 直接计算，不经过 Adam。`MAIL_ORPHAN_SCAN` 目前没有自动消费者：对周期性事实做无状态回应只会制造周期性噪声，要支持它需要滞回状态或人类摘要通道，另行设计。Adam 的生命周期 Lisp 规则保留；资格政策入口已退役。

## 实现入口

| 机制 | 位置 |
|---|---|
| spec 加载与校验 | [member_spec.py](../../src/tlon_prototypes/member_spec.py) |
| 统一规则解释与动作执行 | [runtime.py](../../src/tlon_members/runtime.py) |
| 装配与工具子集 | [assembly.py](../../src/tlon_server/runtime/assembly.py) |
| 生命周期、退休、待停与唤醒 | [agent_registry.py](../../src/tlon_members/agent_registry.py) |
| 默认生命周期政策 | [adam.py](../../src/tlon_server/runtime/adam.py) |
| 退休交接清点 | [retirement.py](../../src/tlon_members/retirement.py) |

## 未实施方向

- 审批社会化：已有咨询性同行评审，自动晋级尚不存在。
- 通用知识共享：当前只有教训随包继承，不提供跨成员私有记忆读取。
- 磁盘增长治理：历史保留有持续存储成本，自动归档清理政策尚未建立。
- 停止请求的更细社会政策：工具展示不能替代宿主身份与领域检查。

原型与成员的技术 ID 由系统生成（[原型与成员标识](prototypes.md#原型是什么)）；原型显示名描述行为，不认证派生者职业，地址不携带原型名。
