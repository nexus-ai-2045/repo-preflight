# 検査の流れと設定の置き場所

Repo Preflight は、指定された Git リポジトリを読み、検査した範囲と停止理由を JSON で返します。検査を使う人や CI が、その結果を見て次の操作を決めます。

## 検査の流れ

1. [CLI](../scripts/readiness_scan.py) が対象のルートと Git の参照を確定します。差分を調べる場合は比較元が先端の祖先かを確認します。
2. 作業中のファイルと、指定範囲の履歴を調べます。秘密情報、個人パス、名義、必須文書を別々に判定します。検査できない形式や上限超過は結果に記録します。
3. 各項目を集計し、開始時に固定した参照と再照合します。通常の検査は `repo-preflight.scan/v3` を返します。
4. `--intent` を指定すると、[操作前の確認](../scripts/dialogue_gate.py) が必要な設定や承認を添えて `repo-preflight.dialogue/v3` を返します。送信・公開の実行と結果確認は呼び出し側が担当します。

### 検査器を変更するとき

外部から呼ぶ入口は `scripts/readiness_scan.py` です。引数の処理、判定結果、検出規則、媒体、名義、履歴の処理を分けています。検査の合格記録には、入口と実行時に読み込んだ部品を合わせた照合値を使います。[部品の境界と照合方法](adr/0022-readiness-scan-facade-and-parts.md)

| 対象 | どこで確認するか |
|---|---|
| 作者・コミッター・共著者、追加行 | [名義と公開用の検査](../scripts/identity_gate.py) |
| 文字列を組み立てた個人パス | [静的な文字列の復元](static-string-recovery.md) |
| 画像・音声・文書の検査条件 | [形式別の対応範囲](runtime-support.md) |
| Git の保存データを直接検査する処理 | [保存データの検査](../scripts/git_data_privacy_gate.py) |
| 文書と実装の整合性 | [整合性検査](repository-consistency-gate.md) |

## このリポジトリの設定

単発の検査は対象リポジトリを読み取ります。次の設定は Repo Preflight 自身の開発・公開に使います。利用先にこのフォルダを丸ごとコピーする手順はありません。

| ファイル | 用途 |
|---|---|
| [`.repo-preflight/ratchet-baseline.json`](../.repo-preflight/ratchet-baseline.json) | 全項目が0件の基準値ファイル。0でない件数は共通CIとpre-pushで止まります。公開コマンドは指定の基準値ファイルがあることも確認します。[理由](adr/0029-all-zero-baseline-only.md) |
| [`.repo-preflight/identity-fixture-exceptions.txt`](../.repo-preflight/identity-fixture-exceptions.txt) | Gitフックと履歴検査で使う、既知のテストデータのパスと内容の照合値。同じ名前でも内容が変われば再検査します。 |
| [`.repo-preflight/reviewed-synthetic-fixtures.json`](../.repo-preflight/reviewed-synthetic-fixtures.json) | 公開済みの合成データを再審査した記録。明示指定された場合に限り、検査器に同梱された版と照合します。[適用条件](adr/0021-public-fixture-policy-trust.md) |
| [`.repo-preflight-consistency.json`](../.repo-preflight-consistency.json) | README のコマンド、リンク、実装と一緒に更新する文書やテストを指定します。 |
| [`.test-selection.json`](../.test-selection.json) | 変更ファイルに対応するテストを指定します。対応を確定できない変更はCIで停止します。 |

必須チェックの `ratchet` は、Git が追跡しているファイルと無視対象が重なると停止します。手元では `python scripts/check_tracked_ignored.py` で同じ検査を実行し、`git ls-files --cached --ignored --exclude-standard` で該当ファイルを確認できます。共通CIで検出件数が0件かを判定する処理は [`preflight_ratchet.py`](../scripts/preflight_ratchet.py) が担当します。

## 検査先で起こること

- [Gitフックの導入](git-hooks.md)を選んだ場合に、Gitの管理領域にフックと登録内容を保存します。
- 確認事項の[表示を抑える設定](intent-dialogue-options.md)を保存すると、対象ルートに `.repo-preflight.json` ができます。
- [共通CI](publish-and-ci-gate.md)を導入するときは、利用先のワークフローで検査器の版を指定します。

## 検査結果を使うとき

ファイル名、内容、履歴、リモートURL、Gitの出力は検査対象の入力です。ローカルのPython・Git・ファイル権限と、実行する検査器の版を確認してください。[信頼する範囲と脅威](threat-model.md)

通常のローカル検査だけでは、GitHub上の設定や現在のCI結果は確定しません。非公開の送信先確認や例外の適用には、GitHubの現在の状態を照会します。`configure_settings` は設定を読み取り、[変更案](../scripts/github_settings_gate.py)を提示します。PRの検査結果やレビューの照合には[専用の確認手順](cli-reference.md#prレビューの収束確認)があります。

[GitHub Actions](../.github/workflows/ci.yml) は変更内容に応じて Linux の Python 3.11・3.13、Windows の Python 3.13、macOS の Python 3.9 で試験します。公開前には、ログ、ライセンス、第三者素材も人が確認します。[保証と制約](guarantees-and-limits.md)
