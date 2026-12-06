# Gitea 软件协作设计

> Tlon 托管 Gitea，并为成员提供独立身份、项目授权和邮件通知。macOS + Colima 已实测协作链路，Linux/Windows 回调尚未实测。

采用托管 Gitea 复用现成的仓库、issue、权限和评审机制。成员在一次性执行单元里使用 Git 和 tea；Tlon 负责本实例的账号、授权和通知桥接。个人 fork 把普通成员的写入限制在个人仓库，上游 reviewer 权限和分支保护继续由 Gitea 管理。测试证据随 PR 提供，成员提交的结果由有权限的人评审。

历史来源：[Gitea 托管与项目治理](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0055-managed-gitea-collaboration.md)。

## 托管服务

`build_runtime()` 只装配 [GiteaFacade](../../src/tlon_server/application/gitea.py)，不创建容器或打开端口。`ServerApp.start()` 在核心 HTTP 就绪后在后台初始化 Gitea，因此拉取镜像、Docker 不可用或端口冲突不会阻断邮件。启动终端输出地址与结果，`GET /admin/gitea` 经原有 WebUI 请求边界返回 `not_started` / `starting` / `ready` / `unavailable`；公共 `/health` 不返回 Gitea 身份或路径。

实现分为 [service](../../src/tlon_gitea/service.py)（异步生命周期）、[storage](../../src/tlon_gitea/storage.py)（私有记录）、[docker_service](../../src/tlon_gitea/docker_service.py)（容器与挂载）、[initialize](../../src/tlon_gitea/initialize.py)（HTTP/账号/组织）及 [control](../../src/tlon_gitea/control.py)（截止与取消）。包依赖由 import-linter 约束，serving 只通过 facade 使用服务。

- 固定镜像 `docker.gitea.com/gitea:28.2.0-rootless`；SQLite；`TLON_GITEA_PORT` 默认 3000，范围 1–65535，发布到 `127.0.0.1`。不自动升级，不支持远程 Gitea 模式。
- 数据位于 `{TLON_HOME}/infrastructure/gitea/`：`state.json` 保存实例 UUID、规范路径和端口；`data/` 与 `config/` 是 Gitea 持久挂载。端口或路径变更、状态损坏以及容器归属/配置冲突均拒绝，不静默接管或重建。
- 每次启动使用实例文件锁及挂载读写往返探测。Docker daemon 必须真正共享数据目录；Colima 默认仅共享用户家目录，未共享的 `/private/tmp` 不能作为 Gitea 数据根。探测使用同镜像的无网络短命容器，结束后删除，只有持久服务被保留。
- 服务按宿主非 root UID/GID 运行；root 宿主和 Windows 使用 1000:1000。设置 `USER=git` 供官方 Gitea 的用户名解析使用；不使用 root 运行 Gitea、不放宽目录到 777。平台实际文件共享权限仍须满足挂载探测。
- 在首次启动前通过镜像环境配置锁定安装入口、关闭公开注册、要求登录、禁用 SSH 和 Actions。使用不带认证的 `/api/healthz` 确认数据库/缓存就绪，再初始化账号，避免未创建管理员时以认证 API 判定健康造成死锁。
- 宿主管理账号 `tlon-service` 与人类账号 `tlon-operator` 分离。人类账号为私有组织 `tlon` 的 owner，首次登录强制改密；创建基础只读 `members` 团队，成员对账将有效成员加入该团队。重启查询已有账号、组织和团队，不重置密码；组织返回的 visibility 必须为 private（创建响应也校验），缺失、非私有或团队配置漂移均明确报错，不自动修改组织可见性。
- `credentials.json` 保存宿主初始化密钥，`operator-credentials.json` 仅交付人类账号的初始密码。目录/文件采用私有权限；状态与日志只暴露人类凭据文件路径，不返回密码。首次网页登录自行读取该文件，改密后文件中的初始密码不再有效。
- 启动工作使用 300 秒协作预算，HTTP/Docker 请求设超时，镜像流按进度检查截止；管理员 CLI 使用容器内 30 秒 kill 截止及宿主 detached exec 轮询。退出发取消信号并等待正在进行的有限 IO 与清理，不留下仍会继续创建容器的后台线程；总预算不是能中断内核或 Docker daemon 的硬实时保证。
- 退出只释放集成任务和客户端，持久容器使用 `unless-stopped` 重启策略。服务停止、升级、删除和数据恢复仍由明确的管理操作完成，当前没有新增自动销毁或迁移命令。

`ready` 表示本轮服务初始化及配置检查通过，是启动结果快照，不是持续存活监控。运行中手工停止 Gitea 后，重启 dream 会再次确保可用；当前状态端点不自动探活或重启服务。成员同步状态单独报告；项目治理按请求查询实际状态，通知桥接独立报告就绪与投递状态。

## 成员与执行接入

宿主按稳定 member ID 的 SHA-256 派生 Gitea 用户名，在私有 `members/` 记录绑定、密码及执行 token。账号不随显示名或运行容器重建而变化。对账在服务初始化后后台运行；新增成员不等待 Gitea，失败通过 `GET /admin/gitea` 的 `members` 状态暴露并自动重试。休眠成员仍是有效成员；退休以邮件库的持久退休事实为准，删除成员也撤权。退休先禁止登录，再撤销全部 token、退出组织，保留账号与历史；撤权失败保留待处理状态，不能因为进程重启丢失。继任 ID 创建新账号，不能复活旧绑定。

新建成员默认接入 Gitea，无需初始化后逐个修改 YAML。以下为默认 Docker 开关及网络配置：

```yaml
docker:
  enabled: true
  network_mode: gitea
```

`gitea` 是实例网络的逻辑名称，不是一个全局 Docker 网络。默认值为 `gitea`，适用于初始社会成员、管理端创建和原型生成的成员；该值不改变 `docker.enabled`。显式 `none` 仍表示离线。授权成员的一次性执行单元使用随包提供配方构建的开发镜像；文件柜仍使用声明的基础镜像且不联网。该模式下执行镜像由集成管理，`docker.image` 仅决定文件柜镜像。开发镜像基于官方 `node:24-bookworm-slim`，预装 Node/npm、Python/pip/venv、C/C++/make、完整 Perl、Git/curl、jq/rg/zip/unzip；tea 固定 `0.16.0`（amd64/arm64 下载均校验 SHA256）。配方 tag 用于本地缓存，不保证滚动基础镜像及发行包逐字节复现。启用 Docker 的成员装配时先准备镜像，同一进程的成员共用构建锁，完成后才开放执行工具；构建失败不创建执行单元。Shell 调用不再承担镜像构建时间。启用 Docker 的 Gitea 成员启动上限为普通装配的 60 秒加共享镜像准备预算，避免外层启动计时提前取消冷构建；禁用 Docker 的成员不准备开发镜像，其他成员保持 60 秒。开发镜像冷构建使用 900 秒协作预算、流式取消与 120 秒构建请求读取超时，退出等待宿主 worker 结束；关闭客户端流不等同于保证 Docker daemon 的构建任务立即停止。

每次执行通过注入端口获取本成员凭据，并检查成员仍存在、未退休；sandbox 不读取宿主凭据文件。临时容器环境提供 `GITEA_INSTANCE_URL`、`GITEA_TOKEN`（tea 原生支持）和 `TLON_GITEA_URL`、`TLON_GITEA_USERNAME`、`TLON_GITEA_TOKEN`。Git 使用预装 credential helper，精确匹配内部服务的协议与主机，禁用 HTTP 重定向，不依赖可写 HOME 或上次容器的登录文件。tea 启动仍需创建配置目录，`XDG_CONFIG_HOME=/tmp/tlon-config` 指向每次执行的 tmpfs；不执行 `tea login`，认证仍来自环境。工作副本的 remote 保留无凭据 URL。环境凭据对本成员的代码可见，不能防止成员主动输出自己的 token；宿主管理密码不进入执行单元。

浏览器继续使用 `http://127.0.0.1:<port>/`；成员 clone 使用 `$TLON_GITEA_URL/tlon/<repo>.git`，tea 通过 `--repo tlon/<repo>` 指定仓库。不能直接在容器使用 API 返回的浏览器 clone URL。每个临时执行单元保留既有只读 rootfs、workspace 挂载及资源限制，完成后清理；不挂 Docker socket。该网络是 Docker bridge，授权也意味着接入该网络的网络能力，并非只允许 Git 请求的应用防火墙。

默认成员身份用于阅读和讨论；个人 fork 和上游 reviewer 授权由项目治理提供。

## 个人 fork 与上游治理

WebUI 设置页提供私有组织项目的创建、已有仓库纳管、保护规则替换及 reviewer 合并授权；fork、提交 PR 和评审使用 Gitea 原生界面或 Git/tea，不新增 Tlon 开发工作流按钮。管理接口继续使用现有浏览器来源边界，只接受稳定 member ID，宿主解析为绑定账号；成员执行 token 不用于调用这些管理接口。

[ProjectManager](../../src/tlon_gitea/projects.py) 直接查询 Gitea 的仓库、团队、成员和保护规则，不保存另一份本地授权表。每个项目以仓库 ID 命名一个 reviewer 团队，只绑定该仓库，授予 code/PR write；默认 `members` 团队仍为 read。普通成员没有上游写权，在自己的私有 fork 中开发，不需要额外开发授权。

新项目自动初始化默认分支，默认名称为 `main`；将已有项目纳入管理时，沿用该项目当前的默认分支。默认分支始终受保护，设置页预填额外规则 `develop, release/**`，人类可显式替换。保存时先建立所需的分支保护，再删除已经由 Tlon 管理、但不再需要的规则；未知权限、跨项目团队、直接协作者或冲突的外部规则均报告问题，不静默接管。项目状态和授权变更都读取实际配置，校验失败会报告失败；多次 Gitea API 请求可能只完成其中一部分，部分失败应检查实际状态后重试。

受保护分支禁止直接推送、强推和删除，合并名单仅包含项目 reviewer 团队及人类账号 `tlon-operator`，不允许管理员绕过正常合并检查。reviewer 获得上游写权但不是仓库管理员；其未保护分支仍遵循 Gitea 原生 write 权限。个人 fork 不注入上游保护规则，可正常强推和删除自己的开发分支。

固定 Gitea 28.2.0 实测确认：成员的 `max_repo_creation=0` 禁止新建普通仓库，但镜像默认 `ALLOW_FORK_WITHOUT_MAXIMUM_LIMIT=true` 允许原生 fork，不需为此提升账号权限。退休会禁用账号、撤销 token 并退出组织，保留 fork 与已打开 PR；已打开 PR 的提交仍可经上游 PR ref 获取和合并。私有 fork 不保证 reviewer 能直接 clone，评审使用上游 ref，具体命令见下文。

## 通知桥接

独立 webhook listener 由 dream 托管，`TLON_GITEA_WEBHOOK_PORT` 默认 `3001`，监听 `0.0.0.0`，仅提供实例专属的 `/gitea/{instance_id}` 回调路径，不挂载管理 API。已有 WebUI/管理入口仍保留原来的 loopback、Host 和同源请求边界。回调必须通过原始请求体的 HMAC-SHA256 验签、1 MiB 请求大小限制及实例核对；签名通过后还会查询 Gitea 当前项目治理，精确匹配受管私有仓库 ID 与 `tlon/<repo>` 全名。

宿主探测 Gitea 容器可达的回调地址，在受管 `app.ini` 中设置精确的回调 IP 与端口 allowlist，不放行任意私网或整个局域网；必要时重启持久 Gitea 容器使配置生效，保留数据和容器身份。写入配置前持久保存待重启标记，重启失败或崩溃后继续恢复，健康检查通过才清除标记。启动从实际 Gitea 容器发起带签名的 ping，连通性验证成功后才进入桥接就绪流程。macOS + Colima 的回调通路已有实测；Linux 与 Windows 尚未实测，各实例仍须实际 ping 成功，不能仅凭平台分支存在就宣称支持。

桥接为每个当前受管仓库创建实例 URL 对应的 Gitea webhook，关注 issue、指派、评论、PR、review 请求、review 和 PR 同步事件。按精确实例 UUID 路径识别自有 hook；回调 IP/端口变化时更新原 hook URL，保留密钥与 delivery 历史。重复实例 hook 或冲突类型会报错，不接管其他实例路径的 hook。API 配置使用 `pull_request_review` 事件组，接收使用 `X-Gitea-Event-Type` 区分三个具体 review 事件。作者、被指派者、请求的 reviewer、当前正文中的 mention，以及分页查询到的讨论/评审参与者组成候选收件人；用户名大小写不敏感，排除操作者，只映射到仍有效且可投递的成员。历史描述里的 mention 不会因每条新评论重复唤醒。

`webhooks.sqlite3` 在同一事务内保存事件、delivery ID、不可变邮件计划和待投递记录。邮件身份、时间、内容和稳定 mail ID 首次接受后固定；新 delivery ID 的重投不会重算已接收事件的投递计划。重启后即使 Gitea/回调暂不可用，已接收但投递失败的记录仍通过邮局自动重试，重试按尝试次数排列，避免前面的失败收件人阻塞后续通知；退休或不可投递成员记为跳过。邮件使用外部集成身份 `notifications@gitea.invalid`，接入原有邮局和调度，不强制唤醒休眠成员。

在 `GET /admin/gitea` 的 `webhooks` 字段查看状态、pending/failed/unrouted 计数及近期 delivery 与事件关联；WebUI 设置页刷新 Gitea 状态可看到同一结果。此状态与 Gitea 主服务启动快照分开：容器仍运行不代表回调 listener 在线，队列积压也不表示事件从未收到。

Webhook 桥接的可用状态绑定 listener 与签名探针生命周期：探针成功前、失败后和 listener 停止后均不执行 hook 同步，也不能由后台 worker 标记为 ready；已经接收的持久队列继续投递。远端同步的暂时失败可以重试，但不能恢复已经失效的回调生命周期。

停机期间从未接收的事件不会出现在本地 pending 中。恢复 dream 后，应由有项目设置权限的人类在 Gitea 项目的 **Settings → Webhooks** 中打开本实例 hook，检查失败 delivery，并手工重投。固定版本已实测原生登录会话与仓库 hook 页面，再调用该页面的 `POST /tlon/<repo>/settings/hooks/<id>/replay/<delivery UUID>` 重投操作；它会复制原 payload 并生成新的 delivery UUID。同源保护会拒绝跨站重投；连续两次重投仅产生一封持久邮件。不要通过改写 payload 或新建评论模拟重投。

签名密钥保存在宿主私有 `webhook.json`，固定于 hook 创建时。Gitea 28.2 的 PATCH API 不更新 secret，GET 也不返回 secret；桥接只对账 URL、事件、启用状态和内容类型，不宣称自动修复密钥漂移。人工修改 Gitea hook secret 后，验签失败会在桥接诊断中呈现。确认密钥不一致时，先检查并保留需要的失败 delivery 记录，经人类确认后手工删除该实例 hook，桥接会用持久密钥重建；删除 hook 会丢失其 delivery 历史，因此程序绝不自动删除。

macOS + Colima、Gitea 28.2.0 与 tea 0.16.0 已实测 fork 开发、请求评审通知、评审意见通知、修订推送通知、reviewer 合并及人类 operator 合并；测试证据绑定最终 commit。隔离 dream 的 HTTP 投信与持久收件箱，以及退出后 Gitea 留存均通过。质量门结果见对应 PR。

## 数据所有权

每个成员以独立身份参与软件开发，人类和成员共同使用 Gitea 的仓库、issue、PR、review。Tlon 提供成员运行环境、身份接入和邮件唤醒；Git/tea 承担正常开发操作，不重写软件协作平台。

| 事实 | 权威来源 |
|---|---|
| member ID、Docker 开关、休眠与退休状态 | Tlon 成员系统 |
| 代码、分支、issue、PR、review、仓库权限 | Gitea |
| member 与 Gitea 用户的绑定、宿主凭据、桥接处理记录 | Tlon 实例私有集成存储 |
| 成员收到的通知邮件、已读与待处理状态 | Tlon 邮局 |
| 工作副本和本地测试产物 | 各成员自己的 workspace |

Gitea 项目权限不复制为另一套可独立修改的 Tlon 权限表。绑定记录本身不授予权限，评审通过不自动赋予合并权，邮件不是 PR 状态的第二权威。

## 维护与验证

托管服务、成员接入、项目治理和桥接实现分别见 [#261](https://github.com/rika-moe/TlonImpact/pull/261)、[#262](https://github.com/rika-moe/TlonImpact/pull/262)、[#263](https://github.com/rika-moe/TlonImpact/pull/263) 和 [#264](https://github.com/rika-moe/TlonImpact/pull/264)。开发执行镜像的默认接入见 [#265](https://github.com/rika-moe/TlonImpact/pull/265)。

普通 Docker bridge 提供到 Gitea 的连通性，通用出口限制仍属独立能力。维护时可用[服务端启动编排](../../src/tlon_server/serverapp.py)、[桥接测试](../../src/tests/gitea/test_webhook_coordinator.py)和[项目测试](../../src/tests/gitea/test_projects.py)定位实现。
