# 首启初始社会

全新实例首次运行 `tlon dream` 时创建五位初始人物。安装 Python 包本身不操作用户数据目录；初始化在 ConfigService 读取成员前完成，不发送邮件、不调用 LLM。

首次启动提供一组可直接通信的成员，减少新用户先设计成员和关系的成本。只在全新实例播种，可以让已经建立的成员关系、人格和删除决定由实例自己维护。

历史来源：[首启设计](https://github.com/rika-moe/TlonImpact/blob/7d13e690e06e6b2378091b663d6b809e41db4f53/docs/decisions/0036-initial-society.md)。

## 人物与有向关系

人物和逐条关系由[随包 manifest](../../src/tlon_server/runtime/initial_society/manifest.json)维护。相生、相克各形成一个有向环。单向初始情感可以随交往改变，不授予职位、权限或工具。

## 包内资料与实例数据

`src/tlon_server/runtime/initial_society/` 随 wheel/sdist 提供 manifest 与五位人物的中文 IDENTITY.md、SOUL.md、RULES.md，共十五个人格文件，不复制运行中的 ~/.tlon。

manifest 中每个成员包含 key、name、background、element（wood/fire/earth/metal/water），不再有 organization。relations 是由 source、target、kind（love/hate）、reason 组成的有向对象列表。先为全部成员分配 m-UUID，再解析关系；种子键只用于关联资料。成员地址使用分配好的标识。未知端点、自指、重复边、错误的度数或未组成五节点环的图必须被拒绝。

人格职责见 [identity](identity.md)：IDENTITY 是自我定义，SOUL 是价值观、性格与初始爱恨倾向，RULES 是具体工作方式。情感写入 SOUL，随人格进入上下文；真实联系地址在 `workspace/CONTACTS.md` 中按需读取。联系簿中每人只记录自己对另外两位成员的关系，每条包含目标姓名、背景、本实例地址、明确方向和理由；不把入边当成自己的感情，不生成反向关系。CONTACTS 正文不自动注入系统提示，成员可用普通文件工具维护。系统不提供动态关系状态机；后续的人格与联系簿更新由成员自己维护。

## 创建与生命周期

bootstrap 先写入内置原型和技能，再初始化成员。初始成员使用标准智能体原型，默认模型与部署设置由[初始化代码](../../src/tlon_server/runtime/initial_society/seed.py)维护。API key 由用户在实例 `.env` 配置，不打包密钥。

`initial-society.json` 保存初始化状态、初始成员地址索引和未完成计划，多个进程通过 SQLite 初始化锁互斥，`.initial-society-staging/` 暂存完整成员。未完成计划会冻结地址、manifest 和人格；中断后按原计划继续，已发布的成员文件不被覆盖。完成后重启或升级不再创建、补回或覆盖成员，也不应重新验证已经完成的历史人物计划。完成后保留地址索引，供首次模型配置定位初始成员；manifest 与人格计划不再承担运行职责。

如果实例已有成员配置（包括无效配置）、成员持久状态、共享邮件数据库或 WebUI 身份，则跳过初始成员创建。不把已有的三十人社会改成五人，也不删除用户原型或成员。旧的未完成关系计划不兼容、不迁移；损坏或不符合当前格式的未完成计划会明确失败，不重新编号，也不会悄悄丢弃计划。

## 验证边界

[资源测试](../../src/tests/agents/test_initial_society_resources.py)核对人物和关系资源，[初始化测试](../../src/tests/agents/test_initial_society.py)覆盖恢复与播种边界。真实 HTTP 投信和持久化验收记录见 [#249](https://github.com/rika-moe/TlonImpact/pull/249)。
