# 成员 Runtime

成员通过 v2 Behavior 把事件映射到导出的模块函数。语言、宿主调用及恢复边界分别见 [DSL](dsl.md)、[宿主操作](operations.md)和[调用恢复](invocation-recovery.md)。

## 装配与执行

注册表负责成员加载、四态调度资格、邮局和成员生命周期。MemberServices 装配模型、任务、工具、沙箱及领域服务。MemberRuntime 订阅事件并串行受理对应模块入口，驱动 ProgramDriver；普通函数控制自身的模型与工具调用。

受理运行的事务会冻结程序及其全部依赖源码、事件输入、资源限制和宿主提供的模型上下文。ProgramStore 保存运行身份、逐调用 intent/回执、模型预留与结算、完成结果及待处理的调度请求。程序完成状态和调度请求在同一事务中保存。恢复只执行冻结程序，不读取当前行为替换旧入口。

只有入口结果驱动下一次唤醒、等待或死亡。嵌套函数和 `finish-turn` 返回只结束局部工作。排空时要等待程序和已经发出的工具调用完成；长期笔记读写属于显式文件操作，没有后台蒸馏或反思任务。

## 模型与工具

每次新效果按当前授权校验。分派批次逐叶持久化并按输入顺序返回；已提交效果在重放时复用已记录结果。标准对话保留完整的 assistant 工具请求和与之配对的工具结果。模型超时与普通工具期限见 [执行作用域](execution-scope.md)。

model-call 经 ModelService 使用宿主绑定身份、系统输入、成员模型与合法工具目录，只返回数据。tool-execute 给每个实际调用分配稳定身份；写入按声明顺序通过可重入成员 gate，允许独立读取并发。取消、截止、预算、构建失配与 unknown 不转成模型可以任意重试的业务结果。

邮件、任务、文件和生命周期各由领域服务维护自己的语义；长期笔记复用普通文件操作。邮件是否投递成功以实际回执为准；自然语言和未发送草稿不能代替投递事实。程序可显式组合投递前审阅；标准行动循环只通过工具发送邮件，发送后继续行动，直到独立的 finish-turn 成功。纯文本和空输出不能结束行动循环，也不会自动投信；截断明确失败且不自动标读。内部规划、显式审阅与压缩允许文本结果，不默认增加自评调用。

## 上下文与历史

ContextBuilder 只提供成员资料读取及人格缓存，不解释工作流程。member-context 返回固定字段；标准模块自行组合、裁剪或压缩 messages。所有模型请求及压缩共用根预算。长期笔记不由 ContextBuilder 或 member-context 自动读取，也不注入 system/user 消息；成员可以通过 file-list/search/read/write/edit 按需维护，或完全不读写，见 [记忆设计](memory.md)。

RunJournal 仅从 ProgramStore 提供原始 run_id 的只读查询、摘要与导出；事件为 run/start、run/end，来源字段为 source_run_ids。run-read 只读查询历史，不恢复执行。Agent session 及旧 SQLite 历史查询已删除；客户端连接 SessionManager、REST `/sessions` 和 SSE 仍由 serving 层管理。

## 运行边界的取舍

一个 Program Run 负责冻结入口、源码、调用、额度与调度意图；turn 是该 run 内的局部控制流。统一身份使同一个效果在恢复、回读、派生额度和执行证据中都有同一来源，并保留 serving 层独立的客户端连接。标准行动循环要求显式交付和显式结束，是为了让持久投递、未执行草稿和模型的内部文字可分别核对。

上下文裁剪与压缩只改变后续模型看到的视图，原始调用和运行证据仍可回读。尽量保持系统输入与工具声明稳定，以便利用服务商前缀缓存；缓存收益以实际用量和任务表现评估。报社等标准程序通过宿主回执决定下一步，外部结果须以实际调用返回为准。

历史来源：[上下文压力](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0008-context-pressure.md)、[前缀缓存](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0015-prompt-caching.md)、[草稿与预算通知](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0040-unsent-drafts-and-budget-notices.md)、[报社的效果回执](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0043-newspaper-member-workflow.md)、[显式行动循环](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0048-action-loop-and-model-budgets.md)、[Program Run](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0049-retire-agent-session.md)。

## 旧记录处置

旧 Agent Session 归档不进入运行历史查询，也不迁移。启动前仍只读检查旧工作及非入口 program 的未完成记录。发现旧 pending、未知数据库格式或读取失败时，停止启动该成员，并显示路径和身份；不重放、不迁移、不标记成功、不清库。ProgramStore 中的 run 历史可读取。操作员保留证据、确认原外部效果后选择处置；完整说明见 [P5 旧记录处置](../releases/p5.md#处置旧未完成或不可读的记录)。

程序总预算及派生额度归 run；is_busy 覆盖程序及其外部效果，排空时看程序及其外部效果是否结束。
