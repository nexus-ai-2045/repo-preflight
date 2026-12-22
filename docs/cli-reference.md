# CLI・AI連携の詳細

[README](../README.md)の補足です。以下のコマンドは、このツールのcheckout直下で実行します。

## 使い方

**テキストと標準PNGの検査**には、Python 3.9以降とGitが必要です。追加パッケージは不要です。JPEG・GIF・PSD・CMO3には画像用の追加依存が必要です。Pillowを使う画像・PDF画像検査にはPython 3.11以上とPillow `>=13,<14`が必要です。導入手順は[README](../README.md#最短の検査)、形式ごとの条件は[ランタイム対応](runtime-support.md)を参照してください。

```bash
git clone https://github.com/nexus-ai-2045/repo-preflight.git
cd repo-preflight
python scripts/readiness_scan.py --repo /path/to/your-repo
```

`.repo-preflight-consistency.json` に impact_map がある repo では、整合性検査に差分の scope が要ります。最短コマンドでは未指定時に `origin/main` を既定候補として使います（usable な remote base で、HEAD の祖先であること）。別の比較元にしたいときだけ `--consistency-base-ref` を付けます。repo 全体 scan（secret・個人path・必須文書）は狭めません。

調べたいリポジトリは、このツールとは別の場所にあってかまいません。中身は読むだけで、書き換えません。

開発と互換性テストでは `python -m pip install -e ".[test]"` で依存を入れます。[開発手順](../CONTRIBUTING.md)

### PRレビューの収束確認

GitHub CLIで認証済みの環境では、CI、review、inline threadを同じPR HEADへ束縛して確認できます。

```bash
python scripts/github_pr_review_snapshot.py \
  --repo owner/name \
  --pr 123 \
  --expected-head <40文字のcommit SHA> \
  --required-reviewer chatgpt-codex-connector \
  --grace-seconds 30
```

通常コメント、review概要、CI、GraphQL review threadを別々のsurfaceとして読みます。HEAD不一致は
`tool_error`、未解決threadやCI失敗は`blocked`、review待ちやCI実行中は`pending`です。
`pass`はreview snapshotの機械検査結果であり、merge承認ではありません。

### 結果の読み方

同じ CLI でも、返す JSON の schema と `status` 語彙が分かれます。混ぜて読まないでください。

| モード | いつ | schema | `status` |
|---|---|---|---|
| 検査 | `--repo` のみ、または CI | `repo-preflight.scan/v3` | `pass` / `blocked` / `tool_error` |
| 対話 | `--intent` 指定時 | `repo-preflight.dialogue/v3` | `needs_human_input` / `blocked` / `ready_after_confirmation` |
| 抑止記録 | `--record-dismissal` | `repo-preflight.preferences/v1` | `recorded` |

検査モード:

| 返る値 | 意味 | 次にすること |
|---|---|---|
| `pass` | 機械の範囲では引っかからなかった | 中身と見せる相手を人が決める |
| `blocked` | 直すべき点がある | 指摘に対応してもう一度実行する |
| `tool_error` | Gitやファイルを十分に読めなかった | この結果を判断に使わない |

対話モード（詳細は [SKILL.md](../SKILL.md)）:

| 返る値 | 意味 | 次にすること |
|---|---|---|
| `needs_human_input` | 質問や設定確認が残っている | 人に聞いてから外への操作をしない |
| `blocked` | secret 等で fail-closed | 無視して進まず、修復方針を聞く |
| `ready_after_confirmation` | 機械不足は埋まっている | 最終確認のあと intent 準備へ |

読めなかったものを「問題なし」とは言いません。**判断がつかないときは、通さない側に倒します。**

## AIエージェントから使う

AI用skillは、エージェントが次の操作へ進む**直前**に検査を呼ぶための手順です。実際に呼ばれたかは、対象エージェントの実行記録で確認してください。

```mermaid
flowchart LR
    A[作る] --> B[push]
    B --> C[PR]
    C --> D[マージ]
    D --> E[共有・公開]
    E --> F[リリース]
```

GitHub を採用するとき（リポジトリ作成・最初の push・PR・merge）の契約は、この `--intent` 対話です。cloneしただけ、GitHubのページを開いただけでは対話は走りません。`--intent`を付けると`repo-preflight.dialogue/v3`の確認事項が生成されます。呼出側は未確認・失敗の結果を受けたら外部操作を中止する必要があります。CLI自身が他のプロセスを停止したり、GitHub.comを対話画面に変えたりする機能はありません。

```bash
python scripts/readiness_scan.py --repo PATH --intent <場面> --human
```

| 場面 | `--intent` | 追加引数 | 主に確認すること |
|---|---|---|---|
| リポジトリを新しく作る | `create_repo` | `--repo` 不要 | 公開範囲、最初の文書、名義 |
| push する | `push` | 初回private保存は `--initial-private-save OWNER/REPO`。既存ブランチへの差分は `--base-ref origin/比較元` | 今回の変更、履歴、未コミット |
| PR を作る | `open_pr` | `--base-ref origin/比較元` | 差分、文書とテストの追随 |
| マージする | `merge` | `--base-ref origin/比較元` | 統合前の残作業と人の確認 |
| GitHub Settings の変更準備 | `configure_settings` | `--github-settings-profile` | remote設定の実測とpreview |
| 共有・納品・公開 | `publish` | `--audience public` など | 見せる相手、全履歴、権利 |
| リリース準備 | `release` | なし | READMEの情報設計と運用記録 |

初回private保存では、作成を承認したGitHubリポジトリ名を指定します。照合の基準になる名前は依頼者が指定した送信先から取り、originから自動で埋めないでください。

```bash
python scripts/readiness_scan.py --repo PATH --intent push --initial-private-save OWNER/REPO --human
```

この検査にはGitHub CLIの読み取り権限と、名義照合用の非公開設定が必要です。送信先が一致し、空のprivateリポジトリであることを確認して、削除済みファイルを含む全履歴を検査します。通常のpush経路でも、既存の送信先と確認できなければ停止します。手元に残った追跡ブランチだけでは初回保存の確認を省略できません。最初のPRでは実際のベースブランチを `--base-ref` で指定します。変更追随を適用するルールと比較元の条件は[整合性ゲート](repository-consistency-gate.md)にあります。

検査後の送信は別の操作です。確認パケットのコミットを、明示した `origin` の、検査時のローカルブランチと同名のブランチへ送る場合に使います。タグの追加送信、別名ブランチ、mirror送信には使えません。検査と実際のpushは別々の要求なので、送信先・履歴・公開範囲が変わった場合は再検査してください。

返ってくるのは**質問リスト**です。エージェントはそれを人へ番号付きで見せ、答えが返るまで外部への操作をしません。

次の図は、検査後にAIが人へ何を返すかを示します。最終確認に進める場合も、送信や公開の実行には対象と操作についての承認が要ります。

```mermaid
stateDiagram-v2
  s0: 検査結果を読む
  s1: 修復が必要
  s2: 不足項目を人に確認する
  s3: 操作前の最終確認に進める
  [*] --> s0
  s0 --> s2: 必須の対応が残る
  s0 --> s1: 秘密情報の指摘または検査不能
  s0 --> s3: 停止理由と必須の対応がない
```

`configure_settings` は `gh api` のGETだけで remoteを実測し、`solo_public` / `team_public` / `high_risk_public` と比較します。認証account、複数rulesetの累積効果・bypass、required check名、default/advanced CodeQLを分けて確認し、設定候補は一件ずつ現在値・推奨値・外部影響・rollback・API操作previewを返します。**設定変更は実行しません。** 403 / 404 / plan制約は `false` とみなさず `unavailable` にします。

```bash
python scripts/readiness_scan.py --repo PATH --intent configure_settings \
  --github-settings-profile solo_public --human
```

既定の枝に保護を当てる中身（計画）は、`scripts/github_settings_gate.py protection-plan` が同じくGETだけで出します。基準の項目、`noop` / `create` / `overlay` / `blocked` の意味、当てる側が守る手順は [GitHub repository設定ガイド](../references/github-settings.md) の「既定の枝に保護を当てる計画」にあります。引数もそこに書いています。

**認証情報や個人のパスが見つかったときは、「無視して進む」という選択肢を出しません。**

範囲の絞り込み、同じ質問を次回から出さない設定、GitHub設定ガイドの鮮度は [intent 対話の運用オプション](intent-dialogue-options.md) にあります。

## 文書とコードのずれ

`.repo-preflight-consistency.json` を置くと、リンク切れ・READMEに書いたコマンドと実体のずれ・コード変更に文書やテストが追随していない箇所・生成物の古さを調べます。**何を守るかは各リポジトリが宣言し、調べる仕組みはこのツールが持ちます。**

| 段階 | ふるまい |
|---|---|
| `shadow` | 調べるが止めない。まず実態を知る |
| `ratchet` | 今ある分は通し、**新しく増えた分だけ**止める |
| `enforce` | 引っかかったら止める |

`ratchet` は締める方向にしか進みません。問題が減ったときは、見逃す枠も一緒に縮めます。

このリポジトリ自身は `enforce` に固定し、CIで毎回検査しています（ubuntu は Python 3.11・3.13、Windows は 3.13、macOS は 3.9）。設定を消したり段階を下げたりすると、CIが失敗します。設定例は [リポジトリ整合性ゲート](repository-consistency-gate.md)、設計判断は [ADR一覧](adr/README.md)、実行環境は [docs/runtime-support.md](runtime-support.md) です。

このリポジトリの `ratchet` チェックは、Git が無視対象にしているファイルを追跡していると失敗します。[検査と該当ファイルの確認方法](architecture.md#このリポジトリの設定)

## 名義の設定

通常の検査で `identity_gate` が `private_patterns_not_configured` を返したら、検査対象の外にUTF-8のJSONファイルを用意し、環境変数 `PREFLIGHT_PRIVATE_PATTERNS_FILE` にその絶対パスを設定します。`allow_emails` には公開を許可したメールを、`allow_names` には対応する表示名を登録します。承認された名義の一覧を使い、非公開設定はリポジトリの外で管理します。

通常の検査で公開名簿を使う場合は `--allowed-identities` にレビュー済みのJSONを指定できます。[名簿の形式](../references/public-commit-identities.json)では、作者と記録者の両方に使える名義と、記録者だけに使える名義を分けています。`--intent` で送信や公開の前に確認する場合は、次の非公開設定も必要です。

持ち主の個人名義を人に書かせずに照合する `scripts/local_identity_guard.py` の使い方は [docs/local-identity-guard.md](local-identity-guard.md) を参照してください。

CIのシークレットなどでJSONを直接渡すときは `PREFLIGHT_PRIVATE_PATTERNS` を使います。型・正規表現・入力ファイルが不正な場合は、値を出さずに検査を止めます。通常は全参照、差分操作は指定した比較元以降の全コミットを検査します。リリース時の `--identity-base-ref` で名義の比較範囲を指定しても、コミット本文は全参照で検査します。

`REDACTED`という伏せ字は、作者・コミッター等の登録名義として拒否します（共著者行の伏せ字も止めます）。ログの伏せ字表示と、Gitに保存する名義は別です。非公開設定の`deny_email_sha256s`には、メールを前後の空白除去・大小文字の正規化後にSHA-256へ変換した値を登録できます。禁止メールの判定は許可リストより優先し、表示名を変えても拒否します。ハッシュは匿名性の保証ではなく、公開設定へ個人の照合値を載せないための入力形式です。禁止リスト自体も非公開で管理してください。

操作intentでは、名義検査に加えて正規化した個人識別子・履歴object・ファイル名も `private_identity_scan` で検査します。`PUBLIC_IDENTITY_DENYLIST` には、検査対象の外で管理する非公開UTF-8リストの絶対パスを指定してください。検出器は同梱の正本を使い、別の採用済み検出器を指定する場合だけ `PUBLIC_IDENTITY_GUARD_SCRIPT` を渡します。入力不足・内容変更・検査不能は停止し、報告には値を含めず入力のhashと検査状態を記録します。

同梱の検出器を使うとき、作業treeの本文検査で合格した内容はSHA-256だけを `${XDG_CACHE_HOME:-~/.cache}/repo-preflight/identity-scan/`（ディレクトリ0700・ファイル0600）に控え、次回から同じ内容の本文検査を省きます（ファイル名の検査は毎回行い、報告の `worktree_files_cache_reused` に省いた数が出ます）。検査器（`scripts/readiness_scan.py` と、それが読み込む `scripts/readiness_scan_*.py` の全体。[ADR-0022](adr/0022-readiness-scan-facade-and-parts.md)）・方針・正規化器・reviewed例外・remote・Pythonのどれかが変わる、控えが壊れている、repo内にある、のいずれかなら全体を読み直します。控えのフォルダの権限が0700より緩いときは自動で直さず、控えを読みも書きもしません（直すときは手で `chmod 700` してください）。控えを使わないときは `REPO_PREFLIGHT_IDENTITY_SCAN_CACHE=off` を渡します。控えには署名が無く、同じユーザーの権限で動くコードは書き換えられるため、CIでキャッシュのフォルダを復元・共有する設定や、信頼できないPRを検査するジョブでは `REPO_PREFLIGHT_IDENTITY_SCAN_CACHE=off` にしてください。

このリストと名義用の `PREFLIGHT_PRIVATE_PATTERNS_FILE` のJSONは、責務と形式が異なります。名義を確認する既存gateと、正本の正規化検査を両方通してください。非公開のリストやJSONを公開リポジトリへコピーしないでください。

### 非公開送信の承認済みcommit名義

個人用の非公開repoで承認したGit名義を維持する場合は、`scripts/readiness_scan.py`の`--allow-expected-private-commit-identity`を明示できます。`--private-submission`、originの比較元を示す`--base-ref`、`--expected-identity`が必要です。対象intentは`push`・`open_pr`・`merge`に限ります。

liveのPRIVATE・実送信先・固定base/headを照合し、既存の型付き名義policyが成功し、期待名義と完全一致したauthor/committer欄だけを、個人情報検査へ渡す派生viewで同byte長の空白に置換します。元のcommit bytes・OID・本文・未知headerは保持し、秘密情報と正規化pathは元bytesでも検査します。本文、ファイル名、素材の許可には使えません。PUBLIC・不明な公開範囲・名義不一致・検査中のref変更は停止します。

報告の`approved_private_commit_identity_fields`に扱った欄数、`approved_private_commit_identity_sha256`に期待名義のhash、`approved_private_commit_identity_scope`に適用範囲を記録します。名義の実値や設定値を公開文書へ加えません。この指定で既存の非公開policyを省略したり、push・PR・mergeの実行承認を発行したりはしません。

共通CIと`preflight_ratchet.py`は、既定で`references/public-commit-identities.json`を使い、作者・コミッター・署名行を検査します。共著者行（`Co-authored-by`）は開発道具が自動で付けるものも含めて受け入れます。メールが名簿にある、道具の noreply（`users.noreply.github.com`、local 部に `noreply` / `no-reply`）、明示一覧 `TOOL_COAUTHOR_EMAILS`、予約ドメインのどれかのときだけ通し、個人メール・名簿にない会社メール・伏せ字・メールの形でないものは止めます。伏せ字や許可外の作者・コミッターの名義は`public_attribution`で失敗し、件数の基準値では免除しません。別の運用名義を使う導入先は、レビューした一覧を`--allowed-identities IDENTITIES.json`で明示してください。

開発道具が自動で付ける痕跡（`Claude-Session` 行、作業・セッションURL、`Co-Authored-By` の共著者行、「Generated with …」の署名行）は止めません。止めるのは個人名・個人メール・OSアカウント名・端末名・ホームのパス・秘密情報と、コミット名義が公開名義でないことです。共著者行のメールが個人メール（gmail など）、照合リストの個人名義、名簿にない人のメールなら、個人名義として止めます。

共著者行の回帰テストでは、許可するツールの署名と、拒否する個人メール風・名簿外の会社メールを区別して試します。テストで使うアドレスは、コード上でアカウント部分とドメインを分けて持ち、試験時に組み立てます。定期の全参照監査は閉じたPRの履歴も読むため、旧版のテストに完成した入力例が残っている場合は検出されます。

## CIから使う

`--repo` だけを渡すと、質問をせずに検査結果だけを返します。CIから使うときはこの形です。

変更差分を見る設定（`impact_map` や生成物）がある場合、比較元が要ります。最短コマンドでは未指定時に `origin/main` を試し、usable ならそれを使います。完全な初期コミット1件だけの場合は、全追跡ファイルを初期変更として検査します。それ以外でusableな比較元がなければ止まります。浅いcloneを初期履歴とは扱いません。

差分へ絞るときは **`--base-ref`** を使います。CLI に `--target-diff` フラグはありません。

private repositoryへのコミット済み送信だけを検査する場合は、明示的に次を指定します。

```bash
python scripts/readiness_scan.py --repo PATH --intent open_pr --base-ref origin/main --private-submission
```

`--private-submission` は `push` / `open_pr` / `merge` 専用です。GitHub APIで現在のprivate状態とlive base SHAの完全一致を確認し、実効push先も同じrepositoryの単一URLと検証します。public・不明・API失敗・比較元不一致は `tool_error` です。credential入りURLも拒否します。

この明示モードは `base..HEAD` で導入されたcommit/tree/blobのraw bytesを検査します。中間commitで削除された内容、commit metadata、変更entryの名前と改名も含みます。変更していないbaseline blobと未送信のdirty・未追跡本文は内容検査しません。clean-worktreeと整合性のgateは残るため、dirtyなら別の理由で止まります。結果の `scan_scope.mode=private_committed_submission` とbase/head SHA・live private確認は今回の範囲の証拠であり、repository全体の検査証明ではありません。treeの構造・OIDは検証しますが、変更していない兄弟entry名は再判定しません。

`--base-ref` だけの既定動作、public・full・publish・releaseの検査、形式・容量制限、キャッシュ方針は変わりません。公開・releaseへこの限定を流用しないでください。

### 主な引数

| 引数 | 何をするか |
|---|---|
| `--intent <場面>` | 操作の直前ゲート（対話 schema） |
| `--repo <パス>` | 調べる対象。新規作成のときだけ不要 |
| `--private-submission` | live確認済みprivate repositoryへのコミット済み送信だけを検査（`--base-ref` 必須） |
| `--base-ref <比較元>` | 今回の変更へ絞る（`push` / `open_pr` / `merge`） |
| `--consistency-base-ref <比較元>` | 文書チェックだけ差分に絞る（未指定時は `origin/main` を試す） |
| `--expected-identity "<名前> <メール>"` | 全コミットの名義を確認する |
| `--allowed-identities <JSON>` | レビュー済みの公開許可名義を照合する |
| `--require-private-identity` | 通常検査でも非公開の個人識別子検査を必須にする（操作intentでは既定で必須） |
| `--identity-base-ref origin/main` | releaseに限り、明示したremote ref以降の今回コミット名義を照合し、既存全履歴の名義不一致件数を別に報告する |
| `--audience <相手>` | 見せる相手を指定する |
| `--github-settings-profile <profile>` | Settings比較profile |
| `--human` | 質問は人向け、結果は機械向けに分ける |
| `--release` | READMEの情報設計チェックも走らせる |
| `--interactive` | コンソール補助（本体ではない） |
| `--record-dismissal <id>` | 推奨質問の抑止を記録して終了 |
| `--dismissal-mode` | `7d` / `30d` / `90d` / `forever` |
| `--dismissal-reason` | 抑止理由（任意） |

対話 UI の「次から出さない」は主に `30d` / `90d` / `forever` です。CLI は `7d` も受け付けます。

### 終了コード

| 値 | 意味 |
|---|---|
| `0` | 検査 `pass`、対話 `ready_after_confirmation`、または抑止 `recorded` |
| `1` | 検査 `blocked`、または対話の `needs_human_input` / `blocked` |
| `2` | 検査そのものが失敗した（`tool_error`） |

このツールは既定で読むだけです。リポジトリ作成、push、PR、マージ、投稿は行いません。公開範囲の変更は公開コマンド `scripts/publish_gate.py` の `--apply` だけです。各リポジトリの CI から1行で呼ぶ共通ゲートとラチェットは [公開コマンドと共通CIゲート](publish-and-ci-gate.md) にあります。

## 見せる相手を広げるとき

公開だけが終点ではありません。社内共有、客先納品、外部協力者への一時提供でも、**承認 → 実際に広げる → 広げた後の確認**は同じです。

```mermaid
flowchart TD
    M[マージ済み] --> AA[広げる承認を得た]
    AA --> AE[実際に広げた]
    AE --> EC[広げた後の確認が済んだ]
    EC --> CU[後片付けが済んだ]

    AA -.どこまで広げるか明示.-> AUD

    subgraph AUD["広げる相手の例"]
      direction LR
      W["Web全体<br/><i>いわゆる公開</i>"]
      T["社内・チーム"]
      C["客先<br/><i>納品</i>"]
      X["外部協力者<br/><i>期限付き</i>"]
    end

    style AA fill:#2F6B8A,color:#fff,stroke:none
    style AE fill:#2F6B8A,color:#fff,stroke:none
    style EC fill:#4A7550,color:#fff,stroke:none
```

公開なら「外から見えるファイルと全コミット履歴」、チーム共有なら「権限を持つ人の一覧」、外部協力者なら「与えた権限と、いつ切れるか」が証拠になります。非公開のまま止めることも、PRまで、マージまでも、正式な完了地点です。詳しくは [状態一覧](../references/lifecycle.md)。

## Skill として使う

| 使う環境 | 入口 |
|---|---|
| 正本 | [SKILL.md](../SKILL.md) |
| Claude Code | [runtime/claude-code/SKILL.md](../runtime/claude-code/SKILL.md) |
| Grok | [runtime/grok/SKILL.md](../runtime/grok/SKILL.md) |
| Codex | [共有 agents 向けの配布手順](runtime-support.md)から配置した skill |

```bash
python scripts/runtime_smoke.py --repo .
```

配り方と保証境界は [docs/runtime-support.md](runtime-support.md) です。skillは**各自がcloneしてから配布**してください。他人のskillフォルダをコピーしないでください。

公開リポジトリの保護設定は [GitHub repository設定ガイド](../references/github-settings.md)、参加の約束は [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)、脆弱性報告は [SECURITY.md](../SECURITY.md) です。

## レビュー済みの限定 secret 例外

既知の誤検知を内容まで確認したときだけ、`--reviewed-secret-exceptions REVIEWED.json` を明示指定できます。通常の secret 正規表現、UTF-8/UTF-16、URL復号、作業ツリーと削除済みを含む履歴の検査は維持します。例外ファイルは自動読込せず、全束縛条件が一致した検出だけを除外します。private原資料の個人pathを扱うversion 2は、liveのprivate確認・UTC期限・人間レビュー参照を必須にします（[ADR-0006](adr/0006-private-evidence-path-exceptions.md)）。この指定は公開・push・導入の承認ではありません。キー一覧・件数集約・結果フィールド・失敗時の扱いなど詳細は [ADR-0005](adr/0005-reviewed-secret-exceptions.md) にあります。

公開fixture用version 3の条件と今回の5履歴blobの確認記録は[ADR-0008](adr/0008-public-synthetic-path-fixtures.md)を参照してください。v2のprivate限定条件は維持します。

改名などでPDF・MP3・MP4の形式宣言が追加・変更されたcommitted tree entryは、blobがbaselineに既存でも再検査します。変更していないbaseline全体は追加しません。

明示private送信では、同じpathの直前の比較親と現在commitから得たtextだけを比較します。変更text内の不変行と不変の正規化候補は再判定せず、追加本文と新しい正規化値を調べます。変更部分に依存する再構成は、同値が親の別箇所にもあっても検査します。正規表現の役割に基づく既存のmaskは保持します。新規・copy・renameで同pathの比較元が無い場合、binary・media、commit metadataは全文検査のままです。全中間commitを調べるため、途中で追加後に削除した値も対象です。外部providerで差分の同等性を証明できない場合は全文側へ倒します。

text比較は合計200万文字またはold/new行数の積1600万を上限にし、超えた変更fileだけを全文検査します。`private_identity_scan.text_delta_full_fallbacks` がその回数を記録します。不変性を証明できない候補も検査側へ倒します。公開・fullの検査方針、画像・媒体のstrict decoderと既存上限は変更しません。


## 非公開の制作媒体をmetadata中心に確認する方針（提案）

`--private-submission --base-ref origin/main --media-inspection metadata`は、live確認した非公開originへの`push`・`open_pr`・`merge`に限る明示的な方針です。既定の`strict`や公開・releaseには適用しません。SHAは全ファイルで計算し、形式・既知metadata・先頭末尾sampleを確認します。圧縮payloadの全走査、映像・音声の意味や個人情報の判定は行わず、その範囲をJSONへ記録します。依存不足、壊れた形式、Git OIDやSHAの不一致、制限超過は成功にしません。

## テスト選択とパス表記の補足

### 関連テストの選択と解析の境界

テストの対象と必要な環境は各repositoryが所有します。共通ゲートは利用側のpytestを一律に起動しません。差分の選択処理は `scripts/local_check.py` で再利用でき、対象・根拠・未解決と版hashを返します。コマンドと設定は[関連検査の運用](../OPERATIONS.md)を参照してください。各repositoryのpolicyがroot・関連範囲・明示対応を定め、runnerが選択したtestと必要な検査を実行します。CIと通常の選択検査では、対応不明を全件実行や対象なしへ置き換えません。例外は、持ち主がpolicyで `unmatched_files` を選んだ場合だけです。互換入口での全件切り替えの条件は[運用手順](../OPERATIONS.md)を参照してください。

本repository自身も [`.test-selection.json`](../.test-selection.json) と同じ選択入口をCI・手元で使います。文書metadataの明示対応と、実際に処理が読み取る契約・設定の依存を区別します。共有ゲートの固定SHAを更新するだけでは、利用側に別に書かれたテストworkflowは変更されません。

star importの束縛、class本体（メソッドのdefault式を含む）で束縛値を必要とするbare nameの静的評価、変数名を経由する可変listのcommand値は静的に確定せず、対応不明としてowner mappingを求めます。確実なimport文の依存、メソッド実行内部の通常scope、直接のliteral argvと不変tupleのargvは維持します。globals/localsと無引数varsによる字句namespaceの露出は対応外として停止します。展開引数などで引数個数が不明なvarsも停止し、単一の通常のobj引数を取るvarsだけをobject観測として区別します。

object属性の内容や、外部関数によるmodule namespace書換えを一般に捕捉する保証はありません。複数importの候補由来は保持し、loader/CLI producerの候補を含む不確定なcalleeは停止します。これはPython全体の実行順や外部関数の副作用を推測しないための境界です。

`source_roots` / `test_roots` はrepository相対のディレクトリまたは個別ファイルを指定できます。ディレクトリは再帰列挙し、ファイルは一件だけを親ディレクトリ基準で解析します。重複は一度だけ解析し、`"."` と既存のpath・symlink境界検査を維持します。宣言外の新しいコード変更は、明示ruleがなければ未知として停止します。

ruleの `dependency_mode: "supplement"` は必須の `tests` / `checks` を追加し、依存解析modeは決めません。他の一致ruleが無ければ `auto`、明示 `auto` が一件でもあれば `auto`、残りがすべて `mapped` の場合だけownerの完全な対応表を使います。未知modeと未解決の依存は、CIと通常の選択検査では停止し、全件実行へ切り替えません。

policyの `"unmatched_files": "all_tests"` は、範囲を決めるruleに当たらないファイルのために未解決になる場合だけ、全テストと全check IDを選びます。省略時と `"stop"` は停止します。planの `unmatched_files` に対象のファイルを、CIの要約の `unmatched_count` に件数を出します。`conftest.py` の変更、ruleの誤り、repository外への参照、`auto` を明示したファイルの未解決、全テストでも動かないファイル（`.mjs`・`.sql`・`.sh` など、`test_roots`・`test_patterns` から外れたテスト）は、設定しても停止します。最後のものは、ruleの `changes` に正確なパスで書くと選べます。選んだ理由は[ADR-0027](adr/0027-owner-opt-in-all-tests-for-unmatched-files.md)にあります。

条件付きの `toml_only_keys` は、Gitの比較元と現在のTOMLを読み、指定したキー以外が同じと確認できた場合に限り `tests` を選びます。別のキーが変わった場合や比較できない場合は、明示された `toml_other_tests` を使います。指定がなければ、従来どおり他の規則と依存解析で判定します。

`base-guard` の配布と共通CIからの呼出しは廃止しました。利用先では独立workflowの削除、固定参照の更新、必須チェック設定からの除去を同じ変更単位で確認します。以前の署名判断の形式は[履歴資料](human-decision-chain.md)に残しています。

### 個人のパスで止まった時の書き方

テストや例に置く架空のパスを文字列の連結で組み立てると、個人のパスとして止まります。OSの違いを吸収する標準ライブラリ `pathlib` の `PureWindowsPath`（Windows）や `PurePosixPath`（Mac・Linux）で組み立ててください。

```python
from pathlib import PurePosixPath, PureWindowsPath

windows_sample = str(PureWindowsPath("C:/", "Users", "fixture-person", "notes.txt"))
posix_sample = str(PurePosixPath("/", "home", "fixture-person", "notes.txt"))
```

実際のホームを使うコードは、`Path.home()` や `Path(...).expanduser()` で環境変数（`HOME`、Windowsでは `USERPROFILE`）から読み、値をファイルに書き込まないでください。止まった時の確認事項（`--intent`）にも同じ案内を出します。
