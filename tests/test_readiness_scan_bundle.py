import ast
import hashlib
import importlib.util
import os
import shutil
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FACADE = SCRIPTS / "readiness_scan.py"
PART_PREFIX = "readiness_scan_"
FORBIDDEN_NAMES = {
    "__file__",
    "__import__",
    "compile",
    "eval",
    "exec",
    "globals",
    "importlib",
    "runpy",
    "subprocess",
}
FORBIDDEN_ATTRIBUTES = {("os", "environ"), ("sys", "modules"), ("os", "getenv")}


def load_facade(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = load_facade(FACADE, "readiness_scan_bundle_tests")


def part_files():
    return sorted(SCRIPTS.glob(PART_PREFIX + "*.py"))


def expected_digest(entries):
    lines = "".join(
        name + "\0" + hashlib.sha256(data).hexdigest() + "\n"
        for name, data in sorted(entries.items())
    )
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def test_bundle_names_match_part_files():
    assert MODULE.scanner_bundle_names() == tuple(
        sorted([FACADE.name] + [path.name for path in part_files()])
    )


def test_bundle_digest_covers_facade_and_every_part():
    entries = {FACADE.name: FACADE.read_bytes()}
    entries.update({path.name: path.read_bytes() for path in part_files()})
    assert MODULE.scanner_bundle_sha256() == expected_digest(entries)


def test_identity_cache_key_uses_bundle_digest():
    assert MODULE._scanner_source_sha256() == MODULE.scanner_bundle_sha256()


def bundle_entries(scripts, **extra):
    entries = {FACADE.name: (scripts / FACADE.name).read_bytes()}
    entries.update(
        {
            path.name: path.read_bytes()
            for path in sorted(scripts.glob(PART_PREFIX + "*.py"))
        }
    )
    entries.update(extra)
    return entries


def shipped_part_names():
    return [path.name for path in part_files()]


def copied_scripts(tmp_path):
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts)
    return scripts


def test_loading_a_part_extends_the_bundle(tmp_path):
    scripts = copied_scripts(tmp_path)
    facade = load_facade(scripts / FACADE.name, "readiness_scan_bundle_probe")
    before = facade.scanner_bundle_sha256()
    probe = scripts / (PART_PREFIX + "probe.py")
    probe.write_bytes(b"VALUE = 1\n")

    first = facade._part(PART_PREFIX + "probe")
    assert first.VALUE == 1
    assert probe.name in facade.scanner_bundle_names()
    with_probe = facade.scanner_bundle_sha256()
    assert with_probe != before
    assert with_probe == expected_digest(bundle_entries(scripts))

    assert facade._part(PART_PREFIX + "probe") is first

    probe.write_bytes(b"VALUE = 2\n")
    second = facade._part(PART_PREFIX + "probe")
    assert second is not first
    assert second.VALUE == 2
    assert facade.scanner_bundle_sha256() not in (before, with_probe)


def test_executed_part_is_the_hashed_part(tmp_path):
    scripts = copied_scripts(tmp_path)
    facade = load_facade(scripts / FACADE.name, "readiness_scan_bundle_same_size")
    probe = scripts / (PART_PREFIX + "probe.py")
    probe.write_bytes(b"VALUE = 1\n")
    facade._part(PART_PREFIX + "probe")
    stamp = probe.stat()
    probe.write_bytes(b"VALUE = 9\n")
    os.utime(probe, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert facade._part(PART_PREFIX + "probe").VALUE == 9
    assert facade.scanner_bundle_sha256() == expected_digest(
        bundle_entries(scripts, **{probe.name: b"VALUE = 9\n"})
    )


def test_unloaded_part_stops_the_bundle_digest(tmp_path):
    scripts = copied_scripts(tmp_path)
    facade = load_facade(scripts / FACADE.name, "readiness_scan_bundle_unloaded")
    (scripts / (PART_PREFIX + "stray.py")).write_bytes(b"VALUE = 1\n")
    with pytest.raises(RuntimeError, match="scanner_part_not_loaded"):
        facade.scanner_bundle_sha256()


def test_only_scanner_parts_can_be_loaded():
    for name in ("identity_gate", "local_check", "readiness_scan_../x", "x"):
        with pytest.raises(ImportError, match="scanner_part_name_rejected"):
            MODULE._part(name)


def test_failed_part_is_not_registered(tmp_path):
    scripts = copied_scripts(tmp_path)
    facade = load_facade(scripts / FACADE.name, "readiness_scan_bundle_broken")
    (scripts / (PART_PREFIX + "broken.py")).write_bytes(b"raise RuntimeError('x')\n")
    with pytest.raises(RuntimeError, match="x"):
        facade._part(PART_PREFIX + "broken")
    assert "_" + PART_PREFIX + "broken" not in sys.modules
    (scripts / (PART_PREFIX + "broken.py")).unlink()
    assert facade.scanner_bundle_names() == tuple(
        sorted([FACADE.name] + shipped_part_names())
    )


def test_part_loading_works_from_executed_bytes(tmp_path):
    scripts = copied_scripts(tmp_path)
    scanner = scripts / FACADE.name
    module = types.ModuleType("_managed_readiness_bundle_tests")
    module.__file__ = str(scanner)
    exec(compile(scanner.read_bytes(), str(scanner), "exec"), module.__dict__)
    (scripts / (PART_PREFIX + "probe.py")).write_bytes(b"VALUE = 3\n")
    assert module._part(PART_PREFIX + "probe").VALUE == 3
    assert module.scanner_bundle_names() == tuple(
        sorted([FACADE.name, PART_PREFIX + "probe.py"] + shipped_part_names())
    )


def seams(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            yield node.id
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in FORBIDDEN_NAMES:
                    yield alias.name
                if root in ("os", "sys") and alias.asname not in (None, root):
                    yield alias.name + " as " + alias.asname
        if isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root in FORBIDDEN_NAMES:
                yield node.module
            for alias in node.names:
                if alias.name in FORBIDDEN_NAMES or (root, alias.name) in (
                    FORBIDDEN_ATTRIBUTES
                ):
                    yield node.module + "." + alias.name
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and (node.value.id, node.attr) in FORBIDDEN_ATTRIBUTES
        ):
            yield node.value.id + "." + node.attr


def test_seam_detector_catches_indirect_access():
    leaks = {
        "from os import environ": "os.environ",
        "from os import getenv": "os.getenv",
        "from sys import modules": "sys.modules",
        "import os as o": "os as o",
        "import sys as s": "sys as s",
        "import os\nos.environ": "os.environ",
        "__import__('subprocess')": "__import__",
        "globals()['x']": "globals",
        "from importlib import util": "importlib",
        "exec('x = 1')": "exec",
    }
    for source, hit in leaks.items():
        assert hit in set(seams(ast.parse(source))), source
    assert list(seams(ast.parse("import os\nfrom pathlib import Path\n"))) == []


def test_failed_reload_keeps_the_previous_part(tmp_path):
    scripts = copied_scripts(tmp_path)
    facade = load_facade(scripts / FACADE.name, "readiness_scan_bundle_reload")
    probe = scripts / (PART_PREFIX + "probe.py")
    probe.write_bytes(b"VALUE = 1\n")
    first = facade._part(PART_PREFIX + "probe")
    probe.write_bytes(b"raise RuntimeError('y')\n")
    with pytest.raises(RuntimeError, match="y"):
        facade._part(PART_PREFIX + "probe")
    assert sys.modules["_" + PART_PREFIX + "probe"] is first


def test_parts_have_no_seams():
    found = {
        path.name: sorted(set(seams(ast.parse(path.read_text(encoding="utf-8")))))
        for path in part_files()
    }
    assert {name: hits for name, hits in found.items() if hits} == {}


READER_ROOTS = ("scripts", "tests", "templates", ".github", "runtime")
READER_SUFFIXES = {".py", ".sh", ".yml", ".yaml", ".json", ".toml"}


def candidate_readers():
    for root in READER_ROOTS:
        for path in sorted((ROOT / root).rglob("*")):
            if path.is_file() and path.suffix in READER_SUFFIXES:
                yield path


# CIの実行環境を選ぶ表。部品をパス名の文字列としてだけ持ち、読み込まない。
CI_SCOPE = "ci_runner_scope"
PATH_ONLY_READERS = {
    f"scripts/{CI_SCOPE}.py",
    f"tests/test_{CI_SCOPE}.py",
}
FILE_LOADERS = ("importlib", "runpy", "__import__", "exec(")


def mentions_a_part(relative, source, names):
    if relative in PATH_ONLY_READERS and not any(
        loader in source for loader in FILE_LOADERS
    ):
        for name in names:
            source = source.replace(f'"scripts/{name}.py"', "")
    return any(name in source for name in names)


def test_path_only_readers_may_list_a_part_but_not_load_it():
    names = ["readiness_scan_identity"]
    listed = '{"scripts/readiness_scan_identity.py"}'
    for relative in PATH_ONLY_READERS:
        assert not mentions_a_part(relative, listed, names)
        assert mentions_a_part(relative, "import readiness_scan_identity", names)
        for loader in FILE_LOADERS:
            assert mentions_a_part(relative, f"{loader} {listed}", names)
    assert mentions_a_part("scripts/other.py", listed, names)


def test_parts_are_reached_only_through_the_facade():
    names = [path.stem for path in part_files()]
    excluded = {FACADE.resolve(), Path(__file__).resolve()}
    excluded.update(path.resolve() for path in part_files())
    readers = [
        path.relative_to(ROOT).as_posix()
        for path in candidate_readers()
        if path.resolve() not in excluded
        and mentions_a_part(
            path.relative_to(ROOT).as_posix(),
            path.read_text(encoding="utf-8", errors="replace"),
            names,
        )
    ]
    assert readers == []


def test_reader_search_covers_nested_folders():
    found = {path.relative_to(ROOT).as_posix() for path in candidate_readers()}
    assert any(path.startswith(".github/workflows/") for path in found)
    assert any(path.count("/") >= 2 for path in found)


REPORT = MODULE._report
STATUSES = ("pass", "fail", "unknown", "tool_error", "not_configured")


def gate(**overrides):
    arguments = {
        "identity_gate": {"status": "pass"},
        "allowed_identities_configured": False,
        "require_private_identity": False,
        "private_identity_report": {"status": "not_configured"},
        "target_diff": False,
        "release": False,
    }
    arguments.update(overrides)
    return REPORT.gating(**arguments)


GATING_CASES = {
    "repository": gate(),
    "target_diff": gate(target_diff=True),
    "release": gate(release=True),
    "attribution": gate(allowed_identities_configured=True),
    "required_private": gate(require_private_identity=True, target_diff=True),
    "covered_identity": gate(
        identity_gate={"status": "fail", "reason": "private_patterns_not_configured"},
        allowed_identities_configured=True,
    ),
}


def test_gating_sets_follow_scan_mode():
    always = set(REPORT.ALWAYS_GATED_CHECKS) | {"repository_consistency"}
    repository = set(REPORT.REPOSITORY_SCOPE_CHECKS)
    assert GATING_CASES["repository"].names == always | repository
    assert GATING_CASES["target_diff"].names == always
    assert GATING_CASES["release"].names == always | repository | set(
        REPORT.RELEASE_CHECKS
    )
    assert GATING_CASES["attribution"].names == always | repository | {
        "public_attribution"
    }
    assert GATING_CASES["required_private"].names == always | {"private_identity_scan"}
    assert GATING_CASES["covered_identity"].names == (
        always | repository | {"public_attribution"}
    ) - {"identity_gate"}


@pytest.mark.parametrize("reason_matches", [True, False])
@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize("required", [True, False])
def test_identity_gate_is_covered_only_by_public_attribution(
    reason_matches, allowed, required
):
    reason = "private_patterns_not_configured" if reason_matches else "other"
    result = gate(
        identity_gate={"status": "fail", "reason": reason},
        allowed_identities_configured=allowed,
        require_private_identity=required,
    )
    covered = reason_matches and allowed and not required
    assert ("identity_gate" not in result.names) is covered
    if covered:
        assert result.identity_gate_override == {
            "status": "not_configured",
            "reason": "private_patterns_not_configured",
            "covered_by": "public_attribution",
        }
    else:
        assert result.identity_gate_override is None


@pytest.mark.parametrize("status", STATUSES)
def test_required_private_identity_is_always_gated(status):
    required = gate(
        require_private_identity=True, private_identity_report={"status": status}
    )
    assert "private_identity_scan" in required.names
    optional = gate(private_identity_report={"status": status})
    assert ("private_identity_scan" in optional.names) is (status != "not_configured")


def test_covered_identity_override_is_a_fresh_value():
    first = GATING_CASES["covered_identity"].identity_gate_override
    first["status"] = "changed"
    assert GATING_CASES["covered_identity"].identity_gate_override is first
    assert (
        gate(
            identity_gate={
                "status": "fail",
                "reason": "private_patterns_not_configured",
            },
            allowed_identities_configured=True,
        ).identity_gate_override["status"]
        == "not_configured"
    )


def expected_status(statuses):
    if "tool_error" in statuses:
        return "tool_error"
    if "fail" in statuses or "unknown" in statuses:
        return "blocked"
    return "pass"


@pytest.mark.parametrize("case", sorted(GATING_CASES))
@pytest.mark.parametrize("tool_error", [True, False])
@pytest.mark.parametrize("fail", [True, False])
@pytest.mark.parametrize("unknown", [True, False])
def test_aggregate_status_priority_for_each_gated_set(case, tool_error, fail, unknown):
    names = sorted(GATING_CASES[case].names)
    planted = [
        status
        for status, wanted in (
            ("tool_error", tool_error),
            ("fail", fail),
            ("unknown", unknown),
        )
        if wanted
    ]
    checks = {name: {"status": "pass"} for name in names}
    checks["human_visual_review"] = {"status": "fail"}
    checks["outside_gate"] = {"status": "tool_error"}
    for offset, status in enumerate(planted):
        checks[names[offset * 3]] = {"status": status}
    assert REPORT.aggregate_status(checks, GATING_CASES[case].names) == (
        expected_status(planted)
    )


@pytest.mark.parametrize("status", STATUSES)
def test_aggregate_status_reads_every_gated_check(status):
    names = GATING_CASES["release"].names
    for name in sorted(names):
        checks = {other: {"status": "pass"} for other in names}
        checks[name] = {"status": status}
        assert REPORT.aggregate_status(checks, names) == expected_status([status])


def test_moved_report_names_are_republished_by_the_facade():
    for name in (
        "SCHEMA",
        "GUARANTEES",
        "NON_GUARANTEES",
        "boundary_sections",
        "format_boundary_text",
        "dialogue_exit_code",
        "format_check_line",
        "format_human_report",
        "unexpected_exception_issue",
        "report_exit_code",
    ):
        assert getattr(MODULE, name) is getattr(REPORT, name)


def test_secret_rules_are_published_by_the_facade():
    part = MODULE._secrets
    for name in ("SECRET_PATTERNS", "SECRET_RULE_IDS", "_zip_exact", "secret_matches"):
        assert getattr(MODULE, name) is getattr(part, name)


CLI = MODULE._cli


def test_moved_cli_names_are_republished_by_the_facade():
    for name in (
        "DEFAULT_CONSISTENCY_BASE_REF",
        "AUDIENCE_CHOICES",
        "MODE_CHOICES",
        "ScanOptions",
        "valid_initial_private_scope",
        "_emit",
        "prompt_from_stdin",
        "prompt_text",
        "prompt_choice",
        "prompt_yes_no",
    ):
        assert getattr(MODULE, name) is getattr(CLI, name)


def test_default_input_function_is_the_moved_prompt():
    for function in (
        MODULE.main,
        MODULE.resolve_options,
        MODULE.collect_interactive_options,
        CLI.resolve_options,
        CLI.collect_interactive_options,
    ):
        assert function.__kwdefaults__["input_fn"] is CLI.prompt_from_stdin


def test_cli_part_receives_the_gate_the_facade_loads(monkeypatch):
    gate = types.SimpleNamespace(
        INTENTS=("only_intent",), intent_needs_scan=lambda intent: False
    )
    monkeypatch.setattr(MODULE, "load_dialogue_gate", lambda: gate)
    parsed = MODULE.build_parser().parse_args(["--intent", "only_intent"])
    options = MODULE.resolve_options(parsed, stdin_is_tty=False)
    assert (options.repo, options.intent) == (None, "only_intent")


def test_interactive_menu_prints_the_boundary_text_of_the_facade(monkeypatch):
    monkeypatch.setattr(MODULE, "format_boundary_text", lambda: "boundary-marker")
    lines = []
    MODULE.collect_interactive_options(input_fn=lambda _: "", output_fn=lines.append)
    assert "boundary-marker" in lines
    lines.clear()
    parsed = MODULE.build_parser().parse_args(["--interactive"])
    MODULE.resolve_options(
        parsed, stdin_is_tty=True, input_fn=lambda _: "", output_fn=lines.append
    )
    assert "boundary-marker" in lines


MEDIA = MODULE._media


def test_moved_media_names_are_republished_by_the_facade():
    for name in (
        "CMO3_SUFFIX",
        "CMO3_ENTRY_NAME",
        "_CMO3_XOR_TABLE",
        "_ZIP_LOCAL_HEADER",
        "media_kind",
        "media_candidate",
        "_metadata_media_names",
    ):
        assert getattr(MODULE, name) is getattr(MEDIA, name)


def test_git_port_calls_the_run_subprocess_the_facade_has_now(monkeypatch):
    calls = []
    monkeypatch.setattr(
        MODULE, "run_subprocess", lambda *args, **kwargs: calls.append((args, kwargs))
    )
    MODULE.GitPort().run_subprocess(["git", "status"], cwd="here")
    assert calls == [((["git", "status"],), {"cwd": "here"})]


def test_media_part_reaches_git_through_the_port(monkeypatch):
    requested = []

    def fake_run_subprocess(args, **kwargs):
        requested.append(list(args))
        return types.SimpleNamespace(returncode=1)

    monkeypatch.setattr(MODULE, "run_subprocess", fake_run_subprocess)
    identity = types.SimpleNamespace(
        report={"provider_kind": "bundled_canonical", "media_adapter_sha256": None}
    )
    monkeypatch.setattr(
        MODULE,
        "_load_media_providers",
        lambda _: types.SimpleNamespace(),
    )
    with pytest.raises(RuntimeError, match="git_history_inventory_failed"):
        MODULE._inspect_history_media(Path("."), "0" * 40, 10, ("asset.png",), identity)
    assert requested == [["git", "cat-file", "blob", "0" * 40]]


IDENTITY = MODULE._identity


def test_moved_identity_names_are_republished_by_the_facade():
    for name in (
        "_is_coauthor_line",
        "effective_identity",
        "_guard_worktree_parent_components",
        "IdentityScanCache",
        "IDENTITY_SCAN_CACHE_VERSION",
        "_IDENTITY_SCAN_CACHE_DISABLED",
        "_IDENTITY_SCAN_CACHE_MAX_ENTRIES",
        "_IDENTITY_SCAN_CACHE_MAX_BYTES",
        "_HEX64",
    ):
        assert getattr(MODULE, name) is getattr(IDENTITY, name)
    assert issubclass(MODULE.PrivateIdentityScan, IDENTITY.PrivateIdentityScan)


def test_identity_port_calls_the_names_the_facade_has_now(monkeypatch):
    port = MODULE.PrivateIdentityScan.port
    monkeypatch.setattr(MODULE, "media_kind", lambda data, names=(): ("kind", data))
    monkeypatch.setattr(MODULE, "media_candidate", lambda data, names=(): "candidate")
    monkeypatch.setattr(MODULE, "secret_matches", lambda data: ("secret", data))
    monkeypatch.setattr(MODULE, "text_has", lambda patterns, data: (patterns, data))
    monkeypatch.setattr(MODULE, "SECRET_PATTERNS", "patterns")
    monkeypatch.setattr(
        MODULE, "diagnostic_evidence_label", lambda label, scan=None: "label"
    )
    assert port.media_kind(b"x") == ("kind", b"x")
    assert port.media_candidate(b"x") == "candidate"
    assert port.secret_matches(b"x") == ("secret", b"x")
    assert port.secret_text_has(b"x") == ("patterns", b"x")
    assert port.diagnostic_evidence_label("a") == "label"


def test_patched_check_reaches_the_label_probe(monkeypatch, tmp_path):
    monkeypatch.delenv("PUBLIC_IDENTITY_GUARD_SCRIPT", raising=False)
    monkeypatch.delenv("PUBLIC_IDENTITY_DENYLIST", raising=False)
    scan = MODULE.PrivateIdentityScan(tmp_path, False)
    assert scan.report["status"] == "not_configured"
    scan.checker = lambda *args: None
    seen = []

    def check(self, data, **kwargs):
        seen.append(bytes(data))
        self.findings += 1

    monkeypatch.setattr(MODULE.PrivateIdentityScan, "check", check)
    assert scan.label_status("probe.txt") == "private"
    assert seen == [b"probe.txt"]


def test_identity_lines_load_the_gate_only_for_coauthor_lines(monkeypatch):
    def unavailable():
        raise ImportError("identity_gate_unavailable")

    monkeypatch.setattr(MODULE, "load_identity_gate", unavailable)
    author = "A <a@example.invalid>|A <a@example.invalid>"
    assert MODULE._identity_line_mismatch(author, "A <a@example.invalid>") is False
    with pytest.raises(ImportError):
        MODULE._identity_line_mismatch("A <a@example.invalid>", None)
    with pytest.raises(ImportError):
        MODULE._coauthor_line_blocked("A <a@example.invalid>")


def test_cache_reads_the_environment_when_it_opens(monkeypatch, tmp_path):
    scan = types.SimpleNamespace(checker=None, report={})
    calls = []

    def setting():
        calls.append("setting")
        return MODULE._identity_cache_setting()

    monkeypatch.setenv(MODULE.IDENTITY_SCAN_CACHE_ENV, "off")
    assert (
        MODULE.IdentityScanCache.open(
            tmp_path,
            scan,
            None,
            "",
            setting=setting,
            cache_home=lambda: calls.append("home"),
            scanner_sha256=lambda: calls.append("sha"),
            distribution_version=lambda name: calls.append(name),
        )
        is None
    )
    assert calls == ["setting"]
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "late"))
    assert MODULE._identity_cache_home() == str(tmp_path / "late")


def test_patched_revision_resolver_reaches_history(monkeypatch):
    def resolver(repo, rev_args):
        raise RuntimeError("resolver_probe")

    monkeypatch.setattr(MODULE, "fixed_history_revisions", resolver)
    with pytest.raises(RuntimeError, match="resolver_probe"):
        MODULE.history_hits(Path("."))


def test_parent_blob_reads_the_budget_and_git_the_facade_has_now(monkeypatch):
    requested = []
    monkeypatch.setattr(MODULE, "run", lambda repo, *args: (0, "10"))
    monkeypatch.setattr(
        MODULE,
        "run_subprocess",
        lambda args, **kwargs: requested.append(list(args))
        or types.SimpleNamespace(returncode=1),
    )
    monkeypatch.setattr(MODULE, "_HISTORY_BATCH_BUDGET_BYTES", 5)
    assert MODULE.verified_parent_blob(Path("."), "0" * 40) is None
    assert requested == []
    monkeypatch.setattr(MODULE, "_HISTORY_BATCH_BUDGET_BYTES", 100)
    with pytest.raises(RuntimeError, match="git_history_inventory_failed"):
        MODULE.verified_parent_blob(Path("."), "0" * 40)
    assert requested == [["git", "cat-file", "blob", "0" * 40]]


def test_comparison_parent_reaches_git_through_the_facade(monkeypatch):
    requested = []
    monkeypatch.setattr(
        MODULE,
        "run_subprocess",
        lambda args, **kwargs: requested.append(list(args))
        or types.SimpleNamespace(returncode=1),
    )
    with pytest.raises(RuntimeError, match="git_target_diff_inventory_failed"):
        MODULE.comparison_parent(Path("."), "base", "commit")
    assert requested == [["git", "show", "-s", "--format=%P", "commit"]]


def test_added_lines_use_the_text_rule_the_facade_has_now(monkeypatch):
    monkeypatch.setattr(
        MODULE,
        "run_subprocess",
        lambda args, **kwargs: types.SimpleNamespace(
            returncode=0, stdout=b"@@ -0,0 +1 @@\n+probe\n"
        ),
    )
    monkeypatch.setattr(MODULE, "text_has", lambda patterns, data: data == b"probe")
    assert MODULE.diff_added_lines_have(Path("."), MODULE.PATH_PATTERNS, "HEAD")


def test_commit_identity_view_loads_the_gate_the_facade_has_now(monkeypatch):
    def unavailable():
        raise ImportError("identity_gate_unavailable")

    monkeypatch.setattr(MODULE, "load_identity_gate", unavailable)
    with pytest.raises(ImportError):
        MODULE.private_commit_identity_view(b"tree x\n\nbody", "A <a@example.invalid>")


HISTORY = MODULE._history


def test_moved_history_names_are_reached_through_the_facade():
    assert MODULE._decode_scannable_text is HISTORY._decode_scannable_text
    for name in (
        "fixed_history_revisions",
        "changed_committed_entries",
        "submission_text",
        "verified_parent_blob",
        "private_commit_identity_view",
        "history_hits",
        "diff_added_lines_have",
        "comparison_parent",
        "target_diff_personal_path_hits",
    ):
        assert callable(getattr(HISTORY, name))
        assert getattr(MODULE, name) is not getattr(HISTORY, name)


def test_history_port_reads_the_names_the_facade_has_now(monkeypatch):
    port = MODULE.HistoryPort()
    for name in MODULE.HistoryPort._NAMES:
        marker = object()
        monkeypatch.setattr(MODULE, name, marker)
        assert getattr(port, name) is marker
    with pytest.raises(AttributeError):
        port.scan
    assert port.SubprocessError is MODULE.subprocess.SubprocessError
    assert isinstance(port, MODULE.GitPort)
