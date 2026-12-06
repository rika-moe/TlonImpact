# 集成测试的成员范围

普通进程内集成测试默认跳过创建 5 位预设成员的步骤。每个用例自行创建需要的成员。测试仍使用真实服务、HTTP、SQLite、成员执行和重启流程；原型库和技能照常初始化，每个用例有独立的数据目录。

该策略仅由 `src/tests/integration/conftest.py` 中每个测试函数单独运行的 fixture 实现，不修改产品启动行为，不增加环境变量或运行配置。fixture 只替换创建初始社会的函数，其余初始化步骤照常执行。

验证初始社会本身的用例必须标记 `@pytest.mark.full_initial_society`。初始社会、首次模型配置和冻结便携包验收仍会创建全部 5 位预设成员，并保留原有断言。真实 `tlon dream` 子进程不受进程内 fixture 影响，继续覆盖完整 CLI 启动和退出。

普通用例需要验证重启后保留的成员时，应明确创建对应成员，不能把原有非空断言改成空集合断言；例如成员目录用例创建一位保留成员和一位随后退休的成员。

验证入口仍为 `scripts/check_all.sh --integration`，完整检查使用 `scripts/check_all.sh`。比较耗时时使用相同环境，并同时核对通过用例数与完整社会用例的结果。

## CLI 子进程清理

真实 CLI 用例退出时应回收完整子进程树，并验证服务端口不再监听。只观察 launcher 的返回码无法验证后代退出。Linux 进程组与 Windows Job Object 的平台边界见 [Windows 适配](../design/windows-support.md)及 [#216](https://github.com/rika-moe/TlonImpact/pull/216)。
