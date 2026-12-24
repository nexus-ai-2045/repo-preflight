---
name: verify-repo-preflight
description: repo-preflight の変更が、利用者の使い方で本当に効くかを確かめる。検査・共通CIの判定・公開を止めるフック・Gitのフックを変えた後、PR を出す前に使う。
---

# repo-preflight を利用者の使い方で確かめる

画面の無い CLI なので、起動しておく物はありません。仮のリポジトリを作り、利用者と同じコマンドを動かして、止まる物が止まり、通る物が通るかを見ます。GitHub へは何も送りません。

```bash
python .claude/skills/verify-repo-preflight/verify.py --keep .artifacts/verify
```

- 前提: Python 3.9 以上と git。Git のフックまで見るには、固定した版の gitleaks（`references/gitleaks-pins.json`）が PATH か `REPO_PREFLIGHT_GITLEAKS` に要ります。無ければその項目だけ「未確認」になります。
- 結果: 0 はすべて期待どおり、1 は期待と違う、2 は確かめられない項目がある。2 を合格と書かないでください。
- 証拠: `--keep` のフォルダに、動かした命令と出力が残ります。仮のリポジトリは終わると消えます。

## 確かめること

| 機能 | 使う入口 | 期待 |
|---|---|---|
| 公開前の検査 | `readiness_scan.py` | そろったリポは合格。LICENSE の不足と個人のパスは止まる |
| 共通 CI の判定 | `preflight_ratchet.py` | 指摘 0 件だけ通る。件数を書き換えても止まる |
| AI の直接公開 | `publish_guard_hook.py` | 公開への変更は止まり、ふだんの操作は通る |
| Git のフック | `manage_git_hooks.py`、`git commit` | 鍵を含むコミットは止まる。登録が古い時は理由が出る |

GitHub への送信、公開コマンド、GitHub 上の自動検査は対象外です。使っていれば別に確かめ、報告に「未確認」と書きます。

## 変えるとき

検査の入口や結果の形を変えたら、`verify.py` に項目を足します。足した項目は、直す前の版で1回 NG になることを確かめてください。
