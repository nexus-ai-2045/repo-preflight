"""CI のイベントが示す差分から、必要なテストランナーを選ぶ。"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ALL_RUNNERS = frozenset({"linux", "macos", "windows"})
PROSE_FILES = frozenset(
    {"README.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md"}
)

CLI_GUIDES = frozenset({"docs/cli-reference.md", "docs/runtime-support.md"})
POSIX_HOOK_FILES = frozenset(
    {
        "scripts/benchmark_git_hooks.py",
        "tests/test_benchmark_git_hooks.py",
    }
)


def runners_for(paths: list[str]) -> set[str]:
    runners = set()
    for path in paths:
        suffix = PurePosixPath(path).suffix.lower()
        if path in CLI_GUIDES:
            runners.add("linux")
            continue
        if path in PROSE_FILES or (
            path.startswith("docs/")
            and suffix == ".md"
            and not path.startswith("docs/releases/")
        ):
            continue
        if path in POSIX_HOOK_FILES or path.startswith(
            ("scripts/macos/", "tests/macos/")
        ):
            runners.update(("linux", "macos"))
        elif path.startswith(("scripts/windows/", "tests/windows/")) or (
            path.startswith("scripts/") and suffix in {".ps1", ".cmd", ".bat"}
        ):
            runners.update(("linux", "windows"))
        else:
            return set(ALL_RUNNERS)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args(argv)
    paths = event_paths(args.repo, args.base, args.head)
    runners = ALL_RUNNERS if paths is None else runners_for(paths)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name in sorted(ALL_RUNNERS):
            print(f"{name}={str(name in runners).lower()}", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# runner-selection shared code verification
