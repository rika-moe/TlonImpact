# 原型与 spawn 体系设计

> 当前实现采用 [普通模块工作程序](runtime.md)：只接收完整 v2 behavior/modules 包；stage 引擎与 v1 运行路径已删除。

> 本文定义原型目录、实例化、提案审批、spawn 预算和谱系。成员模型、工具边界与默认生命周期政策见 [unified-member-model.md](unified-member-model.md)。当前 stop 为永久退休，idle drain 为可唤醒休眠；二者均不隐式删除历史。历史来源：[原 ADR 0006](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0006-unified-member-model.md)、[原 ADR 0030](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0030-sqlite-post-office.md)。

Tlon 的新成员不从代码里长出来，而从**原型**里派生：原型是一份纯数据的行为模板，spawn 是把它拷贝成一个真实 agent 的动作。这套体系是「新成员由社会内部产生」的当前形态。本文解释它为什么长现在这样，以当前实现为准（原型库在 [src/tlon_prototypes/](../../src/tlon_prototypes) 包，内置原型在 [src/tlon_prototypes/builtin/](../../src/tlon_prototypes/builtin)，spawn 工具在 [src/tlon_members/lifecycle_service/](../../src/tlon_members/lifecycle_service)）。

## 原型是什么

原型是一个**源码包目录**，包含受限 DSL 模块与元数据。判定标准只有一条：目录里有 `behavior.tlon`（[agents/prototypes/info.py](../../src/tlon_prototypes/info.py) 的 `_is_prototype_dir`）。目录内容：

- `prototype.tlon`——元数据 map：`:name`、`:display-name`、`:description`、`:trusted`、`:author`，以及谱系字段 `:parent`（父原型名，根缺省）、`:generation`（int，根=1，子=父+1，服务端推导）、`:proposal-note`（本代变更说明，自由文本，可缺省）。缺省时以目录名兜底（`_read_metadata`）；无谱系字段的旧文件读取时按根处理（parent=None、generation=1），不做落盘迁移。
- `behavior.tlon`——v2 入口声明 `{:version 2 :handlers {...} :fuel ...}`。
- `modules/`——完整 `.tlon` 模块源码，工作流程由普通函数实现。behavior 与 modules 的精确内容共同形成 `program-digest`；已发布程序包不可原地修改，变更需创建带 parent 的新原型。
- `LESSONS.md`——**可选**：随包传递的教训文本——由成员主动整理并提交的经验（见 [memory.md](./memory.md)），经 `prototype-write` / `write_trusted_prototype` / `update_prototype` 的 `lessons` 参数（或 admin REST 的 `lessons` 字段）写入；详情端点（`get_prototype_detail`）把文本带回，评审提案时可见。
- `REVIEW.md`——**可选**：staging 提案的同行评审记录，`prototype-review-submit` 显式提交意见（宿主时间、评审者、run、材料 digest、verdict、理由）；读取元数据或列出原型时都不用打开它，approve 的完整包发布把它带进 trusted 库；详情端点以 `reviews` 字段带回文本。

统一成员模型：原型**不带人格文件**——原型是行为的基因型，创建成员时可以初始化人格文件，之后 IDENTITY.md / SOUL.md 可由成员自主修改，RULES.md 由人类维护，见 [identity.md](identity.md)；这些文件不是基因型的一部分。这也让进化的单位保持纯粹：进化单位是受限 DSL 入口与完整模块包，自由文本人格不进基因库。

两个「不声明」值得注意：

- **不声明运行时类型**。原型是行为程序模板，元数据不含 `:runtime`；条件、循环、模型会话都通过普通函数组合，不能按某个动作的有无给成员分类。
- **不提供任意行为 overrides**。入口、函数和上下文组合来自完整模块包，模板只能填写事先声明的常量位置。`:execution {:enabled ...}` 声明创建成员时写入 `docker.enabled`；运行时权限还受装置配置、挂载和工具注册约束，不能把 spec 称为所有权限的唯一来源。

原型列表对缺失元数据提供展示缺省值，但实例化必须读取有效的 `prototype.tlon`，确认 `trusted=true` 且 `program-digest` 与 behavior/modules 的精确内容一致。staging 写入显式标为不可信；人类批准后才允许从该包派生成员。

[src/tlon_prototypes/builtin/](../../src/tlon_prototypes/builtin) 随包携带 3 个行为原型。目录及元数据 `name` 使用一次生成并固定的 `p-<uuid4 hex>`，播种不会重新编号。显示名与描述说明实际行为，不赋予职业：

| 行为显示名 | Docker | 实际差异 |
|---|---|---|
| 标准智能体 | 启用 | 普通工具循环，最多 200 轮 |
| 定址转发 | 禁用 | 按程序直接转发，`to` 参数指定转发目标 |
| 条件路由 | 禁用 | 按条件直接转发；投递给自己，且指定发件人和正文正则同时匹配才转发 |

标准智能体沿用原技术 ID，显示名由“标准工具迭代”更新；DSL fuel 硬顶与该原型 fuel 预算提高到 400000，其他程序默认 fuel 仍为 1000。标准库循环实测 199 轮每轮 5 个工具、再在第 200 轮结束消耗约 19 万 fuel，保留约一倍余量；回归测试覆盖第 200 轮完成及轮数耗尽失败。既有实例与用户原型不会由播种自动覆盖。

轮数是程序上界，实际还受共享 fuel 与模型额度约束。达到工具轮数上限会明确失败并保留原邮件与执行记录，不伪报成功或自动标读。入口的总模型额度来自成员 `program_token_budget`（默认 100000 输出 token），覆盖规划、模型工具轮次和边界交接摘要；每次请求按冻结模型输出能力、剩余上下文和 run 剩余预算取小值（含推理消耗），成功后按可靠 usage 结算并释放预留差额；程序可为特定调用指定更小上限。标准循环不自动自评或重写发信正文，模型原始工具调用与真实回执按顺序追加。效果是否发生以已提交回执为准，不能把模型草稿当作执行证据。

条件路由的创建参数为 `sender`（精确发件地址）、`pattern`（正文正则）与 `to`（转发地址列表），仅在事件的 recipient 为自己时处理，不匹配则不执行转发；其他收件人的投递事件不会触发转发。路由本身不调用 LLM。它仍受普通邮件通信机制约束，不提供路由网络的全局去环保证。

当前 prototype 是成员相对稳定的行动习惯：实例化后按自己的 spec 运行。程序已可按任务组合上下文与函数；自动更新长期习惯属于远期方向，见 [原 ADR 0037](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0037-adaptive-working-methods.md) 与 [Issue #173](https://github.com/rika-moe/TlonImpact/issues/173)，尚未实施。

原型只回答「怎样行动」。系统不从原型名或显示名推导成员职业、组织、能力认证或人格。创建原型必须提供非空行为显示名；技术 ID 由写入函数生成，调用方不得指定。成员显示名和人格种子仍可自主表达社会身份。

`:execution {:enabled ...}` 是 Docker 开关声明（见 [execution-device.md](./execution-device.md)），创建成员时写入 `agent.yaml` 的 `docker.enabled`；省略时默认启用。内置程序通过 `tlon.agent/respond` 组合上下文、模型请求、工具调用和跨 run 交接，方法与轮次参数在模块源码中可见；没有 Python stage 名称表。

原型不带人格。创建成员时会写入 IDENTITY.md / SOUL.md / RULES.md 的初始内容；前两者可由成员自主修改，RULES 由人类维护。人格、模型部署与执行权限各自保留权威边界。

系统生成的技术 ID 让原型可以改显示名，也允许独立发布内容相似的行为。原型展示描述实际工作方式，职业和社会角色由成员人格与相互关系决定。只有审批通过的完整源码包可以作为派生来源，审批摘要绑定实际可运行内容。

历史来源：[技术 ID 与行为原型](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0035-generated-ids-and-behavior-prototypes.md)。

## 生命周期：播种 → 列出 → 实例化

### 播种：幂等，永不覆盖

`seed_prototypes`（[agents/prototypes/catalog.py](../../src/tlon_prototypes/catalog.py)）由 runtime 的 `agents/bootstrap.py` 在装配早期运行（须在任何 agent 启动前——spawn 路径假设库已就位），把包内原型经 `importlib.resources` 拷贝到 `~/.tlon/prototypes/`。关键语义是**已存在的文件一律跳过**：用户在播种目录里的修改和新加的原型在重启后原样保留。播种是一次性「初始化资产」，不是同步——安装包更新后，用户的改动仍然保留。这也解释了为什么 `list_prototypes` 读的是 `~/.tlon/prototypes/` 而不是包内目录：agent 看到的库就是用户手里的库，单一事实源。

### 为什么原型是目录而不是单文件

原型需要打包异质内容：EDN 元数据、EDN 入口声明、DSL 模块源码、可选的 Markdown 教训文本（`LESSONS.md`）。单文件方案要么发明新的打包格式，要么把元数据塞进行为文本。目录是零发明的答案：每种内容保持自己的格式与工具链，`behavior.tlon` 的存在与否天然成为判定谓词，「加一个原型」就是「拷一个目录」——approve 的完整包发布也因此保留一切随包文件。

### 列出与实例化

`prototype-list` 工具（[evolution/list_prototypes.py](../../src/tlon_server/runtime/operations/prototypes/list_prototypes.py) 的 `PrototypeCatalog`）把库的元数据暴露给 agent（名称、显示名、描述、trusted 标志）。`instantiate` 做真正的派生，语义是**拷贝，不是引用**：

1. 读原型的 `behavior.tlon`；声明了 `:parameters` 则先用调用方给的 `params` 渲染（见下节），未声明则必须为空 params——参数门是双向的：该给的没给拒绝，不该给的给了也拒绝（`render_template` 对未知参数直接报错）。模板契约是精确的，没有「多给了就忽略」的宽松。
2. 完整行为与渲染后的模块源码写入新 agent 的 `~/.tlon/{agent_id}/config/`——行为在创建时刻**冻结**，此后改原型不影响已派生的 agent。原型携带 `LESSONS.md` 时同样逐字拷贝到同一目录（与 behavior.tlon 为邻），普通程序可通过 `member-context` 读取这些教训后自行构造对话；原型没有该文件则成员侧也不产生。
3. `agent.yaml` 走 `yaml_save` 标准路径写出，`prototype` 字段记录来源。`llm.model_name` 来自 `instantiate` 的必填 `model` 参数（[原 ADR 0016](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0016-member-level-llm-config.md)——模型选择是部署策略，不是基因型；spec 语法已删除顶层 `:llm` 键，残留即加载报错）；没有进程级兜底，成员未声明模型时，装配直接报错。
4. 无需重启生效：调用方（ops 管理 API 或注册表 spawn）热收养（`POST /admin/config/agents/{id}/reload` → `AgentRegistry.adopt_agent`）。

拷贝而非引用的理由是成员规则需要明确的权威副本：如果实例引用原型，改原型就会静默改变活着的 agent 的行为——成员行为会取决于后来变化的原型，无法审计或复现当时的行为。冻结拷贝让每个成员保存自己的可执行规则副本；人格、模型配置和装置权限仍由各自文件与执行机制决定。

列出路径还有一条刻意的容错原则：**元数据读取不许失败**。`_read_metadata` 对坏 `prototype.tlon` 回退目录名兜底；`_read_parameters` 对解析不了的 `behavior.tlon` 回退空参数。理由是 listing 是发现入口——一个坏原型不该让整个库列表消失。代价是坏原型在列表里看起来正常（回退值恰好合理时），失败被推迟到实例化或启动。

## 模板：写侧专属的参数化

`behavior.tlon` 可以在顶层声明 `:parameters` map（如 relay 的 `{:to {:type :string-list :required true}}`），并在模块源码中用 `${to}` 引用。这层机制在 [agents/behavior_template.py](../../src/tlon_prototypes/behavior_template.py)，核心性质是**写侧专属**：

- 实例化在落盘前渲染占位符并删除 `:parameters` 声明。运行时只接收具体 v2 包，遇到残留模板声明直接拒绝。
- `analyze` 解析声明并做结构校验：把 `${var}` 替换为类型对应的 stand-in（`""` 或 `[""]`）后试解析 EDN，得到 `standin_text`。这保证模板在**不执行任何东西**的前提下可被结构验证——校验器看到的是一份具体得足以过 schema 的文本。
- `render_template` 做真正的替换：必填缺失、未知参数、类型错误全部拒绝；值经 EDN `dumps` 序列化后替换进文本，产出合法 EDN。
- 声明与引用必须闭合：每个 `${var}` 都要在 `:parameters` 里声明，每个声明都要被引用。
- 声明本身有 schema：`:parameters` 是非空 map，每个参数只允许 `:type`（`:string` 或 `:string-list`，默认 `:string`）与 `:required`（默认 true）两个键，键名重复、未知键、未知类型全部在 `analyze` 阶段拒绝。参数类型刻意只有两种——够表达「一个地址」「一组地址」这类配置，不构成通用计算。

「写侧专属」是安全设计：模板语法只存在于 authoring 时刻，不进入 DSL 的运行时语义。DSL 保持受限、可停机，参数化没有给它增加任何表达能力——只是让同一份行为可以带着不同常量被拷贝多次。

以 relay 为完整例：它的 `behavior.tlon` 声明 `:parameters {:to {:type :string-list :required true}}`，模块函数内是 `(mail-forward {:mail_id (mail-field (get event :mail) :id) :to ${to}})`。spawn 时传 `params={"to": ["a@tlon.internal", "b@tlon.internal"]}`，渲染后落盘的实例文件里是 `(mail-forward {:mail_id (mail-field (get event :mail) :id) :to ["a@tlon.internal" "b@tlon.internal"]})`——占位符消失，值已是序列化好的 EDN 字面量。同一个转发原型由此可以派生出转发目标各异的任意多个 relay 实例，而原型本身保持一份。

## spawn：从原型派生新成员

agent 侧入口是 `LifecycleService`（[lifecycle/service.py](../../src/tlon_members/lifecycle_service/service.py)，工具名 `member-spawn`）：指定原型名、显示名、可选模板参数，从原型派生一个新 agent 并立即启动。配额归属取自宿主 `CallContext.run_id`，普通程序与工具分派共享冻结执行根；日志 contextvars 不决定配额桶，模型不能自行指定执行根。

真正的管线在 `AgentRegistry.spawn_member`（[agents/agent_registry.py](../../src/tlon_members/agent_registry.py)），顺序是刻意安排的：**信任门先于一切预算检查**——`untrusted_prototype` 的拒绝在计数之前，staging 里的原型连预算都消耗不到。随后：

1. **预算检查**（见下节）。
2. **生成 id**——`m-<uuid4 hex>`，由注册表生成、调用方无法指定，字符集收敛在 AgentConfig 允许的范围内（原型名先做字符清洗）。`c-` 前缀一眼可辨，uuid 后缀防碰撞，没有任何语义可供依赖。
3. **`instantiate`**——拷贝落盘（行为冻结）。
4. **血缘审计**——`spawned_by` 记录 spawner、`spawn_depth` 继承递增（成员侧血缘；原型侧谱系见「谱系」一节）。不设任何角色标记：lazy/常驻由入口声明中的 `:boot` handler派生。
5. **注册并启动**，发布 `AGENT_SPAWNED`。

孤儿策略是**reparent 而非 kill**：新成员独立于 spawner 注册，spawner 睡眠或停止不影响它，回收只由它自己的空闲策略决定（sleep，不删）。理由：成员可能在为多个委托方工作（邮件寻址是开放的，任何人都能 @ 它），spawner 只是它的出生证明，不是它的所有者；所有权归注册表，生命周期归空闲事实——这与全系统「idle 是事实、drain 是策略」的分工一致。

### spawn 预算：落盘账本

三道防失控闸门（注册表构造参数，硬编码默认值）：全局同时运行上限 `max_activations = 8`、spawn 链深度 `max_spawn_depth = 3`、每 (spawner, run) 配额 `run_spawn_quota = 2`。三者只有 (spawner, run) 配额是账本，落盘 `~/.tlon/shared/spawn-quota.json`（原子替换写入，损坏时告警并从头开始，绝不阻碍启动），重启后仍保留——执行根及回执通过 ProgramStore 重启后仍保留，纯内存账本会让 spawner 重启后重新拿到完整配额，防失控闸失效。三个维度分别防三种失控：总量防资源耗尽，深度防无限递归 spawn，运行配额防单个任务循环里刷成员。`max_activations` 从当前运行表计数，重启后重新形成；`max_spawn_depth` 从成员持久化的 `spawn_depth` 递增派生，两者不另建账本。

所有成员使用相同的固定配额，不按出生来源、背书或血脉用量调整，也不检查偿付资格。账本损坏时从头开始是当前可用性取舍，不等于配额在磁盘损坏后仍有严格保障。

拒绝经 `SpawnRejectedError` 带回机器可读的 `reason`（`invalid_run` / `max_activations` / `max_spawn_depth` / `run_quota` / `untrusted_prototype` / `config_reload_failed`），生命周期工具保留该 reason 与拒绝原文；程序与模型据此区分资源限制、执行根错误和原型尚未批准。

### 出生行为与能力边界

新成员的 spec 只能来自 trusted 原型，LLM 临场创作进入 staging；spawn 不接受任意行为 overrides，模板参数只能填原型声明的槽位。这保证出生行为经过可信库选择，不能绕过提案审批。

该保证不等于「子成员权限必定是父成员权限的子集」：当前 spawn 路径不比较父子的执行层级。新成员的执行层来自可信原型的声明并受运行时装置检查约束，详细边界见 [execution-device.md](execution-device.md)。

### 休眠、退休与保留

空闲回收只卸载等待中的实例，不改变逻辑状态。定时睡眠由成员自身 sleep-until 请求，来信不能提前唤醒；exit-agent 或管理端等待现有工作结束后终止成员，成员进入死亡状态，拒收新信但保留历史。详见 [agent-scheduling-states.md](agent-scheduling-states.md)。

这两种自动生命周期都不隐式删除成员 home；人类显式 admin 删除是独立治理动作。spawn 成员独立注册，spawner 休眠或退休不会连带停止它，`spawned_by` 只记录成员由谁派生。

`member-list` 是统一成员寻址黄页，包含可投递的已登记通信成员及 Adam，只输出公开 id / name / address，并过滤退休成员；运行状态和血缘在管理详情及专门查询中展示。spawn 成功回执带回 `agent_id`、`spawn_depth` 等信息，供后续寻址与管理使用。

## 信任分级：staging 闸

「agent 创造 agent」的安全闸是两区制：

- **trusted 区**（`~/.tlon/prototypes/`）——包内播种的与人类手写的原型，`:trusted true`，可直接 spawn。手写即可信：能写文件进这个目录的人本来就有系统的完全控制权。
- **staging 区**（`~/.tlon/prototypes-staging/`）——LLM 经 `prototype-write`（[evolution/write_prototype.py](../../src/tlon_server/runtime/operations/prototypes/write_prototype.py) 的 `PrototypeWriter`）创作的原型落在这里，元数据强制 `:trusted false`、`:author` 记录作者 agent id（审计）。`member-spawn` 拒绝 spawn 不可信原型。

`write_staging_prototype`（[agents/prototypes/staging.py](../../src/tlon_prototypes/staging.py)）必须**先校验，再写入磁盘**：格式与模板校验 → EDN 解析 → `validate_program_sources` 完整入口及模块校验（用无 host 谓词的默认注册表——host 谓词是 Adam 的词汇表，不许过闸），任何一步失败则什么都不写，错误原文返回给 LLM 让它改了重试。名称做字符集检查（字母数字加 `-`/`_`），且在两个区里都须唯一；`reject_prototype` 删除时还有路径穿越防护（resolve 后必须严格落在 staging 根下）。`prototype-write` 可带可选的 `parent`/`proposal_note` 参数记录谱系（见下节）：给了 `parent` 时校验父原型存在（trusted 或 staging 皆可——staging 提案可以继续派生提案），`:generation` 由服务端推导为父代 + 1，客户端无权指定。`lessons` 参数（可选）把随包提交的经验写入 `LESSONS.md`——后续从该原型创建成员时，这些经验也随包提供。

晋级只由人类完成：`approve_prototype` 把目录从 staging 移入 trusted 库并把元数据改写为 `:trusted true`（`:author` 保留——批准后仍能追查原作者）；`reject_prototype` 整个删除 staging 目录。这是 Gatekeeper 模型——LLM 可以创作行为，但只有人类能把创作变成可执行的成员。审批界面在 ops 的 Agents 视图（`s`）与 WebUI 的 PROTOTYPES 视图；校验失败时给 LLM 的 ToolResult 里带 `hint`（schema 速查），让它能自助修正重试——校验仍然严格，模型可以根据提示修正后重试。

人类手写有直达入口（WebUI 的 PROTOTYPES 视图，`POST /admin/prototypes`（behavior + 必填 display_name）→ `write_trusted_prototype`）：直接写进正式库、`:trusted true`、无 `:author`——handwritten implies trusted，与元数据读取的默认方向一致；写前跑的是与 staging 完全相同的校验链（`_validate_behavior`），失败不落盘。编辑（`update_prototype`，`PATCH /admin/prototypes/{name}` 及 staging 变体）可改 `display-name`/`description`、`lessons`（重写 `LESSONS.md`，不传则保留）和/或重写 `behavior.tlon`：behavior 变更先跑校验链、失败则磁盘原样，元数据改写保留既有 `:trusted`/`:author`（于是 staging 原型可以在审批前被人类修正，晋级语义不变）。删除分两侧：正式库走 `delete_prototype`（`DELETE /admin/prototypes/{name}`，与 `reject_prototype` 同款路径穿越防护），staging 的删除即 reject。

`prototype-write` 的机器创作入口只接受完整 v2 behavior/modules，不写人格文件；普通 `tlon.authoring/draft` 根据传入任务/经验，用现有文件工具读取文档与标准源码，以 program-check 校验并修订候选；不再有专用一次性起草操作。发布复用完整包验证与 digest。人工和机器提案采用同一完整包验证；v1 原型与旧 rules 起草、执行路径均已删除。

提案不检查作者的偿付资格或与既有原型的相似度；相似程序允许独立提交，其价值由人类审批判断。见 [成员资格与资源边界](unified-member-model.md#领域约束)。

提案还支持**显式同行评审**。旧 `prototype-review` 及其 Python 专项模型调用退役，不保留别名。普通 Lisp 程序或成员的行动循环决定是否读取材料、怎样分析以及是否提交；可以完全不调用模型，也可以复用当前行动循环，不强制增加一次模型请求。

- `prototype-read` 默认返回提案元数据、文件清单和材料 digest；指定相对文件路径后，分页读取 `prototype.tlon`、`behavior.tlon`、`modules/*.tlon` 或 `LESSONS.md`。路径限制在原型包内，拒绝符号链接与路径穿越。后续读取可带 digest，材料变化时拒绝，避免混读多个版本。谱系与 diff 仍由独立的 `prototype-lineage` 按需读取，不自动注入模型上下文。
- 材料 digest 覆盖上述实际源码、教训和元数据的精确内容及路径，不包含 `REVIEW.md`。它与只覆盖 behavior/modules 的 `program-digest` 各负其责；其他人的评审不使已读材料失效。
- `prototype-review-submit` 接受 `name`、`digest`、`verdict`（通过／不通过／弃权）和非空 `reason`，仅对仍在 staging 且材料版本相符的提案新增记录。评审者、run、调用标识和时间由宿主绑定，模型不能指定。记录表达成员意见，不声称由独立或异质模型验证；不根据配置模型伪造意见来源。
- `REVIEW.md` 原子写入意见及可恢复的结构化回执。相同宿主调用只生成一条记录；发生“记录已写、操作回执未提交”时，恢复钩子按调用标识读取已存回执，批准搬迁后也可恢复，绝不重新请求模型。材料读取、评审提交及人工更新（staging 和 trusted 的元数据／教训）、批准／拒绝使用同一把跨进程锁；更新的完整读取、校验与写入都在锁内，避免读出混合版本或写入已搬离的目录。

评审仍是咨询性的，不自动批准。人类详情接口展示记录，批准时随包保留。可选的评审 skill 提供阅读与分析步骤；Docker 开关是否必要、显示名、实际行为、模块依赖与教训均应按任务审阅。详情 payload 的 `execution_enabled`、`red_flags` 和 WebUI 警示保留；省略 `:execution` 按默认启用处理。

信任门与预算检查的顺序也是设计：`spawn_member` 里 `untrusted_prototype` 的拒绝排在一切预算检查**之前**。不可信原型连预算都消耗不到——否则 LLM 可以用不存在的权限反复试探配额边界，把拒绝回执当成预算状态的探针。

## 谱系：原型谱系作为一等数据

成员侧血缘落在 `agent.yaml` 的 `prototype`/`spawned_by`/`spawn_depth`，原型侧谱系落在元数据中。二者分别记录成员出生与行为演化：

- **落盘的只有三个元数据字段**：`:parent`（父原型名）、`:generation`（代数，根=1、子=父+1，永远服务端推导）、`:proposal-note`（本代变更说明）。写入点只有 `write_staging_prototype` / `write_trusted_prototype` / `update_prototype` 三处；`approve_prototype` 的晋级是目录搬迁 + 元数据改写，谱系字段原样保留（审计链不断）。
- **谱系查询是派生的，不另落盘**：`get_prototype_lineage` 沿 `:parent` 链向上走到根，返回每一代的 `{name, generation, author, proposal_note, trusted}` 加相邻两代 behavior 和全部 modules 逐文件的 unified diff（difflib 文本 diff，不做结构化 diff——模板 `${var}` 占位符会让 EDN loads 失败，而 behavior.tlon 本身已是规范化文本）。父原型被删除/改名时链断在哪就停在哪，最老可达的一代标注 `broken`；环与失控链由 visited 集合 + 链长上限（32）截断，同样标注 `broken`。
- **两个查询面**：agent 侧有 `prototype-lineage` 工具（[evolution/get_lineage.py](../../src/tlon_server/runtime/operations/prototypes/get_lineage.py)），`prototype-list`/`prototype-staging-list` 的输出也带上了 `parent`/`generation`；人类侧 `GET /admin/prototypes/{name}`（含 staging 变体）的详情 payload 内嵌同一份 lineage 结果，`POST`/`PATCH` 接受 `parent`/`proposal_note`（`generation` 不接受客户端指定）。

已知限制：同名原型原地 `update_prototype` 改写 behavior 不产生新代——代际只在「创建新原型」时推进，原地编辑会造成同一 `generation` 下行为混杂。这是刻意的简化：代际语义绑定在派生动作上，不绑定在编辑动作上。

## 依赖倒置

生命周期与演化操作通过领域服务访问注册表和原型库。端口声明在领域侧，装配层注入实际实现；领域服务不导入 agents 实现：

- [lifecycle/ports.py](../../src/tlon_members/lifecycle_service/ports.py) 定义生命周期、成员目录及状态查询端口与共享拒绝异常。
- [evolution/ports.py](../../src/tlon_prototypes/ports.py) 定义 `PrototypeError` 与只读 `PrototypeSummary`；原型库的 `PrototypeInfo` 结构化满足该协议。旧 tools 目录下的重复端口已删除。

装配层（`assemble_member_services`，[agents/assembly.py](../../src/tlon_server/runtime/assembly.py)）将成员身份、注册表和 callable 绑定到 LifecycleService 与演化领域服务，Operation handler 负责共享契约投影。依赖方向由 `uv run lint-imports` 检查。异常类型放在领域端口中，使调用方与实现方共享同一个错误身份，无需反向导入实现模块。

普通起草及评审程序中的显式模型请求使用当前 ExecutionScope；原型读取和意见提交本身不调用模型。额度不足与已知截止错误保持原错误类型；provider 明确拒绝（包括上下文长度拒绝）投影为 RejectedError；已派发但未取得可靠回执仍为 unknown。同一调用恢复不重发未知模型请求，未通过模型步骤不会写入提案或评审。

## 未实施方向

与愿景的差距主要有两处：

- **实例化是纯拷贝，无变异算子**——「新成员从社会内部生长」目前只有复制一种算子：完整源码拷贝（可填入声明过的模板参数）。实例化不会自行变异、重组或交叉，派生成员的行为来自已有原型和模板参数。成员已经可以用普通 `tlon.authoring/draft` 起草变更后的完整 v2 模块包 并进入 staging；尚未实现的是实例化时的自动变异、重组和交叉。
- **staging 审批是人工瓶颈**——Gatekeeper 模型里人类是每个 LLM 创作的原型的必经之路，这与愿景里「人类从审批者退为规则的守护者」相悖。审批社会化的第一步已落地：成员可显式读取 staging 材料并通过 `prototype-review-submit` 提交意见，评审记录（含成员、run 和材料 digest）落盘 `REVIEW.md` 并随详情端点呈现给审批者——人类不再是唯一读提案的人。但**自动晋级仍不做**：评审是咨询性的，approve 依旧是人类决定；下一步才是「评议通过的原型按规则自动晋级」，人类退到「定评议规则」的位置。

## 技术标识与存量

新原型技术标识统一由系统分配为 `p-<uuid4 hex>`，新成员由管理创建或 spawn 分配为 `m-<uuid4 hex>`，均不含职业、原型显示名或父本片段。创建接口拒绝旧 name／agent_id 参数；返回的 name（原型 ID）／agent_id（成员 ID）用于后续引用。parent 指向原型 ID。底层 instantiate 仅落实系统已分配的 ID，arena 使用系统 run-id，Adam、人类地址和既有成员不重编号。已有用户目录不被重命名或删除，不提供旧内置名别名、映射或迁移脚本。

## 完整模块审阅

普通起草程序接收任务与调用方提供的材料，通过现有文件工具查阅 workspace 里的文档和标准库源码，模型提交候选给 program-check 后根据诊断修订。校验通过后只返回候选内容。prototype-write 会再次校验，然后才写入 staging。没有专用 behavior-propose 调用或隐式材料注入。依赖来自显式 require，缺源码、非法路径或入口在发布前拒绝。同伴评审按需读取源码和教训，如需比较谱系中的原型差异，可单独查询；人工批准不变。

批准绑定作者源码 digest，实例化复制完整包；篡改批准内容拒绝新实例，已有实例和冻结运行保持原源码。标准工作库由宿主显式链接，实际使用的依赖在运行时冻结；现有实例的冻结源码保持原样。

行动循环必须通过 `mail-send` / `mail-forward` 交付，通过独立且成功的 `finish-turn` 结束；纯文本不自动发信或结束。截断、空输出及无工具调用明确失败，不自动标读。内部规划和边界交接允许文本输出，但拒绝截断结果；标准循环不自动自评。见 [显式行动循环](runtime.md#模型与工具)。

## Agent 作者入口

原型编写、静态检查及审批步骤见 [Agent 作者指南](../guides/writing-a-prototype.md)。

## 预置原型精简（2026-10-31）

预置目录仅保留标准智能体、条件路由、定址转发。删除「计划后执行」「短回合交流」「标准文件迭代」「标准无执行迭代」四个原型的随包源码；不提供兼容别名或迁移。普通标准库函数及成员执行层级能力不因此删除，初始社会继续使用标准智能体。此次修改不清理用户数据目录中的既有原型或实例。

审批覆盖完整包及其依赖摘要。已发布的 v2 源码包通过关联 parent 的新提案修订，元数据编辑不重新批准源码。运行时从冻结程序包和宿主标准库解析导入，既有运行继续使用已冻结的源码。
