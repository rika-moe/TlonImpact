# Tlon 开发指南


## 项目规范

1. 不保留向后兼容。过时的直接删，别加兼容层、别写迁移逻辑，也别留备用路径。
2. 选能满足当前需求的最简单实现。不要预防性抽象，不要多此一举的配置层。
3. 系统按层逐步扩展。先跑通一个最小的端到端版本，再往上加东西。绝不为了未完成的复杂度拆掉能跑的东西。
4. 组件保持模块化，关注点分离。
5. 优先用成熟的、有人维护的库。没有明确理由别自己重写。
6. 先翻项目里已有的依赖能做什么，再考虑加新包或自己写。别上来就假设库里没有。
7. 做架构决策时考虑长期使用。不接受"先这样以后再换"的临时方案。
8. 先看成熟产品怎么解决同一个问题，用已验证的模式，别从零发明。

## 快速开始

```bash
# 安装依赖
uv sync

# 配置环境（Tlon 读 ~/.tlon/.env，.env.example 是模板）
cp .env.example ~/.tlon/.env
# 编辑 ~/.tlon/.env，按所用 provider 填 API key（{PROVIDER}_API_KEY，如 DEEPSEEK_API_KEY）
# 模型是成员级配置：创建成员时在 WebUI 选择，落 agent.yaml 的 llm.model_name

# 运行服务端与 WebUI
uv run tlon dream     # 服务端，REST + SSE，默认 127.0.0.1:8080；启动 banner 显示 WebUI 地址
# 浏览器 WebUI 由 dream 托管于 /ui/（需先 cd apps/webui && npm install && npm run build）

# 单元测试
uv run pytest
```

## 包结构

| 包 | 职责 |
| --- | --- |
| `tlosure` | DSL 语言核心（EDN 解析、燃料计费求值、静态校验、通用词汇），不依赖任何 tlon 包 |
| `tlon_foundation` | 路径、执行作用域、事件、共享配置与观测基础设施 |
| `tlon_operations` | 操作定义、注册、执行、调用记录和恢复 |
| `tlon_mail` | 邮件、投递、地址解析和持久邮箱 |
| `tlon_sandbox` | 工作区、文件、shell 和容器执行 |
| `tlon_prototypes` | 原型内容、模板、评审、发布与渲染 |
| `tlon_arena` | 隔离原型评测、语料和报告 |
| `tlon_gitea` | Gitea 服务、凭据、仓库管理与 Webhook 投递 |
| `tlon_members` | 成员配置、实例化、注册、调度、程序运行与恢复 |
| `tlon` | 迁移中的成员工厂、宿主词汇和初始社会 |
| `tlon_server` | serving 进程：REST/SSE、session/notification、WebUI 托管；只通过 `tlon_server.application` 的领域接口访问 runtime |
| `tlon_launcher` | `tlon` CLI 入口（dream 子命令），装配上面各包 |

上述各包共同组成一个发行包。具体依赖方向见[运行时包边界](docs/architecture.md#运行时包边界)，由 import-linter 检查。文件系统路径无全局单例：`TlonPaths` 在进程入口构造一次，作为参数传给各层。

-- 
## 开发规范
- **禁止直接推送 main 分支** — 所有修改必须通过分支 + PR
- 合理划分模块，高内聚，低耦合
- 排查 bug 时找出根因，检查其他地方是否也有同样的问题，避免复发
- **必须使用 type hint 类型注解**
- 必须使用lint工具: `uv run ruff`

---

## 协作工作流（人与 AI 结对）

### 流程
- 一切改动走分支 + PR；PR 合并（squash）后先 `checkout main && pull` 再拉新分支
- git 操作（建分支 / commit / push / 创建 PR）等用户明确指令，不擅自执行
- 涉及项目方向的改动先讨论，由用户决定。把决定和取舍写进[架构或对应领域设计](docs/documentation.md)，再写代码
- 大任务拆阶段，每阶段独立提交或独立 PR；先完成保持现有行为的改动，再增加能力

### 执行
- 大任务交给 subagent 时写明精确的文件:行号、已核实的现状事实、已定稿决策、测试要求、验证命令；超时/中断用 resume 续跑；完成后必须自己复核（质量门 + 审 diff + 真实冒烟），不盲信汇报
- 验证质量门：一条命令 `scripts/check_all.sh`（分组 `--static` 静态检查+TS 门禁 / `--unit` / `--integration`，可组合，无参全量；逐项跑完并汇总，任一失败退出码 1），全绿才算完。检查项只在脚本内定义（单一事实源），CI 三个 workflow（static / unit-test / integration-test）与 pre-commit 均调同一脚本分组；TS 门禁要求 apps 下已 `npm install`，缺失时本地跳过、CI 必跑
- 真实冒烟：以隔离 `TLON_HOME` 起 dream + HTTP 发邮件 + 查该实例持久化收件箱验证；完事清理临时数据和进程、释放 8080 端口，不触碰真实 `~/.tlon`

### EPIC 施工流程（AI 自服务闭环）

带任务清单的 EPIC issue 按下面的标准流程执行，已在 // 验证。默认仍是「等人类合并」；用户明确说「自己合并」后，AI 才按下面的流程合并 PR。

1. **拆分**：一个任务项一个 PR，严格串行。优先按依赖关系排序，修改同一区域的任务尽量排在一起。
2. **每个 PR 的循环**：
   - `checkout main && pull`，拉新分支（`fix|feat|perf(<域>): 描述`）
   - 派 coder subagent 实现：brief 给文件:行号、已核实事实、设计约束（边界/不做什么）、测试要求、质量门命令、**禁止 git 操作**
   - 主会话复核：审 diff（重点抽查 subagent 声明的关键事实，如接口签名、调用方、共享可变性），亲自重跑质量门——不盲信汇报
   - commit（conventional 格式 + 中文描述 + `Refs #issue`）→ push → `gh pr create`（body：修复内容/实现/设计决策/测试/验证结果/偏离说明）→ `gh pr checks <N> --watch` 等 CI → 绿后 `gh pr merge <N> --squash` → 删本地分支 → 下一个
3. **收尾**：全部合并后回 EPIC issue 勾选任务清单并标注 PR 号。
4. **事故处理**（都是实战踩过的）：
   - subagent 超时：先查看工作区实际保存了哪些改动——改动完整则主会话接手审查验证后自行提交；不完整或无产出则 resume 续跑
   - `gh` 网络 EOF：直接重试；重试前先确认真实状态（PR 是否已建、merge 是否已发生），防重复操作
   - 实施时发现前序 PR 漏更新的文档：顺带修，在 PR 描述中注明
   - 网络抖动后 `git pull` 失败导致分支基点错误的，删了重建分支再继续

### 版本发布流程

发布细节见 [Windows 发布阶段验证](docs/design/windows-support.md#发布阶段验证)；自动发布步骤以 [Release 工作流](.github/workflows/release.yml) 为准。

1. **准备版本 PR**：`pyproject.toml` 使用规范版本号（如 `0.0.5a1`），执行 `uv lock` 和 `uv run python scripts/gen_runtime_identity.py`，将版本、`uv.lock`、`src/tlon_operations/_locked_dependencies.py` 一起提交。只改项目版本也会改变锁文件指纹，不得漏更新。
2. **发布前验证**：运行 `scripts/check_all.sh` 和上述隔离 `TLON_HOME` 真实冒烟；推送候选分支后执行 `gh workflow run windows.yml --ref <分支名>`，等待 Windows 全部任务通过，包括实际 ZIP/冻结 EXE 验收。普通 PR CI 不包含 Windows 检查；手动 Windows 工作流只上传 CI artifact，不发布版本。
3. **合并与标签**：PR CI 和 Windows 验收全绿后合并，执行 `git checkout main && git pull --ff-only`，核对发布提交，再创建并推送与版本对应的 `v<版本号>` 标签。自行合并仍须用户明确授权，打标签与发布须在用户授权范围内。
4. **跟踪自动发布**：标签触发 Release，依次完成 Windows 验收、Linux 全量质量门、标签与包版本一致性检查、Python 包构建、PyPI Trusted Publishing 和 GitHub Release 创建。Windows ZIP 与 Python 包附在同一 Release；当前工作流标记为预发布。
5. **发布后核验**：确认整个工作流成功，并查询 PyPI 对应版本的 wheel/源码包及 GitHub Release 的 Windows ZIP 附件。汇报版本、发布链接、下载链接和验证结果；仅触发工作流不算发布完成。
6. **失败处理**：修复仍走分支 + PR；重跑旧标签不会包含新提交。先核对 PyPI 与 GitHub Release 是否已产生发布结果；仅在尚未发布且用户明确授权时更新失败标签，并用指定旧 SHA 的 `--force-with-lease` 防止覆盖并发变更。已有发布结果则递增版本号，不覆盖已发布版本。网络异常后先查真实状态，再重试，避免重复发布。

### 质量准则
- 无须保证现有测试的通过率，失败的单元测试可以直接删除
- 文档与代码同步：设计文档随代码更新；历史达成情况保留，被废止的决策用删除线或新决策覆盖
- 诚实优先：review 给证据说话；发现用户指令有问题时摆数据提出，由用户定夺

### 沟通
- 汇报带实质：改动清单、测试数、质量门结果、与计划的偏差及原因
- 未完成/未验证的不说成完成；过程事故（subagent 超时、替换误伤等）如实记录

---

*最后更新：2026-10-31*
