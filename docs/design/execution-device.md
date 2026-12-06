# Execution Device：成员执行权限与容器机制

> 当前实施决策：[ADR 0056](../decisions/0056-docker-enabled-switch.md) 与 [ADR 0047](../decisions/0047-workspace-contact-files.md)。执行权限只保留 `docker.enabled` 布尔开关；CONTACTS.md 移入自己的 workspace，按需使用普通文件操作，不全文注入。旧 contacts 专用服务与操作删除，无兼容或迁移。

执行装置隔离成员的文件访问和代码执行。自己的 workspace 文件访问独立于装置；每个成员通过布尔开关决定是否授权 Docker，启用后同时具备装置文件访问和 Linux 命令执行能力。Capability 已删除，见 [ADR 0045](../decisions/0045-remove-capabilities.md)；行为评估见 [arena](arena.md)。

## 领域约束

- 运行时执行权限的权威是成员 `agent.yaml` 的 `docker.enabled`。原型 `behavior.tlon` 的 `:execution {:enabled ...}` 是实例化输入，不是每次运行重新授权的来源；成员自改 spec 不能提高运行权限。
- 禁用 Docker 的成员不创建 DockerRuntime，装配层不注册 Shell 工具，装置层也拒绝 `run()`；权限不能只靠提示词表达。
- 启用 Docker 后，文件柜通过 archive API 提供 workspace 外的文件访问，每条 Shell 命令使用一次性执行单元。跨命令持久状态通过挂载的 workspace 保存。
- 容器只挂载自己的成员目录，家目录只读；代码执行不能获得其他成员目录或宿主 Docker socket。
- 对命令执行保留时间、CPU、内存和网络边界；资源用量记录用于查看消耗，强制配额用于限制消耗。

## 开关与授权

| `docker.enabled` | 当前实现 | 可用能力 |
|---|---|---|
| `false` | 无 Docker 装置 | tlosure 计量求值及非装置工具；五个文件工具读写自己的 workspace，作者资料只读；无 Shell，不能通过装置访问 workspace 外文件 |
| `true`（默认） | 文件柜 + 一次性执行单元 | 装置文件访问及 `shell-run` / `shell-check`；Docker 不可用时按现有降级规则处理 |

[base/config.py](../../src/tlon/base/config.py) 的 `DockerRuntimeConfig` 默认 `enabled=True`，并拒绝旧 `level` 字段。[agents/prototypes/instantiate.py](../../src/tlon/agents/prototypes/instantiate.py) 的 `instantiate` 在创建成员时把原型声明写入成员配置；[agents/assembly.py](../../src/tlon/agents/assembly.py) 的 `assemble_member_services` 按成员配置装配。所有成员都注册五个文件工具，自己的 workspace 和只读作者资料无需 Docker。启用成员的 workspace 外访问仍需装置；成员装配时 Docker 初始化失败则不注册 shell-run / shell-check，也不创建 ShellService，workspace 外依赖装置的文件调用仍报错。运行中 Docker 失联由调用报告失败，恢复后需重新装配成员才会重新注册。

内置原型按实际行为声明：定址转发、条件路由显式禁用 Docker；标准智能体启用 Docker。原型技术 ID 均为系统生成的 p-UUID，显示名不代表职业（ADR 0035）。未声明 `:execution` 的原型使用默认启用值。不可信原型启用 Docker 会在评审中显示 `docker-enabled` 风险提示，不会自动拒绝原型。

更强的 gVisor/microVM 隔离不是当前实现。

## 接口与审计

[sandbox/device.py](../../src/tlon/sandbox/device.py) 定义 `ExecutionDevice` Protocol：

```python
async def run(program: str, timeout: int = 60, workdir: str | None = None) -> ExecutionResult
async def check_path(path: str, allowed_paths: list[str], *, write: bool = False) -> None
async def read_file(path: str) -> bytes
async def fetch_archive(path: str) -> bytes
async def write_file(path: str, content: bytes) -> bool
async def file_exists(path: str) -> bool
def close() -> None
```

`ExecutionResult` 只有 `exit_code`、`stdout`、`stderr`。`close()` 幂等释放客户端连接，不删除文件柜；关闭后的装置实例不再复用。

装配层通过 `AuditedExecutionDevice` 包装装置。每次正常返回的 `run()` 记录 `device.exec` span 与 `device_exec` 日志，包括成员、工作目录、命令的前 200 个字符、耗时、退出码和超时标记。完整工具调用保存在 session journal 中；文件 I/O 和生命周期调用只转发给装置，不会生成逐次 exec 审计记录。

接口保持当前实现需要的最小形态，不提供文件 diff、资源计量 outcome 或通用 inputs/budget 数据结构。

## 双容器模型与生命周期

[sandbox/docker_runtime.py](../../src/tlon/sandbox/docker_runtime.py) 的 `DockerRuntime` 实现两种容器：

- **文件柜**：`tlon-agent-{agent_id}`，创建后不启动，只经 Docker archive API 服务文件 I/O。
- **一次性执行单元**：`tlon-agent-{agent_id}-exec-{uuid8}`，启用 Docker 时每次 `run()` 创建，start → wait → 分别取 stdout/stderr → finally 强制删除。避免 auto_remove 在读取日志前删掉容器。

`run()` 在禁用 Docker 时立即拒绝。命令使用容器内 `timeout` 加外层 `asyncio.wait_for(timeout + 5)`；超时返回退出码 -1 和 `Command timed out after … seconds`。默认镜像使用 coreutils。busybox timeout 作为 PID 1 时可能需要由外层强制结束，最长多等待约 5 秒。

取消发生于容器 create/start 的阻塞线程尚未结束时，宿主等待该步骤完成后清理已创建容器，避免后台线程结束时留下容器。成员自己启动的后台进程不跨命令存活；`background=true` 使用宿主任务包裹一次性容器，由 `shell-check` 查询。`/tmp`、根文件系统变化和进程状态随执行单元消失。

文件柜跨睡眠和进程重启保留，但不是永不重建。`ensure_running` 比对镜像、挂载、内存/CPU 限额、网络、只读 rootfs 和 tmpfs，发现实际配置与预期不同时，删除并重建文件柜；workspace 在宿主挂载上，重建不删除它。显式删除成员与演武场拆除另有生命周期，不由 `close()` 隐式完成。

## 挂载与文件通道

workspace 下的 `tlon/docs` 与 `tlon/stdlib` 是 runtime 文档和标准库源码的只读映射。现有文件工具可在没有 Docker 时读取这两个资料目录；禁用 Docker 的成员同时可读写自己的普通 workspace 文件。启用 Docker 时也在同一位置只读挂载，写入或编辑被拒绝。目录按配置的 working_dir 定位，作者可使用相对路径。

两种容器共用 `_container_kwargs` 与 `_bind_mounts`：

| 宿主数据 | 容器位置 | 权限 |
|---|---|---|
| 成员 workspace | `docker.working_dir`，默认 `/workspace` | 读写 |
| 整个成员家目录 | `/tlon-home` | 只读 |
| 容器 rootfs | `/` | 只读 |
| 临时 scratch | `/tmp` tmpfs，64 MiB | 读写、随容器丢弃 |

成员可读取自己的行为定义、人格和记忆；邮箱通过邮件工具访问共享邮局，不靠成员目录里的旧邮件文件。只有 workspace 的写入跨执行单元持久保存。

文件领域服务将逻辑工作目录绑定到成员自己的宿主 workspace，五个操作直接访问该目录，无需 Docker。宿主通道拒绝路径逃逸、符号链接与硬链接；目录遍历遇到这些链接时拒绝整次列出/搜索，不跟随目标，并保持作者资料只读；具体实现见 [ADR 0047](../decisions/0047-workspace-contact-files.md)。workspace 外的装置通道经 path_guard 做容器路径白名单检查，再由装置 check_path 检查目标及其祖先，拒绝符号链接路径。读侧额外允许 `/tlon-home`；写/edit 使用配置的写白名单。归档解析拒绝绝对路径、`..` 等非法条目，链接仅列出而不读取其目标。Docker stat 与 archive API 并非同一个原子 open-beneath 操作；并发命令改写路径仍有 TOCTOU 窗口，不能声称已消除任意并发 symlink 竞态。成员挂载隔离与内核只读挂载仍是最终边界，其他成员目录和宿主 Docker socket 不进入容器。

宿主文件通道按平台选择原生实现：POSIX 保留目录描述符相对访问；Windows 使用父目录句柄相对打开、保留祖先句柄并拒绝共享写入/删除，拒绝所有 reparse point（包括 junction），由临时文件句柄完成替换。Windows workspace 限定固定本地磁盘，逻辑路径拒绝反斜杠、备用数据流、设备名和有歧义的尾点/空格；配置根的宿主祖先须为可信管理路径。Windows 文件刷盘后替换不声称与 POSIX 目录 fsync 具有同等断电持久性。实现及验证范围见 [Windows 适配设计](windows-support.md)。内置作者资料在宿主路径拼接前执行同样的 Windows 组件校验，遍历或打开前拒绝链接和 reparse point；其安装资源树仍是可信只读来源。

装置通道的 `read_file` 与 `write_file` 使用 get_archive / put_archive，字节不经 stdout 解码；MemberFilesystemService 在领域边界另要求 UTF-8 文本。`file_exists` 读 archive 响应头；list/search 把目录 tar 拉回宿主分析，由 [sandbox/archive.py](../../src/tlon/sandbox/archive.py) 完成遍历与匹配，不依赖镜像内 find/grep。搜索内容正则采用 Python `re`。写入父目录通过 tar 目录条目创建，只加入缺失父目录，避免修改已有目录元数据。

## 网络与资源

网络默认 `gitea`：启用 Docker 的执行单元使用预装开发镜像、实例网络和瞬时成员凭据；文件柜不启动、保持离线且没有凭据。成员仍可显式声明 `none` 或其他 `docker.network_mode`。

每容器内存/CPU 限额由 Docker 执行。[sandbox/resource_monitor.py](../../src/tlon/sandbox/resource_monitor.py) 的 `ContainerResourceMonitor` 在后台采样，按成员归并执行单元，向 metrics 提供内存、CPU 与社会汇总的内存快照；metrics 读取不阻塞等待 Docker。连不上 Docker daemon 时记录警告，返回空的资源用量记录。

社会级 `TLON_CONTAINER_MEMORY_BUDGET` 目前只报警，不拒绝激活。每日 CPU 秒、磁盘总量和社会级强制预算尚不存在，不能把它们当作已有安全保证。

## Gitea 接入目标（未实施）

[ADR 0055](../decisions/0055-managed-gitea-collaboration.md) 接受在执行镜像预装 Git/tea，并为每次一次性执行注入成员凭据和明确授予的网络连通性。2026-11-01 决策改为所有成员默认接入 Gitea，账号创建不改变 `docker.enabled`；workspace 保留仓库，临时登录状态不作为跨命令依赖。身份、权限、服务和通知的完整契约见 [Gitea 软件协作](gitea-collaboration.md)。

## 历史与未实施方向

此领域的建设经过接口化、只读 rootfs、默认断网、资源监控、一次性执行单元和文件层等步骤；ADR 0056 删除执行等级，当前规则以上述布尔开关为准。行为与执行授权的关系参见 [DSL 设计](dsl.md)。

尚未实施：workspace 自动 Git 提交与 diff 审计、通用资源计量结果、社会级强制资源闸、替代隔离运行时、egress 代理。它们是后续方向，不是执行装置已承诺的接口或能力。突变直接起草为 tlosure artifact，已由能力 staging 通道实现，不再以 workspace 程序为起点。
