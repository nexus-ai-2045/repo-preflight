# Changelog

## Unreleased

### 使われていない3つの道具を消す

- `scripts/ai_entry_contract.py`（AI 入口ファイルの検査）、`scripts/github_pr_review_snapshot.py`（PR レビュー状況の表示）、`scripts/benchmark_git_hooks.py`（フックの速さの計測）と、専用のテスト・文書を消しました。送信前の検査、共通 CI、Git フックの判定は変わりません（ADR-0030）。
- **更新時の注意**: この3つを直接呼んでいる場合は、v0.15.0 のタグのファイルを使ってください。

### README を元データに自動でそろえる

- `scripts/release_metadata.py` が、README の版の行に加えて、対応する Python、Pillow の条件、必須文書、CI の OS と Python の版も元データから書き直します。PR の文書検査とリリースの直前に、ずれていれば止めます（ADR-0031）。
- 説明文は自動で変えません。README が案内しているコマンドや文書を変えたのに README の説明文を変えていない PR では、見直しの候補を知らせます。知らせるだけで、止めません。

### 質問を隠せる期間を最大30日にする

- 推奨・任意の質問を隠す選択肢から、90日と無期限を外しました。`--dismissal-mode` は `7d` と `30d` だけを受け付けます。
- **更新時の注意**: 以前の版で記録した無期限・90日の設定も、記録日から30日を過ぎると再び質問します。記録日を読めない記録では隠しません。`.repo-preflight.json` を書き換える必要はありません。

### `PREFLIGHT.md` を必須の文書から外す

- `required_documents` の必須文書を `README.md`、`LICENSE`、`SECURITY.md`、`CONTRIBUTING.md` の4つにしました。`PREFLIGHT.md` は無くてもよく、残っていても必須文書の検査では不合格にしません。目印の検査、検査結果の `invalid` 欄、テンプレートを削除しました（ADR-0028）。
- **更新時の注意**: 共通 CI を古い版に固定しているリポジトリは、固定先をこの版以降へ上げてから `PREFLIGHT.md` を消してください。先に消すと古い検査が不合格にします。

### 0 でない基準値を認めない

- 共通 CI のラチェットは、指摘が1件でもあれば止めます。0 でない件数を持つ基準値ファイルは、CI でも pre-push でも `blocked` になります。1件直して別の1件を足すと件数が同じで通っていた穴を塞ぎました。`stale_baseline` は廃止し、基準値を更新する引数は全件 0 のファイルを書くだけにしました。比較元を渡す引数は受け取りますが、判定は変わりません（ADR-0029）。
- **更新時の注意**: 0 でない基準値を持つリポジトリは、この版へ上げる前に指摘を直し、基準値を全件 0 にしてください。

### 公開ガードのすり抜けを塞ぐ

- `scripts/publish_guard_hook.py` が、値を文字で読めない公開設定の変更も止めます。公開先を変数で渡す `gh repo edit` や、本文をファイルで渡す `gh api` での変更が対象です。前から止めていた操作は今も止めます。残るすり抜けは [docs/publish-and-ci-gate.md](docs/publish-and-ci-gate.md) に書きました。

### Git フックが止まった理由を出す

- 登録と今の環境が食い違って止まったとき、`hook_conflict` に続けて理由（`python_changed` など）と直し方の場所を出します。これまでは理由が分かりませんでした。直し方は [docs/git-hooks.md](docs/git-hooks.md) の「止まったとき」に書きました。

### 利用者の使い方で確かめる手順を足す

- 仮のリポジトリで検査・共通 CI の判定・公開ガード・Git フックを動かし、止まる物が止まるかを確かめるスキル `verify-repo-preflight` を足しました。CI でも動きます。

### PDF 検査の固定版を pypdf 7.4.2 に上げる

- `media`・`test` の pypdf を 7.4.1 から 7.4.2 に上げました。ASCII85 の展開の上限を下げる安全面の修正を含みます。
- `scripts/media_identity.py` の版の照合を 7.4.2 にし、中身が変わった内部実装 1 つ（`pypdf._reader`）の SHA-256 を 7.4.2 の wheel から取り直しました。ほかの 2 つは同じ中身でした。

### PDF 検査の固定版を pypdf 7.4.1 に上げる

- `media`・`test` の pypdf を 7.3.1 から 7.4.1 に上げました。ASCII85 の展開と、展開した中身の保持に上限を付ける安全面の修正を含みます。
- `scripts/media_identity.py` の版の照合を 7.4.1 にし、中身が変わった内部実装 2 つ（`pypdf._reader`・`pypdf.generic._data_structures`）の SHA-256 を 7.4.1 の wheel から取り直しました。`pypdf.generic._utils` は同じ中身でした。
- pypdf 7.4 は、XRef stream の中の `/XRefStm` を読めなくても警告だけで続けます。その PDF を合格にしないことを試験で固定しました。
- 検査用の PyYAML の固定を 6.0.4 から 6.0.5 に上げました。

### gitleaks の見落としを塞ぐ

- 公開コマンドが、公開される全 branch / tag の履歴を固定した版の gitleaks でも調べるようにしました。これまでは内蔵の規則だけを見ていて、gitleaks だけが見つける形（Google API キー、base64 の鍵、`.env` のパスワードなど）が残っていても `ready` になりました。公開コマンドを使う環境には固定した版の gitleaks が必要です。
- gitleaks が呼び出した git が失敗したとき、合格ではなく `tool_error` にします。git が何も出さずに失敗したときと、途中で強制終了されたときも、git 自身の終了の記録（trace2）で見分けます。ステージした差分の検査も同じです。
- マージコミットだけに入った変更と、`.gitattributes` の `-diff`・`binary` で差分を隠したファイルも調べます。pre-push、共通 CI ゲート、全 ref 検査に共通です。

### dependabot だけが作った PR の題名と本文の日本語検査を外す

- `identity_gate.py` の PR の題名と本文の日本語検査は、作者と事象を起こした者がともに `dependabot[bot]`（`type: Bot`）で、PR のコミットがすべて dependabot の名義（記録者は GitHub）のときだけ外す。利用側のリポジトリで題名を日本語にする設定は要らない。人が作った PR、dependabot の枝に人がコミットを足した PR、bot を名乗る別の login は今までどおり見る。秘密情報・名義などのほかの検査は外さない（ADR-0025。ADR-0024 の本文の見出しだけ外す形を置き換えた）。

## 0.15.0 - 2026-12-17

### 送信先と公開対象の確認

- 空の非公開リポジトリへの初回送信で、指定した送信先と origin、GitHub上の公開範囲を確認します。
- 公開前に確認したコミットと、実際に公開するブランチ・タグを照合します。変更があれば再確認を求めます。
- GitHubの既定ブランチに適用される保護設定を調べ、変更案を表示します。

### 検査と導入手順の整理

- 通常の検査、Gitフック、共通CIがそれぞれどこに設定を置くかを [README](README.md) にまとめました。起動確認は一時リポジトリで完結し、サンプル検査が止まった場合にも失敗を返します。
- Gitの保存データを検査した報告に、入口と読み込んだ部品を合わせた照合値を追加しました。
- 変更したファイルに応じてCIの実行環境を選びます。追跡中のファイルと無視対象の重複はGitで直接検査し、文書CIの依存をpytestに絞りました。
- 未導入の運用契約、廃止済みの `base-guard` 専用コード、旧CI用の配布ファイルを削除しました。過去の配布物は [v0.14.0 の記録](https://github.com/nexus-ai-2045/repo-preflight/blob/v0.14.0/vendor/README.md) で確認できます。

### Dependabot の更新範囲と日本語の題名

- `.github/dependabot.yml` の pip を `versioning-strategy: increase-if-necessary` にし、範囲がすでに新しい版を許すなら下限を上げない（Python 3.9 で入らない版へ下限を上げる PR を作らない）。題名の先頭を `依存更新` にする（ADR-0024）。
- `identity_gate.py` の PR 文面の日本語検査は、作者が `dependabot[bot]`（`type: Bot`）のときだけ「本文に日本語の見出しがない」を外す。題名の日本語と、ほかの検査は外さない。

### PDF 検査の固定版を pypdf 7.3.1 に上げる

- `media`・`test` の pypdf を 7.0.0 から 7.3.1 に上げた。7.0.1〜7.3.1 は画像バッファ・相互参照 stream・CMap・名前付き destination などの資源上限を足す安全面の修正を含む。
- `scripts/media_identity.py` の版の照合を 7.3.1 にし、束縛している内部実装 3 つ（`pypdf._reader`・`pypdf.generic._data_structures`・`pypdf.generic._utils`）の SHA-256 を 7.3.1 の wheel から取り直した。版や実装が違えば止める仕組み（ADR-0014）は変えない。

### 依存関係と版番号の変更を区別する

- 版番号だけを更新する場合はリリースの検査を選びます。依存関係を変えたときやTOMLを比較できなかったときは全テストを選びます。変更した他のファイルの検査も加えます。[選択の仕組み](docs/adr/0023-dependency-manifest-runs-all-tests.md)
- README 冒頭の版、日付、変更内容、リリースノートへのリンクを同期し、PR作成時と公開直前に照合します。

### 開発ツールの共著者行と公開名義の検査

- `Co-Authored-By` の共著者行、セッション行（`Claude-Session` など）、Claude・Codex・Cursor・ChatGPT の作業・セッションURL、PR本文の署名は、検査で止めない（2026-11-20 所有者決定）。個人名義の検査は緩めない。
- 共著者行のメールが通るのは、名簿（公開許可名義）にあるもの、道具の noreply（`users.noreply.github.com`、local 部に `noreply` / `no-reply`）、明示一覧 `TOOL_COAUTHOR_EMAILS`、予約ドメインだけ。個人メール・照合リストの個人名義・名簿にない会社メール・伏せ字・メールの形でないものは止める（文言は「名簿にないメールの形」「共同作者行が伏せ字」「共同作者行の形が不正」）。
- 共著者以外の署名行（`Signed-off-by` など）は従来どおり許可名義と完全一致。

#### 移行の注意

- 秘密情報の規則 `claude_session` を廃止した。`reviewed-secret-exceptions` に `rule: claude_session` の既存エントリがあっても、読み捨てて読み込みを壊さない（廃止した規則 ID は `RETIRED_RULE_IDS`）。未知の規則 ID は従来どおり読み込みエラー。
- 非公開設定の旧キー `reject_all_coauthors` は廃止した。登録済みの設定に残っていても読み捨てる（値は使わない）。
- `.gitleaks.toml` のセッション行・作業URLの独自規則を削除した。既定の秘密情報の規則だけを使う。
- `identity_gate.py` の `SESSION_TRACE_RES`・`session_trace_found` と、診断の「セッション行あり」を削除した。

### readiness_scan の窓口 `scan()` を段の関数に分ける

- `scripts/readiness_scan.py` の `scan()`（本体 929 行）を、9 つの段の関数（`_scan_scope_error`・`_resolve_scan_target`・`_load_scan_inputs`・`_required_documents`・`_scan_worktree`・`_scan_history`・`_collect_checks`・`_aggregate_report`・`_recheck_refs`）に分け、`scan()` の本体を段を順に呼ぶ 150 行にした（ADR-0022）。段の関数には元の文を同じ順番のまま移し、早期の return と `try` の範囲も変えていない。git で確かめた走査の対象は小さな型 `_ScanTarget` にまとめ、以後の段は書き換えない。段の関数は窓口に置くので、試験が差し替える窓口の名前は、段の中からも呼ぶ時点の値で読む。`scan()` の名前と引数、呼ぶパス・終了コード・出力の JSON は変わらない。窓口の中身が変わるので、名義検査の合格控えは 1 回だけ全部外れる。

### readiness_scan の履歴と差分の検査を部品に移す

- `scripts/readiness_scan.py` から、履歴の検査（`history_hits`・`fixed_history_revisions`・`changed_committed_entries`・`verified_parent_blob`・`submission_text`・`private_commit_identity_view`）と差分の検査（`diff_added_lines_have`・`comparison_parent`・`target_diff_personal_path_hits`・`_decode_scannable_text`）を部品 `scripts/readiness_scan_history.py` に移した（ADR-0022）。部品は窓口の名前を、窓口が呼ぶたびに作る `HistoryPort` から読む。`HistoryPort` は `GitPort` を継ぎ、属性を読んだ時点の窓口の値（`run`・`fixed_history_revisions`・`text_has`・`SECRET_PATTERNS`・`_HISTORY_BATCH_BUDGET_BYTES` など）を返すので、試験が窓口の名前を差し替えても部品の奥まで届く。窓口には同じ引数の薄い関数が残る。呼ぶパス・引数・終了コード・出力の JSON は変わらない。部品が 1 つ増えるので、名義検査の合格控えは 1 回だけ全部外れる。

### readiness_scan の名義の判定と控えを部品に移す

- `scripts/readiness_scan.py` から、登録済み個人情報の本文検査（`PrivateIdentityScan` の `check`・`label_status`・`record_location`・`result` など）・合格の控え（`IdentityScanCache` と `IDENTITY_SCAN_CACHE_VERSION` などの定数）・コミットの名義の行の判定（`_is_coauthor_line`・`_coauthor_line_blocked`・`_identity_line_mismatch`・`_identity_line_allowed`・`effective_identity`）・`normalized_personal_path_matches`・`_guard_worktree_parent_components` を部品 `scripts/readiness_scan_identity.py` に移した（ADR-0022）。`PrivateIdentityScan` は、環境変数・同梱 file・provider の実行を受け持つ `__init__` だけを窓口の派生クラスに残し、本文の判定は部品の基底クラスが持つ。部品は窓口の判定（媒体の種類・秘密情報の規則・報告名の伏せ方）を、派生クラスの `IdentityPort` から呼ぶたびに読む。控えは、環境変数・`_scanner_source_sha256`・版の照会を窓口から関数として受け取り、変更前と同じ時点で呼ぶ。`identity_gate.py` と `identity_normalization.py` の読み込みは窓口に残る。呼ぶパス・引数・終了コード・出力の JSON は変わらない。部品が 1 つ増えるので、名義検査の合格控えは 1 回だけ全部外れる。

### readiness_scan の媒体の判定を部品に移す

- `scripts/readiness_scan.py` から、媒体の種類の判定（`media_kind`・`media_candidate`）・`.cmo3` の展開（`cmo3_contents_xml`）・履歴の媒体メタデータ検査（`_inspect_history_media`・`_metadata_media_names`）・コミット済み媒体の一覧（`changed_committed_media_entries`）を部品 `scripts/readiness_scan_media.py` に移した（ADR-0022）。部品は git を直接呼ばず、窓口が呼ぶたびに作る `GitPort` を引数で受け取る。`GitPort.run_subprocess` は、呼ばれた時点の窓口の `run_subprocess` へ転送するので、試験が窓口の名前を差し替えても部品の奥まで届く。兄弟ファイルの読み込み（`media_metadata.py`・`media_identity.py`・`caff_archive.py`）と、試験が差し替える `CMO3_MAX_XML_BYTES`・`_MEDIA_METADATA_DECODED_BUDGET_BYTES` は窓口に残り、呼ぶたびに部品へ渡す。呼ぶパス・引数・終了コード・出力の JSON は変わらない。部品が 1 つ増えるので、名義検査の合格控えは 1 回だけ全部外れる。

### readiness_scan の引数と対話入力を部品に移す

- `scripts/readiness_scan.py` から、引数の定義・検査オプションの解決・対話入力・`ScanOptions` を部品 `scripts/readiness_scan_cli.py` に移した（ADR-0022）。部品は兄弟ファイルを読まないので、窓口の `build_parser`・`resolve_options`・`collect_interactive_options` が、`dialogue_gate` を読み込む関数と境界文を作る関数を渡す薄い関数として同じ名前・同じ引数で残る。呼ぶパス・引数・`--help` の出力・終了コード・出力の JSON は変わらない。部品が 1 つ増えるので、名義検査の合格控えは 1 回だけ全部外れる。

## 0.14.0 - 2026-11-14

### 既存のglobalフックを保持して共通AI入口へ導入する

- 単一のglobalフックを明示して継承する導入を追加した。元ファイルとglobal設定を保ち、対象repoのローカル登録だけを追加・解除する。固定gitleaksは専用変数で選び、PATH全体を差し替えない。
- Claude Codeと共有agentsの入口からGitフック管理を呼べるようにした。配布前に全対象のcheckout衝突を検査し、不明な実ディレクトリや通常ファイルがあれば既存入口を書き換えず停止する。管理元が失われた入口から対象repo内のコードへfallbackしない。
- 新規リポジトリ作成を専用入口へ縛らず、コメント禁止lintは今回の共通導入条件としない。

### 不合格の種類と修正箇所をその場で示す

- フックとスキャンに、検出種別・安全な相対ファイル名・行番号・短縮コミットID・名義欄・非公開設定の項目番号を持つ診断を追加した。個人情報や秘密の実値を再掲せず、未取得の位置は未確定とする。
- 判定と件数を維持し、場所の探索は不合格時だけ既存の本文・差分から行う。診断の上限と、提供元が一致・不一致しか返さない場合の範囲は[診断の説明](docs/diagnostics.md)に記した。

### Gitフックの管理と履歴検査の重複削減

- POSIX向けの`manage_git_hooks.py`で、導入前確認・状態確認・導入・更新・解除を扱う。既存フックを元の場所へ残して成功後に呼び継ぎ、解除時に元の登録状態へ戻す。既存の`core.hooksPath`設定は上書きせず、未設定の場合だけローカルに登録する。管理対象の改変、同時操作や途中状態では停止する。端末への自動導入は行わない。
- コミット本文の読取りをGitのbatch処理へまとめ、readiness側のGit環境隔離と既存の呼出し注入契約を維持した。全ref監査では共通祖先のLFSポインタ検査を一度にまとめた。検査対象・基準値・タグ注釈・gitleaks検査は減らさない。
- 実際のフックを合成リポジトリで測る`benchmark_git_hooks.py`を追加した。比較は固定した検査器に対して交互に実行し、失敗と処理対象を確認する。運用方法と測定の限界は[Gitフックの説明](docs/git-hooks.md)に記した。

### pypdf を 7.0.0 に上げる

- optional の `media`・`test` 依存の pypdf を 6.21.4 から 7.0.0 に上げた。PDF 検査が束縛する pypdf の内部実装の source hash（`_reader`・`generic._data_structures`・`generic._utils`）も新しい版に合わせた。pdfminer の hash は変わらない。
- pypdf 7 で削除されたモジュール定数 `pypdf.filters.ZLIB_MAX_OUTPUT_LENGTH` の代わりに、`pypdf.overwrite_configuration(zlib_maximum_output_length=...)` で Flate 展開の上限を同じ値に設定する。
- pypdf 7.0.0 は Python 3.10 以上を要するので、両方の依存に `python_version >= '3.10'` を付けた。Python 3.9 の PDF 検査はこれまでどおり dependency unavailable で止まる。3.9 では pypdf で合成 PDF を作るテストを飛ばす。3.9 で止まることの確認は、pypdf を読み込まずに走る試験に分けて残した。

### readiness_scan の出力の約束と集計を部品に移す

- `scripts/readiness_scan.py` から、出力の約束の定数・報告の整形・終了コード・検査結果の集計を部品 `scripts/readiness_scan_report.py` に移した（ADR-0022）。集計は、どの検査を判定に入れるかを決める `gating` と、tool_error・fail/unknown・pass の優先順で全体の status を決める `aggregate_status` の 2 つの純粋関数にした。窓口は移した名前を同じ名前で出し続け、呼ぶパス・引数・終了コード・出力の JSON は変わらない。部品が 1 つ増えるので、名義検査の合格控えは 1 回だけ全部外れる。

### readiness_scan を部品に分けるための照合値の仕組み

- `scripts/readiness_scan.py` に、同じフォルダの部品（`scripts/readiness_scan_*.py`）を読み込む `_part` と、窓口と部品の全体から照合値を取る `scanner_bundle_sha256()` を足した（ADR-0022）。報告処理の部品も同じ照合値に含め、呼ぶパス・引数・終了コード・出力のJSONは維持する。
- 名義検査の合格控えは、この照合値で検査器の版を見分ける。値の書き方が変わるので、既存の控えは 1 回だけ全部外れる。判定は変わらず、最初の検査に時間がかかるだけである。

### CIと検査入口を整理する

- YAML内のPR本文・全ref検査処理と、`local_check.py`の依存解析を部品へ移した。同じ履歴の反復走査と同一文字列の重複検索を減らし、検査範囲と失敗時の停止を維持した。CI全体の安定した高速化率は未確認。
- CIと通常の選択検査は、対応不明の変更を停止する。`local_check.py`の関連テスト実行用の互換入口だけはポリシー内の全件へ切り替える。計画・個人名義・未処理check IDの停止も維持する。
- 主要なCLI入口の通過・停止と終了コードを特性試験で固定した。
- READMEを最短手順・依存条件・AI連携・結果の読み方へ整理し、詳細をCLI参照へ移した。

## 0.13.0 - 2026-11-02

### CI の環境を必要な分に絞る

- CI の環境を 7 つから 4 つにした（ubuntu の Python 3.11・3.13、Windows の 3.13、macOS の 3.9）。Mac の 3.11・3.13 と Linux の 3.9 を外した。直近 16 回の CI 失敗のうち、これらの環境だけで落ちた回は 0 回で、いつも残す環境と一緒に落ちていた。job の合計時間はおよそ半分になる。必須チェック `test (3.11)`・`test (3.13)` の名前は変えていない。

### repository が検査範囲と実行環境を所有する

- 差分から実際の Python import・明示ファイル参照・支持する CLI 呼出しをたどり、必要な test と周辺の consumer を選ぶ。単語一致による偽の依存を除き、未知の対応は停止する。全件 test への自動 fallback は行わない。
- owner の `mapped` scope と、必須 companion 検査だけを加える `supplement` を分離。ファイル単位の source root と、変更版・policy・selector の hash 束縛を支持する。Python 以外の汎用依存解析や任意の動的 Python 実行の完全解析は保証しない。
- CI と手元は repository の選択 policy と実行環境を使う。固定版を参照する利用先の採用は別途必要で、release だけで自動更新しない。

### PRIVATE 名義検査と媒体検査

- PRIVATE 送信の期待名義を構造化した commit 欄へ限定し、公開時の名義検査と本文・媒体の検査を維持する。更新 push の対象は未送信 commit に限定する。
- MP4 の JPEG カバーを型付き metadata として検査し、合成 MP4 の回帰試験を実機 ffprobe から分離する。

### 依存の警告を解消

- optional の `media`・`test` 依存の pypdf を 6.21.2 から 6.21.4 に上げ、GitHub の Dependabot 警告（high 7件）を解消。PDF 検査が束縛する pypdf の内部実装の source hash（`_reader`・`generic._data_structures`）も新しい版に合わせた。`generic._utils` と pdfminer の hash は変わらない。

## 0.12.0 - 2026-10-30

### 保護変更を登録された判断連鎖へ結び付ける

- `base-guard`に設計判断と具体的な差分判断のSSH署名検証を追加。対象repository・PR・base branch・操作・保護パス・差分hash・信頼設定hashを照合し、親のhash、範囲、有効期間、取消を検証する。証拠や信頼設定が無い場合は従来どおり停止し、必須検査や承認元設定の変更は通常の差分承認で免除しない。
- 導入テンプレートは固定した検証器を使い、PRコードを実行せずGit objectとして読む。信頼設定は最新baseから取得してcommit SHAへ固定し、判定の前後にGitHubの現在の対象を照合する。取得失敗・baseやheadの変化は停止し、古いevent-baseへ戻さない。`--decision-request`は未署名の確認対象を表示するだけで、承認・署名・送信を行わない。
- 保証するのは登録鍵による署名であり、その場で物理的な人間が操作した証明ではない。既存利用先への導入と実際の署名元の選定・登録は未実施で、別PRへの承認流用や複数PRにまたがる委任には対応しない。詳しくは[判断連鎖の説明](docs/human-decision-chain.md)と[リリースノート](docs/releases/v0.12.0.md)を参照。

## 0.11.0 - 2026-10-29

### 公開ダミー例外の自己承認を拒否

- すべての例外形式で実際のrepositoryと公開状態を照合し、publicではv3だけ、privateでは既存v1/v2だけを認める。公開用台帳は固定した検査器のcommitに同梱された内容へ束縛し、target台帳や未コミットの変更による自己承認・旧形式への切替を拒否する。既存CIの自動読込みなし、内容hash・件数・期限、独立したsecret検査を維持する。[ADR-0021](docs/adr/0021-public-fixture-policy-trust.md)に移行と攻撃検証を記録。

### Pillow媒体検査の安全な下限

- Python 3.9のcore（text・標準PNG）を維持し、Pillowを利用するGIF・PSD・画像メタデータ・PDF画像検査だけをPython 3.11以上とPillow `>=13,<14`へ限定する。入力の読取り前に実版と配布metadataを照合し、旧版・不明版・欠損を拒否する。guardのPillow 11固定を削除し、既存13のhashを維持する。旧互換指定と移行は[ADR-0019](docs/adr/0019-pillow-media-runtime-floor.md)を参照。

### 非公開送信に限定したメタデータ検査

- `--media-inspection metadata`を追加。実際のprivate originと今回のcommit済み送信範囲を照合し、動画・画像のメタデータを原本のSHA-256・Git objectへ束縛して検査する。映像・画像の内容のプライバシーは検証しない。既定strict検査は維持し、public・releaseではこの限定モードを拒否する。

### 形式別の媒体検査

- PDF・MP3・限定H264 MP4を同梱adapterから既存の文字・画像検査へ接続。worktreeとGit blobのextension/magicを同じ入口で確認する。MP4は同一sourceのstrict Hachoir・packet・全decode・traceを結合し、container補集合とSEI UUID/payload/連結viewを検査する。外部providerにbinary exemptionを与えない。
- decoder環境の完全束縛まで媒体のclean-pass cache lookup/recordを停止。adapter hashとdecoder versionsを値非表示のreportへ残す。

- PDFの原本stream read範囲をobject identityへ束縛し、header/comment/free objectを含む補集合とPDF文字列escapeを既存parserで検査。正しいxrefのコメント・free文字objectの見逃しを回帰化した。依存版/source hash、Flate完全消費、位置・EOF・resourceを検証し、GoTo navigation/構造属性/Type3 glyphの役割を区別する。PDF lexerはPython 3.10+、埋込みfont検査は3.11+のoptional依存とし、core3.9は維持。

- 既存readerの標準null互換を明示known-free参照だけに限定し、元free bytesの検査・strict読取り・競合拒否を維持。mailtoを非送信のmetadataとして原文/percent復号を確認する。CJK glyph名の測定に基づきunique文字列数のみ既存100000 object上限へ整合し、文字量2MBや他上限を変更しない。

- 実FontFileの既存guarded Type1 decoderとexact readstring/object結合を追加し、raw/decrypted metadata・comments・unused sourceを検査。通常のTilingPattern/Function graphicsをinert sourceとして確認し、checksumだけは公式warning診断へ分離する。全table/glyphの読取り、未知/破損・予算超過拒否、原本bytes保持は維持。

- PDFの全linked xref componentを同一原本の既存strict readerで確認し、上書きされた圧縮metadata・旧actionも省略しない。XRef streamのW/Index/decoded長と全消費、graph/cycle、global budgets、exact source rangeの同一性を検査する。
- MP4の全decoder入力をmov・external drefs/absolute無効・file/pipeへ限定。復号された合成secretをworktreeと削除済み履歴の既存secret gateへ接続し、Hachoir/helper SHA/decoder版・固定diagnosticを残す。

### 検出精度と大きな文書の差分

- 検出用の標準正規表現と個人パスを構文・役割で区別し、未知のsuffixや親参照は停止する。公開済み合成負例は既存v3の有限signatureと全内容hash・対象・件数・期限・レビュー記録へ束縛する。秘密情報や個人語の検出は維持する。
- 大きな文書の変更は厳密一致する両端を先に確定し、残りへ既存の比較予算を適用する。全文の復元文脈と出典対応を維持し、判定不能時は全文検査へ戻す。公開前の全履歴検査は省略しない。

### その他の変更

- 手元の検査の入口 `scripts/local_check.py` を追加。既定の full は、CI が回す試験と検査のうち手元で回せるものを全部回す（PR 本文の検査・base_guard・全 ref の走査は CI でだけ回る）。途中の作業用に、差分に関係する検査だけを回す quick を用意（CI の代わりではない）。個人情報の検査はどのモードでも、コミット済みの全差分・ステージ・未ステージ・未追跡の全部を見る。要約だけを画面に出し、全文はログファイルへ落とす。

- PR 本文の日本語ひな形（変更点・なぜ・確かめたこと・影響範囲）の写し元を `templates/github/pull_request_template.md` に追加。新しいリポへ写す元で、このリポ自身は既存の `.github/PULL_REQUEST_TEMPLATE.md` を使い続ける。
- 名義の検査のファイル単位の例外（`.repo-preflight/identity-fixture-exceptions.txt`）に、他リポ note-publishing-suite の README 用の画面 GIF を2件足した（品質係が全コマを目視して OK、2026-10-25）。SHA256 で固定し、そのパスでその中身のときだけ外す。試験で他リポの行に GIF を許し、承認の記録として決まった書き方だけを通す。
- 旧履歴 `719dc3a` の本人採用済みADR-0012を再構築後のmain `ad1531f` へ移植。検証済みPNG/JPEGのcoding・pixel・CRC領域とGit相対名を本文から区別し、metadataの全UTF-16 alignment・strict復号・不正入力の停止を維持する。現行PSD/GIF対応と公開名義policyは変更しない。

- `scripts/local_identity_guard.py` の読み飛ばしを、許可名義の一覧（`references/public-commit-identities.json`：nexus の noreply と許可済みの bot）に載った名義だけに絞った。git の global のメールは、一覧に載ったものだけを外し、ほかの GitHub の noreply はローカル部分とログイン名も個人名義として止める。端末名はこれまでどおり集め、一覧の語（例「bot」）だけを照合から外す（`dependabot[bot]` の行の誤検知を直す）。端末名にだけ出る個人名は止まる。一覧が読めないときは何も外さない。
- CI を全 OS で緑にした。CI の全ジョブで、`references/gitleaks-pins.json` の gitleaks を配布物と本体の両方の SHA-256 を確かめて入れる（`scripts/install_pinned_gitleaks.py`）。Windows では `ai_command_guard.py` の stderr を UTF-8 に固定し、試験の偽 gitleaks を `.cmd` にし、WSL の入口ではなく動く bash を使う。
- 本体に全 ref の定期検査 `.github/workflows/all-refs-scan.yml` を足した（毎日と手動実行、`contents: read` だけ）。PR の無い枝・タグ・PR の head ごとに、既存の `identity_gate.py`・`preflight_ratchet.py`・固定版 gitleaks を、デフォルト枝の版の例外一覧で回す。注釈付きタグは commit に直す前に作者（tagger）と注釈文を `identity_gate.check_pushed_tags` で見る。ログに出すのは件数と種類だけで、ref 名・ファイル名・作者名（commit の作者・タグの作者）・値・ハッシュは出さない。`actions/checkout` は使わず、全 ref と検査の版を `git fetch -q` と静かな checkout で取り、git の出力はすべて作業場のファイルへ書く（デフォルト枝の名前と SHA もログに出さない）。ref ごとの checkout は filter（LFS を含む）とシンボリックリンクを切って行い、取り出せない ref は `checkout できない ref` として赤にして残りの ref の検査を続ける。LFS のポインタは中身を検査できないので、ref の履歴全体（git rev-list で辿れる全 object）にあるポインタの形の blob を数えて1件でも赤にする（足してから消したものも。git-lfs と同じく先頭の空白・タブ・改行は落としてから形を見る）。HEAD という名前の枝も飛ばさない。取得するのは枝・タグ・PR の head だけで、`refs/notes` などそれ以外の名前空間の ref は検査の対象外（文書に明記）。
- Dependabot の PR が止まらないようにした。`readiness_scan` の名義検査を役割ごとの完全一致にし（`committer_only` は記録者だけ）、自前の workflow を Action 参照の読み取り器で読める block 形式にした。ci.yml の規則に `allow_github_action_ref_updates` を足した。pip の更新は path 依存だけの `requirements-tools.txt` を `exclude-paths` で外した。
- base-guard（`scripts/base_guard.py`）は、repo-preflight 本体（`--self-repository` が `nexus-ai-2045/repo-preflight`）に限って、`./.github/workflows/preflight-gate.yml` を `preflight-ref: ${{ github.sha }}` で呼ぶ自己検査の定義を通す。ほかの repo と、ほかの形はこれまでどおり赤。
- 名義の検査のファイル単位の例外（`.repo-preflight/identity-fixture-exceptions.txt`）に、他リポの画像・図・雛形・ノートを25件足した（画像20件・SVG 3件・XMind 1件は人承認 2026-10-24 16:14・品質係の目視 OK 16:16、清掃済みの版。ノート1件は人承認 2026-10-24 16:19）。どれも SHA256 で固定し、そのパスでその中身のときだけ外す。このリポに無いファイルの行は、理由の頭に「他リポ <リポ名> の」を書く決まりにし、試験で確かめる。XMind・ノートが例外なしでは止まり、中身が変われば、また止まることも試験に足した。
- GIF拡張本文を固定版gitleaksへ渡して、通常のGit差分では見落とす秘密情報を検査する。別名blobの順序に左右されず、復号器がない場合は停止する。
- PowerShell単引用符の連結を静的に読み取り、有効なPythonの式を代替解析の失敗で拒否しない。例示用fixtureの確認主体を事実に沿って訂正する。
- setup-pythonを7.1.0、Python 3.10以上のsetuptools下限を84.2.1、mutagen下限を1.48.1へ更新する。古いPythonの互換指定は維持し、検査用画像依存はhash付きで固定する。

## 0.10.0 - 2026-10-24

- 新しいリポとして作り直した初版（履歴は1コミット）。
- 名義の検査（足した行の形と読めないファイル）から、人が中身を確かめた試験データだけをファイル単位で外せるようにした。一覧は `.repo-preflight/identity-fixture-exceptions.txt`（1行1ファイル、SHA256 と理由つき）。検査は固定した repo-preflight 側の一覧だけを読み、そのコミット（またはステージ）での中身の SHA256 が一致するときだけ外す。中身が変われば、また止まる。フォルダ・ワイルドカードは書けず、tests/ の新しいファイルはこれまでどおり検査する。今回は試験データ15件・カナリア脚本1件・保全した wheel 1件の計17件（2026-10-24 に人が確認）。
- 対応する Python を 3.9 以上に下げ、共通フック（M2）とそろえた（`requires-python = ">=3.9"`、black の対象も py39）。3.9 で動かない書き方を洗い出し、型注釈の `X | Y` を評価しないよう `from __future__ import annotations` を足し、試験の `tomllib` は 3.10 以下で `tomli` を使う。試験の依存は版ごとに分けた（当時は3.9でpytest 8とPillow 11。Pillow 11互換はADR-0019で廃止）。組み立て用の setuptools も版ごとに分けた（3.10 以上は 84 以上、3.9 は 77.0.3 以上 81 未満。84 は 3.10 以上が要るため）。CI に `test-py39`（ubuntu と macOS、pytest と runtime_smoke だけ）を足した。保全した ai-ratchet-gate の wheel と black は 3.11 以上が要るので、その試験は 3.9 では飛ばし、3.11 以上のジョブで回す。

- 敵対的レビュー（残り4件）を直した。M2: Mac 標準の Python 3.9 でも検査が `tool_error` で止まらないよう、`readiness_scan.py` の `zip(strict=True)` を同じ働きの関数に置き換えた。共通フックは 3.9 以上の Python を新しい順に探し、無ければ版を確かめるよう理由を出して止める。M3: `.gitattributes` でフック・スクリプト・ワークフロー・ひな形の改行を LF に固定し、Windows の `core.autocrlf=true` でも CRLF にならないようにした。M7: pre-push は、送る commit の基準値ファイルを送り先の基準値（送り先の commit、無ければ送り先を追う手元の ref、どれも無ければ全件 0）と比べ、手で件数を上げた基準値や commit に入っていない基準値では止める（`scripts/push_baseline_guard.py`、検査は回さない）。M8: AI のシェル実行の前に呼ぶ `scripts/ai_command_guard.py` を追加し、フックを飛ばす指定（no-verify と `git commit` の短い n）・`core.hooksPath`・`git commit-tree`・検査が頼る環境変数（`REPO_PREFLIGHT_*`・`PATH`・`PYTHON*`・`GIT_*`、表示まわりは除く）の上書きを拒む。Claude Code と Codex の PreToolUse のひな形（`templates/ai/`）を置いた（各機械の実際の AI 設定は変えない）。共通フックは Python を `-E -s` で呼び、`PYTHONPATH` などの差し替えを読まない。

- 共通 pre-push は全履歴ラチェットを回さない（H5）。同じ判定は必須チェック preflight（CI）が PR・merge_group・push のすべてで回す。手元では基準値ファイルの有無だけ見て、無ければ今まで通り止める。足した行の写し（符号化を戻す・NFKC など）は変わり得るときだけ作り、1件で足した行が400万字を超える commit は読まずに人の承認待ちで止める（push の時間の上限を守る）。
- 品質判定の「公開前に必ず直す」を直した。H1: セッション行は行頭に限らず、箇条書き・強調・空白区切り・全角コロンでも止め、Codex・ChatGPT・Cursor の作業 URL と Claude Code のプロジェクトの URL も止める（`.gitleaks.toml` の規則も同じ形に広げた。全履歴のラチェットの型は数を比べるので広げない）。H2: 足した行にも名簿にないメールの判定を掛け、全角の `＠`・伏せ字（`[at]`・`(dot)`）・国や地域で末尾が変わる個人向けの大手も見る。H3: URL 符号化を何重にでも戻し、JSON の `\u`・`\/`、HTML 実体、文字列の連結、大文字小文字違い、WSL の `/mnt/<drive>/` を見る。画像・圧縮・PDF・ノートなど中身を形で読めないファイルを足すと人の承認待ちで止める。H4: pre-push と pre-commit の gitleaks は、`references/gitleaks-pins.json` のハッシュと一致する版だけを使い、送る範囲の gitleaks は入口の中で見る。H6: `[skip ci]` 系と `skip-checks: true` を止める。H7: pre-push で注釈タグの作者と本文を見る。M1: `GitHub <noreply@github.com>` は記録者（committer）だけに許す（`committer_only`）。M4: 呼び出し側のひな形 `templates/github-actions/public-privacy-preflight.yml` を、再利用ワークフロー `preflight-gate.yml@SHA`・`preflight-ref`・`all-green`・`edited` の形に差し替えた。M5: base-guard の別ワークフローで、PR 側の呼び出しの SHA と自分の固定 SHA が repo-preflight の版のタグ（`v*`）から辿れるかを見る（フォーク網の SHA を弾く）。M6: 署名行は `〜-by:` をすべて名簿と照合する。あわせて pre-push で、相手に無い根の commit（別の履歴）を送ろうとしたら止める（H8）。
- 敵対的レビュー（重大）を直した。C1: 必須チェック `base-guard` を `pull_request_target` の別ワークフロー（`templates/github-actions/preflight-guard.yml`）にした。定義は比較元の版が動き、PR のコードは checkout も実行もせず、PR の commit を git の中身として読むだけ。job 名と必須チェック名は同じ `base-guard`。C2: 名簿（許可名義の一覧）はリポに置かず、固定した repo-preflight に同梱の一覧だけを使う。`.repo-preflight/identity-policy.json` は手元でも CI でも読まない。検査を変えるパス（`references/protected-paths.json`: `.github/`・`.githooks/`・`.repo-preflight/`・`.gitleaks.toml` など）を変える PR は base-guard が赤にする。C3: `scripts/base_guard.py` は PyYAML の安全ローダーで読み、重複キー・アンカー・別名・明示タグ・壊れた YAML は「導入前」ではなく赤。呼び出し先は `nexus-ai-2045/repo-preflight` の preflight-gate と大文字小文字を区別せず完全一致だけ通す（別 owner・似た名前・手元の写しは赤）。PR 側の ref を渡すと、PR 側の定義と変わったパスも見る。PyYAML はハッシュ固定（`requirements-guard.txt`）で入れる。
- 再利用ワークフローで、PR だけでなく push・merge_group でも足した範囲を 公開モードの `identity_gate.py` で見る（H6）。gitleaks を版とハッシュで固定して入れ、足した範囲（初回は全履歴）を repo-preflight 側の設定で見る（H4）。
- 設計抜け点検 12-3 の穴5件を直した。(1) コミット文・PR本文・範囲の本文で、名簿にないメール（会社・組織のドメインを含む）を止める。予約ドメイン（example.*・.invalid・.test・localhost）は通す。(2) pre-push は基準値ファイルが無ければ飛ばさず止める。(3) 比較元に基準値が無い PR も、全件 0 と比べて緩めを止める。(4) 再利用ワークフローの `preflight-ref` を必須の 40桁 SHA にし、既定 `main` を外した。取り出した版が SHA と一致するかも見る。(5) 公開名簿から `github-actions[bot]` を外した（ワークフローは push しない方針）。
- base-guard（`scripts/base_guard.py`）を追加。比較元（保護された側）の呼び出し定義を `git show` で読み、`uses` の `@` と `preflight-ref` が同じ 40桁 commit SHA かを job ごとに見る。ずれ・枝名やタグ・`preflight-ref` の欠落は止める。PR 側の定義は見ないので、PR が自分の定義を書き換えても判定は変わらない。再利用ワークフローの最後の step で、初回 push 以外は毎回走る（比較元に呼び出しが無い導入前は見送る）。値は出さず種類だけ出す。
- `templates/hooks/commit-msg`（上限1秒）と `templates/hooks/pre-commit`（上限2秒）を追加。どちらも共通の入口 `identity_gate.py`（公開モード）を呼ぶだけで、入口が見つからなければ止める。pre-commit 用に `identity_gate.py` へステージ検査（これから作る commit の名義・ステージした差分の形・gitleaks）を追加。gitleaks が無ければ止める。

- 開発道具が本文へ付ける `Claude-Session` 行（行頭の見出しとコロン）と、Claude Code のセッションURLを止める対象に追加。コミット本文（commit-msg フック用の本文検査、範囲検査、公開名義検査 `public_attribution`）、PR題名・本文・コメント（`identity_gate.py` のPRイベント検査）、差分と履歴の秘密検査（規則 `claude_session`）のどれでも、値を出さず件数だけで止める。`public_attribution` の失敗は基準値で免除しない。既存の履歴に残る行は消さない（書き換えは別の手順）。
- 閉じない引用の終端を各位置から探し直して本文検査が長時間止まる問題を修正。同じliteral文法の終端位置を一度計算し、回復解析の入口・本体・一文字区切り候補の探索で共有する。非公開方針、検出対象、原資料やbaselineの例外は変更しない。

- 共通CIの通常pushで比較元が未指定となり、`master`の利用側で整合性検査が停止する問題を修正。PR・merge queue・pushのイベントSHAを取得した固定remote refと、基準値比較を同じcommitへ接続する。欠落・不正・force・削除・無関係履歴を拒否し、初回の単一rootだけは既存の初期ツリー契約を再利用する。
- 非公開の利用側で比較元fetchが無認証にならないよう、read tokenを一命令の環境だけへ供給。checkoutの資格情報非永続化、検査processへのtoken非継承、権限の最小化を維持する。
- 個人識別子の本文検査で、合格した内容のSHA-256を利用者だけが書ける控え（`${XDG_CACHE_HOME:-~/.cache}/repo-preflight/identity-scan/`）に残し、同じ内容の再検査を省く。控えるのは同梱検出器で例外の助けなしに合格した本文だけで、不合格・検査不能・reviewed例外で通った本文、本文やpathそのものは控えない。検査器・方針・正規化器・reviewed例外・remote・Pythonの版のどれかが変わる、控えが壊れている・所有者や権限が違う・repo内にあるときは全体を読み直す。`REPO_PREFLIGHT_IDENTITY_SCAN_CACHE=off` で無効化できる。

## 0.9.0 - 2026-10-23

- 公開ガードのフックをユーザー設定へ登録するとき、リンク経由の実行でもリンクのパスで登録し、POSIXではホーム配下を `${HOME}` で書く。登録が古い場所を指していれば書き直し、重複した古い登録は消す。
- CIのテストを `pytest-xdist` で並行に走らせる。
- Pythonとして読めない文章は、引用の直後に `+` が来る連結があるときだけ文字単位の回復解析を行う（注釈は入力の長さに比例する1回の走査で読み飛ばす）。全引用の走査は、文字列配列か、区切り（空白かエスケープ）が3つ以上ある引用があるときだけ行う。本文のliteralと絶対pathの照合は残します。
- 個人識別子は作業treeの在庫全体を検査したまま、送信に含まれない既存JPEGの構造不正だけは、そのfileを未展開として送信全体を止めない。送信に含まれるJPEG、容量上限、依存不足、PNGの検査不能は止めます。
- 公開名義検査が `import identity_gate` で sys.path に依存し、配布済みランチャーが古いと `unexpected_exception:ModuleNotFoundError` になる問題を、同梱 file からの読込みへ変更して修正。読込み失敗時は中途半端な module を残さず、次の検査も構造化された `tool_error` にする。
- 作者欄の区切り文字で名義検査をすり抜ける問題を、共通の原本commit解析へ変更して修正。制御文字・不正な名義ヘッダーは値を表示せず拒否し、本文全体と名義subsetの検査範囲は維持します。
- 検査器とCI接続を二段階に分離。配布workflowは未稼働のtemplateとして保存し、正本がmainに残った後、その確定SHAへ置換して導入します。
- PR内の公開検査が変更されても、信頼済みのGitデータ検査で秘密情報・個人パスを独立に判定します。forkのPR一覧照合とmerge queueの合成SHAに対応します。
- 同名の通常Actionsジョブによる代用を防ぐため、専用GitHub Appの発行元を照合する導入候補に変更。鍵・照合設定はmain限定の保護環境で管理し、未設定や異なる発行元では成功になりません。実App・環境・必須チェックの適用は人間レビュー後です。
- 信頼済み検査器が bare Git のデータだけを読み、登録済みの個人情報と名義を検査する入口を追加。設定欠落・不完全履歴・上限超過は失敗にします。
- 公開プリフライトと非公開照合の composite action を追加。SHA 一か所で検査器を選び、非公開照合結果を対象コミットの check に記録する導入候補です。運用有効化・必須チェック化は人間レビュー後に別途検証します。
- インストール済みランチャーを別ディレクトリから実行した場合も、同梱の名義検査 module を解決するように修正。README の詳細は専用ガイドへ移動しました。
- JPEGを実signatureで認識し、strict復号と文字metadata検査で、圧縮画素のコード誤解析を修正。JPEG用の任意追加依存`images`がない経路は検査不能で停止する。
- 未解析のJPEG APP payloadはsource連結の対象から外し、バイナリが不完全なソースに似ていても検査全体を止めない。rawのliteralと絶対path照合は維持する。APP1のXMP本文だけは文字として連結検査へ戻す。

- PNGの圧縮画素を静的コードとして解析して停止する不具合を修正。raw照合を維持し、文字metadataと圧縮文は既存のprivate identity検査へ接続する。
- PNG構造・CRC不正、metadataの解釈失敗・展開上限超過は検査不能で停止し、安全な診断コードを返す。
- PNG変更の個別検証はPNG回帰と直接の既存拒否ケースを対象とする。全体の検証結果は各CIを参照する。

## 0.8.0 - 2026-10-22

### 公開版の再構成と検査の接続

- 公開履歴を再構成した版です。以前の公開版のコミットSHA・タグへの互換参照は保証しません。導入先は公開後の `v0.8.0` または公開main上の確定SHAへ固定し直してください。
- このrepository自身にも共通CIを接続し、9項目すべて0件の基準値から指摘の増加を判定します。GitHubの必須チェック・main保護の適用は、workflowの配置とは別に確認します。
- `PUBLIC_READY.md` に公開対象と確認の入口を追加しました。
- 初回push通知のゼロ比較元は、非shallowで全参照が単一root commitの場合だけ既存の初期ツリー検査へ接続します。複数commit・shallowの履歴は拒否します。
- CIの起動確認用サンプルにだけ合成policyを渡し、利用者の非公開設定がない環境でもCLI契約を検証します。実運用の照合設定や配布済みskillのずれの検査は維持します。
- 依存検査ツールの原本wheelを `vendor/` に同梱し、既存SHA-256・LICENSEを保持しました。hash必須の通信なしインストール、改変拒否、Gitの改行変換を通したバイト保持を検証します。
- 伏せ字 `REDACTED` は登録名義として拒否し、禁止メールの正規化SHA-256照合を非公開設定から行います。公開名義の全履歴検査はラチェット件数で免除しません。

### その他の変更

- `docs/publish-and-ci-gate.md` に、共通 CI ゲートの `@` は repo-preflight の `main` 上の commit かタグにする決まりを足す。PR ブランチの SHA に pin した repo で、squash merge と枝削除のあと CI が検査スクリプトを取れずに止まったため。
- 公開コマンド `publish_gate.py` は、HEAD に共通 CI ゲート（`preflight-gate.yml` を呼ぶ workflow）とラチェットの基準値ファイルが無ければ公開しない（`ci_gate_missing` / `ratchet_baseline_missing`）。全項目 pass で公開しても、ゲートが無いと公開後の push と PR で検査が一度も走らなかったため。
- `.github/workflows/preflight-gate.yml` が PR と merge queue で必ず `tool_error` になっていたのを直す。比較元を生の SHA で渡していたが、`readiness_scan.py` は `refs/remotes/origin/` 配下の名前しか受け付けないため。比較元は `origin/<比較先ブランチ>` で渡し、基準値の比較は従来どおり SHA で行う。
- AI エージェントが repository を直接公開するのを止める Claude Code の PreToolUse フック `scripts/publish_guard_hook.py` を追加。公開は公開コマンドへ案内する。設定は [docs/publish-and-ci-gate.md](docs/publish-and-ci-gate.md) の「4.」。`--install` でユーザー設定へ1行で入れられる（macOS・Linux・Windows 共通）。

- 全 CLI の標準出力・標準エラーを UTF-8 に固定。Windows の既定コードページ（cp1252 / cp932）でパイプへ日本語を出すと落ちていた（`local_identity_guard.py` の pre-push フックを含む）。出力の文字コードを ASCII に絞った回帰テストを追加。
- 個人パス検査が、JSON やソース内でエスケープされた Windows のパス（区切りが `\\`）を見逃していたのを修正。照合エンジン側と同じ規則にそろえた。
- レビュー済み例外の内容 digest を、作業ツリーが CRLF（Windows の autocrlf）でも LF の digest と照合するようにした。

## 0.7.0 - 2026-10-17

- `.github/workflows/release.yml` を追加。手動起動で、版の整合（pyproject・CHANGELOG・`docs/releases/vX.Y.Z.md`）を確かめてから tag と GitHub Release を作る。任意で、開いた PR の無い不要なリモートブランチを先に消す。手順は OPERATIONS.md。
- 公開・CI・ラチェットの3点セットを追加（[docs/publish-and-ci-gate.md](docs/publish-and-ci-gate.md)、ADR-0009）。`scripts/publish_gate.py` は全体検査が `pass` で、手元と origin の全 ref が一致し、人が `--apply --confirm OWNER/NAME` を打ったときだけ公開へ切り替える（既定は dry-run）。`.github/workflows/preflight-gate.yml` は各リポジトリから `uses:` 1行で呼べる reusable workflow。`scripts/preflight_ratchet.py` は検査ごとの指摘件数を基準値ファイルと比べ、増加・基準値の緩和・締め忘れを失敗にする。公開の判定は基準値を使わない。
- 名義検査（`identity_gate`）を全体の必須停止判定へ接続。設定の欠落・不正や履歴取得の失敗は値を出さずに止め、全参照の本文検査とリリース時の名義照合範囲を区別する。
- `local_identity_guard.py exec` が親から継承して子へ渡す照合値も出力の伏せ字対象に含め、子の出力への素通りを防ぐ。

- `scripts/identity_normalization.py`（汎用の個人名義照合エンジン）を `codex/privacy-preflight-final-20261016` から単独で取り込む。private側の identity guard がこのmoduleを読むため、無いと照合リストを読めずに止まっていた。readiness_scan への組み込みは含めない。

- `scripts/local_identity_guard.py` を追加。持ち主の個人名義（OSのアカウント名、ホーム名、氏名、gitのglobal名義、端末名、そのrepoの履歴で私用メールを使ったコミットの名義）を実行中の環境から自動で集め、コミット名義・メッセージ・追加行・ファイル名を照合する。人が名前を書く照合リストを前提にせず、値は表示も保存もしない（報告はhashの先頭だけ）。コミット名義はGitHubのnoreplyとbotだけを許す。`exec` は既存のidentity guardへ値を環境変数で渡し、出力に値が出たら伏せ字にする。
- `AGENTS.md` に、個人名義をチャット・PR・コミット・ファイルに書かない、ユーザーに書かせる案を出さないルールを追加。
- `scripts/identity_gate.py` を追加。作者・コミッター名義の許可リスト、Co-authored-by / Signed-off-by 行、コミット本文の個人の型を、基点から HEAD までの全コミットで検査する。個人の型はリポに書かず、非公開設定（`PREFLIGHT_PRIVATE_PATTERNS_FILE` または `PREFLIGHT_PRIVATE_PATTERNS`）から読む。設定が無ければ fail。見つけた値は出力せず件数だけ返す。
- `readiness_scan.py` の結果に `identity_gate` 欄を追加。今は報告のみで、全体の判定（status）には入れない。必須化は別途決める。

## 0.6.0 - 2026-10-16

- 公開の合成fixtureをversion 3の明示policyで扱う。予約済み合成値だけに限定し、repo・path・blob・検出hash・件数・UTC期限・レビュー参照を固定する。任意の個人pathとsecretは登録できず、v2のprivate限定条件と全履歴検査を維持する。

- 公開説明のパス例を仮のホーム表記へ変更し、合成エラー値とテストのコメントから実ユーザーホーム形式を除いた。空白入りパスの処理と例外型による秘匿の検証は維持する。過去のコミットは変更しない。

### 修正

- 検査対象の `.git/config` に `core.fsmonitor` が設定されていると、`readiness_scan.py` と `consistency_gate.py` の
  `git status` などがそのコマンドを実行していた。git 呼び出しへ `-c core.fsmonitor=`（空の値。Git 2.36 以降は無効、
  それより前は hook なしとして扱われる）を渡す。あわせて `GIT_OPTIONAL_LOCKS=0` にし、`git status` が検査対象の
  `.git/index` を書き戻さないようにした。filter driver など
  名前が任意の設定は一括で無効化できないため、受け取った repository は新しく clone した複製を検査する旨を
  `docs/threat-model.md` に明記した。
- UTF-8 / UTF-16 として全体を復号できないファイル（Shift_JIS・Latin-1・binary）の中の secret と個人pathを
  検出していなかった。復号できない場合も生byteで照合する。作業tree・削除済み履歴・`--base-ref` の差分の
  全経路が対象。検出は増える方向だけで、正規表現の処理時間は増える。
- `configure_settings` が default branch の保護を ruleset からしか読まず、classic branch
  protection だけで保護された repository を「保護なし」の必須変更と誤判定していた。
  `branches/{default}/protection` も読み、ruleset と累積して評価する（GitHub は両方が掛かると全規則を
  強制し、同じ規則は厳しい方が効く）。保護の無い branch は本文 `Branch not protected` の 404、権限不足は
  `Not Found` の 404 で区別し、権限不足は `false` と推測せず `unavailable` にする。classic 側の
  `enforce_admins` 無効と PR 要件の bypass 許可は bypass actor として数える。設定名
  （`default_branch_ruleset`、`ruleset_*`）は packet schema v1 の互換のため変えず、
  `enforced_by` に由来、`sources_unavailable` に確認できなかった情報源を出す。
- 必須 status check の照合先を、default branch の HEAD から、直近に merge された PR（新しい順に最大 5 件）の
  head commit の check-runs と commit status へ変えた。PR でしか走らない check（`pr-body-hygiene` など）を
  HEAD では観測できないため、必須 check が空洞化している誤判定になっていた。merge 済み PR が無い、または
  取得できない場合は `unavailable` にする。
- Actions 設定（`actions/permissions`、`actions/permissions/workflow`、`selected-actions`）の変更案が、観測時の
  値を固定 body に埋めていたため、順に実行すると先の変更を戻していた。実行直前に取り直した現在値へ、
  承認された項目の変更だけを重ねて 1 回 PUT する手順（`fresh_read` / `copy_from_fresh_read` / `overlay`）で
  示す形に変えた。`allowed_actions` を `selected` へ変える案は、`all` の間 `selected-actions` が 409 を返すため
  「切り替え → 許可 list 設定」の 2 段にし、許可 list は default branch の `.github/workflows` の `uses:` から導く
  （GitHub 製は `github_owned_allowed`、それ以外は `OWNER/REPO@*`）。`selected_actions_patterns` も、導出した
  list と照合し、全消去の案を出さない。導出できない構文の workflow は推測せず `unavailable` にする。
- 設定ガイドと packet の推奨度の食い違いを揃えた。PR 経由・branch を最新にする・review thread 解決・承認数・
  `can_approve_pull_request_reviews` は推奨（必須ではない）。`can_approve_pull_request_reviews` が ON のとき、
  `GITHUB_TOKEN` による PR の作成も止まる旨と、「ON を維持して理由を記録する、または GitHub App token へ移して
  から OFF にする」例外を packet に出す（release-please などは workflow から検出する）。ガイドと packet の推奨度の
  対応は `tests/test_github_settings_guide.py` が機械で照合する。
- `references/github-settings.md` を 2026-10-09 の確認内容で更新した（`sha_pinning_required` を有効にする前の
  順序、CodeQL の必須化、immutable releases、workflow execution protections と `pull_request_target` の既定
  rule、private vulnerability reporting の件数制限と構造化 form、classic protection の ruleset 変換、Copilot code
  review の承認）。
- 「取れない・読めない時に、満たしている側へ倒れる」経路を塞いだ。
  - workflow の `uses:` を読む走査器を、job id・job の key・step の key の 3 段を追う形に
    書き直した。job 名が `container` や `env` でも中身を読み飛ばさない。`uses:` の値が block
    scalar、最上位が flow 記法や引用符付きの key、閉じない引用符、anchor・alias・tab などは、
    `[]` を返さず読み取り不能（`workflow_scan_refused`）にする。読み取り不能の間は、selected へ
    切り替える案を `ready: false` にし、既存の許可 list を消す案を出さない。最上位の `jobs` を
    見なかった文書（文書全体の字下げなど）と、LF 以外で行を切る文字（CR 単独、NEL、U+2028、
    U+2029、`\x0b`、`\x0c`、`\x1c` から `\x1e`）を含む文書も、読み取り不能にする。
  - 許可 list の判定を、集合の等値から「使用中の参照を既存の pattern が覆うか」に変えた。許可側の
    pattern は、`*` が `/` を越えず、大文字と小文字を区別する保守的な照合にした。`!` の拒否 pattern は
    逆に広く読む（`*` が `/` も越え、大文字と小文字を区別せず、`?` `+` `[` を含めば一致とみなす）。
    拒否は順序に関係なく優先する。どの使用中の参照にも一致しない pattern（`unused_patterns`）と、
    owner に `*` を含む、または `**` を含む pattern（`overly_broad_patterns`）は、覆っていても満たして
    いない扱いにする（solo では推奨、high_risk_public では要判断）。足りない参照があるときは、その分だけを
    追加する案にし、既存の pattern は消さず、SHA 固定の pattern を `@*` へ緩めない。使われていない・
    広すぎる pattern を消す案は出さない。照合は戻らない方式で、`*` の多い pattern でも固まらない。
    `allowed_actions` が `local_only`（selected より厳しい）のときは緩める案を出さない。workflow が
    読めないときは `unavailable` にする。
  - selected への切り替え案は、導出できない参照（`docker://`、式）や、走査していない local action
    （`./`、`$/`）があるとき `ready: false` と理由（`allow_list_needs_review:...`）を出す。
  - ruleset の詳細に `bypass_actors` が無いとき（書き込み権限が無いと返らない）は、bypass が無い
    とは読まず `unavailable` にする。
  - 必須 check の照合は、情報源のどれかが確認不能の間は、照合できても満たしたと言わず
    `unavailable` にする。
  - ruleset の一覧は `per_page=100` で読み、上限まで埋まっていたら `unavailable` にする。
    `~DEFAULT_BRANCH` だけを include し exclude が空の active な ruleset だけを default branch の
    保護として数え、それ以外の対象指定（`~ALL`、`refs/heads/<既定>`、glob、exclude 付き）は数えず
    `unavailable` にする（正しい解釈は別の作業）。
  - `unavailable` なのに理由が空になる箇所（classic の項目欠落、許可 list の導出失敗など）に理由を
    付けた。

### packet の形の変化

- Actions の変更案（`actions/permissions`、`actions/permissions/workflow`、`selected-actions`）は、
  観測値を埋めた固定の `body` をやめ、`fresh_read`・`copy_from_fresh_read`・`overlay`・
  `put_once` を持つ形になった（`body` は持たない）。`allowed_actions` を `selected` へ変える案は
  `SEQUENCE`（`steps`、`ready`、`blocked_reason`）になり、その 2 段目（許可 list の設定）だけは、
  workflow から導いた許可 list の `body` を持つ（導出できないときは `body: null`）。
- `body_basis` の値の名前が変わった。ruleset 系は `fresh_all_effective_ruleset_bodies_required` から
  `fresh_all_effective_protection_bodies_required` へ、rollback の `requirement` は
  `capture_each_fresh_ruleset_body_before_change` から
  `capture_each_fresh_protection_body_before_change` へ。Actions 系は
  `fresh_get_then_overlay_approved_changes_only`、許可 list の 2 段目は
  `derived_from_default_branch_workflows` または `derivation_unavailable` になった。
- `recommended_value` の文字列が変わった。`default_branch_ruleset` は
  `active_ruleset_for_default_branch` から `ruleset_or_classic_branch_protection_on_default_branch`
  へ、`required_status_checks` は `all_required_check_contexts_currently_emitted` から
  `all_required_check_contexts_emitted_on_recent_merged_pr_heads` へ。
- `required_status_checks` の `observed_value` は、`observed_on_default_branch` が
  `observed_on_recent_merged_pr_heads` と `evidence_pull_requests` になった。
  `strict_required_status_checks_policy` の `observed_value` は一覧から真偽値になった。
  `default_branch_ruleset` は、classic だけで保護されているとき `classic_branch_protection` を返す。
- `ruleset_bypass_actors` の `observed_value` の要素に、classic 由来の `{source, actor}` の形が
  混ざる。ruleset 由来は従来どおり `{ruleset_id, actor_type, actor_id, bypass_mode}`。
- 追加された項目: 設定ごとの `enforced_by` と `sources_unavailable`（対象は
  `default_branch_ruleset`、`ruleset_deletion_protection`、`ruleset_non_fast_forward_protection`、
  `ruleset_pull_request`、`required_review_thread_resolution`、
  `strict_required_status_checks_policy`）、`selected_actions_patterns` の `derived_patterns`・
  `missing_references`・`unused_patterns`・`overly_broad_patterns`・`derivation`（拒否 pattern が
  使用中の参照に一致するときは `conflicting_negated_patterns`、workflow が読めないときは
  `derivation_unavailable_reason`）、`required_status_checks` の
  `observed_value.sources_unavailable`（情報源の一部が確認不能のとき）、
  `can_approve_pull_request_reviews` の `exception`。
- 推奨度が required から recommended になった項目: `ruleset_pull_request`、
  `required_review_thread_resolution`、`strict_required_status_checks_policy`、
  `required_approving_review_count`、`can_approve_pull_request_reviews`。足りなくても
  `needs_human_input` で止まらなくなる。

### 先行して準備したv0.6.0の変更

### リリース前の確認と履歴検査

- release intentで、直近の到達可能なリリースtagからREADME本文が更新されているかを必須検査する。空白だけの変更は更新扱いにせず、履歴が不足して比較元を決められない場合は停止する。公開前に確認したtagを `--consistency-base-ref` へ明示し、候補tagの作成後も比較基準を保持できる。
- releaseに限り `--identity-base-ref` を追加し、今回のコミット名義を明示したremote refから照合する。既存全履歴の名義不一致は別に報告し、secretと個人パスの全履歴検査を狭めない。省略時の従来の全履歴名義照合は維持する。
- `--base-ref`を指定しない全履歴検査では、shallow cloneを検出して `shallow_history_unavailable` で停止する。取得済みの範囲だけを全履歴検査済みと扱わない。判定できない場合は `git_history_inventory_failed` にする。`actions/checkout` の既定（`fetch-depth: 1`）で全履歴検査をしているCIは `fetch-depth: 0` への変更が必要。
- 引用符で終わるルートだけの合成パス例を誤検知しないようにした。相対パスとの境界、ユーザー名を含むWindows/macOS/Linux絶対パスの検出、限定例外のhash照合は維持する。
- READMEへ現在のリリース確認と、必須レビュー記録の先頭markerの説明を追加した。GitHubへの書込み、公開、tag、releaseの操作は引き続き人間レビューと明示承認を要する。

### 追加

- レビュー済み限定例外のversion 2でprivate原資料の個人pathを扱えるようにした。originとliveのprivate可視性を照合し、全内容hash・検出hash・件数・期限・人間レビュー参照を必須にする。既存のsecret検出とversion 1互換を維持し、未承認の候補は停止する。

### 修正

- 既存の限定例外テストとADRを個人の広いsecret除外から明示的に保護し、trackedかつignoredの矛盾を増やさない。
- `secret_scan` の `openai_key` 規則に前側の区切りを入れ、`task-orchestra-…` や `elon-musk-…` のような英単語の途中の `sk-` を鍵として検出しないようにした (直前が英数字・`_`・`-` の `sk-` は意図して対象外。行頭・空白・引用符・`=`・`/`・escape された改行などの後は従来どおり検出する)。
- `personal_path_scan` が Live2D Cubism の編集ファイル `.cmo3` の中を検査するようにした。
  `.cmo3` は全byteを 0xE3 で XOR した zip entry に XML を raw deflate で入れているため、
  生byteにも UTF-8/UTF-16 の全体decodeにも個人pathが現れず、`psdFile` 要素に
  Mac の絶対pathが入ったfileを pass させていた。repo全体modeでは作業treeの `.cmo3` を
  展開し、data descriptor の CRC-32 と展開後サイズを照合したうえで既存の個人path判定を
  かける。展開・照合に失敗した・展開量が上限を超えたfileは pass にせず、
  `personal_path_scan` を `unknown` にして `unscanned_files` に出す。
  履歴上の `.cmo3` と、base を指定した差分検査での `.cmo3` は展開しない (非保証に追記)。
- `runtime_smoke.py` が install 済み runtime skill コピーの drift を検査するようにした。
  #45 の `install_runtime_skills.py --check` はどこからも呼ばれておらず、drift は
  手で実行したときしか気付けなかった。`ok` / `not_installed` は pass、`drift` は
  `runtime_skills_drift:*`、`missing_adapter`・未知の status・検査の例外は
  `runtime_skills_tool_error:*` として smoke を失敗させる。CI には配布先が無いので
  `not_installed` で pass する。tests が実ホームに依存しないよう `runtime_smoke.py` に
  `--home` を追加した。
- `install_runtime_skills.py --check` が path-file の相対 `ROOT_PATH.txt` を
  cwd 依存で ok にせず `checkout_foreign` にするようにした。Windows junction は
  先に `is_junction()` で識別し、リンク先の `ROOT_PATH.txt` を path-file と
  取り違えない。配布先が file / dangling symlink のときは `not_installed` ではなく
  `dest_unexpected` の drift とし、`--apply` はその node を除いて再配布できる。
  drift 時の `next` は呼び出した script と検査した `--repo` を保持する。
- `--repo` に repository root ではない path を渡したとき、囲っている repository へ
  暗黙に対象を広げるのをやめ、`repo_path_is_not_repository_root` で閉じるようにした。
  `git rev-parse --show-toplevel` は「その path を含む repository」を返すため、
  従来は利用者が指したのと別の repository の判定を、指した path の判定として
  返していた。大きな monorepo の一部を指した場合は全履歴走査に入り、無出力のまま
  数分待たされる形で表面化する。
- 親プロセスの `GIT_DIR` / `GIT_WORK_TREE` 等で別 repository の object DB を指して
  いても、`--repo` で指した path から見える repository 以外の判定を返さないように
  した。subdirectory の暗黙拡大と同じ取り違えの変種で、secret 判定や HEAD まで
  差し替わっていた。
- `ai_entry_contract.py` (#40) のレビュー指摘を、#41 の振る舞いを保ったまま吸収した。
  - marker を最初の出現で決め打ちせず、header / begin / end が各1個・正しい順序・
    header と begin の間が空白だけのときだけ生成ブロックとして扱う。従来は source に
    marker があると再 apply ごとに末尾へ残骸が増え、overlay が marker を引用すると偽 stale の
    うえ引用行から begin までの本文を無警告で削除し、改ざんした複製ブロックは検査されずに
    pass していた。違反は `projection_markers_ambiguous` (検査は stale、apply は書かない)、
    source 側の marker は `source_contains_projection_markers` で止める。
  - source と target が同じファイルに解決される apply を `source_target_identical` で
    拒否する。正本に marker をネストして書き込んでいた。
  - 区切りの改行を 1 個だけ剥ぐようにした。`lstrip` で source 先頭の空行まで剥いで
    恒久的に mismatch になっていた。
  - `ai_entry_contract.py` の manifest パスで `~` を展開しない。`--home` を迂回して
    実 home に解決していた。`~` は `tilde_unsupported_use_home_placeholder`、未知の
    placeholder は `template_placeholder_unresolved`、空のパスは `path_value_invalid`。
  - import pointer を部分文字列一致ではなく `@<path>` のパス解決と `samefile` で判定する。
    フェンス・inline code・HTML コメント内の例示や `@<source>.backup` による false green、
    `@~/` や相対パスでの false red、大小文字の扱いを `os.name` で代理したことによる
    macOS での false red をなくした。instruction pointer の判定 (#41) は変えていない。
  - exit code を 0=pass / 1=blocked / 2=tool_error / 3=human_review に分けた。required の
    失敗が manual の確認待ちだけなら `human_review`。apply 成功時は `applied_entry` を返し、
    manual entry の結果には `evidence` を載せる。
  - 自前定義の code 以外の例外は型名だけに丸め、username を含む絶対パスを JSON に出さない。
  - 既存 target を置き換えるときにファイルモードを引き継ぐ。`mkstemp` の 0600 が
    `os.replace` 後に残っていた (POSIX)。
  - `--apply` なしの `--entry-id` を `entry_id_requires_apply` で拒否する。何もしていなかった
    `--json` は削除した (未 release)。
  - テストが `from scripts import ...` に依存し、素の pytest で collection error になっていた。
  - 自前 code かどうかをメッセージの形ではなく専用の例外型で判定する。entry id に `/` や
    `\` を含む manifest で、#41 の `manifest_runtime_missing:<id>` などが
    `manifest_invalid:ValueError` に潰れていた。
  - import pointer のコード除外を CommonMark に合わせた。`~~~` の中の ```` ``` ````、長い
    フェンスの中の短いフェンス、2 連 backtick の inline code、インデントコードブロック、
    blockquote 内のフェンス、複数行にまたがる inline code の中の例示で pass していた。
  - NUL 文字を含む manifest パスを `path_value_invalid` で止める。検査では `entry_missing`
    と誤読され、apply では `os.replace` の `ValueError` が username 入りの絶対パスを含む
    traceback と exit 1 になっていた。書き込み時の `ValueError` は
    `target_write_failed:ValueError`、想定外の例外は `internal_error:<型名>` (exit 2) にする。
  - required entry が entry 単位で `tool_error` (`entry_unreadable` 等) のとき、全体が
    `blocked` (exit 1) になり exit code 表の 2=gate 自体の問題と矛盾していた。全体 status の
    優先順位を `tool_error` > `blocked` > `human_review` > `pass` に統一した。
  - 未クォートの空白入りパスの import (`@C:/<home with spaces>/AI-CONSTITUTION.md`) が、#40/#41 では
    pass だったのに stale になっていた。空白で切ったトークンが解決できないときは `@` から行末
    (末尾の空白・句読点を除く) も候補にする。コード・HTML コメントと `user@host` の除外は維持。
  - 深い入れ子の manifest で `json.loads` の `RecursionError` が `internal_error` に落ちていた。
    検査と apply の両方で `manifest_json_invalid` (tool_error) に丸める。
  - 読み取り専用の既存 target の置換に失敗したとき、モードを引き継いだ一時ファイルが
    Windows で unlink できず残っていた。後始末で書き込み可能に戻してから消す。
  - 引数エラー (未知の flag・manifest 指定の欠落) は argparse の usage を stderr に出して exit 2、
    JSON は出ないことを docs に明記した。

### 追加

- release intent の最終確認に「Release本文（日本語・非空）を用意したか」を追加した。
- 日本語READMEのクイックスタートを、AIへ貼る URL と危険レビュー指示にする契約を warning として検知する。
- 図が画像自身ではなく ADR / 再現テストへリンクされているかを warning として検知する。空のクイックスタート、否定形の危険レビュー、fence内の見出し/画像例、reference-style画像、pip3、HTMLコメント内URL、英語READMEの図も対象にする。CI/License などの遠隔バッジは図ではないので対象外。
- PRを出す前のセルフレビュー `docs/pr-self-review.md` を追加した。複数リポジトリの
  レビュー指摘を横断で一般化した停止条件 R1〜R14 と、差分に当てる20項目からなる。
  `CONTRIBUTING.md` の開発ルールを展開したもので、出典PR番号も非公開repository名も
  含まない。
- 上記は外部生成の配布物なので、`documentation-contract` で本文hashと `rules_version`
  の一致を検査し、手編集を止めるようにした。判断根拠はADR-0002に記録した。
- PRのCI、review、inline threadをexact HEADへ束縛してread-only判定するreview snapshotを追加した。
- 未解決thread、古いHEADのreview、CI待ちをreview完了と誤認しないfail-closed契約を追加した。
- `install_runtime_skills.py --check` を追加した。ホームへ配布した skill コピーが
  repo 正本から drift していないかを sha256 で検査する。書き込みをしない read-only
  検査で、標準ライブラリのみを使う。比較前に install と同じ射影
  (`REPO_PREFLIGHT_ROOT=` 行の除去) を通すため、install 直後に誤検知しない。
- 併せて `docs/runtime-support.md` の誤りを訂正した。`git pull` で追従するのは
  `checkout/` link だけで、`SKILL.md` / `run_preflight.py` / `README.md` は物理
  コピーのため追従しない。

### 保証境界

- 保証: `docs/pr-self-review.md` がこのrepositoryで改変されていないこと。
- 保証: `install_runtime_skills.py --check` は install 済みコピーの 4 対象
  (SKILL.md / run_preflight.py / README.md / checkout link) を repo 正本と
  sha256 で突き合わせる。`README.md` の検査は `checkout/` の状態に依存しない。
  path-file の相対 target は `checkout_foreign`。junction は fallback marker より
  先に判定する。配布先が存在するが directory でないときは `dest_unexpected`。
  drift 時の `next` は invoked script と `--repo` を含む。
- 保証: install 済み file が UTF-8 として読めない場合も traceback にせず
  `*_unreadable` を返し、残りの target の検査を続ける。
- 保証: 何も検査できなかった run (`missing_adapter`) の `status` は `pass` に
  ならない (`tool_error`・exit 2)。JSON を読む側が fail-open しないため。
- 非保証: `install_runtime_skills.py --check` は配布先が存在しないマシンの状態を
  検査しない (`not_installed` を返して pass)。repo 正本そのものの正しさ、および
  CI 上での検査も対象外 (CI に install 済みコピーは存在しない)。
- 保証: GitHub 採用（`create_repo` / `push` / `open_pr` / `merge`）の直前に `--intent` を付けると `dialogue/v3` の質問リストが機械生成されること。
- 非保証: 生成元の正本が正しいこと、配布物が最新の正本から生成されたこと。
  後者は正本側の配布台帳が担当する。
- 非保証: github.com のページが対話 UI になること。エージェントが skill を無視したときの物理停止。
- 保証: `ai_entry_contract.py` は marker が一意でない target を pass にも書き換えもしない。
  apply は source 自身と非生成ファイルへ書かない。import pointer は gate の `--home` と
  entry のディレクトリだけを基準に解決する。gate が生成する finding には source 本文と絶対パスを
  載せない。manual entry の `evidence` は manifest 作成者が書いた文をそのまま返す。
  想定外の例外でも traceback ではなく tool_error の JSON (exit 2) を返す。
- 非保証: import pointer のコード除外は CommonMark のフェンス・インデントコード・
  inline code・HTML コメント・blockquote に合わせた近似で、各 AI 製品の Markdown
  パーサーとの完全一致ではない (リスト項目の行頭に書いたフェンス等は未対応)。
- 非保証: instruction pointer の読込指示はキーワードの近傍判定で、文意の理解ではない。
  manual entry の確認そのものと、AI 製品が入口を実際に読むことは保証しない。

## 0.5.1 - 2026-08-24

### 追加

- `configure_settings` intent と `solo_public` / `team_public` / `high_risk_public` profileを追加した。
- GitHub SettingsをGETだけで実測し、現在値、推奨値、外部影響、rollback、個別API操作previewを `repo-preflight.github-settings-review/v1` で返すようにした。
- review済みの空baselineと、公開release wheelのURL・SHA-256を固定した `ai-ratchet-gate` v0.1.1を全CI jobへ追加し、trackedかつignoredなpathの新規増加を止めるようにした。

### 修正 / 改善

- Actions permissionsのPUT previewに必須`enabled`とfreshな関連fieldを含め、実行不能な一項目bodyを返さないようにした。
- 認証account、複数rulesetの累積効果、bypass actor、required check名、advanced CodeQLをfail-closedに確認するようにした。
- `high_risk_public`のselected-action patternを未確認のままpassせず、Dependabot security updatesのrequired/recommended境界をガイドと一致させた。
- Windows CIをUTF-8へ固定し、公開release wheelの日本語出力を全OSで実行できるようにした。

### 保証境界

- 保証: Settingsのread-only取得、profile比較、403/404の`unavailable`分類、設定ごとのpreview分離。
- 非保証: GitHub設定の自動変更、organization/enterprise policyの全体把握、設定変更・push・PR・merge・公開・releaseの承認。

## 0.5.0 - 2026-08-17

### 追加

- README可読性ゲートの判定を、公開を止めるエラーと人間確認へ回す警告に分離した。
- Mermaid図の日本語化候補を `Localize Diagram` として、図の追加候補とは別に提示するようにした。
- GitHub Actionsの完全SHA更新だけを限定的に免除するconsistency gateと、判断根拠を記録するADR-0001を追加した。
- DependabotのGitHub Actions向けversion updates設定を追加した。

### 修正 / 改善

- 名前付きstep、reusable workflow、版コメントを伴うAction SHA更新を構造的に判定するよう改善した。
- file mode変更、symlink化、`env`・`run`内の疑似`uses`、YAML flow collection・property・複数行scalar、workflow配下のtemplateを免除しないfail-closed判定へ強化した。
- READMEの表幅、Mermaid label抽出、fence判定、全件報告を改善し、修正と再検査の往復を減らした。
- CIで利用する`actions/checkout`を7.0.1、`actions/setup-python`を7.0.0へ更新し、参照は完全SHAで固定した。

### 保証境界

- 保証: 通常のworkflow構造にある同一Actionまたはreusable workflowの完全SHAだけが変わる場合に限り、明示opt-inされた関連文書・テスト要件を免除する。
- 非保証: 任意のYAML構文を完全解析すること、Action更新の安全性そのもの、GitHub設定・merge・releaseを自動承認すること。

## 0.4.0 - 2026-08-16

### 追加

- `--base-ref`（`push` / `open_pr` / `merge`）により、指定した差分範囲へ検査対象を限定できる preflight mode を追加 (#14)。結果 JSON の `scan_scope.mode` は内部値 `target_diff`。CLI フラグ名としての `--target-diff` はない。
- repository 全体の文書・設定・実装の食い違いを検出する consistency gate を追加 (#15)。
- README の理解順序、表の幅、Mermaid 図のラベルを含む日本語可読性ゲートを追加 (#16, #19)。

### 修正 / 改善

- README を日本語で読みやすい構成へ整理し、詳細説明を `docs/` へ分離 (#13, #17, #18)。
- 空 diff、改行を含む path、浅い・特殊な Git 履歴でも history inventory が安全に完了するよう修正 (#17, #20)。
- sparse checkout では、実際に materialize された `skip-worktree` file を検査対象に含めるよう修正 (#20)。
- consistency JSON と symlink fixture を Windows / Linux / macOS 間で再現可能にした (#14, #15)。

### 保証境界

- 保証: 対象差分と repository 全体の検査範囲を分離し、read-only の scan / consistency / README gate を CI で検証する。
- 非保証: GitHub 設定の自動変更、公開・merge・release の自動承認、依存関係の脆弱性が存在しないこと。

## 0.3.2 - 2026-08-06

### 修正 / 改善

- skill に絶対 path を焼かない portable install に変更。
  - install 先に `run_preflight.py` + `checkout/` link を置く
  - root 解決: `REPO_PREFLIGHT_ROOT` → `checkout/` → cwd 探索
- 他人の skill フォルダをコピーすると壊れる問題を設計上避ける（各自 `install_runtime_skills.py --apply`）
- Claude Code / Grok adapter と runtime-support 文書を更新

## 0.3.1 - 2026-08-06

### 追加

- Claude Code / Grok / Codex 向け runtime adapter と保証境界文書 (`docs/runtime-support.md`)。
- `scripts/runtime_smoke.py`: CLI 対話契約 + skill 入口の最小 smoke。
- `scripts/install_runtime_skills.py`: ホーム skills への pointer 配布 (dry-run 既定、`--apply` で書込)。
- CI を `ubuntu-latest` + `macos-latest` の matrix に拡大し、runtime smoke を必須化。

### 保証境界 (明示)

- 保証: 同一 CLI 契約が Linux/macOS CI で通る。Claude Code/Grok adapter が正本 SKILL を指す。
- 非保証: 各製品が skill を自動導入すること、モデルが skill を無視しないことの物理強制。

## 0.3.0 - 2026-08-06

### 追加

- **AI 実装フロー向け intent 対話ゲート** (`--intent create_repo|push|open_pr|merge|publish|release`)。
  エージェントが repo 作成 / push / PR / merge / 公開 / release に進む直前に自動発火し、
  不足文書・未設定・推奨設定を「設定しますか？」形式の `proposals` / `confirmations` として返す。
- dialogue schema `repo-preflight.dialogue/v3` と `scripts/dialogue_gate.py`。
- **次から出さない / snooze**: 推奨質問に `dismiss_30d` / `dismiss_90d` / `dismiss_forever` を付与。
  採用先 `.repo-preflight.json` に記録 (`--record-dismissal`)。secret 等 fail-closed は抑止不可。
- **GitHub 設定ガイド鮮度**: `references/github-settings.md` の `last_reviewed` 期限切れを検知し、
  更新確認の proposal を出す。リアルタイム自動追従は非保証、鮮度検知と更新確認は保証。
- 保証すること / 保証しないことを scan と dialogue の両方に常に同梱する。
- scan schema `repo-preflight.scan/v3`、`--human`、`--audience`。
- コンソール補助の `--interactive` (本体は intent 対話。TTY メニューは任意)。

### 互換

- 素の検査 (`--repo` のみ、stdout JSON) は維持する。
- `status: pass` と `publication_decision: blocked_human_review_required` の分離は変えない。
- secret 検出時に ignore 選択肢を出さない。
- 旧 `--json` は引き続き受け付けない (v0.2.0 と同様)。

## 0.2.0 - 2026-08-01

### 破壊的変更

- package名、skill名、agent interface keyを`public-readiness`から`repo-preflight`へ変更。旧名は永久欠番とし、再利用しない。
- 必須成果物を`PUBLIC_READY.md`から`PREFLIGHT.md`へ改名。`REQUIRED`が検査対象repositoryに要求するファイル名が変わるため、既存の`PUBLIC_READY.md`は改名が必要。
- README release gateのschema識別子を`repo-preflight.readme-release-gate/v1`へ変更。
- `readiness_scan.py`から`--json`を削除。定義されていたがどこからも参照されておらず、「付けないとJSONにならない」という誤解を生んでいた。出力は以前から常にJSONであり、実際の挙動は変わらない。`--json`を付けて呼んでいた場合はexit 2になるため、フラグを外す。

旧名は「public化がゴール」と読めるが、private保存、PRまで、mergeまでを正規の完了地点として扱う本来の設計と矛盾していた。検査項目は公開可否と無関係に効くため、チーム共有、客先納品、外部協力者への受け渡しでも同じ手順を通す。

### 追加

- release準備時にREADMEの短さ、理解順序、Quickstart、制約、見出し階層を検査するread-onlyゲート。
- `readiness_scan.py --release` からREADME設計ゲートを自動実行する経路。
- READMEの不足内容に応じて必要なデザインskill/pluginだけを提案するrouting。
- 公開repositoryのruleset、merge方式、Actions権限、security機能を選ぶための設定ガイド。

### 修正

- git identityが未設定の環境で全scanが`tool_error`終了していた問題。現在名義のprobeは`--expected-identity`指定時のみ実行し、失敗時はscan全体を落とさず`commit_identity`を`unknown`として返す。CI container上での実行が回復する。
- `i18n.logOutputEncoding`が非UTF-8のrepositoryで作者名が壊れ、誤ったidentity mismatchを報告していた問題。git側の出力encodingをUTF-8に固定してから読む。
- 片方のidentity probeが失敗したとき、成功した側が示すmismatchまで`unknown`へ丸めていた問題。probeを個別に評価し、既知の不一致を隠さない。
- 予期しない例外が終了コード1を返し、`blocked`と区別できなかった問題。`tool_error`として終了コード2へ写像し、path/secretを含み得る例外messageは出力しない。
- Windowsのcp932環境でgit出力が文字化けし得た問題。subprocess出力をUTF-8として明示的にdecodeし、stdoutもUTF-8にする。

### 改善

- secret scanの検出結果に秘密値そのものを表示しない回帰防止。
- release gateのpassと、人間レビュー・release承認を別状態として維持。
- READMEとSKILL.mdに、public化が到達点のひとつであり唯一の終点ではないことを明記。
- package versionとCHANGELOG先頭見出しの整合テストが、古い見出しの残存で通過し得た点を修正。先頭のrelease見出しを解析して比較する。

## 0.1.0 - 2026-07-22

- Gitリポジトリの公開準備をread-onlyで検査する初回release。
