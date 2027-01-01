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


def required_documents(root: Path) -> list[str]:
    tree = ast.parse((root / "scripts/readiness_scan.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "REQUIRED"
            for target in node.targets
        ):
            return list(ast.literal_eval(node.value))
    raise SystemExit("scripts/readiness_scan.py の REQUIRED を読めません。")


def ci_python_versions(root: Path) -> dict[str, str]:
    """CIの各OSで使うPythonの版を、READMEに書く形で返す。"""
    text = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    found: dict[str, set[str]] = {}
    for job in re.split(r"(?m)^  (?=[\w-]+:[ \t]*$)", text):
        runner = re.search(r"(?m)^    runs-on:[ \t]*([a-z]+)-", job)
        versions = re.findall(r'python-version:[ \t]*"(\d+\.\d+)"', job)
        if runner and versions:
            found.setdefault(runner[1], set()).update(versions)
    if set(found) != {"ubuntu", "windows", "macos"}:
        raise SystemExit(
            "ci.yml のOSとPythonの版を読めません。OSを増減したときは"
            "READMEの説明とこの検査を直してください。"
        )
    return {
        system: "・".join(
            sorted(versions, key=lambda v: tuple(int(n) for n in v.split(".")))
        )
        for system, versions in found.items()
    }


def readme_facts(root: Path) -> list[tuple[str, str, str]]:
    """(呼び名, READMEで1か所だけ一致する正規表現, 元データから決まる値)"""
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    python = re.fullmatch(r">=(\d+\.\d+)", project["requires-python"])
    if not python:
        raise SystemExit("pyproject.toml の requires-python を読めません。")
    images = project["optional-dependencies"]["images"]
    pillow = re.fullmatch(
        r"Pillow>=(\d+),<(\d+); python_version >= '(\d+\.\d+)'",
        next((item for item in images if item.startswith("Pillow")), ""),
    )
    if not pillow or int(pillow[2]) != int(pillow[1]) + 1:
        raise SystemExit("pyproject.toml の Pillow の範囲を読めません。")
    documents = "、".join(f"`{name}`" for name in required_documents(root))
    versions = ci_python_versions(root)
    return [
        ("対応するPython", r"(?<=GitとPython )[\d.]+(?=以上が必要です)", python[1]),
        (
            "Pillowの条件",
            r"(?<=Pillowを使う検査はPython )[\d.]+以上とPillow \d+系(?=が必要です)",
            f"{pillow[3]}以上とPillow {pillow[1]}系",
        ),
        ("必須の文書", r"(?<=\*\*必須の文書\*\*（)[^（）\r\n]*(?=）)", documents),
        ("CIのUbuntu", r"(?<=Ubuntu（Python )[\d.・]+(?=）)", versions["ubuntu"]),
        ("CIのWindows", r"(?<=Windows（Python )[\d.・]+(?=）)", versions["windows"]),
        ("CIのmacOS", r"(?<=macOS（Python )[\d.・]+(?=）)", versions["macos"]),
        ("最も古いPython", r"(?<=Python )[\d.]+(?= 専用の依存)", python[1]),
    ]


def sync_readme(root: Path, version: str | None = None, *, write: bool = False) -> str:
    expected = release_line(root, version)
    facts = readme_facts(root)
    readme = root / "README.md"
    content = readme.read_bytes().decode("utf-8")
    intro = content.partition("\n## ")[0]
    entry = re.search(r"(?m)^\[\*\*v[^\r\n]+", intro)
    if (
        not entry
        or content.count("[**v") != 1
        or any(mark in intro[: entry.start()] for mark in ("<!--", "```", "~~~"))
    ):
        raise SystemExit("README.md 冒頭にリリースへのリンクを1行置いてください。")
    updated = content[: entry.start()] + expected + content[entry.end() :]
    stale = ["版"] if updated != content else []
    for label, pattern, value in facts:
        matches = list(re.finditer(pattern, updated))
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


def review_candidates(readme: str, changed: list[str]) -> list[str]:
    """READMEが案内している先のうち、READMEを変えずに変わったファイル。"""
    if "README.md" in changed:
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


def changed_files(root: Path, base_ref: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "-z", "--end-of-options", base_ref, "--"],
        cwd=root,
        capture_output=True,
    )
    if result.returncode:
        raise SystemExit("--base-ref の比較元を読めません。")
    return [name for name in result.stdout.decode("utf-8").split("\0") if name]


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
        candidates = review_candidates(
            (ROOT / "README.md").read_text(encoding="utf-8"),
            changed_files(ROOT, args.base_ref),
        )
        if candidates:
            notice = "READMEの説明文の見直し候補です（止めません）: " + "、".join(
                candidates
            )
            if os.environ.get("GITHUB_ACTIONS") == "true":
                notice = "::notice file=README.md::" + notice
            print(notice)
