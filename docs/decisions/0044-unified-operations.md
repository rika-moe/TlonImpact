# ADR 0044：统一能力定义，分离 DSL 与 LLM 调用入口

> 后续修订：[ADR 0045](0045-remove-capabilities.md) 删除 Capability 与复合 Operation。本文中的相关决定保留为历史。

日期：2026-10-19。

状态：已接受。复合操作由 ADR 0045 删除，现行 Operation 定义见[宿主操作](../design/operations.md)。暂停范围与历史审计见 [#196](https://github.com/rika-moe/TlonImpact/pull/196)。

## 背景

Capability artifact 与 Python Tool 分别绑定了实现形态和调用入口。前者不能引用其他 Capability，也不进入 LLM 工具面；后者把 schema、宿主实现和协议定义耦合在一起。条件语境维护不同注册表；邮件等动作由程序和会话路径分别解释。概念可分类，但组合规则不统一。

## 决策

1. 统一 Operation：一份输入/输出契约、一份实现；实现为宿主原语或 tlosure 组合。Tool 是面向 LLM 的投影，DSL 是另一入口。
2. 复合操作可以静态地具名依赖其他复合操作，加载时检查缺失、环和传递效果；纯语境按效果决定准入，不再另维护能力白名单。
3. 共用宿主执行权限、预算、调用身份、效果提交及结果语义；不合并程序/会话生命周期，不废除现有邮局、程序存储、journal 和调度机制。
4. 确定性纯计算与外部 read/write 分开；复合效果从依赖推导。权限始终属于原调用成员，不属于 artifact 作者。
5. 成员执行边界与模型工具面分离。tools 尽量保持固定，避免随业务阶段或每轮状态频繁改变名称、描述、schema 和顺序；P7 的 Behavior 请求级动态视图、统一 allowlist 与受控阶段暂停均暂停实施。未来更细授权独立讨论，稳定工具面不赋予额外权限，现有领域约束继续生效。
6. 保留 Prototype 的行为打包/复制实例化、人格/模型分离、staging/人工审批。Capability 不保留独立执行体系，MemberCapabilities 装配对象改名 MemberServices。
7. 使用已有依赖中的成熟 schema 校验；不新增流程语言、通用审批系统、外部工作流引擎、版本协商或兼容层。

## 替代范围

- 目标上修订 ADR 0020/0021 所涉及的宿主注册接口与调用准入，不废止 tlosure 语言语义。
- 将 ADR 0043 的效果返回、程序快照/重放扩展到共享调用契约；保留其已完成的验收记录。
- 将 capabilities design 中“只进 DSL、不能引用能力”的 v1 边界替换为可组合操作和两种入口；在实施前仍准确标记为当前限制。
- 保留 ADR 0019 包依赖方向、0030 邮局事务、0039/0041 四态调度、0035 原型实例化原则。

上述是目标替代关系，不表示旧机制已删除。当前运行机制仍以已有 design/reference 为准；相关阶段完成时同步改写当前文档。

## 备选与理由

- 仅给 Capability 加 Tool 包装：能暴露给模型，但无法解决参数/效果/恢复/授权的重复，因此不作为最终架构。
- 把全部操作改成 Python Tool：失去成员通过受限语言组合与提案的能力，不采用。
- 全面换工作流引擎或重写 DSL：成本和影响超出目标，已有持久化机制可复用，不采用。

## 代价与实施

已经统一宿主输出 schema、增加依赖/定义快照并明确拒绝旧 schema；原 P7 请求视图与统一授权未实施且已暂停。不会自动迁移用户数据，也不会静默删除旧运行。

完整契约见 [目标设计](../design/operations.md)，阶段边界和验收见 [实施计划](https://github.com/rika-moe/TlonImpact/blob/cda0c464/docs/design/operations-plan.md)。

P4b 实施说明：成员服务容器已统一命名 `MemberServices`，装配函数为 `assemble_member_services`，不提供旧名别名；Capability artifact 的目录、管理 facade 与符号保持其原有含义。

P5 实施决策：宿主 build_id 与按根冻结的复合定义分开；受信 artifact version=2 使用统一 schema 和单参数 impl，审批绑定传递依赖指纹。控制准入由 Operation.control 统一推导，DSL 与 Tool 投影分置 dsl.py/adapters.py，保持底层不依赖 Tool 协议。程序源码与依赖原子化受理，会话冻结静态暴露集合；仅在恢复激活时不为新行为补定义。实施和验收见 operations-plan。


2026-10-21 修订：P6 三条件统一已通过 #194 合并。为优先保持工具前缀稳定，暂停 P7，拆出不依赖它的 P8a（统一更新文档并检查旧机制）。原请求级视图/撤权目标保留为暂停记录，不声称已经完成，也不声称由当前领域权限替代；其余原型依赖声明与综合验收以后单独决定。
