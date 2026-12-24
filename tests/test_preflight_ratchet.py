"""preflight_ratchet の判定。検査本体は差し替え、件数の扱いだけを確かめる。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import preflight_ratchet as r

ZERO = {name: 0 for name in r.RATCHET_CHECKS}


def report(**overrides):
    checks = {name: {"status": "pass"} for name in r.RATCHET_CHECKS}
    checks["secret_scan"] = {"status": "pass", "finding_count": 0}
    checks["personal_path_scan"] = {"status": "pass", "files": []}
    checks["public_attribution"] = {"status": "pass", "issue_count": 0}
    checks.update(overrides)
    return {"status": "pass", "checks": checks}


def test_件数を検査ごとに数える():
    counts = r.counts_from_report(
        report(
            personal_path_scan={"status": "fail", "files": ["a", "b"]},
            secret_scan={"status": "fail", "finding_count": 3},
            origin={"status": "fail"},
        )
    )
    assert counts["personal_path_scan"] == 2
    assert counts["secret_scan"] == 3
    assert counts["origin"] == 1
    assert counts["clean_worktree"] == 0


def test_unknownは1件として通さない側に倒す():
    counts = r.counts_from_report(report(ci_configuration={"status": "unknown"}))
    assert counts["ci_configuration"] == 1


def test_tool_errorは基準値で見逃さない():
    with pytest.raises(r.RatchetError):
        r.counts_from_report(report(secret_scan={"status": "tool_error"}))
    with pytest.raises(r.RatchetError):
        r.counts_from_report({"status": "tool_error"})


def test_検査が欠けた結果は判定に使わない():
    broken = report()
    del broken["checks"]["origin"]
    with pytest.raises(r.RatchetError):
        r.counts_from_report(broken)


def test_指摘が1件でもあれば止まる():
    assert r.evaluate(ZERO, None)["status"] == "pass"
    assert r.evaluate(ZERO, ZERO)["status"] == "pass"
    for name in r.RATCHET_CHECKS:
        for baseline in (None, ZERO):
            result = r.evaluate(dict(ZERO, **{name: 1}), baseline)
            assert result["status"] == "blocked"
            assert [item["check"] for item in result["increased"]] == [name]


def _run_main(tmp_path, monkeypatch, scan, counts, *args):
    path = tmp_path / r.DEFAULT_BASELINE
    path.parent.mkdir()
    path.write_text(
        json.dumps({"schema": r.BASELINE_SCHEMA, "counts": counts}), encoding="utf-8"
    )
    monkeypatch.setattr(r, "run_scan", lambda repo, scan_args: scan)
    return r.main(["--repo", str(tmp_path), *args]), path


def test_同じ件数で指摘が入れ替わっても通さない(tmp_path, monkeypatch, capsys):
    swapped = report(personal_path_scan={"status": "fail", "files": ["new"]})
    code, _ = _run_main(tmp_path, monkeypatch, swapped, {"personal_path_scan": 1})
    out = capsys.readouterr()
    assert code == 1
    assert json.loads(out.out)["status"] == "blocked"
    assert "指摘を直し" in out.err and "0 にして" in out.err


def test_0でない基準値は指摘が無くても止まる(tmp_path, monkeypatch, capsys):
    code, _ = _run_main(tmp_path, monkeypatch, report(), {"origin": 2})
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert out["increased"] == []
    assert out["loosened"] == [{"check": "origin", "base": 0, "baseline": 2}]


def test_0でない基準値でも検査の失敗はexit2(tmp_path, monkeypatch, capsys):
    code, _ = _run_main(tmp_path, monkeypatch, {"status": "tool_error"}, {"origin": 2})
    assert code == 2


def test_比較元refは受け取るが判定に使わない(tmp_path, monkeypatch, capsys):
    code, _ = _run_main(
        tmp_path, monkeypatch, report(), ZERO, "--baseline-base-ref", "no-such-ref"
    )
    assert code == 0


@pytest.mark.parametrize(
    ("scan", "expected"), [(report(), 0), (report(origin={"status": "fail"}), 1)]
)
def test_基準値の更新は全件0だけを書き指摘は通さない(
    tmp_path, monkeypatch, capsys, scan, expected
):
    code, path = _run_main(
        tmp_path, monkeypatch, scan, {"origin": 2}, "--update-baseline"
    )
    assert code == expected
    assert json.loads(path.read_text(encoding="utf-8"))["counts"] == ZERO


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"schema": "other", "counts": {}}),
        json.dumps({"schema": r.BASELINE_SCHEMA, "counts": {"nope": 1}}),
        json.dumps({"schema": r.BASELINE_SCHEMA, "counts": {"origin": -1}}),
        json.dumps({"schema": r.BASELINE_SCHEMA, "counts": {"origin": True}}),
    ],
)
def test_壊れた基準値は読まない(text):
    with pytest.raises(r.RatchetError):
        r.parse_baseline(text, "baseline")


def test_基準値の書き出しは読み戻せる():
    counts = dict(ZERO, repository_consistency=2)
    assert r.parse_baseline(r.render_baseline(counts), "baseline") == counts


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_指定したcommitの基準値を読む(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    (tmp_path / "x.txt").write_text("x", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "first")
    rel = ".repo-preflight/ratchet-baseline.json"
    assert r.read_baseline_at_ref(tmp_path, "HEAD", rel) is None
    path = tmp_path / rel
    path.parent.mkdir()
    path.write_text(r.render_baseline(dict(ZERO, origin=1)), encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "baseline")
    assert r.read_baseline_at_ref(tmp_path, "HEAD", rel)["origin"] == 1
    with pytest.raises(r.RatchetError):
        r.read_baseline_at_ref(tmp_path, "no-such-ref", rel)


def test_基準値はrepoの外を指せない(tmp_path, capsys):
    assert r.main(["--repo", str(tmp_path), "--baseline", "../x.json"]) == 2


def test_公開名義の一覧を検査本体へ渡す(tmp_path, monkeypatch):
    seen = {}

    def fake_run_scan(repo, scan_args):
        seen["args"] = scan_args
        return report()

    monkeypatch.setattr(r, "run_scan", fake_run_scan)
    allowed = tmp_path / "allowed.json"
    allowed.write_text('{"identities": ["a <a@example.invalid>"]}', encoding="utf-8")

    assert r.main(["--repo", str(tmp_path), "--allowed-identities", str(allowed)]) == 0
    assert seen["args"] == ["--allowed-identities", str(allowed.resolve())]


def test_共通ゲートは公開名義の一覧を必ず渡す():
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "preflight-gate.yml"
    ).read_text(encoding="utf-8")
    identities = (
        Path(__file__).resolve().parents[1]
        / "references"
        / "public-commit-identities.json"
    )

    assert (
        "--allowed-identities tool/references/public-commit-identities.json" in workflow
    )
    assert json.loads(identities.read_text(encoding="utf-8"))["identities"]


@pytest.mark.parametrize("status", ["fail", "unknown", "tool_error", "not_evaluated"])
def test_public_attribution_cannot_be_hidden_in_baseline(status):
    with pytest.raises(r.RatchetError, match="public_attribution"):
        r.counts_from_report(report(public_attribution={"status": status}))


def test_public_attribution_missing_is_fail_closed():
    broken = report()
    del broken["checks"]["public_attribution"]
    with pytest.raises(r.RatchetError, match="public_attribution"):
        r.counts_from_report(broken)
