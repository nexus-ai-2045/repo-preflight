#!/usr/bin/env python3
"""利用者と同じコマンドを一時リポジトリで動かし、止まる物が止まり、通る物が通るかを確かめる。

GitHub へは送らない。値はすべて仮の物。使い方: python verify.py [--keep 証拠のフォルダ]
終了コード: 0 すべて期待どおり / 1 期待と違う / 2 確かめられない項目がある
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
IDENTITIES = ROOT / "references" / "public-commit-identities.json"
DOCUMENTS = ("README.md", "LICENSE", "SECURITY.md", "CONTRIBUTING.md")
WORKFLOW = (
    "name: sample\non: [push]\njobs:\n  check:\n    runs-on: ubuntu-latest\n"
    "    steps:\n      - run: echo sample\n"
)
# 仮の鍵とパス。ここに形のまま書くと、このリポジトリ自身の検査が止める。
KEY = "-----BEGIN OPENSSH {} KEY-----\n{}\n".format("PRIVATE", "0" * 64)
HOME_PATH = "/{}/zzzz/x\n".format("Users")


class Unverified(Exception):
    """この環境では確かめられない。合格にも不合格にも数えない。"""


class Lab:
    """1回の確認だけに使う作業場所。利用者の Git の設定やフックは読まない。"""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.log: list[str] = []
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_"))
        }
        self.env.update(
            GIT_CONFIG_GLOBAL=str(base / "gitconfig"),
            GIT_CONFIG_NOSYSTEM="1",
            PYTHONUTF8="1",
        )

    def run(self, args: list, cwd: Path, text: str | None = None):
        done = subprocess.run(
            [str(a) for a in args],
            cwd=cwd,
            env=self.env,
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        shown = " ".join(str(a) for a in args).replace(str(ROOT), "<repo-preflight>")
        self.log.append(
            f"$ {shown}\nexit {done.returncode}\n{done.stdout}{done.stderr}"
        )
        return done

    def tool(self, name: str, *args, cwd: Path, text: str | None = None):
        return self.run([sys.executable, ROOT / "scripts" / name, *args], cwd, text)

    def repo(self, name: str) -> Path:
        path = self.base / name
        self.run(["git", "init", "-q", "-b", "main", path], self.base)
        person = json.loads(IDENTITIES.read_text(encoding="utf-8"))["identities"][0]
        user, _, email = person.rstrip(">").partition(" <")
        self.run(["git", "config", "user.name", user], path)
        self.run(["git", "config", "user.email", email], path)
        url = "https://github.com/example/sample.git"
        self.run(["git", "remote", "add", "origin", url], path)
        for document in DOCUMENTS:
            (path / document).write_text("sample\n", encoding="utf-8")
        workflow = path / ".github" / "workflows" / "check.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text(WORKFLOW, encoding="utf-8")
        self.commit(path, "base")
        return path

    def commit(self, repo: Path, message: str):
        self.run(["git", "add", "-A"], repo)
        return self.run(["git", "commit", "-q", "-m", message], repo)


def scan(lab: Lab, repo: Path) -> dict:
    done = lab.tool(
        "readiness_scan.py",
        *("--repo", repo, "--allowed-identities", IDENTITIES),
        cwd=repo,
    )
    return json.loads(done.stdout)


def check_scan(lab: Lab):
    """公開前の検査: そろったリポは合格し、文書の不足と個人のパスは止まる"""
    repo = lab.repo("scan")
    yield "文書のそろったリポは合格", scan(lab, repo)["status"] == "pass"
    (repo / "LICENSE").unlink()
    lab.commit(repo, "remove license")
    report = scan(lab, repo)
    missing = report["checks"]["required_documents"]["missing"]
    yield "LICENSE が無いと止まる", report["status"] == "blocked" and missing == [
        "LICENSE"
    ]
    (repo / "LICENSE").write_text("sample\n", encoding="utf-8")
    (repo / "note.txt").write_text(HOME_PATH, encoding="utf-8")
    lab.commit(repo, "path")
    report = scan(lab, repo)
    found = report["checks"]["personal_path_scan"]["status"] == "fail"
    yield "個人のパスがあると止まる", report["status"] == "blocked" and found


def check_ratchet(lab: Lab):
    """共通 CI の判定: 指摘 0 件だけが通り、件数の書き換えでは通らない"""
    repo = lab.repo("ratchet")

    def ratchet(*args) -> int:
        options = ("--repo", repo, "--allowed-identities", IDENTITIES, *args)
        return lab.tool("preflight_ratchet.py", *options, cwd=repo).returncode

    yield "指摘 0 件は通る", ratchet("--update-baseline") == 0
    lab.commit(repo, "baseline")
    (repo / "LICENSE").unlink()
    baseline = repo / ".repo-preflight" / "ratchet-baseline.json"
    data = json.loads(baseline.read_text(encoding="utf-8"))
    data["counts"]["required_documents"] = 1
    baseline.write_text(json.dumps(data), encoding="utf-8")
    lab.commit(repo, "allow one")
    yield "件数を 1 に書き換えても止まる", ratchet() == 1


def check_publish_guard(lab: Lab):
    """AI の直接公開を止めるフック: 公開への変更は止まり、ふだんの操作は通る"""
    cases = (
        ("gh repo edit o/n --visibility public", True),
        ('V=public; gh repo edit o/n --visibility "$V"', True),
        ("gh api -X PATCH repos/o/n --input body.json", True),
        ("gh repo create o/n --private", False),
        ("gh pr create --title x --body y", False),
    )
    for command, stops in cases:
        event = {"tool_name": "Bash", "tool_input": {"command": command}}
        done = lab.tool("publish_guard_hook.py", cwd=lab.base, text=json.dumps(event))
        denied = '"deny"' in done.stdout
        label = "止まる" if stops else "通る"
        yield f"{label}: {command}", done.returncode == 0 and denied == stops


def check_git_hooks(lab: Lab):
    """Git のフック: 入れて、鍵を含むコミットが止まり、止まった理由が読め、外せる"""
    if os.name == "nt":
        raise Unverified("フックの管理は Windows に対応していない")
    name = os.environ.get("REPO_PREFLIGHT_GITLEAKS") or shutil.which("gitleaks")
    if not name:
        raise Unverified("gitleaks が無い")
    repo = lab.repo("hooks")
    manage = ("--repo", repo, "--gitleaks", Path(name).resolve())
    done = lab.tool("manage_git_hooks.py", "install", *manage, cwd=repo)
    if "gitleaks_conflict" in done.stderr:
        raise Unverified("gitleaks が固定した版と違う")
    yield "フックを入れられる", done.returncode == 0
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    yield "ふつうのコミットは通る", lab.commit(repo, "ふつうの変更").returncode == 0
    (repo / "key.txt").write_text(KEY, encoding="utf-8")
    yield "鍵を含むコミットは止まる", lab.commit(repo, "鍵").returncode != 0
    lab.run(["git", "rm", "-q", "--cached", "key.txt"], repo)
    (repo / "key.txt").unlink()
    extra = repo / ".git" / "hooks" / "post-checkout"
    extra.parent.mkdir(exist_ok=True)
    extra.write_text("#!/bin/sh\n", encoding="utf-8")
    extra.chmod(0o755)
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    stopped = lab.commit(repo, "登録が古い")
    yield "登録が古いと理由を出して止まる", (
        stopped.returncode != 0 and "original_hooks_changed" in stopped.stderr
    )
    extra.unlink()
    done = lab.tool("manage_git_hooks.py", "uninstall", "--repo", repo, cwd=repo)
    yield "フックを外せる", done.returncode == 0


CHECKS = (check_scan, check_ratchet, check_publish_guard, check_git_hooks)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", type=Path, help="実行した命令と出力を残すフォルダ")
    args = parser.parse_args(argv)
    wrong = unverified = 0
    for check in CHECKS:
        print(check.__doc__)
        with tempfile.TemporaryDirectory() as name:
            lab = Lab(Path(name).resolve())
            try:
                for label, ok in check(lab):
                    wrong += not ok
                    print(f"  {'OK  ' if ok else 'NG  '}{label}")
            except Unverified as exc:
                unverified += 1
                print(f"  未確認 {exc}")
            if args.keep:
                args.keep.mkdir(parents=True, exist_ok=True)
                text = "\n".join(lab.log).replace(name, "<一時フォルダ>")
                text = text.replace(str(Path.home()), "~")
                (args.keep / f"{check.__name__}.log").write_text(text, encoding="utf-8")
    print("未確認: GitHub への送信、公開コマンドの実行、GitHub 上の自動検査")
    return 1 if wrong else 2 if unverified else 0


if __name__ == "__main__":
    raise SystemExit(main())
