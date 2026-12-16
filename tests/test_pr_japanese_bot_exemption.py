import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import identity_gate as g  # noqa: E402
from identity_test_inputs import fixture_email  # noqa: E402
from path_input_fixture import fixture_path  # noqa: E402

POLICY = str(ROOT / "references" / "public-commit-identities.json")
DEPENDABOT = {"login": "dependabot[bot]", "type": "Bot"}
DEPENDABOT_ID = (
    "dependabot[bot]",
    fixture_email("49699333+dependabot[bot]", "users.noreply.github.com"),
)
GITHUB_ID = ("GitHub", fixture_email("noreply", "github.com"))
HUMAN_ID = (
    "nexus-ai-2045",
    fixture_email("273569186+nexus-ai-2045", "users.noreply.github.com"),
)
ENGLISH_TITLE = "chore(deps): bump pypdf from 7.0.0 to 7.3.1"
DEPENDABOT_BODY = (
    "Bumps [pypdf](https://github.com/py-pdf/pypdf) from 7.0.0 to 7.3.1.\n"
    "<details>\n<summary>Release notes</summary>\n</details>\n\n"
    "Dependabot will resolve any conflicts with this PR.\n\n---\n\n"
    "<details>\n<summary>Dependabot commands and options</summary>\n</details>\n"
)


def _commit(repo, author, committer, message):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME=author[0],
        GIT_AUTHOR_EMAIL=author[1],
        GIT_COMMITTER_NAME=committer[0],
        GIT_COMMITTER_EMAIL=committer[1],
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", message],
        check=True,
        capture_output=True,
        env=env,
    )
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repo(tmp_path, *commits):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    base = _commit(repo, HUMAN_ID, HUMAN_ID, "土台")
    head = base
    for author, committer in commits:
        head = _commit(repo, author, committer, "依存の更新")
    return repo, base, head


def _event(
    tmp_path,
    base,
    head,
    *,
    title=ENGLISH_TITLE,
    body=DEPENDABOT_BODY,
    user=DEPENDABOT,
    sender=DEPENDABOT,
):
    pr = {"title": title, "body": body, "base": {"sha": base}, "head": {"sha": head}}
    if user is not None:
        pr["user"] = user
    event = {"action": "opened", "pull_request": pr}
    if sender is not None:
        event["sender"] = sender
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event), encoding="utf-8")
    return str(path)


def _gate(repo, event):
    return g.main(
        [
            "--public",
            "--allowed-identities",
            POLICY,
            "--repo",
            str(repo),
            "--pr-event",
            event,
        ]
    )


def test_dependabot_only_pr_skips_title_and_body_japanese(tmp_path):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, GITHUB_ID))
    event = _event(tmp_path, base, head)
    assert g._pr_japanese(event, str(repo)) == []
    assert _gate(repo, event) == 0


def test_human_english_pr_still_fails(tmp_path):
    repo, base, head = _repo(tmp_path, (HUMAN_ID, HUMAN_ID))
    human = {"login": "nexus-ai-2045", "type": "User"}
    event = _event(
        tmp_path,
        base,
        head,
        title="Fix docs",
        body="Some text\n",
        user=human,
        sender=human,
    )
    assert "PR本文: PR題名に日本語がない" in g._pr_japanese(event, str(repo))
    assert _gate(repo, event) == 1


@pytest.mark.parametrize(
    "title,user,sender",
    [
        (
            "Bump pypdf from 7.0.0 to 7.3.1",
            {"login": "nexus-ai-2045", "type": "User"},
            {"login": "nexus-ai-2045", "type": "User"},
        ),
        (ENGLISH_TITLE, {"login": "dependabot[bot]", "type": "User"}, DEPENDABOT),
        (ENGLISH_TITLE, {"login": "dependabot", "type": "Bot"}, DEPENDABOT),
        (ENGLISH_TITLE, {"login": "renovate[bot]", "type": "Bot"}, DEPENDABOT),
        (
            ENGLISH_TITLE,
            {"login": "dependabot-preview[bot]", "type": "Bot"},
            DEPENDABOT,
        ),
        (ENGLISH_TITLE, None, DEPENDABOT),
        (ENGLISH_TITLE, DEPENDABOT, {"login": "nexus-ai-2045", "type": "User"}),
        (ENGLISH_TITLE, DEPENDABOT, None),
    ],
    ids=[
        "人がBumpを名乗る",
        "型が人",
        "接尾なし",
        "別のbot",
        "似た名前のbot",
        "作者なし",
        "人が起こした事象",
        "起こした者なし",
    ],
)
def test_lookalike_authors_still_fail(tmp_path, title, user, sender):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, GITHUB_ID))
    event = _event(tmp_path, base, head, title=title, user=user, sender=sender)
    findings = g._pr_japanese(event, str(repo))
    assert "PR本文: PR題名に日本語がない" in findings
    assert "PR本文: PR本文に日本語の見出しがない" in findings
    assert _gate(repo, event) == 1


def test_human_commit_on_dependabot_branch_still_fails(tmp_path):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, GITHUB_ID), (HUMAN_ID, HUMAN_ID))
    event = _event(tmp_path, base, head)
    assert "PR本文: PR題名に日本語がない" in g._pr_japanese(event, str(repo))
    assert _gate(repo, event) == 1


def test_forged_author_with_human_committer_still_fails(tmp_path):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, HUMAN_ID))
    event = _event(tmp_path, base, head)
    assert g._pr_japanese(event, str(repo)) != []


@pytest.mark.parametrize(
    "case",
    ["範囲が空", "SHAの形でない", "SHAが無い", "リポなし"],
)
def test_unverifiable_commits_keep_the_check(tmp_path, case):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, GITHUB_ID))
    repo_arg = str(repo)
    if case == "範囲が空":
        head = base
    elif case == "SHAの形でない":
        head = "HEAD"
    elif case == "SHAが無い":
        head = "f" * 40
    else:
        repo_arg = None
    event = _event(tmp_path, base, head)
    assert "PR本文: PR題名に日本語がない" in g._pr_japanese(event, repo_arg)


def test_dependabot_pr_still_runs_other_checks(tmp_path):
    repo, base, head = _repo(tmp_path, (DEPENDABOT_ID, GITHUB_ID))
    event = _event(
        tmp_path,
        base,
        head,
        body=DEPENDABOT_BODY + "\n" + fixture_path("linux", "zz0000", "work"),
    )
    assert g._pr_japanese(event, str(repo)) == []
    assert _gate(repo, event) == 1


def test_dependabot_pr_still_checks_commit_range(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    root = _commit(repo, HUMAN_ID, HUMAN_ID, "土台")
    outsider = ("Kasou Hito", "kasou@example.invalid")
    base = _commit(repo, outsider, outsider, "範囲の外の変更")
    head = _commit(repo, DEPENDABOT_ID, GITHUB_ID, "依存の更新")
    event = _event(tmp_path, base, head)
    assert g._pr_japanese(event, str(repo)) == []
    assert (
        g.main(
            [
                "--public",
                "--allowed-identities",
                POLICY,
                "--repo",
                str(repo),
                "--range",
                f"{root}..{head}",
                "--pr-event",
                event,
            ]
        )
        == 1
    )
    err = capsys.readouterr().err
    assert f"失敗: {base[:8]}: 作者が公開許可名義と不一致" in err
    assert "日本語" not in err
