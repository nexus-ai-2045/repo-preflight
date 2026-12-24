#!/usr/bin/env python3
"""repo-preflight の検査結果を判定する（CI ゲート用）。

readiness_scan.py を検査モードで実行し、自動検査ごとの指摘件数を数える。

- 指摘が1件でもあれば `blocked`（exit 1）
- 基準値ファイルに 0 でない件数があれば `blocked`（exit 1）。既存の指摘の免除には使えない。
- 検査そのものが失敗した（tool_error）ときは exit 2。

件数だけを扱い、指摘の中身（path・secret）は出力しない。
基準値ファイルは全件 0 だけを受け付ける（ADR-0029）。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import sys
from pathlib import Path

SCHEMA = "repo-preflight.ratchet/v1"
BASELINE_SCHEMA = "repo-preflight.ratchet-baseline/v1"
DEFAULT_BASELINE = ".repo-preflight/ratchet-baseline.json"
SCAN_SCRIPT = Path(__file__).resolve().parent / "readiness_scan.py"

# readiness_scan.py が status の判定に使う自動検査（base_ref なしの全体検査）。
# 指摘件数を持つ検査はその件数、持たない検査は fail / unknown を 1 件と数える。
RATCHET_CHECKS = (
    "clean_worktree",
    "required_documents",
    "secret_scan",
    "personal_path_scan",
    "commit_identity",
    "dependency_configuration",
    "ci_configuration",
    "origin",
    "repository_consistency",
)


class RatchetError(Exception):
    """基準値や検査結果を読めない。判定に使わず exit 2 にする。"""


class AttributionBlocked(RatchetError):
    """検出済みの名義違反。件数の基準値では免除しない。"""


def count_findings(name: str, check: dict) -> int:
    status = check.get("status")
    if status == "tool_error":
        raise RatchetError(f"{name}: tool_error")
    if name == "secret_scan":
        count = check.get("finding_count", 0)
    elif name == "personal_path_scan":
        count = len(check.get("files", [])) + len(check.get("unscanned_files", []))
    elif name == "required_documents":
        count = len(check.get("missing", [])) + len(check.get("invalid", []))
    elif name == "repository_consistency":
        count = check.get("finding_count", 0)
    elif name == "commit_identity":
        count = check.get("mismatch_count", 0)
    else:
        count = 0
    if not isinstance(count, int) or count < 0:
        raise RatchetError(f"{name}: invalid count")
    # 件数欄が 0 でも fail / unknown なら 1 件として数え、通さない側に倒す
    if status in {"fail", "unknown"} and count == 0:
        count = 1
    return count


def counts_from_report(report: dict) -> dict[str, int]:
    if report.get("status") == "tool_error":
        raise RatchetError("scan: tool_error")
    checks = report.get("checks")
    if not isinstance(checks, dict):
        raise RatchetError("scan: checks missing")
    attribution = checks.get("public_attribution")
    if isinstance(attribution, dict) and attribution.get("status") == "fail":
        raise AttributionBlocked("public_attribution: forbidden identity")
    if not isinstance(attribution, dict) or attribution.get("status") != "pass":
        raise RatchetError(
            "public_attribution: pass required; baseline cannot exempt identity"
        )
    counts = {}
    for name in RATCHET_CHECKS:
        check = checks.get(name)
        if not isinstance(check, dict):
            raise RatchetError(f"{name}: missing")
        counts[name] = count_findings(name, check)
    return counts


def parse_baseline(text: str, label: str) -> dict[str, int]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RatchetError(f"{label}: invalid JSON") from exc
    if not isinstance(data, dict) or data.get("schema") != BASELINE_SCHEMA:
        raise RatchetError(f"{label}: schema must be {BASELINE_SCHEMA}")
    counts = data.get("counts")
    if not isinstance(counts, dict):
        raise RatchetError(f"{label}: counts missing")
    unknown = sorted(set(counts) - set(RATCHET_CHECKS))
    if unknown:
        raise RatchetError(f"{label}: unknown checks {unknown}")
    result = {}
    for name in RATCHET_CHECKS:
        value = counts.get(name, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise RatchetError(f"{label}: {name} must be a non-negative integer")
        result[name] = value
    return result


def render_baseline(counts: dict[str, int]) -> str:
    data = {
        "schema": BASELINE_SCHEMA,
        "counts": {name: counts[name] for name in RATCHET_CHECKS},
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def read_baseline_at_ref(repo: Path, ref: str, rel_path: str) -> dict[str, int] | None:
    """ref の commit にある基準値。ファイルが無ければ None。"""
    verify = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--verify",
            "--quiet",
            f"{ref}^{{commit}}",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if verify.returncode != 0:
        raise RatchetError("baseline ref: not found")
    shown = subprocess.run(
        ["git", "-C", str(repo), "show", f"{ref}:{rel_path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if shown.returncode != 0:
        exists = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "-e", f"{ref}:{rel_path}"],
            capture_output=True,
        )
        if exists.returncode != 0:
            return None
        raise RatchetError("baseline ref: unreadable")
    return parse_baseline(shown.stdout, "baseline at ref")


DEFAULT_IDENTITY_POLICY = (
    SCAN_SCRIPT.parent.parent / "references" / "public-commit-identities.json"
)


def resolve_identity_policy(repo: Path, base_ref: str | None, workdir: Path) -> Path:
    """名簿はリポに置かない。比較元にも手元にも一覧があっても、固定した版の同梱一覧だけを使う。"""
    del repo, base_ref, workdir
    return DEFAULT_IDENTITY_POLICY


def run_scan(repo: Path, scan_args: list[str]) -> dict:
    proc = subprocess.run(
        [sys.executable, str(SCAN_SCRIPT), "--repo", str(repo), *scan_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RatchetError("scan: output is not JSON") from exc


def evaluate(current: dict[str, int], baseline: dict[str, int] | None) -> dict:
    """指摘も、0 でない基準値も、1件でもあれば止める。"""
    increased = [
        {"check": name, "baseline": 0, "current": current[name]}
        for name in RATCHET_CHECKS
        if current[name]
    ]
    loosened = [
        {"check": name, "base": 0, "baseline": baseline[name]}
        for name in RATCHET_CHECKS
        if baseline is not None and baseline[name]
    ]
    return {
        "schema": SCHEMA,
        "status": "blocked" if increased or loosened else "pass",
        "counts": current,
        "baseline": baseline,
        "increased": increased,
        "loosened": loosened,
    }


MESSAGES = {
    "pass": "指摘はありません。",
    "blocked": (
        "指摘があるか、基準値ファイルに 0 でない件数があります。"
        "指摘を直し、基準値は全件 0 にしてください（`--update-baseline` で書けます）。"
        "基準値で指摘を免除することはできません。"
    ),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument(
        "--baseline",
        default=DEFAULT_BASELINE,
        help=(
            "基準値ファイルの、repo からの相対 path"
            f"（既定: {DEFAULT_BASELINE}）。全件 0 だけを受け付ける"
        ),
    )
    parser.add_argument(
        "--baseline-base-ref",
        help="互換のため受け取るだけ。判定は変わらない",
    )
    parser.add_argument(
        "--consistency-base-ref",
        help="readiness_scan.py へそのまま渡す",
    )
    parser.add_argument(
        "--allowed-identities",
        type=Path,
        default=None,
        help=("readiness_scan.py へ渡す許可名義の一覧（既定は同梱の一覧）"),
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="全件 0 の基準値ファイルを書く。指摘の判定は変わらない",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    repo = args.repo.resolve()
    rel = Path(args.baseline)
    if rel.is_absolute() or ".." in rel.parts:
        print(json.dumps({"schema": SCHEMA, "status": "tool_error"}))
        print("error: --baseline must be a path inside the repository", file=sys.stderr)
        return 2
    baseline_path = repo / rel
    scan_args = []
    if args.consistency_base_ref:
        scan_args += ["--consistency-base-ref", args.consistency_base_ref]
    policy_dir = tempfile.TemporaryDirectory()
    allowed = args.allowed_identities or resolve_identity_policy(
        repo, args.baseline_base_ref, Path(policy_dir.name)
    )
    scan_args += ["--allowed-identities", str(Path(allowed).resolve())]
    try:
        baseline = (
            parse_baseline(baseline_path.read_text(encoding="utf-8"), "baseline")
            if baseline_path.is_file()
            else None
        )
        current = counts_from_report(run_scan(repo, scan_args))
    except AttributionBlocked:
        print(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "status": "blocked",
                    "issue": "public_attribution: forbidden identity; baseline cannot exempt identity",
                }
            )
        )
        return 1
    except RatchetError as exc:
        print(json.dumps({"schema": SCHEMA, "status": "tool_error", "issue": str(exc)}))
        return 2

    if args.update_baseline:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline = {name: 0 for name in RATCHET_CHECKS}
        baseline_path.write_text(render_baseline(baseline), encoding="utf-8")

    report = evaluate(current, baseline)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(MESSAGES[report["status"]], file=sys.stderr)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
