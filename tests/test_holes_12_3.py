"""設計抜け点検リスト 12-3 の穴5件のカナリア。直す前の版ではどれも落ちる。

値はすべて仮のもの（予約ドメインか、存在しない会社名）。GitHub には何も送らない。
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import identity_gate as ig  # noqa: E402
import preflight_ratchet as r  # noqa: E402

NAME = "nexus_ai"
MAIL = "273569186+nexus-ai-2045@users.noreply.github.com"
ZERO = {name: 0 for name in r.RATCHET_CHECKS}
BASELINE = ".repo-preflight/ratchet-baseline.json"


def _git(repo, *args, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.name", NAME)
    _git(path, "config", "user.email", MAIL)
    _git(path, "config", "commit.gpgsign", "false")
    return path


@pytest.fixture
def clean_git_env(monkeypatch, tmp_path):
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_COUNT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    template = tmp_path / "empty-template"
    template.mkdir()
    monkeypatch.setenv("GIT_TEMPLATE_DIR", str(template))


# 1. 会社ドメインのメールも commit-msg で止める ---------------------------------


def _commit_msg(tmp_path, text):
    msg = tmp_path / "COMMIT_EDITMSG"
    msg.write_text(text, encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/identity_gate.py"),
            "--public",
            "--repo",
            str(tmp_path),
            "--message-file",
            str(msg),
        ],
        capture_output=True,
        text=True,
    )


def test_hole1_会社ドメインのメールはcommit_msgで止まる(tmp_path):
    result = _commit_msg(tmp_path, "試験\n\n連絡先 taro@" "zz-dummy-corp.co.jp\n")
    assert result.returncode == 1
    assert "名簿にないメールの形" in result.stderr
    assert "zz-dummy-corp" not in result.stdout + result.stderr  # 値は出さない


def test_hole1_URL符号化した会社メールも止まる(tmp_path):
    result = _commit_msg(tmp_path, "試験 taro%40" "zz-dummy-corp.co.jp\n")
    assert result.returncode == 1


@pytest.mark.parametrize(
    "text",
    [
        "対照\n",
        f"対照 {MAIL}\n",
        "対照 GitHub <noreply@github.com>\n",
        "例 user@example.com と user@x.invalid と a@b.test\n",
    ],
)
def test_hole1_対照_名簿のメールと予約ドメインは通る(tmp_path, text):
    assert _commit_msg(tmp_path, text).returncode == 0


# 2. 基準値ファイルが無ければ pre-push を止める -----------------------------------


def _push_fixture(tmp_path, *, with_baseline):
    bare = tmp_path / "r.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    work = _repo(tmp_path / "w")
    _git(work, "remote", "add", "origin", str(bare))
    (work / "base").write_text("base\n", encoding="utf-8")
    _git(work, "add", "base")
    _git(work, "commit", "-qm", "土台")
    if with_baseline:
        # 仮のリポなので、今の件数を基準値にする（新リポの本番は全件 0）
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/preflight_ratchet.py"),
                "--repo",
                str(work),
                "--update-baseline",
            ],
            capture_output=True,
            text=True,
        )
        _git(work, "add", BASELINE)
        _git(work, "commit", "-qm", "基準値")
    _git(work, "push", "-q", "--no-verify", "origin", "main")
    (work / "a").write_text("a\n", encoding="utf-8")
    _git(work, "add", "a")
    _git(work, "commit", "-qm", "対照")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    shutil.copy2(ROOT / "templates/hooks/pre-push", hooks / "pre-push")
    (hooks / "pre-push").chmod(0o755)
    env = {**os.environ, "REPO_PREFLIGHT_HOME": str(ROOT)}
    return subprocess.run(
        [
            "git",
            "-C",
            str(work),
            "-c",
            f"core.hooksPath={hooks}",
            "push",
            "origin",
            "main",
        ],
        capture_output=True,
        text=True,
        env=env,
    )


needs_hook_tools = pytest.mark.skipif(
    os.name == "nt"
    or shutil.which("gitleaks") is None
    or shutil.which("python3") is None,
    reason="pre-push の雛形は sh・python3・gitleaks で動く",
)


@needs_hook_tools
def test_hole2_基準値ファイルが無ければpre_pushが止まる(tmp_path, clean_git_env):
    result = _push_fixture(tmp_path, with_baseline=False)
    assert result.returncode != 0
    assert "基準値ファイル" in result.stderr


@needs_hook_tools
def test_hole2_対照_基準値ファイルがあれば通る(tmp_path, clean_git_env):
    result = _push_fixture(tmp_path, with_baseline=True)
    assert result.returncode == 0, result.stderr


# 3. 比較元に基準値が無いときも緩めを見る -----------------------------------------


def _report(counts):
    checks = {name: {"status": "pass"} for name in r.RATCHET_CHECKS}
    checks["secret_scan"] = {"status": "pass", "finding_count": 0}
    checks["personal_path_scan"] = {"status": "pass", "files": []}
    checks["public_attribution"] = {"status": "pass", "issue_count": 0}
    for name, n in counts.items():
        if n:
            checks[name] = {"status": "fail"}
    return {"status": "pass", "checks": checks}


def _pr_adds_baseline(tmp_path, monkeypatch, counts):
    repo = _repo(tmp_path / "repo")
    (repo / "x").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "x")
    _git(repo, "commit", "-qm", "比較元（基準値なし）")
    base = _git(repo, "rev-parse", "HEAD")
    path = repo / BASELINE
    path.parent.mkdir()
    path.write_text(r.render_baseline(counts), encoding="utf-8")
    _git(repo, "add", BASELINE)
    _git(repo, "commit", "-qm", "PR が基準値を足す")
    monkeypatch.setattr(r, "run_scan", lambda repo, args: _report(counts))
    return r.main(["--repo", str(repo), "--baseline-base-ref", base])


def test_hole3_比較元に基準値が無くてもPRが足した免除は緩めとして止まる(
    tmp_path, monkeypatch, capsys, clean_git_env
):
    assert _pr_adds_baseline(tmp_path, monkeypatch, dict(ZERO, origin=1)) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "blocked"
    assert out["loosened"] == [{"check": "origin", "base": 0, "baseline": 1}]


def test_hole3_対照_全件0の基準値を足すのは通る(
    tmp_path, monkeypatch, capsys, clean_git_env
):
    assert _pr_adds_baseline(tmp_path, monkeypatch, ZERO) == 0


# 4. 検査の版は、呼び出された workflow の commit SHA に固定（ADR-0026） ------------

WORKFLOW = (ROOT / ".github/workflows/preflight-gate.yml").read_text(encoding="utf-8")


def _gate_steps():
    import yaml

    return yaml.safe_load(WORKFLOW)["jobs"]["preflight"]["steps"]


def _step(name):
    return next(step for step in _gate_steps() if step.get("name") == name)


def test_hole4_検査の版は呼び出された_workflow_の_SHA_だけで決まる():
    assert _step("Check out repo-preflight")["with"]["ref"] == "${{ job.workflow_sha }}"
    guard = _gate_steps()[0]
    assert guard["env"] == {
        "WORKFLOW_SHA": "${{ job.workflow_sha }}",
        "WORKFLOW_REF": "${{ job.workflow_ref }}",
        "WORKFLOW_REPOSITORY": "${{ job.workflow_repository }}",
        "PREFLIGHT_REF": "${{ inputs.preflight-ref }}",
    }
    # 渡された preflight-ref は照合にだけ使い、取り出す版には使わない
    assert WORKFLOW.count("inputs.preflight-ref") == 1


def _sha_guard():
    return _step("Resolve repo-preflight SHA from the called workflow")["run"]


GATE = "nexus-ai-2045/repo-preflight/.github/workflows/preflight-gate.yml"


def _run_guard(
    workflow_sha,
    preflight_ref,
    called_ref=None,
    workflow_repository="nexus-ai-2045/repo-preflight",
    caller="example/caller",
):
    return subprocess.run(
        [BASH, "-e", "-c", _sha_guard()],
        env={
            **os.environ,
            "WORKFLOW_SHA": workflow_sha,
            "WORKFLOW_REF": f"{GATE}@{called_ref or workflow_sha}",
            "WORKFLOW_REPOSITORY": workflow_repository,
            "GITHUB_REPOSITORY": caller,
            "PREFLIGHT_REF": preflight_ref,
        },
        capture_output=True,
    ).returncode


def _working_bash():
    """実際に動く bash を返す。

    Windows の PATH では C:\\Windows\\System32\\bash.exe（WSL の入口）が先に見つかり、
    Linux 配布物が無い runner では何を渡しても exit 1 で終わる。それでは「止まる」側の
    試験が理由違いで通ってしまうので、`exit 0` が通る bash だけを使う。
    Windows では Git for Windows の bash（GitHub Actions の bash シェルと同じもの）も候補にする。
    """
    candidates = [shutil.which("bash")]
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            root = Path(git).resolve().parent.parent
            candidates += [
                str(root / "bin" / "bash.exe"),
                str(root / "usr" / "bin" / "bash.exe"),
            ]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        try:
            probe = subprocess.run(
                [candidate, "-c", "exit 0"], capture_output=True, timeout=30
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if probe.returncode == 0:
            return candidate
    return None


BASH = _working_bash()


PINNED = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.skipif(BASH is None, reason="workflow の段は bash で動く")
@pytest.mark.parametrize("sha", ["main", "v1.0.0", "abc1234", "0" * 39, "G" * 40, ""])
def test_hole4_workflow_の_SHA_が読めないと止まる(sha):
    assert _run_guard(sha, "") != 0
    assert _run_guard(sha, sha) != 0


@pytest.mark.skipif(BASH is None, reason="workflow の段は bash で動く")
@pytest.mark.parametrize("ref", ["main", "v1.0.0", "f" * 40, PINNED[:39]])
def test_hole4_uses_と違う_preflight_ref_は止まる(ref):
    assert _run_guard(PINNED, ref) != 0


@pytest.mark.skipif(BASH is None, reason="workflow の段は bash で動く")
@pytest.mark.parametrize("ref", ["", PINNED])
def test_hole4_対照_省略か同じ_SHA_は通る(ref):
    assert _run_guard(PINNED, ref) == 0


@pytest.mark.skipif(BASH is None, reason="workflow の段は bash で動く")
@pytest.mark.parametrize(
    "called_ref",
    ["refs/heads/main", "refs/tags/v1.0.0", "main", PINNED[:12], "f" * 40],
)
@pytest.mark.parametrize("workflow_repository", ["nexus-ai-2045/repo-preflight", ""])
def test_hole4_uses_が_SHA_でなければ止まる(called_ref, workflow_repository):
    assert _run_guard(PINNED, "", called_ref, workflow_repository) != 0


@pytest.mark.skipif(BASH is None, reason="workflow の段は bash で動く")
def test_hole4_対照_自分のリポジトリの中で呼ぶときは枝名でよい():
    own = "nexus-ai-2045/repo-preflight"
    assert _run_guard(PINNED, "", "refs/pull/1/merge", own, own) == 0
    # 両方が空なら同じリポジトリとはみなさない
    assert _run_guard(PINNED, "", "refs/heads/main", "", "") != 0


def test_hole4_取り出した版をSHAと照合する():
    assert 'test "$(git -C tool rev-parse HEAD)" = "$WORKFLOW_SHA"' in WORKFLOW


# 5. github-actions[bot] は名簿から外す ------------------------------------------

ACTIONS_BOT = (
    "github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>"
)


def test_hole5_同梱の名簿にgithub_actions_botが無い():
    policy = ig.load_public_policy(ig.DEFAULT_PUBLIC_POLICY)
    assert ACTIONS_BOT not in policy
    assert all(
        "[bot]" not in v or v.startswith("dependabot[bot] ") for v in policy.identities
    )


def test_hole5_github_actions_botのコミットは止まる(tmp_path, clean_git_env):
    repo = _repo(tmp_path / "repo")
    (repo / "x").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "x")
    _git(repo, "commit", "-qm", "土台")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "y").write_text("y\n", encoding="utf-8")
    _git(repo, "add", "y")
    _git(
        repo,
        "-c",
        "user.name=github-actions[bot]",
        "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit",
        "-qm",
        "試験",
    )
    issues = ig.check_public_range(
        ig.load_public_policy(ig.DEFAULT_PUBLIC_POLICY), str(repo), f"{base}..HEAD"
    )
    assert any("公開許可名義と不一致" in i for i in issues)
