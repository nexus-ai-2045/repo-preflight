# 開発に参加する

## 準備

Git と Python 3.11 以上を使います。リポジトリのルートで仮想環境を作り、テスト用の依存を入れます。

```sh
python -m venv .venv
```

macOS と Linux では `source .venv/bin/activate`、Windows の PowerShell では `.venv\Scripts\Activate.ps1` で有効にします。

```sh
python -m pip install -e ".[test]"
python scripts/runtime_smoke.py --repo .
```

秘密情報の検出を試すテストには、[固定した版の gitleaks](references/gitleaks-pins.json) が必要です。[対応する環境と検査範囲](docs/runtime-support.md)も確認してください。

## 変更を確かめる

1. 挙動を変えるときは、その差を再現するテストを先に書きます。
2. 比較元を更新してから、次のコマンドで関係するテスト、名義、文書とコードの整合性を確認します。

```sh
git fetch origin main
python scripts/local_check.py --base-ref origin/main
```

3. 対応するテストを確認するには `python scripts/local_check.py --plan-tests --json` を使います。依存関係が変わる場合は全件が選ばれることがあります。[検査の選び方](OPERATIONS.md)
4. PRを出す前に[セルフレビューの20項目](docs/pr-self-review.md)を差分に当てます。この文書は配布元で管理し、CIで内容の一致を確認しています。

## 守ること

- 検査器は対象を読み取ります。送信や公開の操作は呼び出し側に置いてください。
- 検査できなかった状態は失敗として伝えます。秘密情報や個人情報の実値はテスト出力や報告に残さないでください。
- CI では Linux の Python 3.11・3.13、Windows の Python 3.13、macOS の Python 3.9 を使います。コードは Python 3.9 でも読み込めるようにし、パスと改行の違いを考慮してください。

[脆弱性の報告](SECURITY.md) · [参加にあたっての約束](CODE_OF_CONDUCT.md)
