"""publish_guard_hook の判定。Claude Code が渡す PreToolUse の JSON を模して与える。"""

import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish_guard_hook as h


def run(event):
    out = io.StringIO()
    assert h.main(io.StringIO(json.dumps(event)), out) == 0
    return json.loads(out.getvalue()) if out.getvalue() else None


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def denied(result):
    return (
        result is not None
        and result["hookSpecificOutput"]["permissionDecision"] == "deny"
    )


@pytest.mark.parametrize(
    "command",
    [
        "gh repo edit owner/name --visibility public --accept-visibility-change-consequences",
        "gh repo edit --visibility=PUBLIC",
        "cd x && gh repo edit owner/name \\\n  --visibility public",
        "gh repo create owner/new --public --source .",
        "gh repo create owner/new --visibility public",
        "gh api -X PATCH repos/owner/name -F private=false",
        "gh api -X PATCH repos/owner/name -f visibility=public",
        "curl -X PATCH https://api.github.com/repos/o/n -d '{\"private\": false}'",
    ],
)
def test_直接の公開操作は止める(command):
    assert denied(run(bash(command)))


@pytest.mark.parametrize(
    "command",
    [
        "python scripts/publish_gate.py --repo . --apply --confirm owner/name",
        "gh repo create owner/new --private",
        "gh repo edit owner/name --visibility private",
        "gh repo edit owner/name --description public",
        "gh api repos/owner/name",
        "git push -u origin main",
    ],
)
def test_公開しない操作は通す(command):
    assert run(bash(command)) is None


@pytest.mark.parametrize(
    "command",
    [
        'V=public; gh repo edit o/n --visibility "$V"',
        "gh repo edit o/n --visibility=$V",
        "gh repo edit o/n --visibility \\\n  $V",
        "N=$(grep -c ')' f); gh repo edit o/n --visibility \"$V\"",
        "GH_HOST=github.com gh repo edit o/n --visibility $V",
        "sudo -u me gh repo edit o/n --visibility $V",
        "bash -c 'gh repo edit o/n --visibility $V'",
        "gh repo create o/n $FLAGS",
        'gh repo create o/n "--$V"',
        "gh api -X PATCH repos/o/n --input body.json",
        "gh api --method PATCH /repos/o/n --input - < body.json",
        "gh api repos/$R -X PATCH --input body.json",
        "gh api 'repos/{owner}/{repo}' -X PATCH --input=body.json",
        "gh api -X PATCH repos/o/n -F private=$P",
        "gh api -X PATCH repos/o/n -F private=@p.txt",
        "gh api -X PATCH repos/o/n -f visibility=$V",
        "gh api -X PATCH repos/o/n $OPTS",
        "gh api user/repos -f name=x",
        "gh api -X POST orgs/acme/repos --input body.json",
        "curl -X PATCH https://api.github.com/repos/o/n -d @body.json",
        'curl -X PATCH https://api.github.com/repos/o/n --data "$BODY"',
        'curl https://api.github.com/user/repos -d \'{"name":"x"}\'',
        'curl -X PATCH https://api.github.com/repos/o/n -d "{\\"private\\": false}"',
        "gh repo new o/n --public",
        "if ! gh api -X PATCH repos/o/n --input body.json; then exit 1; fi",
        "{ gh repo edit o/n --visibility $V; }",
        'GH_TOKEN="$(gh auth token)" gh repo edit o/n --visibility "$V"',
        "timeout 60 gh api -X PATCH repos/o/n --input body.json",
        'echo n | xargs -I{} gh repo edit o/{} --visibility "$V"',
        "gh api -X PATCH repos/o/n --jq '.private | not' --input body.json",
        "curl -X PATCH https://api.github.com/repos/o/n -H 'Content-Type: application/json; charset=utf-8' -d @body.json",
        "curl -X PATCH https://api.github.com/repos/o/n --json @body.json",
        'curl -X PATCH https://api.github.com/repos/o/n -H "Authorization: Bearer $T" -d @body.json',
        "gh.exe repo edit o/n --visibility $V",
        "gh repo edit o/n `\n  --visibility $V",
        "gh api -X POST repos/o/n/generate -f name=x",
    ],
)
def test_値を文字で読めない公開設定の変更は止める(command):
    assert denied(run(bash(command)))


@pytest.mark.parametrize(
    "command",
    [
        "OPTS='-F private=false'; gh api -X PATCH repos/o/n $OPTS",
        "GH_PATH=/opt/bin/gh gh repo edit o/n --visibility public",
        "gh api graphql -f query=\"$(cat <<'EOF'\nmutation{createRepository(input:"
        '{name:"n",visibility:PUBLIC}){clientMutationId}}\nEOF\n)"',
        "gh pr list; python3 - <<'EOF'\nos.system('gh repo edit o/n --visibility public')\nEOF",
    ],
)
def test_前から止めていた書き方は今も止める(command):
    assert denied(run(bash(command)))


@pytest.mark.parametrize(
    "command",
    [
        'gh repo edit o/n --visibility "private"',
        "bash -c 'gh repo edit o/n --visibility internal'",
        "gh repo edit o/n --visibility private; echo $V",
        'gh repo edit "$R" --description "$D"',
        'gh repo create "$R" --private --description "$D"',
        "gh repo create --help",
        "gh repo view $R",
        "gh api repos/o/n --jq .private",
        "gh api repos/$R",
        "gh api user/repos --paginate",
        "gh api -X GET user/repos -f type=owner",
        "gh api user/repos -f name=x -F private=true",
        "gh api repos/o/n/issues --input body.json",
        "gh api -X POST repos/$OWNER/$NAME/pulls --input body.json",
        "gh api -X PATCH repos/o/n -F private=true",
        "gh api -X PATCH repos/o/n -f description=x",
        "curl -s https://api.github.com/repos/o/n",
        'curl -X POST "$API/posts" -d \'{"visibility":"public"}\'',
        "grep -rn 'gh repo edit --visibility $V' docs",
        "gh pr create --title x --body 'gh repo create $NAME の説明'",
        "gh api -X POST repos/o/n/releases/generate-notes -f tag_name=v1.0.0",
        'curl -X PATCH https://api.github.com/repos/o/n -H "Authorization: Bearer $T" -d \'{"description":"x"}\'',
        'curl https://api.github.com/user/repos -H "Authorization: token $T" -d \'{"name":"x","private":true}\'',
        'curl https://api.github.com/user/repos -d \'{\n  "name": "x",\n  "private": true\n}\'',
        'gh api -X PATCH repos/o/n -F has_wiki=false > "$OUT"',
        'gh api -X PATCH repos/o/n -f homepage=x --jq "$Q"',
        'gh repo create "$NAME" --description "lint & format" --private',
        'gh repo create "$(basename "$PWD" | tr A-Z a-z)" --private',
        "curl -s -f https://api.github.com/orgs/acme/repos",
    ],
)
def test_ふだんの操作は通す(command):
    assert run(bash(command)) is None


def test_長い入力でも待たせない():
    import time

    start = time.perf_counter()
    for text in ("\n" * 40000, "(" * 40000, "a(b){c=d/e;}" * 9000, "x('a/b" * 9000):
        h.bash_command_publishes(text)
    assert time.perf_counter() - start < 5


def test_MCPでprivate指定の無いrepository作成は止める():
    event = {"tool_name": "mcp__github__create_repository", "tool_input": {"name": "x"}}
    assert denied(run(event))


def test_MCPでprivateのrepository作成は通す():
    event = {
        "tool_name": "mcp__github__create_repository",
        "tool_input": {"name": "x", "private": True},
    }
    assert run(event) is None


def test_GitHub以外のMCPは見ない():
    event = {"tool_name": "mcp__other__create_repository", "tool_input": {}}
    assert run(event) is None


def test_読めない入力では止めない():
    out = io.StringIO()
    assert h.main(io.StringIO("not json"), out) == 0
    assert out.getvalue() == ""


def test_理由に公開コマンドを案内する():
    reason = run(bash("gh repo create o/n --public"))["hookSpecificOutput"][
        "permissionDecisionReason"
    ]
    assert "publish_gate.py" in reason


def test_UTF8のバイト列入力を読む():
    event = bash("echo 公開 && gh repo create o/n --public")
    out = io.StringIO()
    assert (
        h.main(io.BytesIO(json.dumps(event, ensure_ascii=False).encode("utf-8")), out)
        == 0
    )
    assert denied(json.loads(out.getvalue()))


def test_PowerShellのコマンドも見る():
    event = {
        "tool_name": "PowerShell",
        "tool_input": {"command": "gh repo edit o/n --visibility public"},
    }
    assert denied(run(event))


def test_実プロセスとしてstdinから読む():
    import subprocess

    script = Path(h.__file__)
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(
            bash("gh repo create o/n --public"), ensure_ascii=False
        ).encode("utf-8"),
        capture_output=True,
        check=True,
    )
    result = json.loads(proc.stdout.decode("utf-8"))
    assert denied(result)


def test_installはユーザー設定へ一度だけ足し既存の設定を残す(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(
        json.dumps({"model": "x", "hooks": {"PreToolUse": [{"matcher": "Edit"}]}}),
        encoding="utf-8",
    )
    assert h.install(settings) == "installed"
    assert h.install(settings) == "already_installed"
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["model"] == "x"
    entries = data["hooks"]["PreToolUse"]
    assert len(entries) == 2 and entries[0] == {"matcher": "Edit"}
    assert "publish_guard_hook.py" in entries[1]["hooks"][0]["command"]
    assert (tmp_path / "settings.json.bak").exists()


def test_installは設定ファイルが無ければ作る(tmp_path):
    settings = tmp_path / "nested" / "settings.json"
    assert h.install(settings) == "installed"
    assert json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]


def test_installしたコマンドで実際にフックが動く(tmp_path):
    import shlex
    import subprocess

    settings = tmp_path / "settings.json"
    h.install(settings)
    command = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][
        0
    ]["hooks"][0]["command"]
    args = shlex.split(command, posix=(sys.platform != "win32"))
    args = [os.path.expandvars(a.strip('"')) for a in args]
    proc = subprocess.run(
        args,
        input=json.dumps(bash("gh repo create o/n --public")).encode("utf-8"),
        capture_output=True,
        check=True,
    )
    assert denied(json.loads(proc.stdout.decode("utf-8")))


def test_installは登録が古いパスを指していれば書き直す(tmp_path):
    settings = tmp_path / "settings.json"
    stale = '"python3" "/old/place/repo-preflight/scripts/publish_guard_hook.py"'
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": h.MATCHER,
                            "hooks": [{"type": "command", "command": stale}],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    assert h.install(settings) == "updated"
    entries = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert len(entries) == 1
    assert entries[0]["hooks"][0]["command"] == h.hook_command()
    assert h.install(settings) == "already_installed"


@pytest.mark.skipif(
    sys.platform == "win32", reason="シンボリックリンクと ${HOME} は POSIX の挙動"
)
def test_hookのコマンドはリンクをたどらずホームを変数で書く(tmp_path, monkeypatch):
    real = tmp_path / "clones" / "repo-preflight" / "scripts"
    real.mkdir(parents=True)
    (real / "publish_guard_hook.py").write_text("", encoding="utf-8")
    link = tmp_path / "skills" / "repo-preflight" / "checkout"
    link.parent.mkdir(parents=True)
    link.symlink_to(real.parent, target_is_directory=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(h, "__file__", str(link / "scripts" / "publish_guard_hook.py"))
    command = h.hook_command()
    assert (
        "${HOME}/skills/repo-preflight/checkout/scripts/publish_guard_hook.py"
        in command
    )
    assert "clones" not in command


def test_installは今の登録と古い重複があれば古い方を消す(tmp_path):
    settings = tmp_path / "settings.json"
    stale = '"python3" "/old/place/repo-preflight/scripts/publish_guard_hook.py"'
    current = h.hook_command()
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": h.MATCHER,
                            "hooks": [{"type": "command", "command": current}],
                        },
                        {
                            "matcher": h.MATCHER,
                            "hooks": [{"type": "command", "command": stale}],
                        },
                        {"matcher": "Edit"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    assert h.install(settings) == "updated"
    entries = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    commands = [hk["command"] for e in entries for hk in e.get("hooks", [])]
    assert commands == [current]
    assert {"matcher": "Edit"} in entries
    assert h.install(settings) == "already_installed"


@pytest.mark.skipif(
    sys.platform == "win32", reason="シンボリックリンクと PWD は POSIX の挙動"
)
def test_リンク経由のフォルダでcdしてから実行してもリンクのパスで書く(
    tmp_path, monkeypatch
):
    real = tmp_path / "clones" / "repo-preflight"
    (real / "scripts").mkdir(parents=True)
    script = real / "scripts" / "publish_guard_hook.py"
    script.write_text("", encoding="utf-8")
    link = tmp_path / "skills" / "checkout"
    link.parent.mkdir(parents=True)
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.chdir(link)
    monkeypatch.setenv("PWD", str(link))
    monkeypatch.setattr(
        h, "__file__", os.path.join(os.getcwd(), "scripts", "publish_guard_hook.py")
    )
    assert h._invoked_script_path() == str(link / "scripts" / "publish_guard_hook.py")


def test_installは別々のmatcherの登録をまとめてもMATCHERで見る(tmp_path):
    settings = tmp_path / "settings.json"
    current = h.hook_command()
    stale = '"python3" "/old/place/repo-preflight/scripts/publish_guard_hook.py"'
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [
                                {"type": "command", "command": current},
                                {"type": "command", "command": "other.sh"},
                            ],
                        },
                        {
                            "matcher": "mcp__.*github.*",
                            "hooks": [{"type": "command", "command": stale}],
                        },
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    assert h.install(settings) == "updated"
    entries = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    guard = [e for e in entries for hk in e["hooks"] if hk["command"] == current]
    assert len(guard) == 1 and guard[0]["matcher"] == h.MATCHER
    assert {
        "matcher": "Bash",
        "hooks": [{"type": "command", "command": "other.sh"}],
    } in entries
    assert h.install(settings) == "already_installed"
