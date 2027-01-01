import re

try:
    import tomllib
except ImportError:  # Python 3.9/3.10 は tomli（test 依存）
    import tomli as tomllib
from pathlib import Path

import pytest

from scripts.release_metadata import review_candidates, sync_readme

ROOT = Path(__file__).resolve().parents[1]
RELEASE_HEADING = re.compile(
    r"(?m)^## (?P<version>\S+) - (?P<date>\d{4}-\d{2}-\d{2})\s*$"
)


FACT_SOURCES = (
    ".github/workflows/ci.yml",
    "CHANGELOG.md",
    "README.md",
    "pyproject.toml",
    "scripts/readiness_scan.py",
)


@pytest.fixture
def readme_repo(tmp_path):
    """README と、その元データだけを実物から写した場所。"""
    import shutil

    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]["version"]
    for name in (*FACT_SOURCES, f"docs/releases/v{version}.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    return tmp_path


def rewrite(path, pattern, replacement, count=0):
    """実物の今の値に頼らずに書き換える。版を上げてもテストは変えなくてよい。"""
    text, found = re.subn(
        pattern, replacement, path.read_bytes().decode("utf-8"), count=count
    )
    assert found, (path.name, pattern)
    path.write_bytes(text.encode("utf-8"))


CI = ".github/workflows/ci.yml"
SCANNER = "scripts/readiness_scan.py"
PILLOW = r"Pillow>=\d+,<\d+; python_version >= '[\d.]+'"
REQUIRED_SENTENCE = r"\*\*必須の文書\*\*（[^）]*）"


def test_repository_readme_matches_its_sources():
    sync_readme(ROOT)


@pytest.mark.parametrize(
    "source,pattern,replacement,expected",
    [
        (
            "pyproject.toml",
            r'requires-python = ".*"',
            'requires-python = ">=3.90"',
            [r"GitとPython 3\.90以上が必要です", r"Python 3\.90 専用の依存"],
        ),
        (
            "pyproject.toml",
            PILLOW,
            "Pillow>=98,<99; python_version >= '3.91'",
            [r"Pillowを使う検査はPython 3\.91以上とPillow 98系が必要です"],
        ),
        (
            SCANNER,
            r"(?m)^(REQUIRED = \(.*)\)$",
            r'\1, "SUPPORT.md")',
            [r"\*\*必須の文書\*\*（[^）]*、`SUPPORT\.md`）"],
        ),
        (
            CI,
            r'(- python-version: )"[\d.]+"',
            r'\1"3.92"',
            [r"Ubuntu（Python [^）]*3\.92）"],
        ),
        (
            CI,
            r'(- python-version: )"[\d.]+"',
            r"\1'3.92'  # 単引用符",
            [r"Ubuntu（Python [^）]*3\.92）"],
        ),
    ],
)
def test_source_change_stops_until_readme_is_rewritten(
    readme_repo, source, pattern, replacement, expected
):
    sync_readme(readme_repo)
    rewrite(readme_repo / source, pattern, replacement, count=int(source == CI))
    readme = readme_repo / "README.md"
    before = readme.read_bytes()
    with pytest.raises(SystemExit, match="--write"):
        sync_readme(readme_repo)
    assert readme.read_bytes() == before
    sync_readme(readme_repo, write=True)
    after = readme.read_bytes()
    for sentence in expected:
        assert re.search(sentence, after.decode("utf-8")), sentence
    old, new = before.splitlines(), after.splitlines()
    assert len(old) == len(new)
    assert sum(a != b for a, b in zip(old, new)) == len(expected)
    sync_readme(readme_repo)
    sync_readme(readme_repo, write=True)
    assert readme.read_bytes() == after


def test_rewriting_keeps_prose_and_line_endings(readme_repo):
    readme = readme_repo / "README.md"
    original = readme.read_bytes().replace(b"\n", b"\r\n")
    readme.write_bytes(original)
    rewrite(readme, r"Pillow \d+系", "Pillow 1系")
    sync_readme(readme_repo, write=True)
    assert readme.read_bytes() == original


@pytest.mark.parametrize("copies", [0, 2])
def test_missing_or_duplicated_sentence_is_not_guessed(readme_repo, copies):
    readme = readme_repo / "README.md"
    rewrite(readme, REQUIRED_SENTENCE, lambda match: match[0] * copies)
    before = readme.read_bytes()
    with pytest.raises(SystemExit, match="必須の文書"):
        sync_readme(readme_repo, write=True)
    assert readme.read_bytes() == before


@pytest.mark.parametrize(
    "source,pattern,replacement,message",
    [
        (
            "pyproject.toml",
            r'requires-python = ".*"',
            'requires-python = ">=3.9,!=3.10.1"',
            "requires-python",
        ),
        ("pyproject.toml", PILLOW, "Pillow>=98", "Pillow"),
        (SCANNER, r"(?m)^REQUIRED = ", "NEEDED = ", "REQUIRED"),
        (
            SCANNER,
            r"(?m)^(REQUIRED = .*)$",
            r'\1\nREQUIRED += ("SUPPORT.md",)',
            "REQUIRED",
        ),
        # 1つでも読めない版やOSがあれば、読めた分だけで書かない
        (CI, r'(- python-version: )"[\d.]+"', r"\g<1>3.14", "ci.yml"),
        (CI, r'(- python-version: )"[\d.]+"', r'\1"3.13.1"', "ci.yml"),
        (CI, r'(- python-version: )"[\d.]+"', r'\1["3.13", "3.14"]', "ci.yml"),
        (CI, "runs-on: windows-latest", "runs-on: freebsd-latest", "ci.yml"),
        (CI, "runs-on: windows-latest", "runs-on: ${{ matrix.os }}", "ci.yml"),
        (CI, "runs-on: windows-latest", "runs-on: [self-hosted, linux]", "ci.yml"),
    ],
)
def test_unreadable_source_stops_without_writing(
    readme_repo, source, pattern, replacement, message
):
    rewrite(readme_repo / source, pattern, replacement, count=int(source == CI))
    before = (readme_repo / "README.md").read_bytes()
    with pytest.raises(SystemExit, match=message):
        sync_readme(readme_repo, write=True)
    assert (readme_repo / "README.md").read_bytes() == before


def test_pillow_conditions_must_agree_between_extras(readme_repo):
    rewrite(
        readme_repo / "pyproject.toml",
        PILLOW,
        "Pillow>=98,<99; python_version >= '3.91'",
        count=1,
    )
    with pytest.raises(SystemExit, match="Pillow"):
        sync_readme(readme_repo)


def test_commented_ci_lines_are_ignored(readme_repo):
    rewrite(
        readme_repo / CI,
        r"(?m)^  test-windows:$",
        '  test-windows: # 説明\n    # python-version: "3.99"',
    )
    sync_readme(readme_repo)


@pytest.mark.parametrize(
    "changed,expected",
    [
        (["scripts/readiness_scan.py"], ["scripts/readiness_scan.py"]),
        (["scripts/runtime_smoke_part.py"], ["scripts/runtime_smoke_part.py"]),
        (["docs/git-hooks.md", "SKILL.md"], ["SKILL.md", "docs/git-hooks.md"]),
        (["CHANGELOG.md", "docs/adr/README.md", "LICENSE"], []),
        (["docs/releases/v0.15.0.md"], []),
        (["tests/test_readiness_scan.py", "scripts/mp4_identity.py"], []),
    ],
)
def test_review_candidates_are_files_the_readme_points_to(changed, expected):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert review_candidates(readme, readme, changed) == expected


def test_only_a_prose_change_counts_as_reviewed():
    """自動で書いた値だけが変わった README は、説明文を見直したことにしない。"""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changed = ["README.md", "SKILL.md"]
    values = re.sub(r"Pillow \d+系", "Pillow 1系", readme)
    values = re.sub(r"(?m)^\[\*\*v.*$", "[**v0.0.1**](x) · 前の版", values)
    assert values != readme
    assert review_candidates(readme, values, changed) == ["SKILL.md"]
    prose = readme.replace("## 目的", "## ねらい")
    assert prose != readme
    assert review_candidates(readme, prose, changed) == []


@pytest.mark.parametrize("github", [False, True])
def test_prose_review_notice_does_not_stop(readme_repo, github):
    import os
    import shutil
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("GITHUB_ACTIONS", None)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONUTF8="1")
    if github:
        env["GITHUB_ACTIONS"] = "true"
    shutil.copy2(ROOT / "scripts/release_metadata.py", readme_repo / "scripts")

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=F", "-c", "user.email=f@example.invalid", *args],
            cwd=readme_repo,
            env=env,
            check=True,
            capture_output=True,
        )

    def run(base):
        return subprocess.run(
            [sys.executable, "scripts/release_metadata.py", "--base-ref", base],
            cwd=readme_repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    git("init", "--quiet")
    git("add", ".")
    git("-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "base")
    clean = run("HEAD")
    assert clean.returncode == 0 and "見直し" not in clean.stdout
    with (readme_repo / "scripts/readiness_scan.py").open("a") as stream:
        stream.write("\n# changed\n")
    noticed = run("HEAD")
    assert noticed.returncode == 0, noticed.stderr
    assert "scripts/readiness_scan.py" in noticed.stdout and "見直し" in noticed.stdout
    assert ("::notice file=README.md::" in noticed.stdout) is github
    # リリース手順のように、値だけを書き直した README と一緒でも知らせる
    rewrite(readme_repo / "README.md", r"Pillow \d+系", "Pillow 1系")
    sync_readme(readme_repo, write=True)
    rewrite(
        readme_repo / "pyproject.toml",
        PILLOW,
        "Pillow>=98,<99; python_version >= '3.91'",
    )
    sync_readme(readme_repo, write=True)
    assert "見直し" in run("HEAD").stdout
    missing = run("no-such-ref")
    assert missing.returncode != 0 and "比較元" in missing.stderr
    option = run("--output=leak.txt")
    assert option.returncode != 0 and not (readme_repo / "leak.txt").exists()


def latest_changelog_release(changelog: str) -> tuple[str, str]:
    """CHANGELOGの先頭release見出しを返す。古い見出しへのfallbackはしない。"""
    match = RELEASE_HEADING.search(changelog)
    assert match, "CHANGELOGにrelease見出しが1件もない"
    return match.group("version"), match.group("date")


def test_project_version_matches_latest_changelog_release():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    latest_version, _ = latest_changelog_release(changelog)

    assert version == latest_version


def test_newer_changelog_entry_without_version_bump_is_detected():
    """先頭見出しだけを見るので、古い見出しが残っていてもdriftを検知できる."""
    changelog = "# Changelog\n\n## 0.3.0 - 2026-09-01\n\n- next\n\n## 0.2.0 - 2026-08-01\n\n- current\n"

    latest_version, latest_date = latest_changelog_release(changelog)

    assert latest_version == "0.3.0"
    assert latest_date == "2026-09-01"


def test_changelog_release_versions_are_unique():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = [match.group("version") for match in RELEASE_HEADING.finditer(changelog)]
    assert len(versions) == len(
        set(versions)
    ), "同じversionのrelease見出しが重複している"


def _release_steps():
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    )
    return workflow["jobs"]["release"]["steps"]


def test_release_checks_existing_tag_before_remote_writes(readme_repo):
    """実際のworkflowのshellを、ネットワークのない一時repoで実行する。"""
    import os
    import shutil
    import subprocess

    tmp_path = readme_repo
    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("releaseのUbuntu用shellを実行する検査")
    # hook起動時の外側repo/indexへfixtureのGit操作を向けない。
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "VERSION": "1.2.3",
        }
    )

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=tmp_path, env=env, text=True
        ).strip()

    git("init", "--quiet")
    project = tmp_path / "pyproject.toml"
    project.write_text(
        re.sub(
            r'(?m)^version = ".+"$',
            'version = "1.2.3"',
            project.read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )
    (tmp_path / "CHANGELOG.md").write_text("## 1.2.3 - 2026-11-06\n", encoding="utf-8")
    readme = tmp_path / "README.md"
    current = "[**v1.2.3**](docs/releases/v1.2.3.md) · 2026-11-06 · テスト版"
    facts = readme.read_text(encoding="utf-8").partition("\n## ")
    body = "\n" + facts[1] + facts[2]
    readme.write_text(f"# Sample\n\n{current}\n{body}", encoding="utf-8")
    shutil.copy2(ROOT / "scripts/release_metadata.py", tmp_path / "scripts")
    notes = tmp_path / "docs/releases/v1.2.3.md"
    notes.write_text("# 1.2.3 テスト版\n\n変更内容\n", encoding="utf-8")
    git("add", ".")
    git("-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Fixture")
    expected = git("rev-parse", "HEAD")
    env["GITHUB_SHA"] = expected
    steps = _release_steps()
    verification = steps[1]["run"]
    assert steps[2]["if"] == "inputs.delete-branches != ''"

    def verify():
        return subprocess.run(
            ["bash", "-c", verification],
            cwd=tmp_path,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    # タグなしでは公開や枝削除の前に理由付きで拒否。
    result = verify()
    assert result.returncode != 0 and "承認済みタグ" in result.stderr
    assert git("tag", "--list") == ""
    readme.write_text(
        f"# Sample\n\n<!--\n{current}\n-->\n\n> {current.replace('1.2.3', '1.2.2')}\n{body}",
        encoding="utf-8",
    )
    assert "README" in verify().stderr
    readme.write_text(f"# Sample\n\n{current}\n{body}", encoding="utf-8")
    history = tmp_path / "CHANGELOG.md"
    original = history.read_text(encoding="utf-8")
    history.write_text("## 1.2.4 - 2026-11-7\n\n" + original, encoding="utf-8")
    assert "CHANGELOG" in verify().stderr
    history.write_text(original, encoding="utf-8")
    # 軽量タグ・注釈付きタグとも参照先commitが一致すれば通る。
    for annotated in [False, True]:
        if annotated:
            git("-c", "tag.gpgsign=false", "tag", "-a", "v1.2.3", "-m", "Fixture")
        else:
            git("-c", "tag.gpgsign=false", "tag", "v1.2.3")
        assert verify().returncode == 0
        readme.write_text(
            f"# Sample\n\n{current.replace('1.2.3','1.2.2')}\n{body}", encoding="utf-8"
        )
        assert verify().returncode != 0
        sync_readme(tmp_path, write=True)
        assert readme.read_text(encoding="utf-8") == f"# Sample\n\n{current}\n{body}"
        assert verify().returncode == 0
        git("tag", "-d", "v1.2.3")
    # 版が同じでも別commitを指せば通さない。
    git(
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "Other",
    )
    git("-c", "tag.gpgsign=false", "tag", "v1.2.3")
    before = git("rev-parse", "refs/tags/v1.2.3")
    result = verify()
    assert result.returncode != 0 and "一致しません" in result.stderr
    assert git("rev-parse", "refs/tags/v1.2.3") == before


def test_release_publication_requires_remote_tag(tmp_path):
    """公開shellのgh呼出しを置換し、タグ自動作成禁止の引数を確認する。"""
    import os
    import shutil
    import subprocess

    import pytest

    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("releaseのUbuntu用shellを実行する検査")
    notes = tmp_path / "docs/releases/v1.2.3.md"
    notes.parent.mkdir(parents=True)
    notes.write_text("# テスト版\n\n変更内容\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "VERSION": "1.2.3",
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_SHA": "a" * 40,
            "RUNNER_TEMP": str(tmp_path),
        }
    )
    # 同じshell内の関数で外部送信を止め、実際のargvだけを記録する。
    shell = (
        'gh() { printf "%s\\n" "$@" > "$RUNNER_TEMP/argv"; };\n'
        + _release_steps()[-1]["run"]
    )
    result = subprocess.run(
        ["bash", "-c", shell],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "argv").read_text(encoding="utf-8").splitlines()
    assert args[:3] == ["release", "create", "v1.2.3"]
    assert "--verify-tag" in args
    assert args[args.index("--target") + 1] == env["GITHUB_SHA"]
    assert args[args.index("--repo") + 1] == "owner/repo"


def test_cleanup_rejects_unverifiable_branch_before_deleting(tmp_path):
    import os
    import shutil
    import subprocess

    import pytest

    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("releaseのUbuntu用shellを実行する検査")
    env = dict(os.environ, BRANCHES="first second", GITHUB_REPOSITORY="example/repo")
    runner = r"""
gh() {
    if [ "$1" = pr ]; then echo 0; else echo delete_called; fi
}
git() {
    case "${!#}" in
        refs/heads/first) return 0 ;;
        refs/heads/second) return 128 ;;
        *) return 2 ;;
    esac
}
"""
    cleanup = next(
        step
        for step in _release_steps()
        if step.get("name") == "Delete stale remote branches"
    )
    result = subprocess.run(
        ["bash", "-c", runner + cleanup["run"]],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 128
    assert "remote branch lookup failed" in result.stdout
    assert "delete_called" not in result.stdout
    assert "already gone" not in result.stdout
