# Tlon 模块程序参考

行为配置指定每种事件由哪个函数处理。工作流程写在普通模块函数中。语言语法、模块可见性和求值规则见 [tlosure-reference](tlosure-reference.md)。宿主侧的模型、工具、记忆与领域操作见 [tools-reference](tools-reference.md)。

## 1. 行为入口

```clojure
{:version 2
 :handlers {:mail-delivered my.worker/respond :boot my.worker/boot}
 :fuel 1000
 :execution {:enabled true}}
```

`:version` 必须为 `2`；`:handlers` 是非空映射，把事件对应到带命名空间的函数名。`:fuel` 为 1..400000 的共享求值预算，默认 1000。`:execution` 可省略，声明时只接受 `:enabled true/false`；省略时默认启用 Docker。创建成员时写入 `docker.enabled`，运行中修改行为不能提权。旧 `:level` 声明会被拒绝。模型和整个程序的 token 预算由成员部署配置指定。未知字段、旧版本和旧规则格式一律拒绝。

模块源文件位于 `modules/`，受理程序时保存完整源码及其依赖的快照。导入、导出、初始化纯度、路径边界和处理函数均经静态校验；源码更新只影响新受理的程序。

## 2. 事件与返回值

入口接收已组装好的事件 map，含 `:mail`、`:self`、`:sender` 等相应数据。普通函数自行判断条件、读取上下文、调用模型、执行工具或投递邮件。子函数返回只结束自身；只有根入口返回的 `:next` 影响成员调度，返回格式见 [工作流程设计](../design/programmable-workflows.md)。

<!-- BEGIN GENERATED: dsl-on-events -->
合法值共 32 个（`:boot` + 全部 `EventType` 成员，转换逻辑 `member_spec._handler_event` / `MemberHandler.event_name`）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| `:on` 关键字 | 事件值 |
|---|---|
| `:boot` | — |
| `:mail-new` | `mail.new` |
| `:mail-delivered` | `mail.delivered` |
| `:mail-endorsed` | `mail.endorsed` |
| `:agent-join` | `agent.join` |
| `:agent-leave` | `agent.leave` |
| `:agent-response` | `agent.response` |
| `:agent-started` | `agent.started` |
| `:agent-stopped` | `agent.stopped` |
| `:agent-retired` | `agent.retired` |
| `:agent-error` | `agent.error` |
| `:agent-state-changed` | `agent.state_changed` |
| `:agent-waiting` | `agent.waiting` |
| `:agent-waking` | `agent.waking` |
| `:agent-woken` | `agent.woken` |
| `:agent-wake-failed` | `agent.wake_failed` |
| `:agent-sleeping` | `agent.sleeping` |
| `:agent-start-request` | `agent.start_request` |
| `:agent-stop-request` | `agent.stop_request` |
| `:agent-idle` | `agent.idle` |
| `:agent-spawned` | `agent.spawned` |
| `:agent-noisy` | `agent.noisy` |
| `:mail-orphan-scan` | `mail.orphan_scan` |
| `:agent-llm-request` | `agent.llm_request` |
| `:agent-llm-response` | `agent.llm_response` |
| `:tool-error` | `tool.error` |
| `:tool-execute-start` | `tool.execute_start` |
| `:tool-execute-end` | `tool.execute_end` |
| `:system-startup` | `system.startup` |
| `:system-shutdown` | `system.shutdown` |
| `:system-error` | `system.error` |
| `:config-updated` | `config.updated` |
<!-- END GENERATED: dsl-on-events -->

## 3. 宿主词汇

模型调用 `model-call` 只返回数据，`tool-execute` 执行明确工具请求。工具目录和写入权限由宿主绑定。`finish-turn` 是纯操作，返回局部完成信号；它不会停止成员。`sleep-until`、`exit-agent` 和 `run-loop` 不再存在。睡眠或退出由入口结果表达。

`member-context` 是固定结构的只读操作，返回知识、教训、技能索引、当前任务、最近交互摘要、邮件历史与可用工具名。程序决定如何组织这些值；宿主不解释 section 配置。文档和标准库源码可通过 workspace 的只读映射及现有读取工具查询。

<!-- BEGIN GENERATED: dsl-builtins-pure -->
`SCRIPT_BUILTINS`（34 个，按源码定义顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 名称 | pure |
|---|---|
| `map` | 是 |
| `filter` | 是 |
| `reduce` | 是 |
| `assert` | 是 |
| `integer?` | 是 |
| `json-encode` | 是 |
| `assoc` | 是 |
| `dissoc` | 是 |
| `conj` | 是 |
| `keys` | 是 |
| `vals` | 是 |
| `=` | 是 |
| `not` | 是 |
| `contains?` | 是 |
| `get` | 是 |
| `str` | 是 |
| `split` | 是 |
| `join` | 是 |
| `substring` | 是 |
| `count` | 是 |
| `+` | 是 |
| `-` | 是 |
| `*` | 是 |
| `/` | 是 |
| `quot` | 是 |
| `inc` | 是 |
| `dec` | 是 |
| `<` | 是 |
| `>` | 是 |
| `<=` | 是 |
| `>=` | 是 |
| `mail-field` | 是 |
| `from?` | 是 |
| `content-matches?` | 是 |
<!-- END GENERATED: dsl-builtins-pure -->

<!-- BEGIN GENERATED: bridge-query-ports -->
注册表读取使用普通只读 Operation：`member-sleeping`、`member-running`、`member-lazy` 接受 `{:agent_id "…"}`，`member-roster` 接受 `{}`。调用结果经统一 invocation 回执采样与重放；不再注入独立宿主谓词或写入 effects 表。（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）
<!-- END GENERATED: bridge-query-ports -->

## 4. 资源与恢复

模型、工具、压缩及嵌套函数共享根预算和截止时间；持久执行身份与回执来自 ProgramStore。外部操作结果未知时，程序会被阻塞，不能通过更改根调用标识绕过。RunJournal 提供 ProgramStore 运行记录的只读视图，不参与恢复，也不追加新执行记录。

<!-- BEGIN GENERATED: dsl-fuel-defaults -->
语言级求值预算常量（`tlosure/eval.py`，3 个；上文的默认值/上限数字以此表为准）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 常量 | 值 | 用途 |
|---|---|---|
| `DEFAULT_FUEL` | 1000 | 普通程序求值的默认预算 |
| `MAX_FUEL` | 400000 | 程序 `:fuel` 自声明的硬顶（超过即加载拒绝） |
| `DEFAULT_MAX_DEPTH` | 100 | form 嵌套深度上限 |
<!-- END GENERATED: dsl-fuel-defaults -->

## 5. 原型模板

`:parameters` 是写入原型时使用的模板声明。创建成员时会先替换行为配置和全部模块源码中的占位符，移除声明，再校验完整的 v2 程序包。运行时不解释模板参数。内置原型使用普通模块组合，纯路由和转发不调用模型。
