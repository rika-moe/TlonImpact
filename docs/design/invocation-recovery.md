# 调用记录与恢复权威

ProgramStore 保存运行和调用的权威记录。本文描述普通模块的恢复；历史实现见 [原 ADR 0044](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0044-unified-operations.md)、[原 ADR 0046](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0046-programmable-workflows.md)和 [原 ADR 0049](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0049-retire-agent-session.md)。

## 所有权

Operation 定义输入、输出、效果和宿主实现；DSL 和模型 Tool 只负责把同一个操作交给各自的调用方使用，分别位于 operations/dsl.py 与 operations/adapters.py。OperationExecutor 在实际调用 handler 前后统一写入持久记录。单个操作的最终结果只以 ProgramStore 为准，继续使用成员原有 SQLite，不增加另一套数据库。程序 runs 保存冻结入口声明与输入，package_edn 保存模块包；rule_edn 的旧字段名不表示仍有旧规则解释器。注册表读取现为普通 Operation，旧 effects 执行路径已删除。RunJournal 从 ProgramStore 派生只读历史。

纯计算不写叶子记录。运行时始终给 executor 注入成员 ProgramStore；低层隔离测试可以使用无存储 executor，但该模式不提供恢复保证。私有状态写入与 invocation 成功回执在同一 SQLite 事务提交，不再另建 state 专用 effects 回执。

## 稳定身份与冻结

每个调用持久化 call_id、root_id、结构路径、操作名、规范化输入 JSON、契约 definition_id 和宿主 build_id。程序路径由求值顺序产生；工具分派路径包含批次与调用的位置，因此不同轮重复的模型 ID 不会共用调用记录。同一轮有重复的 ToolCall.id 时，在分发前拒绝整轮调用，不启动任何工具或 intent；恢复遇到这种已歧义的旧 dispatch 也拒绝，不能让同 ID 的最后一个结果覆盖先前结果。完成先后不能改变身份。文件溢出回执的文件名取完整 call_id 的哈希，模型协议仍保留原 ToolCall.id。

root 首次创建时冻结宿主身份。宿主身份覆盖 tlon/tlosure Python 运行代码、打包的 uv.lock 摘要、Python 版本、已安装 distribution 的版本，以及宿主 builtin 定义。契约另有内容指纹。恢复先核对冻结身份，再进入程序；已存调用同样核对名称、路径、输入和契约。任何不一致都报告 RecoveryMismatchError，不能在旧调用位置上执行新的工作。不同根独立校验，一个旧根失配不阻止其他成员或新根运行。

这是保守拒绝策略：不恢复旧宿主代码，不提供跨版本兼容。无关已安装包版本变化也可能使旧根失配。构建脚本与质量门检查打包摘要是否与 uv.lock 一致，wheel 携带摘要模块，运行时无需源码仓库中的锁文件。

输入 JSON 按键规范化，用于身份比较；输出 JSON 保留原 map 插入顺序。DSL 可以通过 str 或键遍历观察顺序，重放必须维持原结果，不能将输出排序后再声称等价。

## 执行与故障窗口

| 持久化状态 | 再次调用的行为 |
|---|---|
| 无 intent | 校验新调用，记录 intent，再执行 handler |
| 已有成功结果 | 返回原结果，不重新采样、不重新授权或执行 |
| 已有确定错误 | 重放原错误及数据；输出违约同时保留原始回执 |
| 只有 read intent 或 unknown | 允许重新采样，成功后保存实际结果 |
| 只有 retry_safe write intent 或 unknown | 使用原 call_id 重试，由领域服务兑现幂等承诺 |
| 只有其他 write intent 或 unknown | 返回 UnknownOutcomeError，禁止自动再执行 |
| 已有身份不一致 | 拒绝恢复，不执行新效果 |

调用在 handler 前写 intent，之后提交成功或结构化错误。取消、超时或提交窗口故障后先查同一调用的真实回执，已提交的成功或确定错误优先。只在可能已派发且没有终态回执时保留 unknown；能证明本次 handler 未开始的超时为确定拒绝，不能把旧未知 intent 或另一并发执行的 intent 覆写成未执行。外部取消继续传播，不能据此撤销已经提交的事实。输出 schema 违约也是已执行调用的结果，保存违约错误与可序列化原回执，不能用重试修补一次写入。无法 JSON 编码的原始返回只保留诊断描述。

同一存储的同一 root/path 在进程内用共享异步锁，让并发重试共用同一次调用；SQLite 唯一约束保护调用位置。成员写操作另有 task-owner 可重入 gate，同批 Tool 的写入按声明顺序执行；这些进程内锁不是多进程执行租约。普通领域写入和 SQLite 回执不能自动形成跨系统事务；只有 state-put 在同一事务中原子保存状态与结果，邮件等重试安全操作依赖领域幂等键。

## 模型请求的恢复

普通程序通过 ModelService 调用成员模型。入口受理时将宿主系统提示、工具定义和非秘密模型配置随源码包原子冻结；后续调用使用冻结值。新请求还校验当前工具定义，已提交的历史结果则按冻结契约重放。纯消息模块 `tlon.messages` 随运行源码冻结，不新增模型结果日志。

`model-call` 外层 Operation 与内部模型调用各有稳定路径。模型成功响应与额度结算已提交、外层回执缺失时，executor 在预算、取消和截止检查之前校验原请求并补回外层结果；明确拒绝已记录时补回 RejectedError，保留已退款事实。恢复只读取原模型记录，不派发 provider 请求。内部只有未知 intent 时仍拒绝自动重发，保留预留。output 与 total 均按各自口径的可信实际用量结算，缺失用量时保留预留，核验函数不会另建预算根。

## 隔离与排查

恢复失配或非幂等效果未知时，运行器隔离该根，保留调用、预留和冻结输入。其他运行可以继续工作。整个数据库格式不受支持时，在打开时拒绝。用原 run_id 查看记录并核对外部系统，确认业务事实后再决定是否发起新任务。旧记录处置步骤见 [P5 发布说明](../releases/p5.md#处置旧未完成或不可读的记录)。
