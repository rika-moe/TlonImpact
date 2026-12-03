# 宿主接口与普通程序

当前边界见 [ADR 0046](../decisions/0046-programmable-workflows.md)、[DSL](dsl.md) 和 [Operation reference](../reference/operations-reference.md)。Bridge 不提供通用 Python FFI，也没有 stage 配方解释器。

## 普通调用

DSLAdapter 把 Operation 提供给 DSL，作为可暂停的 builtin。ProgramDriver 在调用处执行宿主调用，记录回执，将实际值交回表达式。模型调用只返回数据，tool-execute 逐个分派最终执行的工具操作；模块函数不注册成 Tool。

ProgramStore 逐次记录调用身份、契约、冻结依赖及结果。state-put 与其回执原子提交；邮件返回真实邮局回执；如果无法确认操作是否生效，执行就会阻塞。嵌套函数共享根调用的预算、取消控制和写入 gate。

## 数据与权限

入口接收已经准备好的事件数据。需要读取领域数据时，程序显式调用只读操作。`member-context` 返回固定结构资料；工作程序决定怎么构造上下文。宿主冻结人格/协议、模型与工具定义，程序不能通过业务输入改写成员身份或扩大授权。

注册表查询使用 member-sleeping、member-running、member-lazy 与 member-roster 普通只读 Operation，传入单个具名参数对象，查询结果由共享的 invocation 回执记录；不再注入独立的宿主 builtin。社会策略保持独立纯求值，输入由宿主在调用时准备好，不执行工作流程或外部读取。

## 已退役

ActionRequest、RuleEnv/LoopEnv/StageCondEnv、run-loop、effects collector 和 stage 条件作用域已删除。v1 行为一律拒绝，无兼容层。新执行和恢复只有模块程序路径；RunJournal 仅查询 ProgramStore，不写入或恢复运行。

reference 中事件、工具、配置与词汇清单由 `scripts/gen_reference_docs.py` 生成；静态校验不保证运行时无类型错误或预算耗尽，运行边界会保存错误并把错误传给上层。

当前历史边界以 [ADR 0049](../decisions/0049-retire-agent-session.md) 为准：agent session 已退役，run-read/run_id/source_run_ids 为唯一程序历史协议；不提供旧历史兼容或迁移，client session 保留。
