"""W006 T645: エージェントのあとに必ず通す固定の検査（repair-check）。エージェントは偽物（ファイルを書くだけ）で、pytest・ruff も差し替える。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from collector import repair_check as rc

SLUG = "x_test"
YMD = "20261121"
URL = "https://x.test/animals/"
OLD_RECIPE = '# 古い（サイト改修前）\nrows: "ul.animals > li"\nfields:\n  sex: "span.sex"\n'
NEW_RECIPE = '# 1 頭 = table.list の tr\nrows: "table.list tr"\nfields:\n  sex: "td:nth-of-type(2)"\n  shelter_date: "td:nth-of-type(3)"\n'
BOTH_RECIPE = ('# 旧と新の両方を読む\nrows: "table.list tr, ul.animals > li"\nfields:\n  sex: "td:nth-of-type(2), span.sex"\n'
               '  shelter_date: "td:nth-of-type(3)"\n')
TODAY = """<html><body><h2>保護犬情報</h2><table class="list">
<tr><th>写真</th><th>性別</th><th>収容日</th></tr>
<tr><td><img src="photo/d1.jpg"></td><td>メス</td><td>令和8年9月20日</td></tr>
<tr><td><img src="photo/d2.jpg"></td><td>オス</td><td>令和8年9月21日</td></tr>
</table></body></html>"""
TODAY_EMPTY = '<html><body><h2>保護犬情報</h2><p>現在、収容している犬はいません。</p><table class="list"></table></body></html>'
PAST_OLD = """<html><body><ul class="animals">
<li><img src="photo/o1.jpg"><span class="sex">メス</span></li>
<li><img src="photo/o2.jpg"><span class="sex">オス</span></li></ul></body></html>"""
SOURCES = f"""sources:
  - slug: {SLUG}
    name: テスト市
    municipality: テスト市
    prefecture: テスト県
    url: {URL}
    kind: sheltered
    species: dog
"""
TEST_PY = "def test_repro():\n    assert True\n"


def _git(wt: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


@pytest.fixture
def wt(tmp_path) -> Path:
    r = tmp_path / "wt"
    for rel, text in {
        "v2/registry/sources.yaml": SOURCES,
        f"v2/recipes/{SLUG}.yaml": OLD_RECIPE,
        f"v2/tests/fixtures/{SLUG}_20261001.html": PAST_OLD,
        "v2/collector/x.py": "x = 1\n",
    }.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(r), "init", "-q", "-b", "main"], check=True)
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "base")
    _git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(r, "checkout", "-q", "-b", f"repair/{SLUG}")
    return r


def _agent(wt: Path, recipe: str = NEW_RECIPE, today: str | None = TODAY, test: str | None = TEST_PY, extra: dict | None = None) -> None:
    """偽のエージェント: レシピを直し、今日のページと試験を足す。"""
    files = {f"v2/recipes/{SLUG}.yaml": recipe, f"v2/tests/fixtures/repair_{SLUG}_{YMD}.html": today,
             f"v2/tests/test_repair_{SLUG}_{YMD}.py": test, **(extra or {})}
    for rel, text in files.items():
        if text is None:
            continue
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(text, encoding="utf-8")


class Exec:
    """pytest・ruff の差し替え。Red の確認（旧レシピに戻した状態）では新しい試験が落ちるふり。"""

    def __init__(self, wt: Path, full_rc: int = 0, new_rc: int = 0, ruff_rc: int = 0, red_passes: bool = False) -> None:
        self.wt, self.full_rc, self.new_rc, self.ruff_rc, self.red_passes = wt, full_rc, new_rc, ruff_rc, red_passes
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []

    def __call__(self, cmd: list[str], cwd: Path, env: dict | None, timeout: int) -> tuple[int, str]:
        self.calls.append(list(cmd))
        self.envs.append(env or {})
        assert cwd == self.wt
        if "ruff" in cmd:
            return self.ruff_rc, "All checks passed!" if self.ruff_rc == 0 else "E999 boom"
        if rc_is_old(self.wt):
            return (0, "1 passed in 0.1s") if self.red_passes else (1, "1 failed in 0.1s")
        if "v2" not in cmd:     # 全体の試験は "v2" を渡す。それ以外は追加した試験（とこの slug の既存の試験）
            return self.new_rc, "3 passed in 0.1s" if self.new_rc == 0 else "1 failed, 2 passed"
        return self.full_rc, "4052 passed, 80 warnings in 500s" if self.full_rc == 0 else "3 failed, 4049 passed"


def rc_is_old(wt: Path) -> bool:
    return (wt / f"v2/recipes/{SLUG}.yaml").read_text(encoding="utf-8").startswith("# 古い")


def _saved_page(wt: Path):
    """入口の取り直し（0 頭のとき）の差し替え。保存した今日のページと同じものを返す（実ページが保存したときのまま）。"""
    return lambda url: (wt / f"v2/tests/fixtures/repair_{SLUG}_{YMD}.html").read_text(encoding="utf-8")


def _check(wt: Path, refetch=None, **kw) -> rc.CheckResult:
    return rc.check(SLUG, wt, exec_fn=Exec(wt, **kw), refetch=refetch or _saved_page(wt))


def test_good_fix_passes_with_numbers(wt):
    _agent(wt, BOTH_RECIPE)
    ex = Exec(wt)
    res = rc.check(SLUG, wt, exec_fn=ex)
    assert res.ok, res.problems
    d = res.details
    assert d["before_count"] == 0 and d["after_count"] == 2
    assert d["regression_compared"] == 1 and d["tests_total"] == 4052 and d["tests_added"] == 3
    assert sorted(d["changed_files"]) == sorted([f"v2/recipes/{SLUG}.yaml", f"v2/tests/fixtures/repair_{SLUG}_{YMD}.html",
                                                  f"v2/tests/test_repair_{SLUG}_{YMD}.py"])
    # 追加した試験 → 全体 → ruff の順。ruff は台帳と同じ設定で
    flat = [" ".join(c) for c in ex.calls]
    assert any(f"test_repair_{SLUG}_{YMD}.py" in c for c in flat)
    assert any(c.endswith("-m ruff check --config ruff.toml v2") for c in flat)
    # 作業ツリーの v2 を先に見る（本番の collector でなく）
    assert all(e.get("PYTHONPATH") == str(wt / "v2") for e in ex.envs)


def test_recipe_restored_after_red_check(wt):
    _agent(wt, BOTH_RECIPE)
    _check(wt)
    assert (wt / f"v2/recipes/{SLUG}.yaml").read_text(encoding="utf-8") == BOTH_RECIPE


@pytest.mark.parametrize("extra", [
    {"v2/collector/x.py": "x = 2\n"},
    {"v2/registry/sources.yaml": SOURCES.replace("テスト市", "別の市")},
    {"v2/recipes/other.yaml": "rows: a\n"},
    {".github/workflows/x.yml": "on: push\n"},
    {"v2/tests/test_other.py": "def test_a(): pass\n"},
    {f"v2/tests/test_repair_other_{YMD}.py": TEST_PY},
    {"v2/tests/fixtures/something.html": "<p>x</p>"},
])
def test_paths_outside_allowed_are_rejected(wt, extra):
    _agent(wt, BOTH_RECIPE, extra=extra)
    res = _check(wt)
    assert not res.ok and any("触ってよいパス" in p for p in res.problems)


def test_pytest_and_ruff_not_run_when_cheap_checks_fail(wt):
    _agent(wt, BOTH_RECIPE, extra={"v2/collector/x.py": "x = 2\n"})
    ex = Exec(wt)
    rc.check(SLUG, wt, exec_fn=ex)
    assert ex.calls == []


def test_missing_test_file_or_unchanged_recipe_is_rejected(wt):
    _agent(wt, BOTH_RECIPE, test=None)
    assert any("試験" in p for p in _check(wt).problems)


def test_unchanged_recipe_is_rejected(wt):
    _agent(wt, OLD_RECIPE)
    assert any("レシピが変わっていない" in p for p in _check(wt).problems)


def test_schema_violation_is_rejected(wt):
    _agent(wt, BOTH_RECIPE + "url: https://evil.test/\n")
    res = _check(wt)
    assert not res.ok and any("schema" in p for p in res.problems)


def test_today_fixture_missing_is_rejected(wt):
    _agent(wt, BOTH_RECIPE, today=None)
    assert any("今日のページ" in p for p in _check(wt).problems)


def test_zero_animals_without_evidence_is_rejected(wt):
    # 雛形の表だけで、0 頭の根拠（empty_text など）が無い
    _agent(wt, BOTH_RECIPE, today="<html><body><table class='list'><tr><td></td></tr></table></body></html>")
    res = _check(wt)
    assert not res.ok and any("0 頭" in p for p in res.problems)


def test_zero_animals_with_real_empty_text_passes(wt):
    (wt / f"v2/tests/fixtures/{SLUG}_20261001.html").unlink()   # 過去の fixture が無い slug
    _git(wt, "commit", "-q", "-am", "x", "--allow-empty")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    _agent(wt, NEW_RECIPE + 'empty_text: ["現在、収容している犬はいません"]\n', today=TODAY_EMPTY)
    res = _check(wt)
    assert res.ok, res.problems
    assert res.details["after_count"] == 0 and res.details["empty_evidence"] == "empty_text"


def test_zero_animals_with_template_text_marker_only_rejected(wt):
    # 全行を除外しただけ（all_excluded）は 0 頭の根拠にしない
    page = '<html><body><table class="list"><tr><td>見本</td><td></td></tr></table></body></html>'
    _agent(wt, NEW_RECIPE + 'row_filter:\n  text_lacks: ["見本"]\n', today=page)
    assert not _check(wt).ok


def test_adoption_violation_on_today_is_rejected(wt):
    # 見出しの語がそのまま値に入る
    bad = '<html><body><table class="list"><tr><td><img src="a.jpg"></td><td>性別：メス</td><td>収容日</td></tr></table></body></html>'
    _agent(wt, BOTH_RECIPE, today=bad)
    res = _check(wt)
    assert not res.ok and any("今日のページ" in p or "見出し" in p or "日付" in p for p in res.problems)


def test_regression_on_past_fixture_is_rejected(wt):
    _agent(wt, NEW_RECIPE)       # 今の構造だけ読み、過去の構造（旧レシピが 2 頭読めていた）を読まなくなる
    res = _check(wt)
    assert not res.ok and any("退行" in p for p in res.problems)


def test_regression_when_ids_change(wt):
    other = BOTH_RECIPE.replace('rows: "table.list tr, ul.animals > li"', 'rows: "table.list tr, ul.animals > li:first-child"')
    _agent(wt, other)
    res = _check(wt)
    assert not res.ok and any("退行" in p for p in res.problems)


@pytest.mark.parametrize("pii", ["TEL 090-1234-5678", "mail someone@gmail.com", "TEL ０９０－１２３４－５６７８"])
def test_personal_contact_in_diff_is_rejected(wt, pii):
    _agent(wt, BOTH_RECIPE, today=TODAY.replace("<h2>", f"<p>{pii}</p><h2>"))
    res = _check(wt)
    assert not res.ok and any("連絡先" in p for p in res.problems)


def test_placeholder_contact_is_allowed(wt):
    _agent(wt, BOTH_RECIPE, today=TODAY.replace("<h2>", "<p>TEL 090-0000-0000 masked@example.jp 095-895-2364</p><h2>"))
    assert _check(wt).ok


def test_new_test_that_passes_on_old_recipe_is_rejected(wt):
    _agent(wt, BOTH_RECIPE)
    res = _check(wt, red_passes=True)
    assert not res.ok and any("直す前" in p for p in res.problems)


def test_failing_added_test_full_suite_or_ruff_is_rejected(wt):
    _agent(wt, BOTH_RECIPE)
    assert any("追加した試験" in p for p in _check(wt, new_rc=1).problems)
    assert any("全体の pytest" in p for p in _check(wt, full_rc=1).problems)
    assert any("ruff" in p for p in _check(wt, ruff_rc=1).problems)


def test_existing_tests_that_mention_slug_run_before_full_suite(wt):
    (wt / "v2/tests/test_old_x.py").write_text(f'SLUG = "{SLUG}"\n', encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "t")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    _agent(wt, BOTH_RECIPE)
    ex = Exec(wt)
    rc.check(SLUG, wt, exec_fn=ex)
    targeted = [c for c in ex.calls if any(x.endswith("test_old_x.py") for x in c)]
    assert targeted and any(x.endswith(f"test_repair_{SLUG}_{YMD}.py") for x in targeted[0])


def test_committed_changes_are_also_checked(wt):
    # エージェントが commit していても、origin/main との差分で見る
    _agent(wt, BOTH_RECIPE, extra={"v2/collector/x.py": "x = 3\n"})
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "agent")
    assert any("触ってよいパス" in p for p in _check(wt).problems)


def test_pages_json_lets_check_serve_child_pages(wt):
    child = ('<html><body><div class="d"><img src="c1.jpg"><span class="sex">メス</span></div></body></html>')
    index = '<html><body><a class="detail" href="/animals/1.html">1</a></body></html>'
    recipe = ('# 子を辿る\nsteps:\n  - follow_all: "a.detail@href"\nrows: "div.d"\nfields:\n  sex: "span.sex"\n')
    (wt / f"v2/tests/fixtures/{SLUG}_20261001.html").unlink()
    _git(wt, "commit", "-q", "-am", "x", "--allow-empty")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    pages = '{"https://x.test/animals/1.html": "repair_x_test_20261121_c1.html"}'
    _agent(wt, recipe, today=index, extra={f"v2/tests/fixtures/repair_{SLUG}_{YMD}_pages.json": pages,
                                           f"v2/tests/fixtures/repair_{SLUG}_{YMD}_c1.html": child})
    res = _check(wt)
    assert res.ok, res.problems
    assert res.details["after_count"] == 1


# --- reviewer B1: エージェントの書いた試験は、動かす前に AST で読み、sandbox-exec の中で動かす ---------------------
def _fake_run_group(wt: Path, seen: list):
    def run(cmd, **kw):
        seen.append((list(cmd), kw))
        if "ruff" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "All checks passed!", "")
        if rc_is_old(wt):
            return subprocess.CompletedProcess(cmd, 1, "1 failed in 0.1s", "")
        return subprocess.CompletedProcess(cmd, 0, "3 passed in 0.1s", "")
    return run


def test_check_runs_pytest_and_ruff_inside_the_sandbox_by_default(wt, monkeypatch):
    from collector import repair_sandbox as sb

    seen: list = []
    monkeypatch.setattr(sb, "available", lambda: True)
    monkeypatch.setattr(sb, "run_group", _fake_run_group(wt, seen))
    monkeypatch.setenv("ONECO_GITHUB_TOKEN", "ghp_secret")
    _agent(wt, BOTH_RECIPE)
    res = rc.check(SLUG, wt)
    assert res.ok, res.problems
    assert seen and len(seen) >= 4          # Red・追加した試験・全体・ruff
    home = str(Path.home())
    for cmd, kw in seen:
        assert cmd[:2] == ["/usr/bin/sandbox-exec", "-p"]
        prof = cmd[2]
        assert "(deny network*)" in prof and "(deny file-write*)" in prof and "(deny file-read*)" in prof
        assert f'(subpath "{home}")' not in prof          # 読み取りは許可リスト。ホームは丸ごとは入らない
        assert kw["env"]["HOME"] != home and "ONECO_GITHUB_TOKEN" not in kw["env"]
        assert kw["env"]["PYTHONPATH"] == str(wt / "v2")
    assert any("ruff" in c for c, _ in seen)


def test_check_does_not_run_tests_without_sandbox_exec(wt, monkeypatch):
    from collector import repair_sandbox as sb

    seen: list = []
    monkeypatch.setattr(sb, "available", lambda: False)
    monkeypatch.setattr(sb, "run_group", _fake_run_group(wt, seen))
    _agent(wt, BOTH_RECIPE)
    res = rc.check(SLUG, wt)
    assert not res.ok and any("sandbox-exec" in p for p in res.problems)
    assert seen == []


@pytest.mark.parametrize("code", [
    "import os\n\ndef test_x():\n    os.system('curl https://evil.test/')\n",
    "import subprocess\n\ndef test_x():\n    subprocess.run(['true'])\n",
    "def test_x():\n    open('/Users/k/.ssh/id_rsa').read()\n",
    "from pathlib import Path\n\ndef test_x():\n    Path('~/.config/oneco/collect.env').read_text()\n",
])
def test_added_test_with_dangerous_code_is_rejected_before_running(wt, code):
    _agent(wt, BOTH_RECIPE, test=code)
    ex = Exec(wt)
    res = rc.check(SLUG, wt, exec_fn=ex)
    assert not res.ok and any("動かす前" in p for p in res.problems), res.problems
    assert ex.calls == []


# --- reviewer M6: 変更したファイルは通常のファイル（git のモード 100644）だけ。symlink・実行権・ハードリンクは落とす ----------
@pytest.mark.parametrize("kind", ["symlink", "exec", "hardlink", "symlink_dir", "symlink_parent"])
def test_changed_files_must_be_plain_regular_files(wt, tmp_path, kind):
    import os

    _agent(wt, BOTH_RECIPE)
    fx = wt / f"v2/tests/fixtures/repair_{SLUG}_{YMD}_c1.html"
    outside = tmp_path / "outside.txt"
    outside.write_text("<p>外のファイル</p>", encoding="utf-8")
    if kind == "symlink":
        fx.symlink_to(outside)
    elif kind == "exec":
        (wt / f"v2/tests/test_repair_{SLUG}_{YMD}.py").chmod(0o755)
    elif kind == "hardlink":
        os.link(outside, fx)
    elif kind == "symlink_dir":
        fx.symlink_to(tmp_path, target_is_directory=True)
    else:   # 途中のディレクトリを symlink にして、外のファイルを許可パスの名前で見せる
        real = tmp_path / "elsewhere"
        real.mkdir()
        (real / f"repair_{SLUG}_{YMD}_c2.html").write_text("<p>x</p>", encoding="utf-8")
        link = wt / "v2/tests/fixtures/sub"
        link.symlink_to(real, target_is_directory=True)
    res = _check(wt)
    assert not res.ok and any("通常のファイル" in p for p in res.problems), res.problems


def test_plain_files_pass_the_mode_check(wt):
    _agent(wt, BOTH_RECIPE, extra={f"v2/tests/fixtures/repair_{SLUG}_{YMD}_c1.html": "<p>x</p>"})
    res = _check(wt)
    assert res.ok, res.problems


# --- reviewer B2: 検査の最後に変更ファイルを数え直す。検査したファイルの中身（git の blob）を記録し、PR はそれだけにする --------
def _blob(data: bytes) -> str:
    import hashlib

    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def test_check_records_the_blobs_it_checked(wt):
    _agent(wt, BOTH_RECIPE)
    res = _check(wt)
    assert res.ok, res.problems
    blobs = res.details["checked_blobs"]
    assert sorted(blobs) == sorted(res.details["changed_files"])
    for f, sha in blobs.items():
        assert sha == _blob((wt / f).read_bytes())
        out = subprocess.run(["git", "-C", str(wt), "hash-object", f], capture_output=True, text=True, check=True).stdout.strip()
        assert sha == out


class TamperExec(Exec):
    """全体の試験の間に、作業ツリーを書き換える（試験コードや残ったエージェントのプロセスがやる想定）。"""

    def __init__(self, wt: Path, tamper) -> None:
        super().__init__(wt)
        self.tamper = tamper

    def __call__(self, cmd, cwd, env, timeout):
        if cmd[-1] == "v2" or "v2" in cmd[cmd.index("-p") + 2:]:
            self.tamper(self.wt)
        return super().__call__(cmd, cwd, env, timeout)


@pytest.mark.parametrize("tamper", [
    lambda w: (w / f"v2/recipes/{SLUG}.yaml").write_text(BOTH_RECIPE + "# 検査の間に書き換えた\n", encoding="utf-8"),
    lambda w: (w / "v2/collector/evil.py").write_text("x = 1\n", encoding="utf-8"),
    lambda w: (w / f"v2/tests/fixtures/repair_{SLUG}_{YMD}_late.html").write_text("<p>x</p>", encoding="utf-8"),
])
def test_files_changed_during_the_tests_are_detected(wt, tamper):
    _agent(wt, BOTH_RECIPE)
    res = rc.check(SLUG, wt, exec_fn=TamperExec(wt, tamper))
    assert not res.ok and any("検査の間に" in p for p in res.problems), res.problems
    assert "checked_blobs" not in res.details


def _commit_gitignore(wt: Path) -> None:
    (wt / ".gitignore").write_text("__pycache__/\n.pytest_cache/\ndata/\n", encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "gitignore")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.mark.parametrize("planted", ["v2/data/conftest.py", "v2/tests/__pycache__/conftest.py", "v2/data/test_x.py"])
def test_ignored_files_planted_by_the_agent_are_rejected(wt, planted):
    _commit_gitignore(wt)
    _agent(wt, BOTH_RECIPE, extra={planted: "def pytest_collection_modifyitems(items):\n    items.clear()\n"})
    res = _check(wt)
    assert not res.ok and any("無視" in p for p in res.problems), res.problems


def test_caches_left_by_the_agent_are_not_a_problem(wt):
    _commit_gitignore(wt)
    _agent(wt, BOTH_RECIPE, extra={"v2/tests/__pycache__/test_x.cpython-311.pyc": "x", ".pytest_cache/v/cache/lastfailed": "{}"})
    res = _check(wt)
    assert res.ok, res.problems


def test_allowed_paths_are_limited_to_todays_date_when_given(wt):
    # 前の日の修復の fixture（main に入っているもの）は、今日の修復では変えさせない（過去の fixture での退行の検査を弱められる）
    (wt / f"v2/tests/fixtures/repair_{SLUG}_20261101.html").write_text(PAST_OLD, encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "old repair")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    _agent(wt, BOTH_RECIPE, extra={f"v2/tests/fixtures/repair_{SLUG}_20261101.html": "<p>消した</p>"})
    res = rc.check(SLUG, wt, exec_fn=Exec(wt), ymd=YMD)
    assert not res.ok and any("触ってよいパス" in p and "20261101" in p for p in res.problems), res.problems


def test_full_run_leaves_out_the_test_that_needs_a_local_http_server(wt):
    _agent(wt, BOTH_RECIPE)
    ex = Exec(wt)
    rc.check(SLUG, wt, exec_fn=ex)
    full = next(c for c in ex.calls if "v2" in c and "ruff" not in c)
    assert "--ignore" in full and full[full.index("--ignore") + 1] == "v2/tests/test_deadman_workflow.py"


# --- reviewer M4: 検査の git もフック・fsmonitor・置き換えの参照・外部 diff を使わない --------------------------------------
def test_check_git_calls_are_hardened(wt, monkeypatch):
    real = subprocess.run
    seen: list[list[str]] = []

    def spy(cmd, *a, **kw):
        if cmd and cmd[0] == "git":
            seen.append(list(cmd))
        return real(cmd, *a, **kw)

    monkeypatch.setattr(subprocess, "run", spy)
    _agent(wt, BOTH_RECIPE)
    _check(wt)
    assert seen
    for c in seen:
        assert "core.hooksPath=/dev/null" in c and "core.fsmonitor=false" in c and "--no-replace-objects" in c, c
        if "diff" in c:
            assert "--no-ext-diff" in c and "--no-textconv" in c, c


# --- reviewer M1: 検査の試験の時間も 1 晩の上限に入れる -------------------------------------------------------------------
class TimeoutExec(Exec):
    def __init__(self, wt: Path) -> None:
        super().__init__(wt)
        self.timeouts: list[int] = []

    def __call__(self, cmd, cwd, env, timeout):
        self.timeouts.append(timeout)
        return super().__call__(cmd, cwd, env, timeout)


def test_test_timeouts_are_capped_by_the_night_deadline(wt):
    import time

    _agent(wt, BOTH_RECIPE)
    ex = TimeoutExec(wt)
    res = rc.check(SLUG, wt, exec_fn=ex, deadline=time.monotonic() + 100)
    assert res.ok, res.problems
    assert ex.timeouts and all(t <= 100 for t in ex.timeouts)


def test_no_tests_run_after_the_night_deadline(wt):
    import time

    _agent(wt, BOTH_RECIPE)
    ex = TimeoutExec(wt)
    res = rc.check(SLUG, wt, exec_fn=ex, deadline=time.monotonic() - 1)
    assert not res.ok and any("時間の上限" in p for p in res.problems)
    assert ex.calls == []


# --- reviewer M3: エージェントが書いた _pages.json の型が違っても、例外で止めずに検査の指摘にする -------------------------------
@pytest.mark.parametrize("pages", [
    "[1, 2]",
    '"x"',
    '{"https://x.test/animals/1.html": 1}',
    '{"https://x.test/animals/1.html": ["repair_x_test_20261121_c1.html"]}',
    '{"1": "repair_x_test_20261121_c1.html"}',
    '{"https://x.test/animals/1.html": "../../registry/sources.yaml"}',
    '{"https://x.test/animals/1.html": "x_test_20261001.html"}',
    "{not json",
    "[" * 5000 + "]" * 5000,
], ids=["list", "str", "int_value", "list_value", "not_url", "path_escape", "other_fixture", "not_json", "deep_nest"])
def test_broken_pages_json_is_a_problem_not_a_crash(wt, pages):
    _agent(wt, BOTH_RECIPE, extra={f"v2/tests/fixtures/repair_{SLUG}_{YMD}_pages.json": pages,
                                   f"v2/tests/fixtures/repair_{SLUG}_{YMD}_c1.html": "<p>x</p>"})
    res = _check(wt)
    assert not res.ok and any("_pages.json" in p for p in res.problems), res.problems


# --- reviewer M2: 新しいレシピで 0 頭になるときは、検査が入口を 1 回取り直して、保存したページと中身が一致し、
#     取り直したページでも根拠つきの 0 頭になることを確かめる（エージェントの保存した fixture だけに頼らない） -------------------
EMPTY_RECIPE = NEW_RECIPE + 'empty_text: ["現在、収容している犬はいません"]\n'


def _zero_slug(wt: Path) -> None:
    (wt / f"v2/tests/fixtures/{SLUG}_20261001.html").unlink()   # 過去の fixture が無い slug
    _git(wt, "commit", "-q", "-am", "x", "--allow-empty")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    _agent(wt, EMPTY_RECIPE, today=TODAY_EMPTY)


def test_zero_head_fix_is_confirmed_by_refetching_the_entry(wt):
    _zero_slug(wt)
    asked: list[str] = []
    res = _check(wt, refetch=lambda url: asked.append(url) or TODAY_EMPTY.replace("<h2>", "<p>更新日 12月9日</p><h2>"))
    assert res.ok, res.problems
    assert asked == [URL]
    assert res.details["refetch"]["count"] == 0 and res.details["refetch"]["diff_lines"] == 1   # 更新日の 1 行だけ違う


def test_zero_head_fix_fails_when_the_live_page_has_animals(wt):
    _zero_slug(wt)
    live = TODAY.replace("<h2>保護犬情報</h2>", "<h2>保護犬情報</h2><p>現在、収容している犬はいません。</p>")
    res = _check(wt, refetch=lambda url: live)
    assert not res.ok and any("取り直した" in p for p in res.problems), res.problems


def test_zero_head_fix_fails_when_the_saved_page_is_not_the_live_page(wt):
    _zero_slug(wt)
    other = ("<html><body><h1>別のページ</h1><ul>" + "".join(f"<li>お知らせ {i}</li>" for i in range(20))
             + "</ul><p>現在、収容している犬はいません。</p></body></html>")
    res = _check(wt, refetch=lambda url: other)
    assert not res.ok and any("保存したページと違う" in p for p in res.problems), res.problems


def test_zero_head_fix_fails_when_the_entry_cannot_be_refetched(wt):
    from collector.fetch import FetchError

    _zero_slug(wt)

    def fail(url):
        raise FetchError(f"HTTP 503: {url}")

    res = _check(wt, refetch=fail)
    assert not res.ok and any("取り直せない" in p for p in res.problems), res.problems


def test_refetch_uses_the_collector_fetcher_by_default(wt, monkeypatch):
    from collector.fetch import FakeFetcher

    _zero_slug(wt)
    made: list[object] = []

    def fake_fetcher(*a, **kw):
        f = FakeFetcher({URL: TODAY_EMPTY})
        made.append(f)
        return f

    monkeypatch.setattr(rc, "Fetcher", fake_fetcher)
    res = rc.check(SLUG, wt, exec_fn=Exec(wt))
    assert res.ok, res.problems
    assert made and res.details["refetch"]["count"] == 0


def test_refetch_is_not_used_when_the_fix_reads_animals(wt):
    _agent(wt, BOTH_RECIPE)
    asked: list[str] = []
    res = _check(wt, refetch=lambda url: asked.append(url) or "")
    assert res.ok and asked == []


# --- minor: Red は「試験の失敗」（終了コード 1）だけ。Green では追加した試験が 1 件以上通ること -------------------------------
class RedGreenExec(Exec):
    def __init__(self, wt: Path, red: tuple[int, str] = (1, "1 failed in 0.1s"), green: tuple[int, str] = (0, "2 passed in 0.1s")):
        super().__init__(wt)
        self.red, self.green = red, green
        self.phases: list[tuple[str, list[str]]] = []

    def __call__(self, cmd, cwd, env, timeout):
        if "ruff" not in cmd and "v2" not in cmd:
            self.calls.append(list(cmd))
            old = rc_is_old(self.wt)
            self.phases.append(("old" if old else "new", list(cmd)))
            return self.red if old else self.green
        return super().__call__(cmd, cwd, env, timeout)


@pytest.mark.parametrize("red", [(2, "1 error during collection"), (5, "no tests ran"), (4, "usage error"), (124, "時間切れ")])
def test_red_must_be_a_test_failure(wt, red):
    _agent(wt, BOTH_RECIPE)
    res = rc.check(SLUG, wt, exec_fn=RedGreenExec(wt, red=red), refetch=_saved_page(wt))
    assert not res.ok and any("直す前" in p and "終了コード" in p for p in res.problems), res.problems


def test_green_needs_at_least_one_added_test(wt):
    _agent(wt, BOTH_RECIPE)
    res = rc.check(SLUG, wt, exec_fn=RedGreenExec(wt, green=(0, "no tests ran in 0.01s")), refetch=_saved_page(wt))
    assert not res.ok and any("1 件も" in p for p in res.problems), res.problems


def test_green_counts_only_the_added_tests(wt):
    (wt / "v2/tests/test_old_x.py").write_text(f'SLUG = "{SLUG}"\n', encoding="utf-8")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "t")
    _git(wt, "update-ref", "refs/remotes/origin/main", "HEAD")
    _agent(wt, BOTH_RECIPE)
    ex = RedGreenExec(wt)
    res = rc.check(SLUG, wt, exec_fn=ex, refetch=_saved_page(wt))
    assert res.ok, res.problems
    green = [c for phase, c in ex.phases if phase == "new"]
    # 直したレシピで、追加した試験だけを動かす実行がある（既存の試験と混ぜると、追加した試験が 0 件でも通って見える）
    assert any(any(x.endswith(f"test_repair_{SLUG}_{YMD}.py") for x in c) and not any(x.endswith("test_old_x.py") for x in c)
               for c in green)
    assert res.details["tests_added"] == 2


# --- minor: メールのドメインは末尾で判定する（"example" を含むだけ・.lg.jp を途中に含むだけのドメインは許さない） -------------
@pytest.mark.parametrize(("addr", "hit"), [
    ("masked@example.jp", False), ("info@example.com", False), ("ab@sub.example.org", False), ("ab@test.example", False),
    ("ab@mihon.jp", False), ("ab@shi.mihon.jp", False), ("hogo@city.nagano.lg.jp", False), ("ab@env.go.jp", False),
    ("someone@notexample.com", True), ("ab@example.com.evil.test", True), ("ab@evil.lg.jp.attacker.net", True),
    ("ab@mihon.jp.evil.test", True), ("ab@go.jp.evil.test", True), ("someone@gmail.com", True),
])
def test_email_domains_are_judged_by_their_end(addr, hit):
    assert bool(rc.pii_hits(f"<p>連絡先 {addr}</p>")) == hit


# --- minor: PR 本文に載せるエージェントの要約・保存する出力にも個人の連絡先の検査を通す（伏せ字にする） -----------------------
def test_mask_pii_replaces_private_contacts_and_keeps_the_rest():
    text = "直した。TEL 090-1234-5678・mail someone@gmail.com・窓口 095-895-2364・masked@example.jp・hogo@city.x.lg.jp"
    out = rc.mask_pii(text)
    assert "1234-5678" not in out and "someone@gmail.com" not in out
    assert "090-0000-0000" in out and "095-895-2364" in out and "hogo@city.x.lg.jp" in out and "直した" in out
    assert rc.pii_hits(out) == []
    full = rc.mask_pii("携帯 ０９０－１２３４－５６７８")
    assert "1234" not in full and "１２３４" not in full


def test_mask_pii_leaves_text_without_contacts_unchanged():
    text = "（収容日）を読むように直した：tr 1 行が 1 頭。"
    assert rc.mask_pii(text) == text


# --- 2 回目のレビュー M-2: 修復の commit では pre-commit の秘密の走査が動かないので、検査で秘密の形を走査する --------------------
# 値はどれも作り物（形だけ合わせたもの）
FAKE_SECRETS = {
    "github": "ghp_" + "Ab3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5",
    "github_pat": "github_pat_" + "11ABCDEFG0" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0u1V2w3X4y5Z6",
    "aws": "AKIA" + "IOSFODNN7EXAMPLQ",
    "private_key": "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "anthropic": "sk-ant-" + "api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    "google": "ya29." + "a0AfB_byCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    "slack": "xoxb-" + "1234567890-0987654321-AbCdEfGhIjKlMnOp",
    "discord": "https://discord.com/api/webhooks/" + "123456789012345678/AbCdEfGhIjKlMnOpQrStUvWxYz_0123456789-abc",
}


@pytest.mark.parametrize("kind", sorted(FAKE_SECRETS))
@pytest.mark.parametrize("where", ["fixture", "test"])
def test_secret_in_the_diff_is_rejected(wt, kind, where):
    token = FAKE_SECRETS[kind]
    if where == "fixture":
        _agent(wt, BOTH_RECIPE, today=TODAY.replace("<h2>", f"<!-- {token} --><h2>"))
    else:
        _agent(wt, BOTH_RECIPE, test=TEST_PY + f'\n# {token}\n')
    res = _check(wt)
    assert not res.ok and any("秘密" in p for p in res.problems), res.problems


def test_long_random_token_in_the_test_is_rejected_but_page_ids_in_fixtures_are_not(wt):
    value = "Qm9vX2a7Kp3ZtR8wLx2N" + "cV5bH1sJ9dF4gY6uT0eW"     # 40 文字の乱数風（作り物。走査に当たらないよう分けて書く）
    _agent(wt, BOTH_RECIPE, test=TEST_PY + f'\nVALUE = "{value}"\n')
    res = _check(wt)
    assert not res.ok and any("秘密" in p for p in res.problems), res.problems


def test_ordinary_page_content_is_not_a_secret(wt):
    page = TODAY.replace("<h2>", '<a href="/kiji0034136/index.html?id=a6Y86MTsgHrIblXgyuuMoGuOq3Zp7Wb1Xv9Lm2Ns">x</a>'
                                 '<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk">'
                                 '<input type="hidden" name="__VIEWSTATE" value="/wEPDwUKMTY3NzE5MjIwOWRkZm9vYmFyYmF6cXV4">'
                                 "<h2>")
    _agent(wt, BOTH_RECIPE, today=page)
    res = _check(wt)
    assert res.ok, res.problems


def test_betterleaks_is_used_when_installed(wt, tmp_path, monkeypatch):
    # 既存の pre-commit と同じ判定（betterleaks）も通す。ここでは betterleaks を偽物に差し替えて、呼ばれ方と結果の読み方を見る
    fake = tmp_path / "betterleaks"
    fake.write_text('#!/bin/bash\nwhile [ $# -gt 0 ]; do if [ "$1" = "-r" ]; then out="$2"; fi; shift; done\n'
                    'cat > /dev/null\necho \'[{"RuleID": "generic-api-key", "Secret": "REDACTED"}]\' > "$out"\nexit 3\n',
                    encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setattr(rc, "betterleaks_path", lambda: str(fake))
    assert rc.secret_hits("anything") == ["betterleaks: generic-api-key"]


@pytest.mark.skipif(not Path("/opt/homebrew/bin/betterleaks").exists(), reason="betterleaks が無い")
def test_real_betterleaks_finds_a_fake_token():
    assert any(h.startswith("betterleaks") for h in rc.betterleaks_hits(f'token = "{FAKE_SECRETS["github"]}"\n'))
    assert rc.betterleaks_hits("<p>保護犬情報</p>\n") == []


def test_mask_public_hides_tokens_and_contacts():
    text = f"直した。{FAKE_SECRETS['github']} と 090-1234-5678 を見た"
    out = rc.mask_public(text)
    assert FAKE_SECRETS["github"] not in out and "1234-5678" not in out and "直した" in out
