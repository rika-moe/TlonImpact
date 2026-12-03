# 统一宿主操作

当前设计见 [ADR 0046](../decisions/0046-programmable-workflows.md) 与 [普通工作程序](programmable-workflows.md)。Capability、复合 Operation、旧规则与 stage 引擎已删除，不提供兼容入口或迁移。

每项宿主操作统一由 Operation 定义，包含名称、描述、输入输出 schema、效果和 Python 实现。DSLAdapter 和 OperationTool 分别让 DSL 和模型能够调用它，两者共用同一个 OperationExecutor，业务实现只维护一份。需要组合多个操作时，用普通模块函数：函数不注册成 Tool，宿主也不需要理解工作流程里的阶段名称。

每个操作都在宿主为该成员准备的上下文中执行。宿主校验输入输出，并检查权限、预算、截止时间、取消信号和成员写 gate。模型调用、邮件、文件、注册表读取和状态修改等外部效果都由宿主执行；纯计算不读写外部。

Behavior 声明事件到模块入口的映射和执行级别；Prototype 携带 Behavior 和模块源码，用于创建 Agent；Agent 绑定私有服务、人格、模型和状态。程序入口可以在返回值里提出调度请求；不存在 run-loop 会话配方解释器。

member-sleeping、member-running、member-lazy 与 member-roster 是普通只读 Operation，具名输入与其他操作一致，每次实际读取的结果写入 invocation 回执。旧的宿主 builtin 和独立 effects 执行路径不保留，具体边界见 [退役代码清理](workflow-retirement-cleanup.md)。

恢复依赖三样东西：冻结的程序包与输入、宿主构建身份、已记录的操作回执。外部结果未知时不自动重做非幂等写入。详见 [调用恢复](invocation-recovery.md)、[执行预算](execution-scope.md) 与 [操作参考](../reference/operations-reference.md)。

[实施计划](operations-plan.md) 和 [审计记录](operations-audit.md) 保留为历史证据，其中描述的已删除机制不再代表现状。
