"""READMEのうち、元データから決まる部分をそろえる。

版・日付・対応Python・Pillow・必須文書・CIの構成は --write で書き直し、ずれていれば
止める。説明文は書き換えず、--base-ref からの変更に合わせた見直しの候補を知らせる。
"""

from __future__ import annotations

import argparse
import ast
from datetime import date
import os
from pathlib import Path
import re
import subprocess

try:
    import tomllib
except ImportError:
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]


def release_line(root: Path, expected: str | None) -> str:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or (
        expected is not None and version != expected
    ):
        raise SystemExit("pyproject.toml の版を確認してください。")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = next(
        (
            h.strip()
            for h in re.findall(r"(?m)^##[ \t]+(.+)$", changelog)
            if h.strip() not in {"未リリース", "Unreleased"}
        ),
        "",
    )
    latest = re.fullmatch(r"(\S+) - (\d{4}-\d{2}-\d{2})", heading)
    if not latest or latest[1] != version:
        raise SystemExit("CHANGELOG.md の先頭のリリースと版が一致しません。")
    released = date.fromisoformat(latest[2])
    path = f"docs/releases/v{version}.md"
    with (root / path).open(encoding="utf-8") as stream:
        title = stream.readline().strip()
    prefix = f"# {version} "
    if not title.startswith(prefix):
        raise SystemExit("リリースノートの見出しと版が一致しません。")
    summary = title[len(prefix) :].removeprefix("— ").strip()
    if not summary:
        raise SystemExit("リリースノートの見出しに変更内容が必要です。")
    return f"[**v{version}**]({path}) · {released} · {summary}"


RELEASE_ENTRY = r"(?m)^\[\*\*v[^\r\n]+"
# 元データから書く値の場所。README の中で1か所だけに一致させる
FACT_PATTERNS = {
    "対応するPython": r"(?<=GitとPython )[\d.]+(?=以上が必要です)",
    "Pillowの条件": r"(?<=Pillowを使う検査はPython )[\d.]+以上とPillow \d+系(?=が必要です)",
    "必須の文書": r"(?<=\*\*必須の文書\*\*（)[^（）\r\n]*(?=）)",
    "CIのUbuntu": r"(?<=Ubuntu（Python )[\d.・]+(?=）)",
    "CIのWindows": r"(?<=Windows（Python )[\d.・]+(?=）)",
    "CIのmacOS": r"(?<=macOS（Python )[\d.・]+(?=）)",
    "最も古いPython": r"(?<=Python )[\d.]+(?= 専用の依存)",
}


def required_documents(root: Path) -> list[str]:
    tree = ast.parse((root / "scripts/readiness_scan.py").read_text(encoding="utf-8"))
    writes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
        and node.id == "REQUIRED"
        and isinstance(node.ctx, ast.Store)
    ]
    for node in tree.body:
        if len(writes) == 1 and isinstance(node, ast.Assign) and writes == node.targets:
            return list(ast.literal_eval(node.value))
    raise SystemExit("scripts/readiness_scan.py の REQUIRED を読めません。")


def ci_python_versions(root: Path) -> dict[str, str]:
    """CIの各OSで使うPythonの版を、READMEに書く形で返す。

    読めない版やOSが1つでもあれば、読めた分だけで答えずに止める。
    """
    text = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)(?:^|[ \t])#.*$", "", text)
    found: dict[str, set[str]] = {}
    unreadable = False
    jobs = text.partition("\njobs:")[2]
    for job in re.split(r"(?m)^  (?=[\w-]+:[ \t]*$)", jobs)[1:]:
        runners = re.findall(r"(?m)^    runs-on:[ \t]*(.*?)[ \t]*$", job)
        system = re.fullmatch(
            r"(ubuntu|windows|macos)-[\w.-]+", runners[0] if len(runners) == 1 else ""
        )
        if not system:
            unreadable = True
            continue
        for value in re.findall(r"(?m)python-version:[ \t]*(.*?)[ \t]*$", job):
            version = re.fullmatch(r"([\"'])(\d+\.\d+)\1", value)
            if version:
                found.setdefault(system[1], set()).add(version[2])
            elif value != "${{ matrix.python-version }}":
                unreadable = True
    if unreadable or set(found) != {"ubuntu", "windows", "macos"}:
        raise SystemExit(
            "ci.yml のOSとPythonの版を読めません。書き方を変えたときやOSを増減した"
            "ときは、READMEの説明と scripts/release_metadata.py も直してください。"
        )
    return {
        system: "・".join(
            sorted(versions, key=lambda v: tuple(int(n) for n in v.split(".")))
        )
        for system, versions in found.items()
    }


def readme_facts(root: Path) -> dict[str, str]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    python = re.fullmatch(r">=(\d+\.\d+)", project["requires-python"])
    if not python:
        raise SystemExit("pyproject.toml の requires-python を読めません。")
    ranges = {
        item
        for extra in project["optional-dependencies"].values()
        for item in extra
        if item.startswith("Pillow")
    }
    pillow = re.fullmatch(
        r"Pillow>=(\d+),<(\d+); python_version >= '(\d+\.\d+)'",
        ranges.pop() if len(ranges) == 1 else "",
    )
    if not pillow or int(pillow[2]) != int(pillow[1]) + 1:
        raise SystemExit("pyproject.toml の Pillow の範囲を1つに読み取れません。")
    versions = ci_python_versions(root)
    return {
        "対応するPython": python[1],
        "Pillowの条件": f"{pillow[3]}以上とPillow {pillow[1]}系",
        "必須の文書": "、".join(f"`{name}`" for name in required_documents(root)),
        "CIのUbuntu": versions["ubuntu"],
        "CIのWindows": versions["windows"],
        "CIのmacOS": versions["macos"],
        "最も古いPython": python[1],
    }


def sync_readme(root: Path, version: str | None = None, *, write: bool = False) -> str:
    expected = release_line(root, version)
    facts = readme_facts(root)
    readme = root / "README.md"
    content = readme.read_bytes().decode("utf-8")
    intro = content.partition("\n## ")[0]
    entry = re.search(RELEASE_ENTRY, intro)
    if (
        not entry
        or content.count("[**v") != 1
        or any(mark in intro[: entry.start()] for mark in ("<!--", "```", "~~~"))
    ):
        raise SystemExit("README.md 冒頭にリリースへのリンクを1行置いてください。")
    updated = content[: entry.start()] + expected + content[entry.end() :]
    stale = ["版"] if updated != content else []
    for label, value in facts.items():
        matches = list(re.finditer(FACT_PATTERNS[label], updated))
        if len(matches) != 1:
            raise SystemExit(
                f"README.md の「{label}」の文が{len(matches)}か所あります。1か所にするか、"
                "文の形を変えたときは scripts/release_metadata.py も直してください。"
            )
        match = matches[0]
        if match[0] != value:
            stale.append(label)
            updated = updated[: match.start()] + value + updated[match.end() :]
    if stale and not write:
        raise SystemExit(
            f"README.md が元データとずれています（{'、'.join(stale)}）。"
            "python scripts/release_metadata.py --write で更新してください。"
        )
    if stale:
        readme.write_bytes(updated.encode("utf-8"))
    return expected


def prose(readme: str) -> str:
    """自動で書く値を除いた README。"""
    for pattern in (RELEASE_ENTRY, *FACT_PATTERNS.values()):
        readme = re.sub(pattern, "", readme)
    return readme


def review_candidates(readme: str, before: str, changed: list[str]) -> list[str]:
    """READMEが案内している先のうち、説明文を変えずに変わったファイル。"""
    if prose(readme) != prose(before):
        return []
    # 変更のたびに増える一覧とライセンスは、説明文の見直しにつながらない
    linked = set(re.findall(r"\]\(([^)#:\s]+)", readme)) - {
        "CHANGELOG.md",
        "LICENSE",
        "docs/adr/README.md",
    }
    # 入口のスクリプトは、同じ名前で始まる部品に分かれていることがある
    commands = tuple(
        name[: -len(".py")] for name in re.findall(r"scripts/\w+\.py", readme)
    )
    return sorted(
        name
        for name in changed
        if (name in linked and not name.startswith("docs/releases/"))
        or (name.endswith(".py") and name.startswith(commands))
    )


def git_output(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True)
    if result.returncode:
        raise SystemExit("--base-ref の比較元を読めません。")
    return result.stdout.decode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", help="公開する版と照合する")
    parser.add_argument(
        "--write", action="store_true", help="READMEの元データから決まる部分を更新する"
    )
    parser.add_argument(
        "--base-ref", help="この版からの変更で、説明文の見直しが要りそうな物を知らせる"
    )
    args = parser.parse_args()
    print(sync_readme(ROOT, args.version, write=args.write))
    if args.base_ref:
        changed = git_output(
            ROOT, "diff", "--name-only", "-z", "--end-of-options", args.base_ref, "--"
        )
        candidates = review_candidates(
            (ROOT / "README.md").read_bytes().decode("utf-8"),
            git_output(ROOT, "show", "--end-of-options", f"{args.base_ref}:README.md"),
            [name for name in changed.split("\0") if name],
        )
        if candidates:
            notice = "READMEの説明文の見直し候補です（止めません）: " + "、".join(
                candidates
            )
            if os.environ.get("GITHUB_ACTIONS") == "true":
                notice = "::notice file=README.md::" + notice
            print(notice)
