# oneco

[oneco](https://oneco.pet)は、全国の自治体が公開している保護動物の情報（里親募集と迷子情報）を毎日集め、都道府県ごとに1か所で探せるようにするサイトです。データベースやAPIサーバーは持たず、毎日の収集で作ったJSONから静的なサイトを公開しています。

現在のコードはすべて`v2/`にあります。ドキュメントは次の順番で読んでください。

1. [v2/README.md](v2/README.md) — 仕組みと動かし方
2. [v2/docs/RECIPE.md](v2/docs/RECIPE.md) — ページの読み方（レシピ）の書き方
3. [v2/docs/OPERATIONS.md](v2/docs/OPERATIONS.md) — 運用

なお、旧版（v1）は2026-12-07にリポジトリから削除しており、gitの履歴にのみ残っています。

## テストとlint

テストにはPython 3.11、`v2/requirements.txt`の依存パッケージ、`pytest`を使います。

テストは`v2/`で実行します。

```bash
python -m pytest -q
```

lintはリポジトリの直下で実行します。

```bash
ruff check --config ruff.toml v2
```

## ライセンス

ソースコードのライセンスはMITです。

[oneco.pet](https://oneco.pet)のページと[https://oneco.pet/data.json](https://oneco.pet/data.json)に掲載している保護動物の情報は、MITの対象外です。テスト用に保存した自治体のページ（`v2/tests/fixtures`）も同様に対象外です。

これらは各自治体が公開した情報の転載です。著作権は各自治体にあります。掲載情報を商業目的で無断で使うことはできません。転載元から取り下げの依頼があった場合は、速やかに応じます。同じ内容をサイトの「[このサイトについて](https://oneco.pet/about/)」にも書いています。

## コントリビュート

貢献の方法は[CONTRIBUTING.md](CONTRIBUTING.md)をご覧ください。セキュリティの問題は[SECURITY.md](SECURITY.md)から非公開で報告してください。

🐕 🐈 保護動物に新しい家族を
