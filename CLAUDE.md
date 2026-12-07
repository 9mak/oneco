# oneco

- コードは v2/ だけにある。仕組みは v2/README.md、レシピの書き方は v2/docs/RECIPE.md、運用は v2/docs/OPERATIONS.md を読む。
- 旧版（v1。FastAPI・Next.js・Cloud Run・Supabase の作り）は 2026-12-07 に消した。git の履歴にある。
- テストは v2 で `python -m pytest -q`。v2/pytest.ini があるので rootdir は v2 になる。worktree で走らせても、v2/tests/conftest.py が worktree の v2 を先に読む。
- lint はリポジトリの直下で `ruff check --config ruff.toml v2`。直下以外から走らせると、ruff.toml の v2 向けの例外（v2/**/*.py）が効かず、CI に無い指摘が出る。
- 公開リポジトリなので、運用の判断や自治体とのやり取りなどの非公開の記録は、コミットや PR に書かない。
