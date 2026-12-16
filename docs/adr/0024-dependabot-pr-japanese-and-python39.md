# ADR-0024: dependabot の PR を、日本語の題名と Python 3.9 の約束に合わせる

状態: 提案。2026-12-15。PR 文面の日本語検査の部分は ADR-0025 で置き換えた。

## 問題

ADR-0023 で依存ファイルの変更が試験の選択を通るようになった後も、dependabot の PR は毎回 2 か所で赤になった（2026-12-15、#92・#93・#102）。

- `preflight / preflight` は、PR の題名に日本語、本文に日本語の見出しを求める（`identity_gate.japanese_findings`）。dependabot は英語の題名で、本文に Markdown の見出しを持たない。
- `requires-python = ">=3.9"`（Mac 標準の Python 3.9 を `test-py39 (macos-latest)` で保証）なのに、dependabot は既定の `increase` で範囲の下限を新しい版へ上げる。新しい版が 3.10 以上専用だと 3.9 で依存が入らない。範囲がすでに新しい版を許していても下限を上げるので、得るものがない。

## 決定

- `.github/dependabot.yml` の pip に `versioning-strategy: increase-if-necessary` を入れる。範囲が新しい版を許すなら `pyproject.toml` は変えない。`==` の固定とハッシュ固定の一覧（`requirements-guard.txt`）は従来どおり上がる。
- 題名は `commit-message.prefix`（`依存更新`、開発依存は `依存更新（開発）`）で日本語にする。題名の日本語の要件は誰にでも求め続ける。
- `identity_gate._pr_japanese` は、PR の作者が `type: Bot` かつ login が `dependabot[bot]` のときだけ、「PR本文に日本語の見出しがない」を外す。dependabot は本文を自分で作り、設定で見出しを変えられないため。ほかの検査（英語だけの見出し、本文の秘密情報・個人名義の形、題名の日本語）は外さない。作者の値は GitHub の事象から読み、PR 本文やラベルからは読まない。

## 退けた選択肢

- dependabot の PR を毎回人が手で日本語に直す: 2026-12-15 に実際に行ったが、毎週同じ手作業が要る。
- bot 全般を免除する: 本文を人や AI が書く bot もあり得るので、名前で 1 つに絞る。
- 3.10 以上専用の版を `ignore` に書く: 版ごとに書き足す必要があり、範囲の下限だけ上げる PR は残る。

## 見直す条件

- Python 3.9 の保証をやめるとき（下限をまとめて上げる）。
- 別の依存更新 bot を入れるとき。
