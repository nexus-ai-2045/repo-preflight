#!/usr/bin/env python3
"""pre-push 用：送る commit の基準値ファイルが全件 0 かを確かめる。

ファイルが無いか、0 でない件数があれば push を止める（ADR-0029）。
検査（readiness_scan.py）は回さないので速い。全履歴の判定は CI の preflight-gate が行う。

標準入力は git の pre-push と同じ「local_ref local_sha remote_ref remote_sha」の行。
枝の削除とタグは見ない。件数だけを扱い、指摘の中身は出さない。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.version_info < (3, 9):  # noqa: UP036 - Mac 標準より古い版では理由を出して止める
    sys.stderr.write("Python 3.9 以上が要ります。push を止めます\n")
    raise SystemExit(1)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preflight_ratchet import (  # noqa: E402
    DEFAULT_BASELINE,
    RatchetError,
    read_baseline_at_ref,
)


def _is_zero(sha: str) -> bool:
    return bool(sha) and set(sha) == {"0"}


def check(repo: Path, lines: list[str], rel: str) -> list[str]:
    """止める理由の一覧（空なら通す）。"""
    problems: list[str] = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, _remote_sha = parts
        if _is_zero(local_sha) or not remote_ref.startswith("refs/heads/"):
            continue
        pushed = read_baseline_at_ref(repo, local_sha, rel)
        if pushed is None:
            problems.append(
                f"基準値ファイル（{rel}）が無いので push を止めます（{remote_ref}）"
            )
            continue
        nonzero = [f"{name}: {count}" for name, count in pushed.items() if count]
        if nonzero:
            problems.append(
                f"基準値に 0 でない件数があるので push を止めます（{remote_ref}）："
                + "、".join(nonzero)
                + "。指摘を直し、基準値を全件 0 にしてください"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument(
        "--remote", required=True, help="互換のため受け取るだけ。判定は変わらない"
    )
    parser.add_argument("--baseline", default=DEFAULT_BASELINE)
    args = parser.parse_args(argv)
    try:
        problems = check(
            args.repo.resolve(),
            sys.stdin.read().splitlines(),
            args.baseline,
        )
    except RatchetError as exc:
        problems = [f"基準値を読めないので push を止めます（{exc}）"]
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
