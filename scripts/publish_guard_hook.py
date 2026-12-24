#!/usr/bin/env python3
"""AI エージェントが repository を直接公開するのを止める Claude Code の PreToolUse フック。

GitHub には公開への切り替えそのものを条件付きで止める設定が無い。公開は `publish_gate.py`
経由に限る運用を、エージェントの操作の手前で機械的に守らせる。

止める操作:
- Bash で `gh repo edit ... --visibility public`、`gh repo create ... --public`
- Bash で `gh api` / `curl` から GitHub API の `private=false` や `visibility=public` を送る
- 公開設定を変える `gh repo edit` / `gh repo create` / `gh api` / `curl` で、値が変数・ファイル・
  標準入力から来るため、非公開のままかを文字で読めないもの
- GitHub MCP の create_repository で `private` が true でないもの（既定は公開になる）

`publish_gate.py` は内部で gh を呼ぶため、このフックからは見えず、そのまま通る。
入力を読めないときは止めない（フックの故障でエージェントの作業全体を止めない）。
人が GitHub の画面や自分の端末で行う公開は止められない。ほかにも、中で gh を呼ぶスクリプト、
変数で組み立てた命令名・オプション・URL、別ファイルや変数で渡す GraphQL、PowerShell の
Invoke-RestMethod に変数で渡す本文などはすり抜ける。うっかりを止める
仕組みで、悪意への防壁ではない。

`--install` を付けて実行すると、Claude Code のユーザー設定（`~/.claude/settings.json`）へ
このフックを足す。macOS・Linux・Windows で同じコマンドが使える。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

REASON = (
    "repository を公開に切り替える操作は repo-preflight の公開コマンドからだけ行います。"
    "`python <repo-preflight>/scripts/publish_gate.py --repo <clone>` で判定し、"
    "人が対象と履歴を確認したら、判定結果の next に示す引数を使ってください。"
    "新しい repository は private で作ってください。"
)

_SEP = r"(?:\s+|\s*=\s*)"
BASH_PATTERNS = (
    re.compile(r"\bgh\s+repo\s+edit\b.*--visibility" + _SEP + r"['\"]?public\b", re.S),
    re.compile(
        r"\bgh\s+repo\s+(?:create|new)\b.*(?:--public\b|--visibility"
        + _SEP
        + r"['\"]?public\b)",
        re.S,
    ),
)
API_CALL = re.compile(r"\bgh\s+api\b|api\.github\.com|\bgh\s+repo\s+edit\b")
API_PUBLIC_FIELDS = (
    re.compile(r"\bprivate['\"]?\s*[:=]\s*['\"]?false\b"),
    re.compile(r"\bvisibility['\"]?\s*[:=]\s*['\"]?public\b"),
)

# 上の判定に足す規則。命令として実行される位置の gh / curl を、区切り（; | & 改行）まで見る。
COMMAND = re.compile(
    r"(?:^|[\n;&|(`]|(?:\b(?:if|elif|while|until|then|do|else|command|exec|time)|[!{])\s"
    r"|-l?c\s+['\"]|\b(?:sudo|env|timeout|xargs)\s[^\n;|&]{0,80}?\s)[ \t]*"
    r"(?:\w+=(?:\"?\$\([^)]*\)\"?|\S*)\s+)*(?:[^\s;|&]{0,200}/)?"
    r"((?:gh(?:\.exe)?\s+(?:repo\s+(?:edit|create|new)|api)|curl)\b"
    r"(?:\\.|\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\n;|&])*)",
    re.I | re.S,
)
# 本文ではない引数。ここに変数があっても公開設定は変わらない。
NOT_BODY = re.compile(
    r"(?:\s(?:-H|--header|-q|--jq|-o|--output)|>)[\s=]*"
    r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|\S+)"
)
SAFE_VALUE = r"[\s'\"]*(?:private|internal|true)\b(?!\$)"
UNSAFE_VISIBILITY = re.compile(rf"--visibility(?:\s|=)(?!{SAFE_VALUE})", re.I)
SAFE_CREATE = re.compile(r"\s--(?:private|internal)(?=[\s'\")]|$)", re.I)
SAFE_FIELD = re.compile(rf"\b(?:private|visibility)['\"]?\s*[:=]{SAFE_VALUE}", re.I)
UNSAFE_FIELD = re.compile(
    rf"\b(?:private|visibility)['\"]?\s*[:=](?!{SAFE_VALUE})", re.I
)
UNREADABLE = re.compile(
    r"--input\b|=@|\s['\"]?\$|(?:-d|--json|--data[\w-]*)[\s=]*['\"]?[@$]"
)
METHOD = re.compile(r"(?:-X|--method|--request)[\s=]*['\"]?(\$|\w+)")
GH_BODY = re.compile(r"\s(?:-[fF]|--(?:raw-)?field|--input)\b")
CURL_BODY = re.compile(r"\s(?:-[dF]|--data[\w-]*|--json)\b")
CREATE_PATH = re.compile(r"\b(?:user|orgs/[^/\s]+)/repos\b(?!/)|/generate(?![\w-])")
REPO_PATH = re.compile(r"\brepos/['\"]?(?:[^/\s'\"]+/)?[^/\s'\"?]+['\"]?(?=[\s)]|$)")


# Windows では PowerShell のツールで gh を呼ぶこともあるため、シェル系はまとめて見る。
SHELL_TOOLS = ("Bash", "PowerShell")


def bash_command_publishes(command: str) -> bool:
    # 二重引用符の中の \" も、ふつうの引用符として読む。
    return any(_publishes(c) for c in {command, command.replace('\\"', '"')})


def _publishes(command: str) -> bool:
    text = command.lower()
    if any(p.search(text) for p in BASH_PATTERNS):
        return True
    if API_CALL.search(text) and any(p.search(text) for p in API_PUBLIC_FIELDS):
        return True
    # 行末の \（PowerShell では空白の後の `）で続く行をつなぐ。
    joined = re.sub(r"(?:\\|(?<=\s)`)\r?\n", " ", command)
    return any(_unreadable_publish(m[1]) for m in COMMAND.finditer(joined))


def _unreadable_publish(call: str) -> bool:
    """公開設定を変えうる1つの命令で、非公開のままと文字で読めないか。"""
    if re.match(r"\S+\s+repo\s+edit", call, re.I):
        return bool(UNSAFE_VISIBILITY.search(call))
    if re.match(r"\S+\s+repo", call, re.I):
        # 公開・非公開の指定が無い作成は gh 自身が断る。変数で渡されうる時だけ見る。
        return "$" in call and not SAFE_CREATE.search(call)
    curl = call[:4].lower() == "curl"
    if curl and "api.github.com" not in call.lower():
        return False
    call = NOT_BODY.sub(" ", call)
    found = METHOD.search(call)
    body = (CURL_BODY if curl else GH_BODY).search(call)
    method = found[1].upper() if found else "POST" if body else "GET"
    unsafe = bool(UNREADABLE.search(call) or UNSAFE_FIELD.search(call))
    if CREATE_PATH.search(call) and method in ("POST", "$"):
        return unsafe or not SAFE_FIELD.search(call)
    return method in ("PATCH", "$") and bool(REPO_PATH.search(call)) and unsafe


def mcp_call_publishes(tool_name: str, tool_input: dict[str, Any]) -> bool:
    name = tool_name.lower()
    if "github" not in name:
        return False
    if name.endswith("create_repository"):
        return tool_input.get("private") is not True
    visibility = str(tool_input.get("visibility", "")).lower()
    return visibility == "public" or tool_input.get("private") is False


def decide(event: dict[str, Any]) -> str | None:
    """止めるなら理由を、通すなら None を返す。"""
    tool_name = str(event.get("tool_name", ""))
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return None
    if tool_name in SHELL_TOOLS:
        if bash_command_publishes(str(tool_input.get("command", ""))):
            return REASON
        return None
    if tool_name.startswith("mcp__") and mcp_call_publishes(tool_name, tool_input):
        return REASON
    return None


def main(stdin=None, stdout=None) -> int:
    # Windows の既定コードページに左右されないよう、入出力は UTF-8 のバイト列で扱う。
    raw = stdin.read() if stdin is not None else sys.stdin.buffer.read()
    try:
        text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
        event = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0
    if not isinstance(event, dict):
        return 0
    reason = decide(event)
    if reason:
        body = json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            },
            ensure_ascii=False,
        )
        if stdout is not None:
            stdout.write(body)
        else:
            sys.stdout.buffer.write(body.encode("utf-8"))
            sys.stdout.buffer.flush()
    return 0


MATCHER = "Bash|PowerShell|mcp__.*github.*"


def _invoked_script_path() -> str:
    """このスクリプトのパスを、リンクをたどらない形で返す。

    Python は ``__file__`` を物理的な作業フォルダで絶対化するため、リンク経由のフォルダへ
    ``cd`` してから相対パスで実行しても実体のパスになる。シェルが持つ論理的な作業フォルダ
    （``PWD``）が今の作業フォルダと同じ場所を指していれば、その前置きに置き換える。
    """
    script = os.path.abspath(__file__)
    pwd = os.environ.get("PWD", "")
    cwd = os.getcwd()
    if (
        pwd
        and os.path.isabs(pwd)
        and pwd != cwd
        and script.startswith(cwd + os.sep)
        and os.path.isdir(pwd)
        and os.path.samefile(pwd, cwd)
    ):
        script = pwd + script[len(cwd) :]
    return script


def hook_command() -> str:
    """この Python とこのスクリプトのパスで組んだ hook のコマンド（OS を問わない）。

    シンボリックリンクはたどらない。スキルの置き場所のような固定のリンク経由で実行された時に
    リンク先の実体パスを書くと、clone を移しただけで登録が存在しない場所を指し、
    Bash を含む全操作のフックが失敗するため。POSIX ではホーム配下を ``${HOME}`` で書き、
    設定ファイルにユーザー名を残さない（hook のコマンドはシェル経由で実行される）。
    """
    script = _invoked_script_path()
    if sys.platform != "win32":
        home = str(Path.home())
        if script.startswith(home + "/"):
            script = "${HOME}" + script[len(home) :]
    return f'"{sys.executable}" "{script}"'


def install(settings_path: Path) -> str:
    """ユーザー設定へフックを足す。元のファイルは .bak に残す。

    同じコマンドで 1 つだけ登録済みなら何もしない。このスクリプトの登録が別のパスを指して
    いれば（clone を移した後など）今のコマンドに書き直し、重複した古い登録は消す。
    """
    settings: dict[str, Any] = {}
    if settings_path.exists():
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("settings.json is not a JSON object")
    hooks = settings.setdefault("hooks", {})
    entries = hooks.setdefault("PreToolUse", [])
    script = Path(__file__).name
    command = hook_command()
    matches = [
        (entry, hook)
        for entry in entries
        for hook in entry.get("hooks", [])
        if script in str(hook.get("command", ""))
    ]
    if (
        len(matches) == 1
        and matches[0][1].get("command") == command
        and matches[0][0].get("matcher") == MATCHER
    ):
        return "already_installed"
    if matches:
        # 1 つだけ残して今のコマンドにし、残りの登録 (古いパスの重複) は消す。
        # 古い登録が 1 つでも残ると、存在しないファイルを呼んで全操作が止まるため。
        # 残す登録は MATCHER の項目に置き、消した項目が見ていた道具も漏らさない。
        keep_entry, keep = next(
            ((e, h) for e, h in matches if h.get("command") == command), matches[0]
        )
        keep["command"] = command
        for entry, hook in matches:
            if hook is not keep:
                entry["hooks"].remove(hook)
        if keep_entry.get("matcher") != MATCHER:
            keep_entry["hooks"].remove(keep)
            entries.append({"matcher": MATCHER, "hooks": [keep]})
        entries[:] = [e for e in entries if e.get("hooks") or "hooks" not in e]
        result = "updated"
    else:
        entries.append(
            {"matcher": MATCHER, "hooks": [{"type": "command", "command": command}]}
        )
        result = "installed"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    if settings_path.exists():
        shutil.copy2(
            settings_path, settings_path.with_name(settings_path.name + ".bak")
        )
    settings_path.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def cli(argv: list[str]) -> int:
    if not argv:
        return main()
    import argparse

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(
        description="引数なしで PreToolUse フックとして動く。--install でユーザー設定へ足す。"
    )
    parser.add_argument(
        "--install", action="store_true", help="Claude Code のユーザー設定へ足す"
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=Path.home() / ".claude" / "settings.json",
        help="足す先の settings.json（既定はユーザー設定）",
    )
    args = parser.parse_args(argv)
    if not args.install:
        parser.error("--install を指定してください")
    print(install(args.settings))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli(sys.argv[1:]))
