# Repo Preflight の目的

GitHubへの初回送信、PR作成、マージ、公開、リリースの前に、共有するファイルと履歴から個人名義・個人パス・秘密情報の混入を検出します。

検査器は人、AI、CIに、検査した範囲、停止理由、確認が必要な項目を返します。対象と操作を人が確認してから、呼び出し側が先へ進みます。

このリポジトリの公開対象は [PREFLIGHT.md](PREFLIGHT.md)、操作ごとの承認条件は [AGENTS.md](AGENTS.md)、検証とリリースの手順は [OPERATIONS.md](OPERATIONS.md) に記載しています。
