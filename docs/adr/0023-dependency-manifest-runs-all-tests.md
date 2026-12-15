# ADR-0023: 依存ファイルの変更は、全テストへの明示の対応付けで選ぶ

状態: 提案。2026-12-15。

## 問題

`.test-selection.json` の規則 11（`pyproject.toml`・`requirements*.txt`・`vendor/**`）は `dependency_mode: "supplement"` だった。supplement は依存解析の mode を決めないので、ほかに一致する規則がなければ `auto` になり、`scripts/local_check.py` はリポジトリ全体の依存を自動で追う。

その結果、依存ファイルだけを変える PR でも、テスト側にある「中身を読めない読み込み口」（`importlib.util.spec_from_file_location` など、2026-12-15 時点で 8 件）が全部未解決として足され、CI の `local_check.py --ci` は `selection_status: unresolved` で止まる。dependabot の PR #92・#93・#101・#102 は、テストの中身を回す前に test (3.11)・test (3.13)・preflight が赤になり、必須チェックのためマージできなかった。

依存の版が変わると、どのテストに影響するかは import の静的な追跡では決まらない。依存はリポジトリ全体に効く。

## 決定

- 規則 11 を `dependency_mode: "mapped"`、`tests: ["tests/test_*.py"]` にする。依存ファイルの変更は、持ち主が「全テスト」を明示に対応付けた範囲として選ぶ。
- `scripts/local_check.py` は変えない。未知の依存・未解決の読み込み口は、これまでどおり CI と通常の選択検査で止め、全件実行へ自動で切り替えない（docs/cli-reference.md・docs/test-efficiency.md の方針を保つ）。今回の変更は自動の切り替えではなく、規則による明示の対応付けである。
- 依存ファイルと同時にコードを変える PR では、コード側のファイルは従来どおり自動追跡され、未解決があれば止まる。
- `pyproject.toml` の `project.version` だけを変える場合の規則 17（`toml_only_keys`）は変えない。

## 退けた選択肢

- 必須チェックを一時的に外してマージする: 依存更新のたびに同じ操作が要り、保護の設定を人が戻し忘れる危険がある。
- 未解決の 8 件それぞれに持ち主の対応を書く: 依存の版の影響範囲は import から決まらないので、対応を書いても選ばれるテストが足りない可能性が残る。
- `local_check.py` に「依存ファイルなら全件」の分岐を入れる: 共通の選択器（利用側リポジトリも使う）の動作を変えることになる。規則で表せるので不要。

## 影響

- 依存ファイルだけの PR は全 101 テストファイルを回す（手元 4 並列で約 3〜4 分）。
- 規則 11 の変更とこの ADR・ADR 一覧の追加は、規則 3（`.test-selection.json` の変更）で `tests/test_local_check.py`・`tests/test_consistency_gate.py` ほか 7 ファイルが選ばれる。

## 見直す条件

- 全テストの時間が CI の上限に近づいたとき。
- 依存ごとに影響範囲を絞れる仕組み（依存名 → テストの対応表など）を入れるとき。
