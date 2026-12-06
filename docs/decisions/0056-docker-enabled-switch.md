# ADR 0056：删除执行等级，改用 Docker 布尔开关

状态：已接受（2026-12-06）。

## 背景

执行装置原有多级权限，分别表示无装置、archive-only 文件层和完整 Docker userland。多级模型增加了配置、DSL、装配、评审接口和文档的重复分支；当前需求只需要决定成员是否可以使用 Docker，不需要单独保留文件层。

## 决策

1. 成员配置只使用 `docker.enabled: bool`，默认 `true`。`true` 提供原完整 Docker userland 能力，包括装置文件访问和 Shell；`false` 不创建 DockerRuntime、不注册 Shell，并拒绝通过装置访问 workspace 外文件。
2. 所有成员仍可直接读写自己的持久 workspace、读取只读作者资料，这部分不依赖 Docker。启用不代表开放宿主 Docker socket、其他成员目录或宿主机 root 权限，既有容器隔离与资源边界保留。
3. 原型 DSL 将旧 `:execution` 等级声明替换为 `:execution {:enabled true/false}`。省略时使用默认 `true`；创建成员时写入 `agent.yaml`，运行中修改行为不能提权。
4. 原型详情的 `execution_level` 替换为 `execution_enabled`。不可信原型启用 Docker（包括省略声明使用默认值）时显示 `docker-enabled` 风险提示，不自动拒绝。
5. Docker 初始化失败时沿用降级语义：成员本体及 workspace 文件操作继续可用，Shell 不注册，依赖装置的文件访问明确报错。`enabled` 是授权而非 Docker 可用性保证。
6. 删除代码、测试、随包原型、示例和现行文档中的等级分支。旧 `docker.level` 配置由模型明确拒绝，不提供兼容层或自动迁移。历史文档同步清理等级描述，当前设计以本决策为准。

## 验证

覆盖默认值、显式开关、旧字段拒绝、DSL 布尔校验与往返、原型实例化、Shell 和 workspace 外文件边界、Docker 不可用降级、Gitea 镜像准备与启动预算、REST/WebUI 字段及内置原型摘要。运行项目完整质量门和隔离实例真实冒烟。
