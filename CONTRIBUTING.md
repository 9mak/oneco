# oneco に貢献する

oneco は全国の自治体保護動物情報を一元化するプロジェクトです。
コード貢献・データ整備・ドキュメント・Issue 報告など、あらゆる形の貢献を歓迎します。

## 貢献の前に

変更を始める前に、[v2/README.md](v2/README.md)で設計の原則や全体の仕組みを確認してください。`v2/docs/`にも、次のドキュメントがあります。

- [v2/docs/RECIPE.md](v2/docs/RECIPE.md) — ページの読み方（レシピ）の書き方
- [v2/docs/OPERATIONS.md](v2/docs/OPERATIONS.md) — 運用

## 開発フロー

### 1. Issue を立てる（または既存 Issue を確認）

- バグ報告: 再現手順、期待動作、実際の動作を明記
- 機能要望: ユーザーストーリー（誰が／何を／なぜ）を明記
- 大きな変更は実装前に Issue で方針合意してください

### 2. ブランチを作成

```bash
git checkout -b feature/short-description
# または
git checkout -b fix/short-description
```

`main` への直接コミットは禁止です。

### 3. テストドリブンで実装

- **テストを先に書く**（Red）→ **実装で通す**（Green）→ **整理する**（Refactor）
- 実装中にテストを変更しないでください
- モックは外部依存（HTTP、LLM API）のみに使用

### 4. ローカルで検証

テストにはPython 3.11、`v2/requirements.txt`の依存パッケージ、`pytest`を使います。

テストは`v2/`で実行します。

```bash
python -m pytest -q
```

lintはリポジトリの直下で実行します。

```bash
ruff check --config ruff.toml v2
```

### 5. コミット

- 1 コミット = 1 つの論理的変更
- メッセージは日本語可。`feat:` `fix:` `docs:` `refactor:` などのプレフィックスを推奨
- `--no-verify` で hook をスキップしないでください

### 6. PR を作成

- タイトル: 70 文字以内、日本語可
- 本文: 概要・テスト計画（チェックリスト）を記載
- 関連 Issue を `Closes #N` で紐付け

## サイト追加

新しい自治体のページを足すときは、コードではなく設定とテストを追加します。詳しい手順は[v2/docs/RECIPE.md](v2/docs/RECIPE.md)をご覧ください。

1. 台帳（`v2/registry/sources.yaml`）に自治体・ページ・区分・電話・所在地の行を足します。
2. ページの読み方をレシピ（`v2/recipes/<slug>.yaml`）に書きます。
3. 実ページを保存したfixtureでテストを書きます。

なお、`robots.txt`は収集の仕組みが守ります。

## 行動規範

このプロジェクトでは [Contributor Covenant](https://www.contributor-covenant.org/version/2/1/code_of_conduct/) を行動規範として採用します。
ハラスメント・差別的言動は許容しません。

## ライセンス

貢献されたコードは [MIT License](LICENSE) の下で公開されます。
