"""PR 文面の日本語検査で、dependabot だけ本文の見出しを求めない（ADR-0024）。"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import identity_gate as g  # noqa: E402

DEPENDABOT_BODY = (
    "Bumps [pypdf](https://github.com/py-pdf/pypdf) from 7.0.0 to 7.3.1.\n"
    "<details>\n<summary>Release notes</summary>\n</details>\n"
)


@pytest.mark.parametrize(
    "title,user,ok",
    [
        ("依存更新: bump pypdf", {"login": "dependabot[bot]", "type": "Bot"}, True),
        ("chore(deps): bump pypdf", {"login": "dependabot[bot]", "type": "Bot"}, False),
        ("依存更新: bump pypdf", {"login": "dependabot[bot]", "type": "User"}, False),
        ("依存更新: bump pypdf", {"login": "renovate[bot]", "type": "Bot"}, False),
        ("依存更新: bump pypdf", {"login": "nexus-ai-2045", "type": "User"}, False),
        ("依存更新: bump pypdf", None, False),
    ],
    ids=[
        "dependabot日本語題名",
        "dependabot英語題名",
        "型が人",
        "別のbot",
        "人",
        "作者なし",
    ],
)
def test_pr_japanese_body_heading_exempt_only_for_dependabot(tmp_path, title, user, ok):
    """dependabot だけ本文の見出しを求めない。題名の日本語は求め続ける（ADR-0024）。"""
    event = tmp_path / "e.json"
    pr = {"title": title, "body": DEPENDABOT_BODY}
    if user is not None:
        pr["user"] = user
    event.write_text(
        json.dumps({"action": "opened", "pull_request": pr}), encoding="utf-8"
    )
    assert (g._pr_japanese(str(event)) == []) is ok


def test_pr_japanese_dependabot_still_rejects_english_only_heading(tmp_path):
    event = tmp_path / "e.json"
    pr = {
        "title": "依存更新: bump pypdf",
        "body": "## Summary\n\n" + DEPENDABOT_BODY,
        "user": {"login": "dependabot[bot]", "type": "Bot"},
    }
    event.write_text(
        json.dumps({"action": "opened", "pull_request": pr}), encoding="utf-8"
    )
    assert g._pr_japanese(str(event)) == ["PR本文: 英語だけの見出しがある"]
