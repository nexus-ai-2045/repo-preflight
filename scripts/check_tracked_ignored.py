"""Git が追跡しているファイルと無視対象の重複を検査する。"""

import subprocess
import sys


def main() -> int:
    try:
        paths = subprocess.check_output(
            ["git", "ls-files", "--cached", "--ignored", "--exclude-standard", "-z"],
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        print("Git の追跡ファイルを取得できません。", file=sys.stderr)
        return 2
    if paths:
        print(
            "追跡中のファイルが無視対象です。手元で "
            "git ls-files --cached --ignored --exclude-standard を確認してください。",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
