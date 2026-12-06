# 统一宿主操作

决策背景见 [ADR 0044](../decisions/0044-unified-operations.md) 与 [ADR 0046](../decisions/0046-programmable-workflows.md)。复合操作的退役见 [ADR 0045](../decisions/0045-remove-capabilities.md)。

每项宿主操作统一由 Operation 定义，包含名称、描述、输入输出 schema、效果和 Python 实现。DSLAdapter 和 OperationTool 分别让 DSL 和模型能够调用它，两者共用同一个 OperationExecutor，业务实现只维护一份。需要组合多个操作时，用普通模块函数：函数不注册成 Tool，宿主也不需要理解工作流程里的阶段名称。

每个操作都在宿主为该成员准备的上下文中执行。宿主校验输入输出，并检查权限、预算、截止时间、取消信号和成员写 gate。模型调用、邮件、文件、注册表读取和状态修改等外部效果都由宿主执行；纯计算不读写外部。

DSLAdapter 将操作暴露为可暂停的内建调用。ProgramDriver 让宿主执行并记录实际效果，再把结果送回表达式。私有状态写入与同次回执原子提交，邮件投递使用邮局的真实回执。

member-sleeping、member-running、member-lazy 与 member-roster 是普通只读 Operation，具名输入与其他操作一致，每次实际读取的结果写入 invocation 回执。恢复返回已记录的采样值。

恢复依赖三样东西：冻结的程序包与输入、宿主构建身份、已记录的操作回执。外部结果未知时不自动重做非幂等写入。详见 [调用恢复](invocation-recovery.md)、[执行预算](execution-scope.md) 与 [操作参考](../reference/operations-reference.md)。
