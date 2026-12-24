"""利用者の使い方の確認（verify-repo-preflight）が、今の版で期待どおりに終わること。"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / ".claude" / "skills" / "verify-repo-preflight" / "verify.py"


def test_利用者の使い方で期待どおりに動く(tmp_path):
    done = subprocess.run(
        [sys.executable, str(VERIFY), "--keep", str(tmp_path / "evidence")],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    # gitleaks の無い環境と Windows では、フックの項目だけ未確認（2）になる
    assert done.returncode in (0, 2), done.stdout + done.stderr
    assert (done.returncode == 2) == ("  未確認 " in done.stdout)
    assert "  OK  " in done.stdout and "  NG  " not in done.stdout
    assert (tmp_path / "evidence" / "check_scan.log").is_file()
