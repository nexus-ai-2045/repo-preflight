"""CI のイベントが示す差分から、必要なテストランナーを選ぶ。"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

try:
    import tomllib
except ImportError:
    import tomli as tomllib

OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ALL_RUNNERS = frozenset({"linux", "macos", "windows"})
PROSE_FILES = frozenset(
    {"README.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md"}
)

CLI_GUIDES = frozenset({"docs/cli-reference.md", "docs/runtime-support.md"})
MACOS_FILES = {
    "scripts/benchmark_git_hooks.py",
    "scripts/manage_git_hooks.py",
    "scripts/mp4_identity.py",
    "scripts/run_git_hook.py",
    "tests/test_benchmark_git_hooks.py",
    "tests/test_commit_hook_templates.py",
    "tests/test_manage_git_hooks.py",
}
WINDOWS_FILES = {
    ".gitattributes",
    "scripts/install_runtime_skills.py",
    "scripts/publish_guard_hook.py",
    "scripts/readiness_scan_identity.py",
    "tests/test_adv_eol.py",
    "tests/test_cli_utf8_stdio.py",
    "tests/test_font_reader_platform_pin.py",
    "tests/test_readiness_scan.py",
    "tests/test_runtime_deployment.py",
}
SHARED_NATIVE_FILES = {
    ".github/workflows/ci.yml",
    "references/gitleaks-pins.json",
    "scripts/install_pinned_gitleaks.py",
    "scripts/media_identity.py",
    "tests/test_hook_pin_isolation.py",
}


def runners_for(paths: list[str]) -> set[str]:
    """Ubuntuを基本に、各OS固有のファイルが必要とする環境を合算する。"""
    runners = set()
    for path in paths:
        suffix = PurePosixPath(path).suffix.lower()
        if path in PROSE_FILES or (
            path not in CLI_GUIDES
            and path.startswith("docs/")
            and suffix == ".md"
            and not path.startswith("docs/releases/")
        ):
            continue
        runners.add("linux")
        if suffix == ".md":
            continue
        if path in SHARED_NATIVE_FILES or path.startswith("templates/hooks/"):
            return set(ALL_RUNNERS)
        parts = set(re.split(r"[/_.-]", path.lower()))
        if (
            path in MACOS_FILES
            or parts & {"macos", "darwin"}
            or suffix in {".command", ".applescript", ".plist", ".zsh"}
        ):
            runners.add("macos")
        if (
            path in WINDOWS_FILES
            or parts & {"windows", "win32"}
            or suffix in {".ps1", ".psm1", ".psd1", ".cmd", ".bat"}
        ):
            runners.add("windows")
    return runners


def event_paths(repo: Path, base: str, head: str) -> list[str] | None:
    if not all(OID.fullmatch(oid) and oid.strip("0") for oid in (base, head)):
        return None

    def git(*args: str) -> bytes:
        return subprocess.check_output(
            ["git", "--no-replace-objects", *args], cwd=repo, stderr=subprocess.PIPE
        )

    try:
        if git("rev-parse", "HEAD").strip() != head.encode("ascii"):
            return None
        if git("rev-parse", "--is-shallow-repository").strip() != b"false":
            return None
        git("merge-base", "--is-ancestor", base, head)
        names = git("diff", "--no-renames", "--name-only", "-z", base, head, "--")
        return [name.decode("utf-8") for name in names.split(b"\0") if name]
    except (OSError, UnicodeError, subprocess.CalledProcessError):
        return None


def marker_runners(condition: str, extra: str) -> set[str]:
    from packaging.markers import Marker

    marker = Marker(condition)
    if "python_full_version" in condition or "platform_release" in condition:
        return set(ALL_RUNNERS)

    def applies(system, version, platform, machine):
        return marker.evaluate(
            {
                "extra": extra,
                "python_version": version,
                "sys_platform": platform,
                "platform_system": system,
                "platform_machine": machine,
                "os_name": "nt" if platform == "win32" else "posix",
            }
        )

    native = set()
    linux_313 = applies("Linux", "3.13", "linux", "x86_64")
    if applies("Windows", "3.13", "win32", "AMD64") != linux_313:
        native.add("windows")
    macos = applies("Darwin", "3.9", "darwin", "arm64")
    if macos != applies("Linux", "3.9", "linux", "x86_64") or (
        macos and not (linux_313 or applies("Linux", "3.11", "linux", "x86_64"))
    ):
        native.add("macos")
    return native


def dependency_runners(repo: Path, base: str, head: str) -> set[str]:
    """追加・削除した依存条件を見る。Python 3.9 の実行機は macOS だけ。"""

    def requirements(ref: str):
        raw = subprocess.check_output(
            ["git", "--no-replace-objects", "show", f"{ref}:pyproject.toml"],
            cwd=repo,
            stderr=subprocess.PIPE,
        )
        data = tomllib.loads(raw.decode("utf-8"))
        project = data["project"]
        groups = [
            (None, data.get("build-system", {}).get("requires", [])),
            ("", project.get("dependencies", [])),
            *project.get("optional-dependencies", {}).items(),
        ]
        packages = {(group, item) for group, items in groups for item in items}
        return project.get("requires-python"), packages

    try:
        old_python, before = requirements(base)
        new_python, after = requirements(head)
        runners = {"macos"} if old_python != new_python else set()
        for group, requirement in before ^ after:
            condition = requirement.partition(";")[2].strip()
            if condition:
                runners.update(marker_runners(condition, group or ""))
        return runners
    except (
        AttributeError,
        ImportError,
        KeyError,
        TypeError,
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ):
        return set(ALL_RUNNERS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args(argv)
    paths = event_paths(args.repo, args.base, args.head)
    runners = set(ALL_RUNNERS) if paths is None else runners_for(paths)
    if paths and "pyproject.toml" in paths:
        runners.update(dependency_runners(args.repo, args.base, args.head))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name in sorted(ALL_RUNNERS):
            print(f"{name}={str(name in runners).lower()}", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
