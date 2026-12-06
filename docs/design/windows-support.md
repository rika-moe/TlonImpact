# Windows 原生运行适配

用户批准分三个阶段实施，每个阶段单独提交 PR；本设计不涉及安装包分发。

1. **跨平台文件锁**：评审、人工修改和发布使用同一目录锁身份，保持跨进程互斥。
2. **进程生命周期**：调整服务信号处理及测试子进程管理，验证启动、邮件和正常退出。
3. **workspace 文件边界**：保持现有接口与安全约束，验证 Windows 句柄、reparse point、硬链接和替换竞争，再实现 Windows 文件访问。

## 跨平台目录锁

- 支持范围是提供操作系统原生文件锁的本地管理目录；不保证不支持原生锁的网络文件系统。
- 将现有间接依赖 `filelock` 声明为直接依赖，使用其平台原生 `FileLock`。
- 目录锁统一放在规范化目录的父目录下 `.tlon-locks/<目录名>.lock`。当前原型目录均在 Tlon 管理目录中；锁不进入原型目录枚举，也不进入成员 workspace。
- 发布锁 `target.parent`，评审锁 `prototypes-staging`；相同目录必定映射到相同锁路径，包括符号链接别名。
- 锁文件生命周期完全交给库管理，不自行删除活跃锁文件。锁依赖操作系统，进程异常退出后可以重新取得；程序不根据自行设定的过期时间抢占锁。
- 保持临时目录完整写入后整体 rename 的发布方式，以及已存在目标拒绝覆盖的行为。
- 当前调用不存在同一目录锁的递归获取；审批持有 staging 锁后获取 trusted catalog 锁，顺序保持不变，不增加重入或锁注册表。
- 目录锁仅用于 Tlon 管理目录，不是面向不可信路径的文件访问接口，也不能代替 workspace 安全隔离。


Windows CI 使用 `bash scripts/check_all.sh --windows-locks`，实际执行跨进程锁、原型评审、staging 和发布操作测试；测试选择只在质量门脚本维护。

## 服务生命周期

- Ctrl+C 由 `asyncio.run()` Runner 取消主任务；Unix SIGTERM、Windows SIGBREAK 请求一次取消，统一由 `run_server` 的 finally 关闭组件。重复停止信号不打断清理，退出恢复原信号处理器。Windows terminate 是强杀，不承诺执行清理。
- 集成测试直接使用当前 Python 运行 launcher 模块。POSIX 继续回收整个 session 进程组；Windows 使用 Job Object（KILL_ON_JOB_CLOSE），先通过 stdin gate 阻塞执行，加入 job 后才运行目标，避免产生未受管后代。Job handle 仅测试控制进程持有。
- Windows 正常停止发送 CTRL_BREAK_EVENT，超时终止整个 job；覆盖父先退出、后代仍持输出管道与端口，以及忽略停止信号的场景。该工具只属于测试基础设施。
- `scripts/check_all.sh --windows-smoke` 是 Windows 生命周期、真实 CLI 及邮件入箱验证所用的统一测试清单，CI 调用该分组。此阶段仍不宣称 Windows workspace 文件边界可用。

Windows 进程树实现依据 [Microsoft Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) 的子进程继承和最后句柄关闭语义；pywin32 的限制字典结构依据其 [win32job 源码](https://github.com/mhammond/pywin32/blob/main/win32/src/win32job.i)。launcher 进程入口将真实 stdout/stderr 文本流配置为 UTF-8，使重定向的中文和 emoji 输出不依赖 Windows 代码页；StringIO 等嵌入流不变。测试不注入 UTF-8 启动选项，并设置 PYTHONIOENCODING=ascii 验证真实 CLI 能启动、输出完整 banner 并正常退出。

## Workspace 文件边界

保留 WorkspaceFiles 的 read/write/archive 接口，POSIX 实现独立保留，Windows 使用 pywin32 和小型 NT 文件接口 ABI 封装。每个用户路径组件先校验，再相对已打开父句柄访问；拒绝 reparse point、非磁盘普通文件及硬链接。目录句柄链在操作期间全部保留并禁止共享写入/删除，避免目录被移动或修改为 reparse point。根目录及其宿主祖先来自可信本地管理配置，根自身仍拒绝 reparse point；首版不支持 UNC/network workspace。

写入独占创建临时文件，刷盘后通过源句柄在已锁定的同一父目录内重命名替换，异常通过句柄删除临时文件，不回退到字符串路径。归档通过目录句柄分页枚举，并在每个子项打开后重新检查类型。Windows 文件刷盘和原子替换不声明与 POSIX 目录 fsync 相同的断电持久性。

Windows 特殊组件校验共享给 author 逻辑路径映射，必须在转换成宿主路径之前拒绝反斜杠、冒号、保留设备名、尾点/空格等。author 资源树由安装管理，拒绝 reparse 项；不声称对受攻击者同时修改的安装资源提供 workspace 级别隔离。

验证须包含 Windows 原生无 Docker 文件工具、分页枚举、链接/junction/硬链接、ADS/设备路径、目标替换和父目录移动竞争。托管 Windows Server CI 不等同于 Windows 10 实机验证；验证结果另行记录。


第三阶段 Windows CI 首次暴露 Win32 `SetFileInformationByHandle(FileRenameInfo)` 对非空 RootDirectory 返回错误 87；改用 NT 相对父目录重命名后又发现系统重新以写权限打开目标目录，与保留的禁止共享写入句柄冲突（错误 32）。最终使用 `NtSetInformationFile(FileRenameInformation)` 的文档化同目录形式：源临时文件句柄保持打开，RootDirectory 为空，目标仅为一个经过校验的文件名。源所在父目录及祖先句柄仍禁止共享写入/删除，因此不能被迁移或重定向；不使用绝对路径，也不放宽共享约束。此语义见 [Microsoft FILE_RENAME_INFORMATION](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information)。修正后的原生验证结果以 CI 为准。

## 便携发行的取舍

采用可解压、可双击的 ZIP，运行时和 WebUI 随包分发，程序资源与实例数据位于同一根目录。数据单独放在 `data/`，便于停止实例后进行复制、备份与手动替换程序。选用浏览器 WebUI 与托盘退出，复用已有客户端和关闭流程，用户无需配置独立 Python 或安装器。发布前验证冻结 EXE，人工 Windows 10/11 实机结果单独记录。

历史来源：[Windows 便携发行](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0053-portable-windows-distribution.md)。

## 发布阶段验证

Windows 检查与便携打包自动由 `v*` tag 的 Release 工作流调用，也支持手动选择分支执行 `Windows` 工作流以验证发布修复（仅测试与上传 CI artifact，不发布版本）；PR 与 main 推送只运行 Linux 静态、单元与集成质量门。保留 Windows 锁、Python 3.11/3.13 workspace、启动冒烟及冻结 EXE 验收，测试清单仍由 `scripts/check_all.sh` 维护。Windows 全部成功后才运行发布 job；Linux 全量质量门和版本检查也必须通过，才能上传 PyPI 并创建 GitHub Release。Windows ZIP 使用独立下载目录，避免混入 PyPI 的 `dist/`，最终附在同一个 GitHub Release。这个取舍会把 Windows 专属问题的发现时间延迟到发布阶段。

发布准备必须将 `pyproject.toml` 版本、`uv.lock` 和生成的 `src/tlon_operations/_locked_dependencies.py` 一起提交。版本使用规范拼写（例如 `0.0.5a1`），tag 为 `v0.0.5a1`，与发布检查一致；修改后执行 `uv lock`、`uv run python scripts/gen_runtime_identity.py` 和 `scripts/check_all.sh`。即使只改变项目自身版本，锁文件内容也会变化，必须更新指纹；CI 继续拒绝过期指纹，不在打包时自动修补。失败 tag 重跑仍读取原提交，修复合并后应由维护者决定新 tag，不能靠重跑让旧 tag 包含新代码。

阶段实现见 [目录锁 #236](https://github.com/rika-moe/TlonImpact/pull/236)、[生命周期 #237](https://github.com/rika-moe/TlonImpact/pull/237)和 [workspace #238](https://github.com/rika-moe/TlonImpact/pull/238)。构建与验收由 [便携构建脚本](../../scripts/build_windows_portable.py) 和 [Windows 工作流](../../.github/workflows/windows.yml) 维护。

在 Windows x64 与 Python 3.13 环境本地验证便携包：

```bash
npm --prefix apps/webui ci
npm --prefix apps/webui run build
bash scripts/check_all.sh --windows-portable
```

冻结 EXE 验收使用本机模拟模型服务。外部服务商与 Windows 10/11 干净实机验收各自记录。
