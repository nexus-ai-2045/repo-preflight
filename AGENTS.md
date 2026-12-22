# repo-preflight Agent Rules

作業前に [リポジトリの目的](REPO_GOAL.md) と [公開範囲](PREFLIGHT.md) を確認する。

## Repository identity

- expected remote: `nexus-ai-2045/repo-preflight`
- 書き込み前にrepo root、remote、branch、upstream、ahead / behind、dirty stateを確認する。

## Human review stoplines

現在会話で対象と操作を明示した人間レビューがあるまで、push、PR、release、repository visibility変更、外部送信、hook install、automation enablement、auth / secret / production設定変更を実行しない。

## Verification

[開発手順](CONTRIBUTING.md) に沿って `python scripts/local_check.py --base-ref origin/main` を実行する。

## 個人名義を出さない（絶対）

- 持ち主の個人名義（本名、私用のメール、OS のアカウント名、端末名、それらを含むホームのパス）を、チャット・PR・Issue・コミット（名義とメッセージ）・ファイル・共有フォルダ・ログのどこにも書かない。確認のためでも書かない。
- 検査が「照合する名前が無い」などで止まっても、ユーザーに名前を書かせる案や、エージェントが値を書き込む案を出さない。照合する値は `local_identity_guard.py`（repo-preflight の `scripts/`）が実行中の環境から自動で集め、表示も保存もしない。
- 値を表示するコマンド（`whoami`、`id -F`、`echo $HOME`、`git config user.email` など）の出力をチャットやファイルへ貼らない。比べる必要があるときは一致・不一致だけを出す。
- コミットの作成者とコミッターは公開用の名義（nexus-ai-2045 の GitHub noreply）だけにする。書き込み前に `python <repo-preflight>/scripts/local_identity_guard.py --public-name nexus-ai-2045 --public-name nexus_ai config` で確かめ、push 前は同じスクリプトの `check` を使う。
- push 前検査や identity guard を緩めない・回避しない（`--no-verify`、`core.hooksPath` の付け替え、照合リストの無効化をしない）。止まったら、値を出さずに原因の箇所を直す。
- 開発道具が自動で付ける痕跡（`Co-Authored-By` の共著者行・セッション行・作業URL・PR本文の署名）は禁止しない（2026-11-20 所有者決定）。緩めたのはこの痕跡の検査だけで、個人名義（個人メール・照合リスト・名簿外の人のメール・伏せ字・形不正の共著者行）と、上の identity guard・個人情報・秘密情報の検査は今までどおり止める。道具の noreply と `TOOL_COAUTHOR_EMAILS` の明示一覧だけが名簿なしで通る。

## 規則と強制手段

| 規則 | 強制手段 |
| --- | --- |
| CIでは対応不明を全件テストの成功で埋めない。例外は、対象リポジトリの設定が `unmatched_files: all_tests` を選んだときの、規則の無いファイルだけ（ADR-0027）。 | `local_check.py --ci` の実行判定、`test_ci_unknown_blocks_successful_fallback`、`test_ci_runs_unmatched_files_only_with_the_owner_opt_in`。 |
| テストの代役関数も実関数の呼出し契約に従う。 | 公開名義境界テストの `create_autospec`。 |
| OSごとの実行形式・ファイル名・リンク形式をfixtureで区別する。 | 固定pinの実行ファイルコピー、診断の全OS文字列検査とPOSIX実ファイル検査、runtimeテストの `_remove_checkout`、native CI。 |
| CLIのOS互換検査で同じ実履歴を繰り返し走査しない。 | `test_self_intents.py` の同一tree・2コミット・空差分の実Git検査と、選択された代表Linux環境の全履歴検査。 |
