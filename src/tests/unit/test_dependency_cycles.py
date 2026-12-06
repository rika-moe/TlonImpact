import subprocess
import sys
from pathlib import Path

CHECK = Path(__file__).resolve().parents[3] / "scripts/check_dependency_cycles.py"


def run_check(root: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    packages = sorted({path.split("/")[0] for path in files})
    (root / "pyproject.toml").write_text(
        f"[tool.importlinter]\nroot_packages = {packages!r}\n", encoding="utf-8"
    )
    for package in packages:
        directory = root / "src" / package
        directory.mkdir(parents=True)
        (directory / "__init__.py").touch()
    for name, content in files.items():
        (root / "src" / name).write_text(content, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(CHECK)], cwd=root, capture_output=True, text=True, check=False
    )


def test_module_cycle_reports_initializer_type_only_and_local_imports(tmp_path: Path) -> None:
    result = run_check(
        tmp_path,
        {
            "alpha/__init__.py": "import alpha.one\n",
            "alpha/one.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from . import two\n",
            "alpha/two.py": "def later():\n    import alpha\n",
        },
    )
    assert result.returncode == 1, result.stderr
    assert "Module cycle: alpha -> alpha.one -> alpha.two -> alpha" in result.stdout
    for name, line in [("__init__", 1), ("one", 3), ("two", 2)]:
        assert f"{Path('src', 'alpha', name + '.py')}:{line}" in result.stdout
    assert "Package cycle:" not in result.stdout


def test_package_cycle_without_module_cycle(tmp_path: Path) -> None:
    result = run_check(
        tmp_path,
        {
            "alpha/source.py": "import beta.target\n",
            "alpha/target.py": "",
            "beta/source.py": "\nimport alpha.target\n",
            "beta/target.py": "",
        },
    )
    assert result.returncode == 1, result.stderr
    assert "Package cycle: alpha -> beta -> alpha" in result.stdout
    assert "Module cycle:" not in result.stdout
    for source, target, line in [("alpha", "beta", 1), ("beta", "alpha", 2)]:
        location = Path("src", source, "source.py")
        assert f"{source}.source -> {target}.target  {location}:{line}" in result.stdout


def test_one_way_dependencies_pass(tmp_path: Path) -> None:
    result = run_check(tmp_path, {"alpha/one.py": "import beta.two\n", "beta/two.py": ""})
    assert result.returncode == 0, result.stderr
    assert "4 modules or 2 root packages" in result.stdout
