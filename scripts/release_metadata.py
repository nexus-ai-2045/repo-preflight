"""このリポジトリの版、変更履歴、リリースノートとREADMEをそろえる。"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import re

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


def sync_readme(root: Path, version: str | None = None, *, write: bool = False) -> str:
    expected = release_line(root, version)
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
    if entry[0] != expected:
        if not write:
            raise SystemExit(
                "python scripts/release_metadata.py --write でREADMEの版を更新してください。"
            )
        updated = content[: entry.start()] + expected + content[entry.end() :]
        readme.write_bytes(updated.encode("utf-8"))
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="公開する版と照合する")
    parser.add_argument(
        "--write", action="store_true", help="READMEの版の行だけを更新する"
    )
    args = parser.parse_args()
    print(sync_readme(ROOT, args.version, write=args.write))
