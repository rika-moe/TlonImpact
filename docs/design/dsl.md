# DSL：工作流程就是普通程序

行为文件只声明 v2 事件入口及资源约束；条件判断、计划、模型对话、工具执行、核验和修订都写在普通模块函数里。完整语法见 [DSL reference](../reference/dsl-reference.md)，编写示例见 [模块指南](../guides/writing-a-module-program.md)。

## 语言与程序集成的取舍

行为包采用 EDN 表达事件映射和普通 Lisp 函数。可直接读写的数据表示适合保存、比对与审阅完整源码包；独立的 tlosure 求值器把解析、静态校验和资源限制留在语言层。工作程序采用显式导入与导出：匿名函数、闭包、递归及高阶函数可复用，副作用仍由宿主执行。这样能用同一种组合方式表达计划、工具调用和业务条件，退役旧 stage 配方及其第二条执行路径。SCI 兼容子集曾用于指导语义选择，JVM 迁移属于历史方向。

历史来源：[EDN 的取舍](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0001-edn-as-dsl.md)、[SCI 语义参考](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0011-sci-compatible-subset.md)、[完整函数](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0021-tlosure-full-functions.md)、[工作程序统一](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0046-programmable-workflows.md)。

## 分工

`tlosure` 提供 EDN、词法作用域、一等函数、模块、静态校验、fuel 与深度限制，不依赖 tlon。模块初始化必须是纯计算。导入和导出必须显式声明，私有函数不能跨模块调用。

`tlon` 提供 Operation 目录及宿主服务。求值时异步发起调用，程序把调用结果当作普通值使用。模型返回工具建议，程序再明确选择是否执行；函数不是 Tool。宿主绑定成员身份、系统约束、工具目录、预算、写 gate 与恢复身份。

行为文件将事件映射到导出的限定函数。入口收到已经准备好的事件数据后，自行读取所需数据并组合函数。只有入口返回值中的调度请求才影响成员调度。内层函数返回相同结构时，结果仍是普通值。

## 安全与持久化

静态校验检查完整依赖闭包、符号、路径和模块初始化纯度。fuel/depth 控制计算，根模型预算和截止时间约束外部调用。源码、输入、依赖、约束与模型上下文都在受理运行时冻结；恢复不能改用当前磁盘源码。

恢复程序时，只以 ProgramStore 保存的运行记录、调用回执和最终状态为准。外部调用结果无法确认时，记录为 unknown 并停止继续执行，不能把失败包装成成功值再自动重试。RunJournal 只读 ProgramStore，不再恢复执行。

## 标准程序与上下文

标准库以普通函数实现消息构造、对话、计划、核验与压缩。内置成员调用 `tlon.agent/respond`；路由和转发模块直接调用领域操作，不调用模型。发送前审阅同样是普通程序，没有宿主 stage 名称。

`member-context` 返回固定结构的成员资料，程序组织 messages。它不接受 section 配方。人格/协议为宿主模型上下文；文档和标准库源码通过 workspace 只读映射及现有工具读取。


## 宿主数据与权限

事件入口接收宿主准备好的数据。程序需要领域事实时，显式调用只读操作。宿主绑定成员身份、系统协议、模型和工具定义，业务输入不授予权限。登记表等外部读取通过[宿主操作](operations.md)记录采样结果。静态校验覆盖语言与模块合同，运行期错误和额度仍由运行器处理。
