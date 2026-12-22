# ADR-0025: dependabot だけが作った依存更新の PR は、題名と本文の日本語検査を外す

状態: 提案。2026-12-17。ADR-0024 の「題名の日本語は誰にでも求め続ける」と「本文の見出しだけ外す」を置き換える。

## 問題

ADR-0024 は、題名を `commit-message.prefix` で日本語にする前提で、本文の見出しの要件だけを dependabot から外した。しかし `preflight-gate.yml` を呼ぶほかの公開リポジトリは、それぞれの `.github/dependabot.yml` に日本語の prefix を持たず、dependabot の PR は英語の題名で毎回 `gate / preflight` が赤になった（quiet-orchestrator-japan#7・#11、discord-context-bridge#11、public-interest-lens#279〜#281）。利用側のリポジトリで 1 件ずつ設定や題名を直すのは、共有の検査が持つべき判断を各所へ散らす。nexus_ai#463 は自分のリポジトリにだけ同じ除外を入れていた。

## 決定

`identity_gate._pr_japanese` は、次をすべて満たす PR に限って、題名と本文の日本語検査（`japanese_findings`）を行わない。

- PR の作者（`pull_request.user`）が `type: Bot` かつ login が `dependabot[bot]`。
- この実行を起こした者（`sender`）も `type: Bot` かつ login が `dependabot[bot]`。人が枝へ push した、題名を編集した、再度開いた事象では外さない。
- `pull_request.base.sha..pull_request.head.sha` のコミットが 1 件以上あり、すべての作者が `dependabot[bot] <49699333+dependabot[bot]@users.noreply.github.com>`、記録者が `GitHub <noreply@github.com>`。dependabot の枝に人がコミットを足した PR は外さない。
- SHA が 40 桁または 64 桁の 16 進で、手元の履歴で範囲を読める。読めない、範囲が空、リポジトリの指定がないときは外さない。

作者・起こした者・SHA は GitHub の事象（`GITHUB_EVENT_PATH`）から読み、題名・枝名・本文・ラベルからは読まない。ネットワークには出ない。外すのは題名と本文の日本語検査だけで、PR 本文とコメントの秘密情報・個人名義の形、コミットの名義と差分、gitleaks、ラチェットは今までどおり見る。

## 退けた選択肢

- 利用側のリポジトリごとに `commit-message.prefix` を入れる: 導入のたびに同じ設定が要り、入れ忘れで再び赤になる。
- 題名だけ外し、本文は従来どおり見る: dependabot の本文は区切り線（`---`）の直前の英文が見出しと読まれることがあり、設定で直せない。
- 作者の login だけで判定する（ADR-0024 と nexus_ai#463 の形）: dependabot の枝に人がコミットを足した PR まで素通りする。

## 限界

コミットの名義は、枝へ push できる者なら偽れる。この除外は言語の体裁の検査に限るので受け入れる。名義の偽装そのものは、許可名義の検査とレビューで扱う。

## 見直す条件

- 別の依存更新 bot を入れるとき。
- GitHub が dependabot のコミットの作者や記録者の名義を変えたとき（除外が効かず赤に戻るので、検知できる）。
