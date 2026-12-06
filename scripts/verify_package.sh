#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

uv run python scripts/gen_runtime_identity.py --check

WEBUI_SRC="apps/webui/dist"
WEBUI_PKG="src/tlon_server/webui_dist"

wheel="${1:-}"
bundle=1

if [ -z "$wheel" ]; then
    bundle=0
    cleanup() { rm -rf dist "$WEBUI_PKG"; }
    trap cleanup EXIT

    rm -rf dist

    if [ -f "$WEBUI_SRC/index.html" ]; then
        rm -rf "$WEBUI_PKG"
        cp -R "$WEBUI_SRC" "$WEBUI_PKG"
        bundle=1
    else
        echo "⚠️  $WEBUI_SRC 不存在，wheel 将不含 WebUI（本地可接受；CI 必含）"
    fi

    uv build >/dev/null
    wheel=$(ls dist/*.whl)
fi

fail=0
check() {
    if unzip -l "$wheel" | grep "$1" >/dev/null; then
        printf '✅ %s\n' "$2"
    else
        printf '❌ %s\n' "$2"
        fail=1
    fi
}

for pkg in tlon_arena tlon_gitea tlon_foundation tlon_operations tlon_mail tlon_sandbox tlon_prototypes tlon_members tlosure tlon_server tlon_launcher; do
    check "$pkg/__init__.py" "wheel 含 $pkg 包"
done
check "tlon_operations/_locked_dependencies.py" "wheel 含锁定依赖指纹"
check "tlon_operations/runtime_identity.py" "wheel 含恢复构建身份实现"
check "tlon_gitea/execution_assets/Dockerfile" "wheel 含 Gitea 执行镜像配方"
check "tlon_gitea/execution_assets/git-credential-tlon" "wheel 含 Git 凭据适配器"
check "behavior.tlon" "wheel 含原型 DSL 数据文件"
check "tlon_members/skill_library/review-prototype/SKILL.md" "wheel 含显式原型评审指导"
check "tlon_foundation/resources/docs/README.md" "wheel 含作者文档目录"
check "tlon_foundation/resources/docs/reference/dsl-reference.md" "wheel 含实际 DSL 文档"
check "tlon_foundation/resources/docs/reference/operations-reference.md" "wheel 含实际 Operation 文档"
check "tlon_foundation/resources/stdlib/messages.tlon" "wheel 含纯消息标准模块"
check "tlon_foundation/resources/stdlib/authoring.tlon" "wheel 含普通起草标准模块"
check "tlon_foundation/resources/stdlib/conversation.tlon" "wheel 含普通对话标准模块"
check "tlon_foundation/resources/stdlib/context.tlon" "wheel 含连续上下文与边界交接模块"
check "tlon_foundation/resources/stdlib/agent.tlon" "wheel 含普通成员通信程序"
check "tlon_foundation/resources/stdlib/workflows.tlon" "wheel 含标准工作方式模块"
check "tlon_foundation/resources/stdlib/newspaper.tlon" "wheel 含普通报社刊期与分发模块"
check "tlon_prototypes/resources/examples/newspaper/modules/newspaper/main.tlon" "wheel 含来信报示例"
check "tlon_prototypes/resources/examples/social-newspaper/modules/social-newspaper/main.tlon" "wheel 含社会文摘报示例"
check "tlon_prototypes/resources/examples/standard-work/modules/work/methods.tlon" "wheel 含可组合标准工作示例"
check "tlon_prototypes/resources/examples/tool-reviewed-reply/modules/work/writing.tlon" "wheel 含工具核验回信示例"
check "tlon_prototypes/resources/examples/reviewed-reply/modules/work/writing.tlon" "wheel 含生成核验修订示例"
if uv run python - "$wheel" <<'PYCODE'
import json
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as archive:
    assert not any(name.startswith("tlon/") for name in archive.namelist()), "obsolete tlon package in wheel"
    prototype_roots = {name.rsplit("/", 1)[0] for name in archive.namelist()
                       if name.startswith("tlon_prototypes/builtin/p-") and name.endswith("/behavior.tlon")}
    assert prototype_roots == {
        "tlon_prototypes/builtin/p-dfb3a5ccdcf84d749c9d075182f12888",
        "tlon_prototypes/builtin/p-91142a0f8d3f4d30847af46a47f9ee9f",
        "tlon_prototypes/builtin/p-39c280594c5b4e4084ce8aad72e6b07f",
    }, "wheel must contain exactly the three supported builtin prototypes"
    for prototype in prototype_roots:
        assert prototype + "/modules/work/main.tlon" in archive.namelist(), prototype
        assert b":version 2" in archive.read(prototype + "/behavior.tlon"), prototype
    root = "tlon_server/runtime/initial_society/"
    manifest = json.loads(archive.read(root + "manifest.json"))
    members = manifest["members"]
    expected_keys = {"confucius", "leonardo-da-vinci", "michael-faraday",
                     "margaret-hamilton", "li-qingzhao"}
    assert len(members) == 5 and {m["key"] for m in members} == expected_keys
    expected_personas = {root + key + "/" + filename for key in expected_keys
                         for filename in ("IDENTITY.md", "SOUL.md", "RULES.md")}
    actual_personas = {name for name in archive.namelist()
                       if name.startswith(root) and name.endswith(".md")}
    assert actual_personas == expected_personas, "wheel must contain exactly 15 persona files"
    names = set(archive.namelist())
    for member in members:
        for filename in ("IDENTITY.md", "SOUL.md", "RULES.md"):
            path = root + member["key"] + "/" + filename
            assert path in names, f"missing packaged persona: {path}"
            assert archive.read(path).strip(), f"empty packaged persona: {path}"
print("✅ wheel 含初始社会清单与全部 15 份中文人格文件")
PYCODE
then
    :
else
    echo "❌ wheel 初始社会资源不完整"
    fail=1
fi
if [ "$bundle" -eq 1 ]; then
    check "tlon_server/webui_dist/index.html" "wheel 含 WebUI 静态资源"
fi

exit $fail
