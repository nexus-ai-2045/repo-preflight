# 公開コマンドと共通 CI ゲート

repo-preflightの失敗を後続操作の中止につなげる導入手順です。**公開は専用コマンドから**、**マージの制限はCIと必須チェックの設定で**、**既存の指摘の増加はラチェットで**確認します。設定や呼出経路を含めて導入先で検証する必要があり、cloneやworkflowの追加だけで全操作が止まるとは扱いません。

| 押さえる場面 | 仕組み | 入口 |
|---|---|---|
| private → public の切り替え | 公開コマンド | `scripts/publish_gate.py` |
| CIの失敗と保護対象branchへのマージ制限 | 共通CIと必須チェックの設定 | `.github/workflows/preflight-gate.yml` |
| 既存 repo の指摘 | ラチェット | `scripts/preflight_ratchet.py` |
| AI エージェントの直接公開 | 公開ガードのフック | `scripts/publish_guard_hook.py` |

> [!IMPORTANT]
> CI ゲートだけでは「CI は緑だけど公開ボタンは素通り」になります。公開は必ず公開コマンドから行うと運用で決めてください。GitHub の設定画面や `gh repo edit` を直接使えば、このコマンドを経ずに公開できてしまいます。

## 1. 公開コマンド

公開コマンドはワークフローを YAML として読みます。repo-preflight のチェックアウトで `python -m pip install '.[publish]'` を実行し、同じ Python で公開コマンドを起動してください。

```bash
# 何も変えずに判定だけ（既定）
python scripts/publish_gate.py --repo /path/to/clone

# 人が公開を決めたあと。対象名をもう一度書く
python scripts/publish_gate.py --repo /path/to/clone --apply --confirm OWNER/NAME --reviewed-snapshot REVIEWED_SNAPSHOT
```

次をすべて満たしたときだけ `gh repo edit OWNER/NAME --visibility public` を実行し、切り替え後に GitHub 上で `PUBLIC` になったことを確かめます。

1. 公開するowner/repository名とbranch・tag名の非公開名義照合が通る。名前の照合を実行できなければ停止する。origin が GitHub で、`--github OWNER/NAME` を付けたならそれと一致する
2. 手元が origin の default branch と同じ commit で、origin の全 branch / tag を取得済み。各branch・tagの先端OIDをローカルrefまたはHEADから照合する
3. `readiness_scan.py` の全体検査（削除済みを含む全履歴）が `pass`
4. 固定した版の gitleaks（CI と同じ版と設定）が、origin の全 branch / tag の履歴で秘密情報の形を見つけない。見つければ `gitleaks_found_secret`、実行できなければ `gitleaks_missing` などの `tool_error` で止まる
5. HEAD に共通 CI ゲート（`preflight-gate.yml` を job の `uses` で呼ぶ workflow、「2.」）と、同じ job が使う基準値ファイル（既定 `.repo-preflight/ratchet-baseline.json`、`baseline:` を渡していればその path）がある。無ければ `ci_gate_missing` / `ratchet_baseline_missing` で止まる。ここで確かめるのはHEADにあるファイルです。対象branchでの起動、実行結果、必須チェックの設定はGitHub上で確認します
6. 人が確認したdry-runの `next` に従い、`--apply`、対象名、`reviewed_snapshot` を渡す。対象名だけを渡す従来の呼び出しは停止する
7. 切り替えの直前に対象のリポジトリID、公開範囲、archive状態、default branch、branch・tagの名前と先端OIDを再取得し、検査前と一致する

未取得のrefがあれば `remote_refs_not_fetched` で停止します。対象のbranch・tagをローカルrefへfetchして再実行してください。検査した履歴が一致しない場合は `scan_history_differs_from_review`、承認後に公開対象が変わった場合は `reviewed_snapshot_mismatch` で停止します。どちらもdry-runからやり直してください。最終照合とGitHubの公開操作は別々の要求です。切り替えが終わるまで、他の人や自動処理からのpush・タグ作成・設定変更を止めてください。

この照合が扱うのはGitHub上のbranch・tagとその履歴です。GitHubに保存されたPR本文、コメント、Actionsログ、branch・tagからたどれないPRの履歴は公開前に別途確認してください。

**ラチェットの基準値は使いません。** 基準値で CI を通している既存の指摘（履歴に残った個人の path など）があると、公開コマンドは止まります。CI が緑でも公開できるとは限らない、という点に注意してください。

全体検査には名義検査（`identity_gate`）も含まれるため、公開コマンドを実行する手元には非公開設定（`PREFLIGHT_PRIVATE_PATTERNS_FILE` または `PREFLIGHT_PRIVATE_PATTERNS`）と、`PUBLIC_IDENTITY_DENYLIST` が指す非公開の照合リストが必要です。値はリポジトリの外で管理してください。

gitleaks は `PATH` か `REPO_PREFLIGHT_GITLEAKS` から探し、固定したハッシュと違えば止まります。無ければ `python scripts/install_pinned_gitleaks.py --dest <置き場所>` で入れてください。

レビュー済みの例外を使う repo は `--reviewed-secret-exceptions` をそのまま渡せます。

| `status` | 意味 | 終了コード |
|---|---|---|
| `ready` | dry-run で全部通った。まだ何も変えていない | `0` |
| `published` | 公開に切り替え、`PUBLIC` を確認した | `0` |
| `already_public` | もともと公開。何もしていない | `0` |
| `blocked` | 条件を満たさない。`issue` と `failed_checks` を見る | `1` |
| `tool_error` | 確認できなかった。判断に使わない | `2` |

`gh` が認証済みで、対象 repository の admin 権限があることが前提です。

## 2. 共通 CI ゲート

各 repository に次の1ファイルを置くだけで導入できます。フォークやコピーは要りません。

```yaml
# .github/workflows/preflight.yml
name: preflight
on:
  pull_request:
    types: [opened, synchronize, reopened, edited]
  merge_group:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  gate:
    uses: nexus-ai-2045/repo-preflight/.github/workflows/preflight-gate.yml@<承認済み commit SHA> # vX.Y.Z
```

- 呼び出し側の repository を全履歴で取得し、repo-preflight は別の場所へ取得するので、検査対象の作業ツリーは汚れません。
- 検査スクリプトの版は `uses:` の `@` の SHA で決まります。以前の `preflight-ref` は要りません。残っている場合は、`uses:` と同じ SHA なら通り、違えば gate が赤になります（[ADR-0026](adr/0026-gate-version-from-called-workflow.md)）。
- `base-guard` の配布と共通ゲートからの呼出しは廃止しました。導入済みrepositoryは独立ワークフローを削除し、共通ゲートの固定参照を廃止後の版へ更新します。必須チェック設定からも `base-guard` を除き、通常のpreflightと製品テストの必須チェックを保持します。
- `@` に書く commit SHA は、repo-preflight の `main` に入っている commit（またはタグ）にしてください。PR ブランチの SHA は squash merge と枝の削除のあと clone から取れなくなり、検査スクリプトを取得する段階で止まります。
- 基準値ファイルの場所を変えるときは `baseline:` を渡します（既定 `.repo-preflight/ratchet-baseline.json`）。
- 比較元はPRの`base.sha`、merge queueの`base_sha`、通常pushの`before`へ固定します。originから同じSHAをremote refへ取得し、基準値の緩和検査と整合性検査を同じcommitへ束縛します。イベント後にbranchが進んでも比較元を置き換えず、`master`を`origin/main`の既定値へ誤って戻しません。
- checkoutの`persist-credentials: false`は維持します。非公開の利用側でも比較元を取得できるよう、組込み`github.token`（`contents: read`）の認証headerをそのfetch一命令の環境だけへ渡します。credential helperとtraceを抑え、tokenをGit設定ファイルへ保存せず、raw tokenや認証設定を後続の検査processへ渡しません。追加Secretsや権限拡張は不要です。
- 比較元の欠落・不正・非祖先、checkoutとイベントHEADの不一致、force push、削除通知は検査本体へ進めず停止します。初回pushのゼロ比較元だけは、既存の`initial_tree`契約（非shallowかつ全参照で単一root commit）を確認して全体検査します。空commitや架空の比較元は作りません。PR・merge queue・push以外からの呼出しは未対応として停止します。

初回private保存の送信前検査は、送信先が空のうちにGitHubへ問い合わせます。送信後のCIに届くゼロ比較元は、既存リポジトリにブランチを追加した場合にも発生します。そのため、複数コミットの初回保存で送信前の検査が通っても、共通CIはゼロ比較元を証明不足として停止します。最初のPRではイベントの比較元を使って文書・生成物の追随を検査します。

### 版を1か所で上げる

`uses:` の SHA を、タグの付いた版（`# vX.Y.Z`）にしておくと、新しい版が出たときに Dependabot が SHA と番号をそろえた PR を作ります。利用側の `.github/dependabot.yml` に次を入れます。

```yaml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule:
      interval: weekly
      timezone: Asia/Tokyo
    commit-message:
      prefix: 依存更新
    groups:
      repo-preflight:
        patterns: ["nexus-ai-2045/repo-preflight*"]
```

- `@` に枝名やタグ（`@main`、`@v1.0.0`）を書くと、共通ゲートは最初の段で止まります。
- `prefix` は、題名に日本語を求める検査を通すためのものです。
- PR は自動でマージしません。検査が増えると判定が変わるので、赤になったら中身を見て直します。
- 同じリポジトリで repo-preflight をほかの用途（試験の選択など）にも取り出しているときは、SHA をもう1度書かず、`uses:` の行から読みます。

```yaml
      - name: repo-preflight の版を uses の行から読む
        id: preflight
        run: |
          sha="$(sed -nE 's#^ +uses: nexus-ai-2045/repo-preflight/\.github/workflows/preflight-gate\.yml@([0-9a-f]{40})( .*)?$#\1#p' .github/workflows/preflight.yml)"
          [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "repo-preflight の版を1つに決められません" >&2; exit 1; }
          echo "sha=$sha" >> "$GITHUB_OUTPUT"
      - uses: actions/checkout@<承認済み commit SHA>
        with:
          repository: nexus-ai-2045/repo-preflight
          ref: ${{ steps.preflight.outputs.sha }}
          path: repo-preflight
          persist-credentials: false
```

共通ゲートを置いていないリポジトリで試験の選択だけを使うときは、`source` action の `uses:` に版を書きます。Dependabot は同じように上げます。

```yaml
      - name: repo-preflight を用意
        id: preflight
        uses: nexus-ai-2045/repo-preflight/.github/actions/source@<承認済み commit SHA> # vX.Y.Z
      - run: python "${{ steps.preflight.outputs.root }}/scripts/local_check.py" --repo . --ci
```

### 全 ref の定期検査（repo-preflight 本体）

通常のPR・pushのCIは、そのイベントのcommitから辿れる履歴だけを見ます。PRの無い枝・タグ・閉じたPRのheadは、本体では `.github/workflows/all-refs-scan.yml` が毎日（03:17 UTC）と手動実行で見ます。監査器・規則・許可一覧・基準値を変更したmainへのpushでも、同じ全ref検査を実行します。分割したscanner部品も対象とし、通常の文書・テストだけの変更では追加起動しません。対象pathの正本は同workflowの `push.paths` です。検査本体と読み取り専用の権限は共通です。

公開時に明示指定する旧テストデータの台帳（`.repo-preflight/reviewed-synthetic-fixtures.json`）は、この監査には渡しません。台帳だけを更新しても全ref検査は起動しません。通常のPR検査と公開時の履歴検査は引き続き行います。

- 同じcommitを指す枝やタグはまとめ、異なるcommitは最大4件ずつ別々に検査します。途中で失敗しても残りを調べ、1件でも失敗すれば監査全体を失敗とします。
- ref（枝・タグ・`refs/pull/*/head`）ごとに、その ref の履歴とデフォルト枝の commit だけを入れた別の作業場を作り、`identity_gate.py --public`・`preflight_ratchet.py`・固定版 gitleaks を呼びます。新しい検査はありません。
- 道具・許可名義・名義検査の例外一覧は、デフォルト枝の版だけを読みます。枝側で例外一覧を広げても通りません。枝で足した試験データが枝側の例外一覧に頼っているときは、その例外が人のレビューを経てデフォルト枝に入るまで赤のままです。
- `identity_gate.py` はデフォルト枝に無い commit を見ます。デフォルト枝の commit は、その push の CI が当時の版で見ています。ラチェットと gitleaks はその ref の全履歴を見ます。基準値はデフォルト枝の版より緩められません。
- 注釈付きタグは、commit に直す前にタグの作者（tagger）と注釈文を見ます（入れ子のタグもたどります）。中身は pre-push と同じ `identity_gate.check_pushed_tags` で、許可名義はデフォルト枝の版です。commit がきれいでも、タグの作者や注釈文が名簿に無ければ赤です。
- 権限は `contents: read` だけで、Issue やコメントは作りません。ログに出すのは件数と種類（例：`赤: 検査 2/5（ref 1 件）: gitleaks: gitleaks github-pat 1 件`）だけです。ref 名・ファイル名・作者名（commit の作者・タグの作者）・注釈文・値は個人名が入りうるので出さず、commit やタグのハッシュも出しません。git を含む各検査の stdout・stderr は作業場のファイルにだけ書きます。`actions/checkout` は取った枝の名前と完全な SHA（全履歴なら取った ref 名も）をログに出すので使わず、全部の枝・タグ・PR の head と検査の版（この実行のデフォルト枝の commit）を `git fetch -q` と静かな checkout で取ります。デフォルト枝の名前と SHA もログの本文には出しません（実行の画面に GitHub 自身が出すこの実行の commit は別です）。ref ごとの checkout は、`.gitattributes` の filter（LFS を含む）を切り、シンボリックリンクを普通のファイルとして置く専用の作業場で行います。git が何か出力した・失敗した ref（長すぎるファイル名、working-tree-encoding に変換できない中身、git が拒むパスなど）は `checkout できない ref` として赤にし、残りの ref の検査は続けます。LFS のポインタは中身を検査できないので、その ref の履歴全体（`git rev-list --objects`）からポインタの大きさ以下の blob を読み、ポインタの形をしたものが1件でもあれば件数を赤として出します（足してから消したポインタも数えます。git-lfs は先頭の空白・タブ・改行を落として展開するので、検査も同じ空白を落としてから形を見ます）。取得して検査するのは枝（`refs/heads/*`）・タグ（`refs/tags/*`）・PR の head（`refs/pull/*/head`）だけです。`refs/notes/*` やそれ以外の名前空間（任意の名前で push された `refs/*`、PR の merge ref など）は取得しないので、この検査の対象外です。どの ref が赤かは、手元で同じ検査を回して確かめます。手動実行はデフォルト枝の版でだけ動きます。

### 通らないとマージできないようにする

repository の Settings → Rules（または Branches）で default branch の保護に**必須チェック**を追加し、`gate / preflight` を選びます。名前は「呼び出し側の job id / preflight」です。job id を `gate` 以外にしたときはそれに合わせます。一度 CI を走らせてからでないと候補に出ません。

## 3. ラチェット

CI ゲートは `preflight_ratchet.py` で判定します。検査ごとの指摘件数を基準値ファイルと比べ、**減るのはよいが増えたら失敗**にします。

| `status` | 意味 | 終了コード |
|---|---|---|
| `pass` | 基準値から増えていない | `0` |
| `blocked` | 増えた検査がある、または PR で基準値を緩めた | `1` |
| `stale_baseline` | 減ったのに基準値を締めていない | `1` |
| `tool_error` | 検査できなかった。基準値で見逃さない | `2` |

基準値ファイルが無い repository は、全検査 0 件が基準です。指摘がある既存 repository へ導入するときは、手元で基準値を作り、人がレビューしてから commit します。

```bash
python /path/to/repo-preflight/scripts/preflight_ratchet.py --repo . --update-baseline
```

- `--update-baseline` は基準値を作るか**下げる**だけです。増えた検査があると書きません。
- 指摘を減らした PR では、同じ PR で `--update-baseline` を実行して締めます。締め忘れは `stale_baseline` で落ちます。
- PR では比較元の基準値より緩めていないかも確かめます（`--baseline-base-ref`）。基準値を上げる変更は CI で落ちます。比較元に基準値が無い初回導入だけは、レビューで値を決めます。
- 件数だけを比べます。同じ検査の中で指摘が入れ替わっても件数が同じなら気づけません。
- 基準値ファイルを書いた直後は作業ツリーが汚れるため、commit してから再実行してください。

数える検査は `clean_worktree`、`required_documents`、`secret_scan`、`personal_path_scan`、`commit_identity`、`dependency_configuration`、`ci_configuration`、`origin`、`repository_consistency` です。件数欄が無い検査は `fail` か `unknown` を1件と数えます。

公開名義の検査`public_attribution`は、この件数比較とは独立した必須検査です。共通CIと`preflight_ratchet.py`は既定で`references/public-commit-identities.json`を使い、全履歴の作者・コミッター・署名行を検査します（共著者行は名簿にある・道具の noreply のメールだけ受け入れ、個人メールや名簿にない人のメールは止めます）。`REDACTED`等の伏せ字や許可外の名義は、基準値を増やしても免除できず`blocked`（終了コード1）になります。結果が欠ける・検査不能なら終了コード2で止まります。名義やメールの生値は結果に出しません。既定の一覧はこのprojectの公開名義です。別の名義で使う導入先は、レビューした一覧を`--allowed-identities`で指定してください。

非公開設定を使う`identity_gate`はCIの件数比較には含めません。これは公開名義の検査で個人情報照合全体を代替できるという意味ではありません。手元の公開・共有前検査では、非公開設定を使う両gateを通す必要があります。

## 4. AI エージェントの直接公開を止めるフック

公開コマンドを使う運用を、Claude Code が操作する手前で機械的に守らせます。`scripts/publish_guard_hook.py` は PreToolUse フックで、次の操作を止めて公開コマンドへ案内します。

- `gh repo edit` での公開への切り替え、`gh repo create` での公開 repository の作成
- `gh api` や `curl` から GitHub API へ非公開の解除を送る操作
- GitHub MCP の `create_repository` で、非公開を明示していない作成（既定は公開）

公開コマンドは内部で `gh` を呼ぶため、このフックからは見えずにそのまま通ります。標準ライブラリだけで書いてあり、入出力は UTF-8 で扱うので、macOS・Linux・Windows で同じように動きます（CI で3つの OS のテストを通しています）。

repo-preflight の clone で次の1行を実行すると、ユーザー設定（`~/.claude/settings.json`、Windows は `%USERPROFILE%\.claude\settings.json`）に足します。すべての repository とセッションに効きます。既存の設定は残し、元のファイルは `settings.json.bak` に保存します。同じ登録があれば何もしません。clone を移した後などで登録が古い場所を指していれば、今の場所に書き直します。スキルの置き場所のようなシンボリックリンク経由で実行した場合は、リンク先ではなくリンクのパスで登録するので、clone を移してもリンクを張り直すだけで済みます。

```bash
python3 scripts/publish_guard_hook.py --install   # Windows は py -3 scripts/publish_guard_hook.py --install
```

手で書く場合は、次の形を `hooks` に足します。

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell|mcp__.*github.*",
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/repo-preflight/scripts/publish_guard_hook.py"
          }
        ]
      }
    ]
  }
}
```

Windows では `command` を `py -3 C:\path\to\repo-preflight\scripts\publish_guard_hook.py` にします（JSON の中では `\` を `\\` と重ねて書きます）。設定後は、Claude Code に公開 repository の作成を頼むと止まることを確かめてください。

止められないもの: 人が GitHub の画面や自分の端末で直接行う公開、Claude Code 以外のエージェント（同じ形のフックを持つものは同じスクリプトを使えます）。フックの入力を読めないときは止めずに通します。

設計判断は [ADR-0009](adr/0009-publish-gate-and-ratchet.md) にあります。
