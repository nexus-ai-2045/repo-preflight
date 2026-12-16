"""CIのOS選択を、ワークフローと実際のGit差分で確認する。"""

import os
from unittest.mock import patch
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_runner_scope


@pytest.fixture
def history(tmp_path):

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=tmp_path, text=True, stderr=subprocess.PIPE
        ).strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "README.md").write_text("# Fixture\n", encoding="utf-8")
    (tmp_path / "common.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1"\n')
    git("add", ".")
    git("commit", "-qm", "root")
    base = git("rev-parse", "HEAD")
    return tmp_path, git, base


def run_scope(repo, base, head):
    output = repo.parent / "outputs.txt"
    output.write_text("", encoding="utf-8")
    with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
        assert (
            ci_runner_scope.main(["--repo", str(repo), "--base", base, "--head", head])
            == 0
        )
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


@pytest.mark.parametrize(
    "paths,expected",
    [
        (("README.md", "docs/git-hooks.md"), set()),
        (("docs/cli-reference.md",), {"linux"}),
        (("scripts/windows/install.ps1", "README.md"), {"linux", "windows"}),
        (("scripts/install.PS1", "scripts/readiness_scan.py"), {"linux", "windows"}),
        (("tests/windows/test_paths.py",), {"linux", "windows"}),
        (("tests/macos/test_hooks.py", "CHANGELOG.md"), {"linux", "macos"}),
        (("scripts/install_runtime_skills.py",), {"linux", "windows"}),
        (("scripts/readiness_scan_identity.py",), {"linux", "windows"}),
        (("tests/test_readiness_scan.py",), {"linux", "windows"}),
        (("scripts/manage_git_hooks.py",), {"linux", "macos"}),
        (("scripts/publish_guard_hook.py",), {"linux", "windows"}),
        (("references/gitleaks-pins.json",), {"linux", "macos", "windows"}),
        (("docs/releases/windows-notes.md",), {"linux"}),
        (("scripts/benchmark_git_hooks.py",), {"linux", "macos"}),
        (("templates/hooks/pre-push",), {"linux", "macos", "windows"}),
        (
            ("scripts/macos/install.sh", "scripts/windows/setup.cmd"),
            {"linux", "macos", "windows"},
        ),
        (("scripts/readiness_scan.py",), {"linux"}),
        (("pyproject.toml",), {"linux"}),
        (("docs/releases/v1.0.0.md",), {"linux"}),
        (("docs/new-config.yaml",), {"linux"}),
        (("new-unclassified-file",), {"linux"}),
        (
            ("pyproject.toml", "README.md", "CHANGELOG.md", "docs/releases/v0.15.0.md"),
            {"linux"},
        ),
    ],
)
def test_platform_selection_from_event_diff(history, paths, expected):
    repo, git, base = history
    for name in paths:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name == "pyproject.toml":
            path.write_text('[project]\nversion = "0.2"\n')
        else:
            path.write_text("fixture change\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "change")
    result = run_scope(repo, base, git("rev-parse", "HEAD"))
    assert set(result) == {"linux", "macos", "windows"}
    assert {
        runner for runner, enabled in result.items() if enabled == "true"
    } == expected


def test_renaming_code_to_a_doc_still_runs_ubuntu(history):
    repo, git, base = history
    git("mv", "common.py", "renamed.md")
    git("commit", "-qm", "rename")
    assert run_scope(repo, base, git("rev-parse", "HEAD")) == {
        "linux": "true",
        "macos": "false",
        "windows": "false",
    }


def test_moving_between_platforms_tests_the_old_and_new_locations(history):
    repo, git, _ = history
    for os_name in ("macos", "windows"):
        (repo / "scripts" / os_name).mkdir(parents=True)
    git("mv", "common.py", "scripts/windows/install.py")
    git("commit", "-qm", "Windows")
    base = git("rev-parse", "HEAD")
    git("mv", "scripts/windows/install.py", "scripts/macos/install.py")
    git("commit", "-qm", "macOS")
    assert set(run_scope(repo, base, git("rev-parse", "HEAD")).values()) == {"true"}


@pytest.mark.parametrize(
    "marker",
    ["python_version < '3.10'", "python_version in '3.9'", "'3.10' > python_version"],
)
def test_only_changed_platform_dependencies_add_runners(history, marker):
    repo, git, base = history
    path = repo / "pyproject.toml"
    path.write_text(f"""[project]
version = "1.0"
dependencies = ["helper==1; {marker}", "common==1"]
""")
    git("add", ".")
    git("commit", "-qm", "support Python 3.9")
    first = git("rev-parse", "HEAD")
    assert run_scope(repo, base, first)["macos"] == "true"
    path.write_text(path.read_text().replace("common==1", "common==2"))
    git("commit", "-qam", "common dependency")
    second = git("rev-parse", "HEAD")
    assert run_scope(repo, first, second)["macos"] == "false"
    path.write_text(path.read_text().replace(marker, "sys_platform == 'win32'"))
    git("commit", "-qam", "replace native dependency")
    assert set(run_scope(repo, second, git("rev-parse", "HEAD")).values()) == {"true"}


def test_adding_an_existing_media_dependency_to_the_test_extra(history):
    repo, git, _ = history
    path = repo / "pyproject.toml"
    requirement = """["helper==1; python_version < '3.10'"]"""
    base = (
        path.read_text() + f"[project.optional-dependencies]\nmedia = {requirement}\n"
    )
    path.write_text(base)
    git("commit", "-qam", "media only")
    before = git("rev-parse", "HEAD")
    path.write_text(base + f"test = {requirement}\n")
    git("commit", "-qam", "also test")
    assert run_scope(repo, before, git("rev-parse", "HEAD"))["macos"] == "true"


@pytest.mark.parametrize("base", ["", "0" * 40, "a" * 40])
def test_unverified_comparison_runs_all_platforms(history, base):
    repo, git, _ = history
    assert set(run_scope(repo, base, git("rev-parse", "HEAD")).values()) == {"true"}


def test_a_different_checkout_does_not_skip_any_runner(history):
    repo, git, base = history
    (repo / "README.md").write_text("a later commit\n", encoding="utf-8")
    git("commit", "-qam", "change")
    assert set(run_scope(repo, base, base).values()) == {"true"}
