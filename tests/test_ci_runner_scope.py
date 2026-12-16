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
        (("scripts/benchmark_git_hooks.py",), {"linux", "macos"}),
        (("templates/hooks/pre-push",), {"linux", "macos", "windows"}),
        (
            ("scripts/macos/install.sh", "scripts/windows/setup.cmd"),
            {"linux", "macos", "windows"},
        ),
        (("scripts/readiness_scan.py",), {"linux", "macos", "windows"}),
        (("scripts/manage_git_hooks.py",), {"linux", "macos", "windows"}),
        (("pyproject.toml",), {"linux", "macos", "windows"}),
        (("docs/releases/v1.0.0.md",), {"linux", "macos", "windows"}),
        (("docs/new-config.yaml",), {"linux", "macos", "windows"}),
        (("new-unclassified-file",), {"linux", "macos", "windows"}),
    ],
)
def test_platform_selection_from_event_diff(history, paths, expected):
    repo, git, base = history
    for name in paths:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture change\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "change")
    result = run_scope(repo, base, git("rev-parse", "HEAD"))
    assert set(result) == {"linux", "macos", "windows"}
    assert {
        runner for runner, enabled in result.items() if enabled == "true"
    } == expected


def test_renaming_code_to_a_doc_still_tests_both_platforms(history):
    repo, git, base = history
    git("mv", "common.py", "renamed.md")
    git("commit", "-qm", "rename")
    assert set(run_scope(repo, base, git("rev-parse", "HEAD")).values()) == {"true"}


@pytest.mark.parametrize("base", ["", "0" * 40, "a" * 40])
def test_unverified_comparison_runs_all_platforms(history, base):
    repo, git, _ = history
    assert set(run_scope(repo, base, git("rev-parse", "HEAD")).values()) == {"true"}


def test_a_different_checkout_does_not_skip_any_runner(history):
    repo, git, base = history
    (repo / "README.md").write_text("a later commit\n", encoding="utf-8")
    git("commit", "-qam", "change")
    assert set(run_scope(repo, base, base).values()) == {"true"}
