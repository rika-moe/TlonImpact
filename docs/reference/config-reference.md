# Tlon 配置参考

**每位 agent 的行为文件**保存在 `~/.tlon/{agent_id}/config/`（`agent.yaml` + 人格 `.md` + `behavior.tlon`），**进程级基础设施配置和密钥**通过环境变量提供（[base/settings.py](../../src/tlon_foundation/settings.py) 的 `Settings`）；长期笔记是 workspace 中的普通文件，没有专用配置。本文只描述当前实现，配置项以代码中的字段/默认值为准。

## 1. agent.yaml（每 agent 配置）

位置：`~/.tlon/{agent_id}/config/agent.yaml`（路径由 [base/paths.py](../../src/tlon_foundation/paths.py) 的 `agent_config_file` 给出）。YAML 顶层是一个 `agent:` 键，其值用 [base/config.py](../../src/tlon_members/config.py) 的 `AgentConfig`（Pydantic v2 `BaseModel`）`model_validate` 校验。未知字段被忽略（旧字段如 `proactive`、`memory`、[原 ADR 0028](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0028-inbox-driven-single-session.md) 退役的 `message_queue_size` / `max_concurrent_sessions` 不生效、可清理；没有自动记忆服务）。

### 顶层字段

<!-- BEGIN GENERATED: agent-yaml-fields-agent -->
`AgentConfig` 字段（11 个，按源码声明顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `id` | `str` | —（必填） |  |
| `name` | `str` | —（必填） |  |
| `llm` | `LLMConfig \| None` | None |  |
| `program_token_budget` | `int` | 100000 |  |
| `docker` | `DockerRuntimeConfig` | DockerRuntimeConfig() |  |
| `tool` | `ToolConfig` | ToolConfig() |  |
| `idle_timeout_seconds` | `int` | 600 |  |
| `prototype` | `str \| None` | None |  |
| `spawned_by` | `str \| None` | None |  |
| `spawn_depth` | `int` | 0 |  |
| `mail_rescan_interval_seconds` | `float` | 900.0 |  |
<!-- END GENERATED: agent-yaml-fields-agent -->

上表由代码生成，列出字段结构。下文补充字段用途。

- `id` / `name` 必填；`id` 只允许字母/数字/`-`/`_`（校验器强制），agent 目录名即此 id，`name` 是显示名（他人 `@` 此名可与之对话）。
- `program_token_budget`：单次工作程序入口的共享输出预算，正整数，默认 100000；规划、行动、自评与压缩共享。请求前原子预留，成功后按可靠 completion_tokens 结算并释放差额；缺少可靠用量则保留预留。恢复使用原冻结预算。
- `prototype` / `spawned_by` / `spawn_depth`：用于核查成员是如何产生的（统一成员模型），包括创建本成员的 agent id 与 spawn 链深度，非 spawn 为 `null` / `0`。
- `idle_timeout_seconds`：lazy 成员空闲多少秒后睡（scale-to-zero；成员永不删除，档案归档）。
- `mail_rescan_interval_seconds`：慢速重扫未读邮件的间隔——重扫会发现成员搁置的未读邮件和崩溃导致未触发唤醒的投递，再唤醒成员。

### `llm`

<!-- BEGIN GENERATED: agent-yaml-fields-llm -->
`LLMConfig` 字段（8 个，按源码声明顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `model_name` | `str \| None` | None |  |
| `max_output_tokens` | `int \| None` | None | 运行时字段，不进 YAML |
| `top_p` | `float` | 0.9 |  |
| `context_window` | `int \| None` | None |  |
| `api_base` | `str \| None` | None |  |
| `max_retries` | `int` | 3 | 运行时字段，不进 YAML |
| `base_delay` | `float` | 1.0 | 运行时字段，不进 YAML |
| `request_timeout` | `float` | 300.0 | 运行时字段，不进 YAML |
<!-- END GENERATED: agent-yaml-fields-llm -->

首装 5 位预设成员使用 `deepseek/deepseek-flash`，明确写入各自配置；后续可在 WebUI 调整，不是进程级兜底。

`model_name` 是**必填**的成员级声明（[原 ADR 0016](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0016-member-level-llm-config.md)——进程不提供全局默认模型）：`provider/model` 形式（如 `deepseek/deepseek-chat`），创建成员时经 WebUI / admin API 的 `model` 字段落盘，成员未声明模型时，初始化会直接报错；API key 不在此配置——litellm 原生读取 `{PROVIDER}_API_KEY` 环境变量（见第 4 节）。采样参数不配置——请求从不携带 temperature，供应商默认生效。`top_p` 每 agent 可调。单次输出默认按 LiteLLM 元数据中的模型输出能力、剩余上下文和 run 剩余预算取小值（含推理消耗）；不再配置 `llm.max_tokens`，程序显式传入 `max_tokens` 只能进一步收紧。模型输出能力是冻结的运行时字段，不写入成员 YAML；无法解析时明确报错。`api_base`（默认 `null`）是成员级的端点覆盖：私有部署 / 代理 / OpenAI 兼容端点配 `model_name: openai/<model>` + `api_base: <url>`，`null` 时走 litellm 注册表路由。`context_window` 为 `null`（默认）时启动组装自动从 litellm 模型注册表解析（[原 ADR 0012](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0012-litellm-llm-provider.md) 阶段 2），显式值作为注册表缺失/滞后时的覆盖。运行时字段（`max_retries`、`base_delay`、`request_timeout`）只有代码默认值（不再有环境变量来源），Pydantic 标注 `exclude=True`，不落盘。

### `docker`

<!-- BEGIN GENERATED: agent-yaml-fields-docker -->
`DockerRuntimeConfig` 字段（6 个，按源码声明顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | True |  |
| `image` | `str` | "ubuntu:22.04" |  |
| `working_dir` | `str` | "/workspace" |  |
| `memory_limit` | `str` | "512m" |  |
| `cpu_limit` | `float` | 1.0 |  |
| `network_mode` | `str` | "gitea" |  |
<!-- END GENERATED: agent-yaml-fields-docker -->

`network_mode` 默认 `gitea`，启用 Docker 时使用实例协作网络和预装 Node/Python/Git/tea 的托管开发镜像，每次执行注入本成员凭据。此模式的 `image` 仅用于离线文件柜。需要离线时可显式设置 `none`。见 [成员接入设计](../design/gitea-collaboration.md#成员与执行接入)。

`enabled` 是 Docker 执行开关，默认 `true`：启用时创建 DockerRuntime，提供 workspace 外的装置文件访问，并在 Docker 可用时注册 Shell；`false` 不创建 DockerRuntime、不注册 Shell，也不能通过装置访问 workspace 外文件。所有成员都可用五个文件工具读写自己的 workspace 和读取只读作者资料。旧 `level` 字段会被拒绝，不提供兼容或迁移。声明即数据，随原型提案一起评审。`docker.enabled` 也可由原型 spec 的顶层 `:execution {:enabled ...}` 段（见 [dsl-reference.md](./dsl-reference.md) 1.1 节）在创建成员时写入。此后运行时只根据本字段决定权限，成员自行修改 behavior.tlon 的 `:execution` 无法提升权限。

### `tool`

<!-- BEGIN GENERATED: agent-yaml-fields-tool -->
`ToolConfig` 字段（2 个，按源码声明顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `per_timeout` | `float` | 30.0 |  |
| `allowed_paths` | `list[str]` | ['/workspace'] |  |
<!-- END GENERATED: agent-yaml-fields-tool -->

`per_timeout` 是成员宿主操作的共享默认超时（DSL 与 Tool 相同），见 [OperationExecutor](../../src/tlon_operations/core.py)；操作默认值、已声明的显式 timeout 和根期限可以覆盖或收紧它；`allowed_paths` 是 workspace 之外装置访问的**容器内绝对路径**白名单（写/edit 仅限该白名单）；自己的 workspace 由宿主独立绑定，不依赖此白名单或 Docker；白名单条目非空且必须以 `/` 开头（校验器强制）。file-read/file-list/file-search 在此之上额外放行 `/tlon-home`（agent 自己家目录的只读挂载，见 tools-reference.md filesystem 一节），该路径不进 `allowed_paths` 配置。

### 完整示例

```yaml
agent:
  id: su-wanqing
  name: 苏晚晴
  llm:
    model_name: deepseek/deepseek-chat   # provider/model 形式（必填）
  docker:
    enabled: true   # Docker 执行开关，默认 true；false 时无 Docker 装置且不能执行 Shell
    image: ubuntu:22.04
    working_dir: /workspace
    memory_limit: 512m
    cpu_limit: 1.0
    network_mode: gitea  # 默认使用托管开发环境与实例网络；显式 none 可保持离线
  tool:
    per_timeout: 30.0
    allowed_paths:
      - /workspace
```

## 2. 人格文件与行为规约

`~/.tlon/{agent_id}/config/` 目录下除 `agent.yaml` 外还有四个文件（路径见 [base/paths.py](../../src/tlon_foundation/paths.py) 的 `agent_identity_file` 等）：

| 文件 | 内容 |
|---|---|
| `IDENTITY.md` | 自我定义：名字、自称、身份叙述、当前自认的角色（成员可自改） |
| `SOUL.md` | 价值观、性格、语气、表达与判断倾向（成员可自改） |
| `RULES.md` | 必须遵循的工作规则、流程与明确约束（人类维护；实际权限由代码执行） |
| `behavior.tlon` | **成员的全部行为规约**——EDN rules-form，语法见 `reference/dsl-reference.md`；spec 是 total 的，规则统一通过 actions 组合会话与普通计算；模型、人格和装置配置仍有各自来源 |

## 3. 长期笔记

成员可按需使用普通文件工具读写自己的 `workspace/memory/`，不要求建立目录或索引，也不要求每个 run 读写。笔记不自动进入提示词，没有蒸馏、反思、embedding 或冲突裁决配置。旧 `memory/` 的 claims 和维护 checkpoint 不再读取、迁移或自动删除，详见 [记忆设计](../design/memory.md)。

## 4. 环境变量

读取方是 [base/settings.py](../../src/tlon_foundation/settings.py) 的 `Settings`（负责进程级基础设施与密钥，业务配置在 `AgentConfig`）与 [base/tracing/otel.py](../../src/tlon_foundation/tracing/otel.py)。`.env` 在 **`{TLON_HOME}/.env`**（默认 `~/.tlon/.env`，配置与数据同目录）加载，且不覆盖已设置的真实环境变量（`load_process_env`，`override=False`）；`TLON_HOME` 本身只认真实环境变量，不来自 `.env`。

<!-- BEGIN GENERATED: env-vars -->
`Settings` 读取的环境变量（12 个，按源码顺序）：（本区块由 `scripts/gen_reference_docs.py` 生成，勿手改；改了会被 `--check` 打回）

| 变量 | 默认 |
|---|---|
| `APP_NAME` | Tlon |
| `LOG_LEVEL` | INFO |
| `DEBUG` | false |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | （未设置） |
| `TLON_LOG_RETENTION_DAYS` | 7 |
| `TLON_CONTAINER_MEMORY_BUDGET` | "" |
| `TLON_ARENA_MODEL` | "" |
| `GITHUB_WEBHOOK_SECRET` | "" |
| `GITHUB_RECIPIENT` | "" |
| `GITHUB_TOKEN` | "" |
| `TLON_GITEA_PORT` | 3000 |
| `TLON_GITEA_WEBHOOK_PORT` | 3001 |
<!-- END GENERATED: env-vars -->

上表列出 `Settings` 读取的所有变量。下面两个变量由其他模块读取。

| 变量 | 默认 | 说明 |
|---|---|---|
| `TLON_HOME` | `~/.tlon` | 数据根目录；显式设置但指向不存在/非目录时**报错拒绝启动**（fail-fast，绝不静默回落真实数据根）；缺省 `~/.tlon` 不存在时自动创建（见 [base/paths.py](../../src/tlon_foundation/paths.py) 的 `_resolve_tlon_home`） |
| `TLON_TRACE_SAMPLE_RATIO` | 恒采样 | 采样率 `[0, 1]`；非法值拒绝（[base/tracing/otel.py](../../src/tlon_foundation/tracing/otel.py) 的 `SAMPLE_RATIO_ENV`） |

LLM 的 API key 不走 `Settings`（[原 ADR 0016](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0016-member-level-llm-config.md)——进程级 `LLM_*` 变量已全部删除）：成员模型为 `provider/model` 形式，litellm 原生按 provider 前缀读取 `{PROVIDER}_API_KEY`（provider 段大写、`-` 换 `_`，如 `DEEPSEEK_API_KEY` / `ANTHROPIC_API_KEY` / `MOONSHOT_API_KEY` / `OPENAI_API_KEY`）；发请求前 LLMClient 有 preflight，缺 key 即报出指明变量名的错误。模型选择是成员级配置（agent.yaml `llm.model_name`），私有部署 / 代理用成员级 `llm.api_base` 覆盖端点。`TLON_LOG_RETENTION_DAYS` 管每日服务端日志文件保留（`~/.tlon/shared/logs/server-{date}.jsonl`）；`DEBUG` 为 `"true"` 时生效。

可选键：`AZURE_OPENAI_*` 等当前代码不读取；`DATA_DIR` 是遗留项，数据目录一律 `$TLON_HOME` 即 `~/.tlon/`。

## 5. 实例数据目录

[base/paths.py](../../src/tlon_foundation/paths.py) 的 `TlonPaths` 是**唯一**的路径构造入口——无模块级单例，实例在进程入口只创建一次，然后作为参数传给各层。`TlonPaths` 是**纯路径解析器**：所有访问器只计算路径，各写入方在实际写入时自行创建父目录；唯一例外是进程引导的 `_resolve_tlon_home`（默认 `~/.tlon` 根）。布局（按用途列示，具体路径以 TlonPaths 为准）：

```
~/.tlon/
├── .env                              # 进程级环境配置（API key 等，可选；真实环境变量优先）
├── webui-identity.json                # 首次 WebUI 设置的实例 username（非密码/凭据）
├── initial-society.json               # 初始社会地址计划、人格快照与完成/跳过状态
├── initial-society-lock.sqlite3       # 初始社会创建互斥锁，不存业务邮件
├── .initial-society-staging/          # 初始化暂存，完成后清理
├── cron.yaml                         # 声明式周期任务邮件（可选；启动时读一次，改动需重启）
├── shared/
│   ├── mail.sqlite3                  # 邮件、邮箱归属、已读状态、幂等与退休记录
│   ├── spawn-quota.json              # 每 spawner/调用根的 spawn 配额账本
│   ├── traces/
│   │   └── trace-{uuid}.jsonl        # 会话追踪
│   └── logs/
│       └── server-{date}.jsonl       # 每日服务端日志
├── prototypes/                       # 行为原型库（只读解析，不自动创建）
│   └── {prototype_name}/
│       ├── prototype.tlon             # 原型元数据（:name / :display-name / :description / :trusted）
│       └── behavior.tlon             # 行为规约（total spec；原型无人格）
├── prototypes-staging/               # LLM 创作、待人类批准的原型（闸门）
├── {agent_id}/
│   ├── config/
│   │   ├── agent.yaml                # 本 agent 配置
│   │   ├── IDENTITY.md / SOUL.md / RULES.md   # 身份/人格及约束（IDENTITY/SOUL 可自主修改，RULES 不可自改，见 identity design）
│   │   └── behavior.tlon             # 行为规约（唯一权威，一切派生）
│   ├── program.sqlite3               # program run、模型及工具回执唯一权威
│   ├── tasks.jsonl                   # TaskManager 持久化
│   └── workspace/                  # 成员工作目录（各等级普通文件工具均可读写，无需 Docker）
│       ├── memory/                 # 可选普通笔记，不自动读取或写入
│       └── CONTACTS.md              # 私人联系簿，按需读取，缺失时可自行创建
```

要点：

- `webui-identity.json` 由 `TlonPaths.webui_identity_file` 定位，内容为 `{"username":"alice"}`；首次设置后地址恒定为 `alice@tlon.internal`。跨浏览器和重启复用；只允许初始化一次，不提供改名功能。文件损坏时启动报错，不回落 guest。WebUI 不再使用 admin token；本地接入边界见 [本地身份与浏览器来源](../design/server-protocol.md#身份与安全边界)。

- 人类 id `human:{username}` 在共享 SQLite 中拥有邮箱归属，首次 attach 或投信时注册。
- 在 SQLite 中已注册的人类即为 known；离线不影响本地入箱。旧 JSONL 邮箱仅保留为离线档案，不读取、不导入、不双写、不删除。
- `prototypes/` 与 `prototypes-staging/` 不存在即视为空（`exists()` 检查无副作用——整个 `TlonPaths` 都是纯解析）；`prototypes/` 是受信任源，`prototypes-staging/` 存放待审提案（人工批准后才能被 spawn）。
- `cron.yaml` 是声明式周期任务（`{name, to, subject, content}` + `interval_seconds` 或 5 字段 `cron` 表达式），由 [agents/cron.py](../../src/tlon_members/cron.py) 的 `CronScheduler` 在启动时读一次——改动需重启生效；不存在或为空即无周期任务，没有内置社会文摘。报社等业务由普通 Lisp 成员处理，调度器只投递静态任务。格式与示例见 [design/mail.md](../design/mail.md)「周期任务：tick 即邮件」。

## 6. 配置相关的常用操作

- **增/删 agent**：[base/config.py](../../src/tlon_members/config.py) 的 `yaml_save` / `yaml_delete`（删除即 `rm -rf ~/.tlon/{agent_id}/`）；运行中重新加载配置时调用 REST `POST /admin/config/agents/{agent_id}/reload`（条件注册，见 `reference/api-reference.md`）。
- **交互式管理**：ops 的 Agents 视图——创建成员（`c`，需选模型）/ 编辑人格与模型（`e`）/ 删除（`d`）/ 原型审批（`s`）；全新实例首启创建 5 位预设成员（[初始社会](../design/initial-society.md)）；已有实例不会补建这些成员。
- **agent 目录结构假设**：任何新路径需求必须加进 `TlonPaths`，不许在其他模块硬编码目录结构；路径解析统一由 [base/paths.py](../../src/tlon_foundation/paths.py) 提供。

模型请求和普通工具分别限时：model-call 使用模型 request_timeout（当前为运行时默认 300 秒），普通工具使用 tool.per_timeout（默认 30 秒），两者均受当前执行域更早的截止时间约束。嵌套模型调用不能扩大父工具期限。派发后未知请求不会自动重发，详见 [模型与工具期限](../design/execution-scope.md#成员写入与取消)。

## 托管 Gitea

`tlon dream` 在核心 HTTP 就绪后自动确保 Gitea 运行；不要求另装 Compose。唯一新增环境配置是 `TLON_GITEA_PORT`（默认 3000，1–65535），宿主网页地址为 `http://127.0.0.1:<port>/`。不同实例需使用不同端口；实例已有状态后改变端口会报告冲突，不自动改造容器。

数据目录为 `{TLON_HOME}/infrastructure/gitea/`，必须由 Docker daemon 共享且可写。`state.json` 保存实例归属；`data/`、`config/` 保存 Gitea 数据和配置；私有 `credentials.json` 保存宿主凭据，`operator-credentials.json` 保存 `tlon-operator` 的初始密码。首次登录需改密，后续启动不会重置。不要把这些文件放进成员 workspace 或提交到仓库。

状态见启动终端及 `GET /admin/gitea`。Docker 不可用或初始化失败不阻断核心邮件；退出 dream 不停止 Gitea。系统在后台核对并同步成员账号，成员账号的同步状态会单独显示；当前没有持续服务健康监控或自动 CI，详细边界见 [设计](../design/gitea-collaboration.md)。
