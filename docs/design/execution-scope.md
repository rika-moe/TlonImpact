# 执行作用域、共享额度与写入边界

本文定义普通模块执行的额度、截止时间、取消与写入边界。调用身份与结果见[调用恢复](invocation-recovery.md)。

## 宿主作用域

ExecutionScope 由宿主创建，包含额度根、确定的调用路径、取消信号和可选的 UTC 截止时间，通过显式绑定的 ContextVar 传到内部服务。Tool/DSL 输入不能指定身份、额度或取消对象。成员的 LLMClient 在发出请求时读取执行作用域，压缩和操作内部的请求也使用该额度。

程序执行使用 output 根，额度来自成员 program_token_budget（默认 100000）；单次输出取冻结的模型输出上限、上下文剩余空间和 run 剩余预算三者中的最小值。规划、行动、压缩、显式审阅及提案内嵌模型请求共享所属根，成功后按可靠的 usage 结算，退还预留额度中未使用的部分。普通模块函数和 turn 不会另开预算，也不会创建另一份用于恢复的历史记录；长期笔记读写沿用普通文件调用，无后台记忆维护根。宿主故障通知使用隔离的零模型额度根，不执行模型或重发原未知效果。ProgramStore 保存根和调用回执，RunJournal 只读查询。旧 agent session 已退役，无历史读取兼容或迁移。

取消信号用于当前进程的任务树，shutdown 中断后仍允许按原记录恢复；它不是跨重启的永久撤销标记。程序终态归 ProgramStore。额度、计量口径与有效 UTC 截止时间则在根创建时持久冻结，恢复不能提高额度、重置消费或延长截止。

成员事件入口默认创建独立执行根，不从当前 ContextVar 推断父执行域；需要嵌套执行时必须显式传入 execution_scope。创建成员的操作仍受调用者期限约束，但新成员的运行不继承创建者的期限或取消信号。成员程序循环、邮箱扫描、事件消费者和独立生命周期后台任务在创建时清除执行域绑定，保留其他上下文（如日志追踪）；同一操作内部的子任务仍继承所属执行域。隔离不重置既有运行冻结的期限、预算或 unknown 回执，不迁移历史失败记录。

模型单次上限与 run 总预算分开。服务商对省略输出参数的解释有差异，宿主根据冻结的模型能力、完整请求剩余窗口和 run 额度计算，再应用调用方指定的更小上限。能力不可解析时显式失败。实际模型请求采用模型期限，避免短工具期限在请求已经派发后让结果落入 unknown；执行域剩余时长只限制实际等待，不进入持久请求身份。父期限始终有效，估算和历史读取仍采用普通操作策略。

历史来源：[模型与工具的独立期限](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0050-model-operation-timeouts.md)、[输出能力与共享预算](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0051-model-output-capability.md)。

## 预留、响应与恢复

每个底层模型请求使用作用域路径和本位置序号标识。ProgramStore 在事务中检查剩余额度、创建 allocation 和模型 invocation intent。allocation 只表示额度占用，完整响应只在原 invocations 中保存，不再另存一份用来恢复的结果。并发请求不能共同预留超过剩余额度；请求的输出上限不能超过剩余额度。

output 根预留获准输出额度，成功后按可靠 usage.completion_tokens 结算。total 根的预留为输入估算加输出上限，成功后按实际 usage.total_tokens 结算；完整的 prompt/completion 用量也可相加。缺少可靠的 usage、请求被取消或提交结果未知时，不退还预留额度。实际消耗超过预留时如实记录超额并拒绝后续新请求，不能宣称 token 估算保证 provider 实际用量永不越界。

成功模型响应与预算结算在同一 SQLite 事务提交。若响应与预算已提交而外层调用回执尚未写入，重放返回原 LLMResponse，不再请求 provider，也不重复扣额度。只有 intent 的模型请求保留 unknown，禁止自动发第二次。明确的 provider 拒绝可以释放预留，并保存拒绝事实。当前作用域内关闭“超时/连接错误后自动再次请求”的路径；恢复不能把未知费用当成零。

## 成员写入与取消

成员只装配一个写 gate，显式注入 OperationExecutor；笔记写入使用普通文件操作，不另建记忆维护锁或后台模型工作流。读操作仍可并发；写操作在 gate 内检查当前取消、截止和实际领域授权后执行。同一 asyncio task 的嵌套 await 可以重入；同一根的不同 task 不能借相同 root_id 重入。

一批 Tool 里的写操作显式按模型声明顺序排等待链，读操作不进入该链。单靠锁的等待顺序不足以兑现声明顺序，因为 SQLite 查询等 await 会改变到锁先后。任务创建与登记之间不插入 await，随后才发布分发事件；取消时能够找到并等待全部子任务，不留下游离写入。

历史回执在锁和当前取消检查之前返回。新效果在等锁后、写 intent 前以及进入 handler 前检查控制信号；超时由共享 executor 实施：普通工具以成员 tool.per_timeout 为默认值；model-call 显式采用成员模型 request_timeout（默认 300 秒），不继承普通工具的 30 秒。其他操作由 default_timeout 覆盖，schema 声明的显式 timeout 再覆盖，另加操作 timeout_grace（Shell 为 10 秒），最后取这个时限和当前执行域剩余时间中的较小值。内部模型请求也受这个较短的时限约束，预算根原先冻结的期限不变。取消不能回滚已经派发的外部效果，未知提交继续沿调用恢复契约处理。该写边界不是统一授权闸；工具展示与领域授权独立。spawn 配额根取宿主 CallContext.run_id，不取日志上下文；恢复仍使用原 run 配额，直接 DSL 使用程序根。

并发控制复用 [asyncio 任务取消](https://docs.python.org/3.13/library/asyncio-task.html#task-cancellation)与[锁](https://docs.python.org/3.13/library/asyncio-sync.html#lock)机制；保留项目现有跨轮 pending 任务所有权，不新增工作流框架。
