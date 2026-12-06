# 统一宿主操作

统一契约让 Lisp 和模型工具以同一份输入校验、权限检查和回执执行领域动作，避免两个入口对同一个效果给出不同结论。组合能力直接由受审阅的模块包表达，宿主目录只暴露实际操作，所以退役复合 Operation 和 Capability 自己的发布、审批及恢复机制。

历史来源：[历史 Bridge API](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0020-bridge-api.md)、[双入口与共享契约](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0044-unified-operations.md)、[Capability 退役](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0045-remove-capabilities.md)。

每项宿主操作统一由 Operation 定义，包含名称、描述、输入输出 schema、效果和 Python 实现。DSLAdapter 和 OperationTool 分别让 DSL 和模型能够调用它，两者共用同一个 OperationExecutor，业务实现只维护一份。需要组合多个操作时，用普通模块函数：函数不注册成 Tool，宿主也不需要理解工作流程里的阶段名称。

每个操作都在宿主为该成员准备的上下文中执行。宿主校验输入输出，并检查权限、预算、截止时间、取消信号和成员写 gate。模型调用、邮件、文件、注册表读取和状态修改等外部效果都由宿主执行；纯计算不读写外部。

DSLAdapter 将操作暴露为可暂停的内建调用。ProgramDriver 让宿主执行并记录实际效果，再把结果送回表达式。私有状态写入与同次回执原子提交，邮件投递使用邮局的真实回执。

member-sleeping、member-running、member-lazy 与 member-roster 是普通只读 Operation，具名输入与其他操作一致，每次实际读取的结果写入 invocation 回执。恢复返回已记录的采样值。

恢复依赖三样东西：冻结的程序包与输入、宿主构建身份、已记录的操作回执。外部结果未知时不自动重做非幂等写入。详见 [调用恢复](invocation-recovery.md)、[执行预算](execution-scope.md) 与 [操作参考](../reference/operations-reference.md)。
