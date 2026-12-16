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


def release_line(expected: str | None) -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or (
        expected is not None and version != expected
    ):
        raise SystemExit("pyproject.toml の版を確認してください。")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    latest = re.search(r"(?m)^## (\S+) - (\d{4}-\d{2}-\d{2})[ \t]*$", changelog)
    if not latest or latest[1] != version:
        raise SystemExit("CHANGELOG.md の先頭のリリースと版が一致しません。")
    released = date.fromisoformat(latest[2])
    path = f"docs/releases/v{version}.md"
    with (ROOT / path).open(encoding="utf-8") as stream:
        title = stream.readline().strip()
    prefix = f"# {version} "
    if not title.startswith(prefix):
        raise SystemExit("リリースノートの見出しと版が一致しません。")
    summary = title[len(prefix) :].removeprefix("— ").strip()
    if not summary:
        raise SystemExit("リリースノートの見出しに変更内容が必要です。")
    return f"[**v{version}**]({path}) · {released} · {summary}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="公開する版と照合する")
    parser.add_argument(
        "--write", action="store_true", help="READMEの版の行だけを更新する"
    )
    args = parser.parse_args()
    expected = release_line(args.version)
    readme = ROOT / "README.md"
    content = readme.read_bytes().decode("utf-8")
    lines = [line for line in content.splitlines() if line.startswith("[**v")]
    if len(lines) != 1 or lines[0] not in content.partition("\n## ")[0]:
        raise SystemExit("README.md 冒頭にリリースへのリンクを1行置いてください。")
    if lines[0] != expected:
        if not args.write:
            raise SystemExit(
                "python scripts/release_metadata.py --write でREADMEの版を更新してください。"
            )
        readme.write_bytes(content.replace(lines[0], expected, 1).encode("utf-8"))
    print(expected)


if __name__ == "__main__":
    main()
