# Repo Preflight

GitHubに送る前に、ファイルとコミット履歴からAPIキー、個人メール、端末のパスを探します。手元のリポジトリを指定して、どこを確認すればよいかを調べられます。

[**v0.15.0**](docs/releases/v0.15.0.md) · 2026-12-17 · 初回送信の確認と、変更に応じたCI

[手元で試す](#最短の検査) · [結果を読む](#結果の読み方) · [導入による変更](#検査先には何が増えるか) · [AIから使う](#aiエージェントから使う)

## 目的

たとえば、設定ファイルからAPIキーを消しても、削除前のコミットを送れば相手にキーが届きます。送信前に、今のファイルと過去の履歴を一緒に確認します。

```mermaid
flowchart TD
    files["作業中のファイル"] --> scan["手元で検査"]
    history["コミット履歴"] --> scan
    scan -->|指摘・検査エラー| fix["場所と理由を確認"]
    fix -->|修正して再検査| scan
    scan -->|合格| review["人が内容と送信先を確認"]
    review -->|承認| send["GitHubへ送信"]
```

## 使い方

### 最短の検査

テキストと標準PNGを調べるには、GitとPython 3.9以上が必要です。まず一時的なサンプルで起動を確認します。

```bash
git clone https://github.com/nexus-ai-2045/repo-preflight.git
cd repo-preflight
python scripts/runtime_smoke.py --repo .
```

`status` が `pass` ならサンプルの検査は完了です。すでにAI用のスキルを導入していて `checkout_foreign` と出た場合は、[導入元の確認方法](docs/runtime-support.md)を参照してください。

次に、`/path/to/your-repo` を調べたいリポジトリのルートに置き換えます。コマンドは引き続き `repo-preflight` の中で実行します。

```bash
python scripts/readiness_scan.py --repo /path/to/your-repo
```

> **初回に `identity_gate` で止まったら**
>
> 公開を許可する名前とメールを設定します。設定ファイルは検査対象の外に置き、`PREFLIGHT_PRIVATE_PATTERNS_FILE` で指定してください。[名義の設定と照合範囲](docs/cli-reference.md#名義の設定)

### 結果の読み方

通常の検査はJSONを返します。最初に `status`、次に `checks` の中で止まった項目を見ます。

| `status` | 終了コード | 次にすること |
|---|---|---|
| `pass` | 0 | 調べた範囲を確認し、共有する内容をレビューする |
| `blocked` | 1 | 指摘されたファイルや履歴、足りない設定を確認し、直して再実行する |
| `tool_error` | 2 | 読み取れなかった履歴や、依存ツールの状態を確認する |

[ファイル・行・コミットの見つけ方](docs/diagnostics.md) · [CLIの全引数と終了コード](docs/cli-reference.md)

### 検査先には何が増えるか

上のコマンドは検査先を読み取ります。検査先に `.repo-preflight/` を作ったり、Gitフックを登録したりする操作はありません。

| やりたいこと | 設定する場所 |
|---|---|
| 手元で必要なときだけ調べる | 上のコマンドで対象を指定すれば使えます。 |
| commit や push の前に自動で止める | [Gitフックを導入](docs/git-hooks.md)すると、対象のGit管理領域にファイルを置き、ローカルの `core.hooksPath` を設定します。 |
| GitHubでマージ前に検査する | [共通CIを導入](docs/publish-and-ci-gate.md#2-共通-ci-ゲート)し、対象のワークフローと必須チェックを設定します。 |
| コード変更と文書のずれも調べる | 対象に [`.repo-preflight-consistency.json`](docs/repository-consistency-gate.md) を置きます。 |

このリポジトリも自身の公開前検査に Repo Preflight を使っています。`.repo-preflight/` にあるのは、[CIの基準値と過去のテストデータの照合記録](docs/architecture.md#このリポジトリの設定)です。

### AIエージェントから使う

PRを作る前に `origin/main` からの変更を確認する例です。名義の設定に加え、`PUBLIC_IDENTITY_DENYLIST` に個人情報の照合リストの絶対パスを指定してください。

```bash
python scripts/readiness_scan.py --repo /path/to/your-repo \
  --intent open_pr --base-ref origin/main --human
```

`--intent` は、AIと人の対話に使う確認事項を返します。`ready_after_confirmation` と表示されたら、対象と操作を確認してから進みます。[AI用の手順](SKILL.md) · [初回の非公開送信](SKILL.md#今回の操作と完了地点) · [公開前の確認](docs/publish-and-ci-gate.md)

## できること

- **履歴と作業中のファイル**から、既知の秘密情報や個人パスの候補を探します。
- **名義**を照合します。共著者行では登録済みのメールや許可されたツールの noreply を受け入れ、個人メールや未登録のメールで止めます。
- **必須の文書**（`README.md`、`LICENSE`、`SECURITY.md`、`CONTRIBUTING.md`、`PREFLIGHT.md`）の有無を確認します。

## 制約

- 取得していない履歴や、対応外の形式に含まれる情報は確認できません。画像やPDFなどには追加の依存があります。Pillowを使う検査はPython 3.11以上とPillow 13系が必要です。[ファイル形式別の対応範囲](docs/runtime-support.md)
- 検査結果はその時点で読めた範囲のものです。PR本文、コメント、ログ、配布する権利は別途確認してください。[保証する範囲](docs/guarantees-and-limits.md)
- 通常の検査は送信や公開を実行しません。GitHub上での実行結果と保護設定は別に確認します。[公開手順とCIの基準値](docs/publish-and-ci-gate.md)

## 開発とリリース

通常のCIは Ubuntu（Python 3.11・3.13）で動きます。Windows 固有の変更には Windows（Python 3.13）、macOS の処理や Python 3.9 専用の依存を変えた場合は macOS（Python 3.9）を追加します。

開発環境は `python -m pip install -e ".[test]"` で準備します。

[開発手順](CONTRIBUTING.md) · [設計と構成](docs/architecture.md) · [設計判断の記録](docs/adr/README.md) · [登録した個人情報のCI検査](docs/private-identity-ci.md) · [設定の確認](references/github-settings.md) · [運用とリリース](OPERATIONS.md)

[GitHub Releases](https://github.com/nexus-ai-2045/repo-preflight/releases) · [変更履歴](CHANGELOG.md) · [セキュリティ報告](SECURITY.md) · [MITライセンス](LICENSE)
