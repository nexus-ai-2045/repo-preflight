# ADR-0026: 検査の版は `uses` の1か所で決め、更新はDependabotのPRで届ける

状態　Proposed（2026-12-22）

## 問題

共通 CI ゲートを呼ぶ側は、同じ SHA を `uses:` の `@` と `preflight-ref` の2か所に書いていました。Dependabot が上げるのは `uses:` だけです。更新 PR をそのままマージすると、新しい workflow が古い検査スクリプトを動かします。そのため更新は手作業になり、2026-12-22 の時点で、利用側に最新の v0.15.0 を使うリポジトリはありませんでした。

## 決定

- 取り出す検査スクリプトの版は、呼び出された workflow 自身の commit（`job.workflow_sha`）にする。呼び出し側が書くのは `uses:` の `@` だけになる。
- `preflight-ref` は省略できる。渡されたときは照合だけに使い、`uses:` の SHA と違えば止める。古い書き方のまま `uses:` だけが上がった PR は、ここで赤になる。
- `job.workflow_sha` が40桁の SHA でなければ止める。枝名やタグ名に置き換えない。
- `uses:` の `@` に40桁の SHA が書かれていなければ止める。`job.workflow_sha` は `@main` やタグで呼ばれても40桁になるので、`job.workflow_ref` の `@` の後ろと比べる。repo-preflight 自身が `./` で呼ぶときは、実行中の commit の workflow が使われるので対象にしない。
- 新しい版は、リポジトリごとに Dependabot の `github-actions` が PR で知らせる。Dependabot は SHA とその後ろの版の番号をそろえて上げるので、固定する SHA はタグの付いた版にする。
- 自動ではマージしない。検査の版が上がると判定が変わるため、リポジトリごとに結果を見てからマージする。

## 退けた選択肢

- `@main` を参照する: 版を上げる手間は消えるが、レビューしていない変更がその日のうちに全リポジトリの必須チェックへ入る。
- 検査スクリプトを各リポジトリへ配る: 同じコードの写しが増え、どれが最新か分からなくなる。
- 全リポジトリを一度に書き換える道具を作る: 書き込み権限を1か所に集めることになる。Dependabot で足りる。

## 影響

- `preflight-ref` を渡している呼び出し側は、値が `uses:` と同じならそのまま動く。
- GitHub Enterprise Server には `job.workflow_sha` と `job.workflow_ref` が無く、このゲートは動かない。
- 同じリポジトリで repo-preflight をほかの用途にも取り出している場合は、その `ref` を `uses:` の行から読む（[手順](../publish-and-ci-gate.md#版を1か所で上げる)）。
- 共通ゲートを置いていないリポジトリは、`source` action の `uses:` に版を書く。`ref:` や環境変数に書いた SHA は Dependabot が見ないので使わない。

## 見直す条件

- GitHub が `job.workflow_sha` か `job.workflow_ref` の意味を変えたとき。
- Dependabot の PR が届かないリポジトリが残ると分かったとき。
