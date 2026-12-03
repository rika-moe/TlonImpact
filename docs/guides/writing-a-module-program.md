# 编写模块工作程序

Agent 从需求开始编写程序时，先读 [原型作者入口](writing-a-prototype.md)。指南里有完整的双模块源码和工具参数，可直接在 workspace 中读取。本文说明模块包如何运行以及必须遵守的规则。

P1 已提供人工编写的完整模块包、事件入口和持久执行。P2 已提供完整模型请求与纯消息标准库；P3 提供受控工具分派和普通对话函数，P4a 已提供 Agent 完整模块提案和标准工作函数；P5 已将全部内置原型切换为 v2 模块程序。设计见 [可编程工作流程](../design/programmable-workflows.md)。

## 文件与入口

每个包有 `behavior.tlon` 和 `modules/`。例如：

```clojure
{:version 2
 :handlers {:mail-delivered work.reply/handle}
 :fuel 1000
 :execution {:level :L0}}
```

`modules/work/reply.tlon`：

```clojure
(ns work.reply
  (:require [work.text :as text])
  (:export handle))

(defn handle [event]
  (let [answer (text/reply (get (get event :mail) :content))]
    (mail-send {:to [(get event :sender)] :content answer})
    {:result answer}))
```

`modules/work/text.tlon`：

```clojure
(ns work.text (:export reply))
(def prefix "收到：")
(defn reply [content] (str prefix content))
```

路径必须与 namespace 对应；只能访问显式 require 的导出函数，其他定义均为私有。模块顶层只接受 defn 和字面常量 def，加载时不执行函数体或宿主效果。入口函数必须固定为只接收一个参数。闭包、高阶函数和递归使用普通求值器，所有函数共享该次入口的 fuel/depth 与根预算。缺依赖、依赖环、私有访问、重复绑定、越界路径或 symlink 都会被明确拒绝。

事件包含原事件字段、`payload` 和冻结的 `self`；邮件事件另外提供已经解析好的 `mail` 和 `sender`。`:boot` 入口的 type 为 `"boot"`，不会把 msg/self 隐式注入模块函数的词法环境。

入口必须返回 `{:result value}`，可选 `:next`。result 是可持久化的严格 JSON 值（map 可用 Keyword 键）；不可返回函数、Symbol、NaN 等。子函数结束不会调度 Agent。

```clojure
{:result "done" :next {:kind "sleep-until" :at "2026-10-22T09:00:00+08:00"}}
{:result "done" :next {:kind "exit"}}
```

next.kind 也接受对应的 Keyword；新提交的 sleep-until 时间必须在未来并带时区，沿用现有宿主调度约束。只有最外层入口的结果会被解释；非法 next 或缺少 result 会将运行标为失败，不回退到旧引擎。无 next 时仅结束本次事件处理。

## 人工发布与审查

调用管理 API 时，仍须满足现有的本地浏览器来源检查。

- `POST /admin/prototypes/staging`：提交 `{display_name, behavior, modules}`，modules 是 `{"work/reply.tlon": "源码", ...}`，路径相对 modules 根；校验通过后一次发布整个包。
- `GET /admin/prototypes/staging/{name}`：查看行为和 modules 源码，WebUI 原型详情也只读展示模块。
- `POST /admin/prototypes/staging/{name}/approve`：验证当前完整包并批准，摘要对应这次批准的行为配置和全部模块内容。
- `POST /admin/prototypes`：人工直接创建受信完整包，同样先校验并绑定内容摘要。
- `POST /admin/config/agents`：按既有 prototype/name/model 格式创建成员，复制完整模块包；装置权限仍来自实例配置。

v2 包源码发布后不可 PATCH，staging 也一样。要修改请创建新包，并用 parent 记录来源；只编辑元数据不构成对源码的重新批准。直接修改已批准目录的源码会导致实例化被拒绝。写侧模板允许 behavior 声明 `:parameters`，并在模块源码中使用占位符；创建成员时会先把模块中的占位符替换为实际值，并移除参数声明。运行时只接收具体的 v2 handlers 包，拒绝仍残留 parameters、rules、recipe 字段的包。

## 执行与恢复

首次受理在同一事务中保存入口、完整源码包、事件输入、fuel 与 token 约束。后续的磁盘修改或删除不改变旧运行。程序用启动时保存的源码重放。宿主已有回执时直接返回原结果。非幂等操作结果未知时，系统不会自动重做。

ProgramStore 的 entry_programs 保存结果与调度意图，运行完成与意图一起原子提交；调度器用 run_id 持久记录已接收的调度意图，避免重复接收。向另一存储交付时可以安全重试，事务仅在各自数据库内生效。成员已经醒来，或管理员已经替换原睡眠安排时，重放不会恢复旧安排。所有程序只通过模块入口执行；旧格式直接拒绝，不做兼容或失败回退。

模块入口通过 ProgramStore 保存交互，RunJournal 提供统一的只读视图，可用来查询来源、回顾交互和清点退休成员的记录。恢复受现有宿主构建身份的约束，不支持更换宿主版本后重放。

## 模型请求与纯消息标准库（P2）

宿主显式提供 `tlon.messages`，作者可导入 `user`、`assistant`、`append`：

```clojure
(ns work.writing (:require [tlon.messages :as m]) (:export generate))
(defn generate [task]
  (model-call {:messages [(m/user task)] :tools []}))
```

`user` 和 `assistant` 构造包含 role/content 的消息 map，`append` 返回追加一条消息的新列表；这些函数没有宿主效果。`tlon.*` 是保留命名空间，作者不能覆盖。宿主标准库源码在链接模块和保存本次运行的源码快照时加入。作者的 modules、管理 API 返回值和送审源码均不包含它。

`model-call` 必填 `messages`，可选正整数 `max_tokens`（省略时按冻结模型输出能力、剩余上下文和 run 剩余预算取小值）；`tools` 是工具名称列表，省略等同于 `[]`。消息 role 可用 user、assistant、tool，作者不能提供 system 消息或任意工具 schema。初始化成员时提供工具目录。模型只生成工具调用建议，程序要显式调用 tool-execute 才会执行工具。

返回值含 `content`（工具专用响应可为 nil）、`tool_calls`、`finish_reason`、`usage`、`reasoning_content`。每条 tool_call 是 `{:id "..." :name "..." :arguments {...}}`；usage 保留 provider 的 snake_case 键。不要将 content 为 nil 当成模型调用失败。生成、核验与修订可组合为三个普通函数，共享同一根预算（成员 `program_token_budget`，默认 100000，与单次输出上限分开）。

v2 受理时会原子冻结宿主系统提示词、模型配置及工具定义；恢复沿用冻结配置。新模型请求校验当前工具目录，已提交的结果允许按原工具契约重放。如果模型响应与额度已提交，但外层 Operation 回执尚未提交，恢复时会从同一 ProgramStore 模型记录补回执，不调用 provider、不重复扣额。已派发但结果未提交仍是 unknown，不能自动重发。output 模式按获准输出额度预留，成功后按可靠 completion_tokens 结算；total 模式按可靠总 usage 结算。缺少可靠用量时保留预留。

输入历史中的 assistant `tool_calls` 使用 provider 消息结构：`{:id "..." :type "function" :function {:name "..." :arguments "JSON字符串"}}`，tool 消息用 `tool_call_id` 关联。它与输出的规范化 `{id,name,arguments}` 不同；P2 不会自动把工具建议执行并写入消息历史，协议拼接由 P3 的 tlon.messages 和 tlon.conversation 完成。

## 工具分派与普通对话（P3）

```clojure
(ns work.dialogue (:require [tlon.conversation :as conversation]) (:export ask))
(defn ask [task]
  (conversation/run {:messages [{:role "user" :content (str task " Use tools for actions; call finish-turn alone when done.")}]
                     :tools ["time-now" "finish-turn"] :max_rounds 4}))
```

对话函数返回局部结果，调用方可继续核验、修订或发送邮件。它不创建隐式 session，也不重置根预算、取消信号或语言 fuel。`max_rounds` 是程序的轮数上限；行动循环必须成功执行一次独立的、空参数的 `finish-turn` 才返回，而不是终止整个事件入口。纯文本、无工具调用、截断或达到轮数上限都会明确失败，不自动发信。发信必须使用 `mail-send` / `mail-forward`，成功投信不结束循环；规划和显式边界交接可以返回文本，标准循环没有自动自评。

需要控制执行顺序时，可直接组合 model-call 与工具执行入口。

```clojure
(tool-execute {:tools ["time-now"]
               :tool_calls [{:id "clock-1" :name "time-now" :arguments {}}]})
```

工具名只能来自该次请求的范围和成员目录。批次先拒绝重复 ID、非法名称和范围外调用；叶子按输入顺序执行并返回结果。每项调用都有固定标识和独立回执。批次没有统一的父 intent，所以部分调用成功时也能查到单项结果。恢复时，已完成项返回历史回执，尚未执行项检查当前工具定义与权限；遇到未知结果会阻塞运行。

只有输入/领域拒绝可转换为模型可修正的工具失败。取消、截止、预算、恢复失配、未知效果和基础设施异常会传播给运行器。工具结果按原 ID 关联完整 assistant 响应，不能用部分成功的结果构造新的模型请求，导致有些调用缺少对应的 tool 结果。

例如子对话读取时钟后返回，外层继续核验、修订和发信；完整工具循环可读取 workspace 的 `tlon/stdlib/conversation.tlon`。内置原型均为 v2 模块程序；旧 agent session 已删除，历史归属于 program run。

## Agent 起草、审阅和派生（P4a）

作者资料直接映射到 workspace：`tlon/docs/` 是当前文档，`tlon/stdlib/` 是实际标准库源码。用现有 file-read、file-list、file-search 查询；相对路径按当前 working_dir 解析，默认绝对路径为 `/workspace/tlon/...`。资料只读，L0 无 Docker 时也可读取；L0/L1/L2 均可用五个普通文件操作读写自己的持久 workspace，无需 Docker；不能借资料映射越界访问宿主或其他成员的文件。联系簿为工作目录下的 `CONTACTS.md`，模型按需读取，使用 file-edit/file-write 更新，不会全文注入系统提示。Docker 可用时同路径也是只读挂载。wheel 带入同一份仓库文档，不维护第二份内容副本。

起草是普通 `tlon.authoring/draft` 函数：传入 messages、max_tokens、max_rounds，可按需显式选择 tools。默认工具是文件读取/列举/搜索与 program-check。提示词仅提供入口路径，模型自行读取资料；宿主不会预读手册并注入内容，也没有专用的一次性起草调用或隐藏的候选缓存。模型通过 program-check 的结构化参数提交 behavior/modules，得到诊断后继续修订；draft 返回通过检查的候选，不负责发布。单模块程序也合法，两个可复用模块是验收场景而非强制门槛。

program-check 是只读 Operation，复用发布时的完整包校验。返回 valid、digest、diagnostics；源码有误时返回校验报告，基础设施异常则继续向上抛出。它不执行候选，不证明程序会终止、业务正确或拥有执行权限。`prototype-write` 最后仍重新验证完整 v2 包并提交 staging，不能只交模块 diff；不保留 behavior-propose 别名或旧机器起草入口。

人工审批仍是必要步骤。先在 WebUI 或原型详情查看全部源码，检查原型各代之间增删改了哪些文件、依赖如何变化，再批准并创建成员。同伴通过 prototype-read 按需读取作者包，再以材料 digest 调用 prototype-review-submit 提交意见；谱系 diff 由 prototype-lineage 单独查询，评审不代替人类批准。审批 digest 绑定完整作者内容，改源码要创建新包；已有实例与旧运行使用各自复制/冻结的源码。宿主标准库随运行冻结，不夹进作者审批内容。

## 标准方法、连续上下文与交接（P4a）

`tlon.workflows` 导出 short-turn、plan-then-act、evidence-check、route、forward。前三项接收普通 conversation options；route 的 method 选择短回合、计划执行或显式证据核验，方法本身仍是可嵌套调用的函数。forward 接收目标地址和原 mail_id，经 mail-forward 转发原信。完整双模块包与提交参数见 [原型作者入口](writing-a-prototype.md)；这些方法的实际实现可读取 workspace 的 `tlon/stdlib/workflows.tlon`。

`tlon.context/assemble` 组合 prefix/history/task；`fit` 根据宿主 model-context 的完整请求估算核查窗口，超限会明确拒绝，`complete` 组合 fit 与 model-call。估算包括冻结系统提示与选定工具，返回 input_tokens、context_window、output_tokens、fits 及 token_budget_limit/token_budget_remaining/token_budget_measure，不调用 provider、不消费模型额度；估算不能保证 provider 的最终 token 计数。

`fit` 只核查资源并为交接留出空间，不在 run 内压缩或替换消息。任务成功完成后，`handoff` 将摘要请求和响应追加到原消息末尾。它返回完整原文，以及带有来源信息、供下一次 run 使用的摘要。摘要不是新的执行回执。标准策略预留窗口与 run 总预算各十分之一，模型能力仍是上界，total 计量还计入重读完整输入的成本；估算不能保证任意工具结果均可容纳，超限会明确失败并保留原文。

v2 运行的责任邮件、原错误与模型草稿都会保留。终止或不安全的 unknown 被隔离时，宿主向已核实的原人类发件人投递稳定、幂等的失败通知；通知使用独立的零模型额度维护根，不增加原程序的额度，不向其他 Agent 发送自动失败信。通知故障不覆盖原错误，可恢复的安全 unknown 仍按原调用键核对结果，取消仍传播。新交互历史已接入统一只读视图；stage 引擎与 v1 执行路径已删除。

## 回读交互来源（P4b）

模块入口的完成状态与模型/工具回执保存在 ProgramStore。记忆或 digest 中的 `run_id` 可直接传给现有 `run-read`，读取有界摘要与来源；旧 agent session 历史不再读取。读取不会恢复执行，也不会消费模型额度。thread recap 与来源回查读取同一视图。长期笔记是普通私有文件，成员使用文件工具自主维护，可引用 run_id；不自动提炼或注入，不要求读写，详见 [记忆设计](../design/memory.md)。

内置 `tlon.agent/respond` 的 `max_rounds` 是工具循环上界，同时受入口共享 fuel 和模型额度约束。达到上限会明确失败，保留未读原邮件与执行回执，按宿主失败通知规则处理；不把用尽轮数当作成功完成。

当前历史边界以 [ADR 0049](../decisions/0049-retire-agent-session.md) 为准：agent session 已退役，run-read/run_id/source_run_ids 为唯一程序历史协议；不提供旧历史兼容或迁移，client session 保留。

`run-previous {}` 返回当前 run_id、冻结模型输入 contract 和 previous（同入口、在本 run 开始前最近成功完成 run 的 run_id/contract/result；不存在为 nil）。标准 agent 由 Lisp 比较契约，并延续 messages 或显式 continuation；模型/系统/工具契约变更时建立新起点。动态检索、当前任务及资料更新追加到末尾，原始响应和真实工具回执不被改写。相同入口的失败或未知运行不会被继承为成功；读取回执仍由原 ProgramStore 提供，恢复以它为权威。


## 周期任务作为普通来信

通用 cron 只按 `cron.yaml` 把静态任务投递给指定成员。它不内置文摘角色、采编 prompt 或人类收件人名单；没有配置时不产生周期邮件。成员在普通 mail-delivered 入口中核对出版发件人，根据触发邮件的时间确定刊期，并使用普通状态、模型和邮件操作完成业务。

刊期冻结与投递恢复的实际实现可读取 workspace 的 `tlon/stdlib/newspaper.tlon`；社会文摘类程序需显式查询观测工具收集材料。创建报社和订阅均需明确操作，不在首次启动或升级时自动创建或订阅。


共享模块 `tlon.newspaper` 提供普通函数 `subscriptions`、`publication-period`、`freeze`、`deliver`、`publish`。采集器是接收刊期的 Lisp 函数，返回 `{:materials ... :source-ids [...] :footer "..."}`；没有第二套 Python 流程配置。`freeze` 先复用已有刊期，仅在有订阅者且有来源材料时编辑；来信报在冻结后、分发前消费投稿 ID，社会文摘报通过 `publish` 组合冻结与分发。资料来源、正文、订阅名单和逐地址 accepted 回执由普通持久状态保存。
