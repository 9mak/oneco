"""W006 T645: 修復の 1 晩の流れ（選別 → エージェント → 検査 → PR → AI レビュー → 通知）。
本物の agy・claude・git・gh・Discord は呼ばない（すべて差し替え）。"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from collector import repair_agent as ra
from collector import repair_check as rcheck
from collector import repair_flow as flow
from collector.registry import Source

DATE = "2026-11-21"


def _src(slug: str) -> Source:
    return Source(slug=slug, name=f"{slug}市", municipality="A市", prefecture="P県", url=f"https://{slug}.example/", kind="adoption")


def _sel(slug: str) -> dict:
    return {"slug": slug, "name": f"{slug}市", "url": f"https://{slug}.example/", "kind": "adoption", "species": "dog",
            "error": "0 頭で empty_text も無い", "error_kind": "parser", "http_status": None}


class Env:
    """flow が呼ぶ外部を全部差し替える。"""

    def __init__(self, monkeypatch, tmp_path: Path, agent_ok: dict[str, bool] | None = None, key: str | None = "sk-key") -> None:
        self.tmp = tmp_path
        self.calls: list[tuple] = []
        self.agent_ok = agent_ok or {}
        self.published: list[dict] = []
        self.reviews: list[tuple[str, str]] = []
        self.sent: list[str] = []
        clone = tmp_path / "clone"
        monkeypatch.setenv("ONECO_REPAIR_CLONE", str(clone))
        monkeypatch.delenv("ONECO_REPAIR_CLAUDE", raising=False)
        monkeypatch.setattr(flow, "load_sources", lambda *a, **k: [_src(s) for s in ("a", "b", "c")])
        monkeypatch.setattr(ra, "prepare_worktree", lambda slug, clone: self._wt(slug))
        monkeypatch.setattr(ra, "remove_worktree", lambda slug, clone: self.calls.append(("remove", slug)))
        monkeypatch.setattr(ra, "reset_clone_git", lambda clone, origin_url=None: self.calls.append(("reset",)))
        monkeypatch.setattr(ra, "base_commit", lambda clone: self.calls.append(("base",)) or "base123")
        monkeypatch.setattr(ra, "verify_worktree_link", lambda clone, wt: self.calls.append(("verify",)))
        monkeypatch.setattr(ra, "pin_origin_main", lambda clone, sha: self.calls.append(("pin", sha)))
        monkeypatch.setattr(ra, "read_api_key", lambda *a, **k: key)
        monkeypatch.setattr(ra, "run_agent", self._agent)
        monkeypatch.setattr(rcheck, "check", self._check)
        monkeypatch.setattr(flow, "publish_pr", self._publish)
        monkeypatch.setattr(flow, "ai_review", lambda url, wt, writer: self.reviews.append((url, writer)) or f"reviewed by other than {writer}")
        monkeypatch.setattr(flow, "_notify", lambda msg: self.sent.append(msg))
        monkeypatch.setattr(flow, "manual_text", lambda: "MANUAL")

    def _wt(self, slug: str) -> Path:
        p = self.tmp / "wt" / slug
        p.mkdir(parents=True, exist_ok=True)
        self.calls.append(("prepare", slug))
        return p

    def _agent(self, runner, prompt, wt, env, remaining_s, run=None, **kw):
        self.agent_kw = kw
        self.calls.append(("agent", runner, wt.name, remaining_s, dict(env)))
        return {"runner": runner, "cmd": [runner], "env_keys": sorted(env), "returncode": 0, "timed_out": False,
                "stdout": "{}", "stderr": "", "error": None, "seconds": 100.0, "summary": f"{runner} が直した"}

    def _check(self, slug, wt, **kw):
        self.check_kw = kw
        runner = next(c[1] for c in reversed(self.calls) if c[0] == "agent")
        ok = self.agent_ok.get(f"{slug}:{runner}", self.agent_ok.get(slug, True))
        self.calls.append(("check", slug, runner))
        details = {"before_count": 0, "after_count": 3, "tests_added": 4, "tests_total": 4052, "regression_compared": 1,
                   "changed_files": ["v2/recipes/x.yaml"]}
        return rcheck.CheckResult(ok, [] if ok else ["退行: 過去の fixture で頭数 2→0"], details)

    def _publish(self, **kw):
        self.published.append(kw)
        return f"https://github.test/pr/{kw['slug']}"

    def process(self, slug="a", **kw):
        return flow.process_slug(_sel(slug), DATE, self.tmp / "data", flow.Budget(3600), **kw)


@pytest.fixture
def env(monkeypatch, tmp_path):
    return Env(monkeypatch, tmp_path)


def _record(env: Env, slug: str = "a", name: str | None = None) -> dict:
    return json.loads((env.tmp / "data" / "repair-attempts" / DATE / f"{name or slug}.json").read_text(encoding="utf-8"))


def test_agy_success_creates_pr_reviews_with_other_runner_and_records(env):
    r = env.process("a")
    assert r["outcome"] == "pr_created" and r["pr_url"] == "https://github.test/pr/a" and r["runner"] == "agy"
    assert [c[1] for c in env.calls if c[0] == "agent"] == ["agy"]
    assert env.reviews == [("https://github.test/pr/a", "agy")]
    pub = env.published[0]
    assert pub["runner"] == "agy" and pub["details"]["after_count"] == 3 and pub["fallback_from"] is None
    rec = _record(env)
    assert rec["outcome"] == "pr_created" and rec["pr_url"] and rec["attempts"][0]["runner"] == "agy"
    assert ("remove", "a") in env.calls


def test_clone_git_is_reset_and_origin_main_pinned_around_the_agent(env):
    # reviewer M4: エージェントは共有の .git を書き換えうる。前後で設定を既定に戻し、worktree のつながりを確かめ、
    # origin/main をエージェントの前の位置に戻してから検査・push する
    env.process("a")
    seq = [c[0] for c in env.calls if c[0] in ("reset", "prepare", "base", "agent", "verify", "pin", "check", "remove")]
    assert seq == ["reset", "prepare", "base", "agent", "reset", "verify", "pin", "check", "reset", "remove"]
    assert ("pin", "base123") in env.calls


def test_worktree_is_removed_even_if_the_last_reset_fails(env, monkeypatch):
    n = {"resets": 0}

    def flaky(clone, origin_url=None):
        n["resets"] += 1
        if n["resets"] >= 3:          # 片付けの前の 3 回目だけ、思わぬ例外
            raise ValueError("config の文字が読めない")

    monkeypatch.setattr(ra, "reset_clone_git", flaky)
    r = env.process("a")
    assert ("remove", "a") in env.calls and r["outcome"] == "pr_created"


def test_night_resets_the_clone_before_reading_its_branches(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, ["a"])
    monkeypatch.setattr(flow, "unmerged_repair_branches", lambda: env.calls.append(("unmerged",)) or (set(), None))
    flow.night(DATE, data_dir=data)
    names = [c[0] for c in env.calls]
    assert names.index("reset") < names.index("unmerged")


def test_publish_and_review_git_calls_are_hardened(repo, monkeypatch):
    _, wt = repo
    _agent_work(wt)
    details = {"ymd": "20261121", "checked_blobs": rcheck.blob_ids(wt, rcheck.changed_files(wt))}
    calls = _gh(monkeypatch)
    _publish(wt, details)
    gits = [c for c in calls if c[0] == "git"]
    assert gits and all("core.hooksPath=/dev/null" in c and "core.fsmonitor=false" in c for c in gits), gits


# --- reviewer M1: 1 晩の全体に壁時計の上限（既定 90 分・ONECO_REPAIR_WALL_MIN）。検査の時間も入る。上限に来たら残りは skipped ----
class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_night_wall_clock_limit_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("ONECO_REPAIR_WALL_MIN", raising=False)
    assert flow.night_wall_s() == 90 * 60
    monkeypatch.setenv("ONECO_REPAIR_WALL_MIN", "30")
    assert flow.night_wall_s() == 30 * 60
    monkeypatch.setenv("ONECO_REPAIR_WALL_MIN", "x")
    assert flow.night_wall_s() == 90 * 60


def test_budget_counts_wall_clock_time():
    clock = Clock()
    b = flow.Budget(3600, wall_s=5400, clock=clock)
    clock.t += 1200          # エージェント以外（検査・PR 作成）に使った時間も減る
    b.spend(100)
    assert b.remaining() == 3500 and b.wall_remaining() == 4200 and b.deadline == 1000.0 + 5400


def test_slugs_after_the_wall_clock_limit_are_skipped(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, ["a", "b", "c"])
    clock = Clock()
    orig_agent, orig_check = env._agent, env._check

    def slow_agent(runner, prompt, wt, e, remaining_s, run=None, **kw):
        clock.t += 25 * 60
        return orig_agent(runner, prompt, wt, e, remaining_s)

    def slow_check(slug, wt, **kw):
        clock.t += 15 * 60       # 検査（全体の pytest）の時間も上限に入る
        return orig_check(slug, wt, **kw)

    monkeypatch.setattr(ra, "run_agent", slow_agent)
    monkeypatch.setattr(rcheck, "check", slow_check)
    flow.night(DATE, data_dir=data, clock=clock)
    agents = [c for c in env.calls if c[0] == "agent"]
    assert [c[2] for c in agents] == ["a", "b"]           # 80 分使ったところで、c は始めない（残り 10 分）
    assert len(env.sent) == 1 and "c（" in env.sent[0] and "90 分" in env.sent[0]
    assert not (data / "repair-attempts" / DATE / "c.json").exists()
    # 2 件目のエージェントの時間は、上限の残りから検査の分を引いた範囲に収める
    assert agents[1][3] <= (90 - 40) * 60 - flow.CHECK_RESERVE_S


def test_check_is_given_the_night_deadline(env):
    clock = Clock()
    flow.process_slug(_sel("a"), DATE, env.tmp / "data", flow.Budget(3600, wall_s=5400, clock=clock))
    assert env.check_kw.get("deadline") == 1000.0 + 5400


# --- reviewer M3: 1 件の思わぬ例外で 1 晩を止めない。slug ごとに failed にして、通知は必ず送る ------------------------------
def test_unexpected_exception_in_a_slug_is_recorded_as_failed(env, monkeypatch):
    def boom(slug, wt, **kw):
        raise TypeError("expected str, got list")

    monkeypatch.setattr(rcheck, "check", boom)
    r = env.process("a")
    assert r["outcome"] == "failed" and "TypeError" in r["reason"]
    assert _record(env)["outcome"] == "failed"
    assert ("remove", "a") in env.calls


def test_night_sends_the_message_even_when_a_slug_crashes(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, ["a", "b", "c"])
    orig = flow.process_slug

    def crash_on_b(sel, *a, **kw):
        if sel["slug"] == "b":
            raise KeyError("pr_url")
        return orig(sel, *a, **kw)

    monkeypatch.setattr(flow, "process_slug", crash_on_b)
    assert flow.night(DATE, data_dir=data) == 0
    assert [p["slug"] for p in env.published] == ["a", "c"]
    assert len(env.sent) == 1 and "直した PR 2 件" in env.sent[0] and "b（KeyError" in env.sent[0]


def test_check_is_limited_to_todays_files(env):
    env.process("a")
    assert env.check_kw.get("ymd") == "20261121"     # 前の日の修復の fixture は変えさせない（B2）


def test_agent_runs_with_a_dedicated_home_that_is_removed_afterwards(env, monkeypatch):
    # 2 回目のレビュー B-1: agy は実の HOME でなく、slug ごとの一時ディレクトリの中の専用 HOME で動かす（使い終わったら消す）
    monkeypatch.setenv("HOME", "/Users/realhome")
    env.process("a")
    agent = next(c for c in env.calls if c[0] == "agent")
    home = agent[4]["HOME"]
    assert home != "/Users/realhome" and Path(home).name == "agyhome"
    # 外側の sandbox は、専用 HOME と作業用クローンの .git（読むだけ）を許す
    assert env.agent_kw["home"] == Path(home) and env.agent_kw["git_dir"] == env.tmp / "clone" / ".git"
    assert not Path(home).exists()


def test_agent_env_given_to_agent_has_no_secret(env, monkeypatch):
    monkeypatch.setenv("ONECO_GITHUB_TOKEN", "ghp_secret")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.invalid/h")
    env.process("a")
    given = next(c[4] for c in env.calls if c[0] == "agent")
    assert "ONECO_GITHUB_TOKEN" not in given and "DISCORD_WEBHOOK_URL" not in given


def test_agy_fails_check_and_claude_is_not_used_without_opt_in(env):
    env.agent_ok = {"a": False}
    r = env.process("a")
    assert r["outcome"] == "failed" and "退行" in r["reason"]
    assert [c[1] for c in env.calls if c[0] == "agent"] == ["agy"]
    assert env.published == []


def test_claude_fallback_is_off_even_with_the_opt_in(env, monkeypatch):
    # reviewer M5: claude -p の予備は、検査（B1）と同じ読み取りと通信の制限を掛けられるまで使わない。ONECO_REPAIR_CLAUDE=1 でも無視する
    monkeypatch.setenv("ONECO_REPAIR_CLAUDE", "1")
    asked: list[int] = []
    monkeypatch.setattr(ra, "read_api_key", lambda *a, **k: asked.append(1) or "sk-key")
    env.agent_ok = {"a:agy": False, "a:claude": True}
    r = env.process("a")
    assert r["outcome"] == "failed" and r.get("runner") is None
    assert [c[1] for c in env.calls if c[0] == "agent"] == ["agy"]
    assert env.published == [] and asked == []          # Keychain の API キーも読まない
    assert all("ANTHROPIC_API_KEY" not in c[4] for c in env.calls if c[0] == "agent")


def test_claude_not_used_without_keychain_key(monkeypatch, tmp_path):
    e = Env(monkeypatch, tmp_path, key=None)
    monkeypatch.setenv("ONECO_REPAIR_CLAUDE", "1")
    e.agent_ok = {"a": False}
    r = e.process("a")
    assert r["outcome"] == "failed" and [c[1] for c in e.calls if c[0] == "agent"] == ["agy"]


def test_claude_runner_is_refused(env):
    r = env.process("a", runners=["claude"])
    assert r["outcome"] == "failed" and "claude" in r["reason"] and "止めている" in r["reason"]
    assert not any(c[0] == "agent" for c in env.calls)


def test_runner_option_runs_only_that_runner(env):
    env.process("a", runners=["agy"])
    assert [c[1] for c in env.calls if c[0] == "agent"] == ["agy"]


def test_repair_agent_command_refuses_the_claude_runner(monkeypatch, capsys):
    from collector import __main__ as cli

    called: list[int] = []
    monkeypatch.setattr(flow, "process_slug", lambda *a, **k: called.append(1) or {})
    assert cli.main(["repair-agent", "a", "--runner", "claude", "--dry-run"]) == 2
    assert called == [] and "claude" in capsys.readouterr().out


def test_dry_run_does_not_publish_and_writes_separate_record(env):
    r = env.process("a", dry_run=True)
    assert r["outcome"] == "dry_run_ok" and env.published == [] and env.reviews == []
    assert _record(env, name="a.dry-run")["outcome"] == "dry_run_ok"
    assert not (env.tmp / "data" / "repair-attempts" / DATE / "a.json").exists()   # 今夜の本番の試行を止めない


def test_budget_exhausted_skips_agent_without_record(env):
    b = flow.Budget(3600)
    b.spent = 3600 - 60
    r = flow.process_slug(_sel("a"), DATE, env.tmp / "data", b)
    assert r["outcome"] == "skipped" and "予算" in r["reason"] and not any(c[0] == "agent" for c in env.calls)
    assert not (env.tmp / "data" / "repair-attempts" / DATE / "a.json").exists()


def test_budget_is_spent_by_agent_seconds(env):
    b = flow.Budget(3600)
    flow.process_slug(_sel("a"), DATE, env.tmp / "data", b)
    assert b.spent == 100.0 and b.remaining() == 3500


def test_process_survives_unexpected_error(env, monkeypatch):
    def boom(slug, clone):
        raise flow.StepError("git が失敗")

    monkeypatch.setattr(ra, "prepare_worktree", boom)
    r = env.process("a")
    assert r["outcome"] == "failed" and "git が失敗" in r["reason"]


def test_agent_crash_or_timeout_is_named_in_the_reason(env, monkeypatch):
    env.agent_ok = {"a": False}
    orig = env._agent

    def crashed(runner, prompt, wt, e, remaining_s, run=None, **kw):
        return {**orig(runner, prompt, wt, e, remaining_s), "returncode": 1, "summary": "authentication failed or timed out"}

    monkeypatch.setattr(ra, "run_agent", crashed)
    r = env.process("a")
    assert r["outcome"] == "failed" and "異常終了（exit 1）" in r["reason"] and "authentication failed" in r["reason"]


def test_agent_summary_in_the_pr_body_cannot_mention_or_link():
    # 2 回目のレビュー minor: 要約はコードブロックに入れる（@メンションもリンクも効かない）。中の ``` で抜け出せない長さの囲いにする
    summary = "直した。@9mak さん見て https://evil.test/x と [x](https://evil.test)\n```\n抜け出し ```` も"
    body = flow.pr_body(_sel("a"), "agy", 1, {}, "m", summary, None)
    block = body.split("エージェントの要約:", 1)[1].strip()
    fence = block.splitlines()[0].removesuffix("text")
    assert set(fence) == {"`"} and len(fence) >= 5
    assert block.splitlines()[-1] == fence
    assert "@9mak" in block and "https://evil.test/x" in block
    assert "@9mak" not in body.split("エージェントの要約:", 1)[0]


def test_manual_given_to_the_agent_leaves_out_the_human_section():
    # 2 回目のレビュー M-3: 閉じ込めの確認の手順（人向け）は手順書の最後に書くが、エージェントへの指示には入れない
    full = flow.MANUAL.read_text(encoding="utf-8")
    assert flow.HUMAN_ONLY_MARK in full and "repair-probe" in full
    text = flow.manual_text()
    assert flow.HUMAN_ONLY_MARK not in text and "repair-probe" not in text and "触ってよいパス" in text


def test_pr_body_has_numbers_runner_and_manual_version():
    body = flow.pr_body(_sel("a"), "agy", 321.4, {"before_count": 0, "after_count": 3, "tests_added": 4, "tests_total": 4052,
                                                    "regression_compared": 2}, "abcd1234", "agy の要約", None)
    for s in ("slug: a", "A市" if False else "a市", "0 頭で empty_text も無い", "直す前 0 頭", "直した後 3 頭", "4 本", "4052 本",
              "agy", "321", "abcd1234", "agy の要約", "draft", "merge"):
        assert s in body
    fb = flow.pr_body(_sel("a"), "claude", 10, {}, "abcd1234", "x", "退行: 過去の fixture で頭数 2→0")
    assert "agy では通らず" in fb and "claude で通った" in fb and "退行" in fb


# reviewer M2: 前回 1 頭以上だった slug を 0 頭にする修復案は、PR のタイトルと本文に目立つ警告を出す
def test_pr_title_and_body_warn_when_a_source_with_animals_goes_to_zero():
    sel = {**_sel("a"), "last_ok_count": 3}
    details = {"before_count": 0, "after_count": 0, "refetch": {"similarity": 0.97, "count": 0, "empty_evidence": "empty_text"}}
    title = flow.pr_title(sel, "agy", details)
    assert title.startswith("v2 repair: [要確認: 前回 3 頭 → 0 頭]") and "a市" in title
    body = flow.pr_body(sel, "agy", 10, details, "m", "s", None)
    first = body.splitlines()[0]
    assert "警告" in first and "3 頭" in first and "0 頭" in first
    assert "97%" in body       # 入口を取り直して確かめた一致の度合い


def test_pr_title_has_no_warning_otherwise():
    assert "要確認" not in flow.pr_title({**_sel("a"), "last_ok_count": 3}, "agy", {"after_count": 2})
    assert "要確認" not in flow.pr_title({**_sel("a"), "last_ok_count": 0}, "agy", {"after_count": 0})
    assert "要確認" not in flow.pr_title(_sel("a"), "agy", {"after_count": 0})
    assert "警告" not in flow.pr_body({**_sel("a"), "last_ok_count": 3}, "agy", 1, {"after_count": 2}, "m", "s", None)


def test_night_message_flags_a_pr_that_goes_to_zero():
    msg = flow.night_message(DATE, [{"slug": "a", "outcome": "pr_created", "pr_url": "https://github.test/pr/a",
                                     "warning": "前回 3 頭 → 0 頭"}])
    assert "要確認" in msg and "前回 3 頭 → 0 頭" in msg


def test_review_runner_is_the_other_one(monkeypatch):
    monkeypatch.setattr(ra, "read_api_key", lambda *a, **k: "k")
    monkeypatch.delenv("ONECO_REPAIR_CLAUDE", raising=False)
    assert flow.review_runner("agy") is None and flow.review_runner("claude") == "agy"
    # reviewer M5: claude -p は止めているので、ONECO_REPAIR_CLAUDE=1 でも claude にレビューさせない
    monkeypatch.setenv("ONECO_REPAIR_CLAUDE", "1")
    assert flow.review_runner("agy") is None and flow.review_runner("claude") == "agy"


class _P:
    def __init__(self, out="", code=0, err=""):
        self.stdout, self.returncode, self.stderr = out, code, err


# reviewer B2: 検査したファイルだけを git add -- で足し、origin/main の上の 1 commit にして、push の前にもう一度検査する。
# git は本物（手元の bare リポジトリへ push する）。gh だけ差し替える
def _g(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@t.invalid")
    monkeypatch.delenv("ONECO_GITHUB_TOKEN", raising=False)
    seed, origin, wt = tmp_path / "seed", tmp_path / "origin.git", tmp_path / "wt"
    for rel, text in {"v2/recipes/a.yaml": "rows: li\n", "v2/collector/x.py": "x = 1\n", ".gitignore": "__pycache__/\n"}.items():
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / rel).write_text(text, encoding="utf-8")
    _g("init", "-q", "-b", "main", str(seed))
    _g("-C", str(seed), "add", "-A")
    _g("-C", str(seed), "commit", "-q", "-m", "base")
    _g("clone", "-q", "--bare", str(seed), str(origin))
    _g("clone", "-q", str(origin), str(wt))
    _g("-C", str(wt), "checkout", "-q", "-b", "repair/a")
    return origin, wt


ALLOWED = ["v2/recipes/a.yaml", "v2/tests/fixtures/repair_a_20261121.html", "v2/tests/test_repair_a_20261121.py"]


def _agent_work(wt: Path) -> None:
    for rel, text in zip(ALLOWED, ("rows: table tr\n", "<p>今日</p>", "def test_a():\n    assert True\n")):
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(text, encoding="utf-8")
    (wt / "v2/tests/__pycache__").mkdir(parents=True, exist_ok=True)
    (wt / "v2/tests/__pycache__/t.cpython-311.pyc").write_bytes(b"cache")


def _gh(monkeypatch) -> list[list[str]]:
    real = flow._run
    calls: list[list[str]] = []

    def fake(cmd, cwd=None):
        calls.append(list(cmd))
        if cmd[0] == "gh":
            return "https://github.test/pull/9\n" if cmd[:3] == ["gh", "pr", "create"] else ""
        return real(cmd, cwd=cwd)

    monkeypatch.setattr(flow, "_run", fake)
    return calls


def _publish(wt: Path, details: dict) -> str:
    return flow.publish_pr(slug="a", name="a市", wt=wt, sel=_sel("a"), runner="agy", seconds=5, details=details, manual_ver="m",
                           summary="s", fallback_from=None)


def test_publish_pr_commits_only_the_checked_files_on_top_of_main(repo, monkeypatch):
    origin, wt = repo
    _agent_work(wt)
    # エージェントが勝手に commit した外のファイル（作業ツリーからは消してある）は、push する履歴に入れない
    (wt / "v2/collector/evil.py").write_text("evil\n", encoding="utf-8")
    _g("-C", str(wt), "add", "v2/collector/evil.py")
    _g("-C", str(wt), "commit", "-q", "-m", "agent")
    (wt / "v2/collector/evil.py").unlink()
    details = {"ymd": "20261121", "checked_blobs": rcheck.blob_ids(wt, rcheck.changed_files(wt))}
    assert sorted(details["checked_blobs"]) == ALLOWED
    calls = _gh(monkeypatch)
    assert _publish(wt, details) == "https://github.test/pull/9"
    o = str(origin)
    assert _g("-C", o, "rev-list", "--count", "main..repair/a").strip() == "1"
    assert _g("-C", o, "rev-parse", "repair/a^").strip() == _g("-C", o, "rev-parse", "main").strip()
    assert sorted(_g("-C", o, "diff", "--name-only", "main", "repair/a").split()) == ALLOWED
    evil = subprocess.run(["git", "-C", o, "cat-file", "-e", rcheck.blob_id(b"evil\n")], capture_output=True, check=False)
    assert evil.returncode != 0
    flat = [" ".join(c) for c in calls]
    assert not any(" add -A" in c for c in flat)
    add = next(c for c in calls if "add" in c and c[0] == "git")
    assert add[add.index("add") + 1] == "--" and sorted(add[add.index("add") + 2:]) == ALLOWED
    push = next(c for c in flat if " push " in c)
    assert "--force-with-lease" in push and push.endswith("origin repair/a")
    create = next(c for c in calls if c[:3] == ["gh", "pr", "create"])
    assert "--draft" in create and create[create.index("--head") + 1] == "repair/a"


@pytest.mark.parametrize("after_check", [
    lambda wt: (wt / "v2/recipes/a.yaml").write_text("rows: div\n", encoding="utf-8"),
    lambda wt: (wt / "v2/collector/new.py").write_text("x = 2\n", encoding="utf-8"),
    lambda wt: (wt / "v2/tests/fixtures/repair_a_20261121_late.html").write_text("<p>x</p>", encoding="utf-8"),
])
def test_publish_pr_refuses_when_files_changed_after_the_check(repo, monkeypatch, after_check):
    origin, wt = repo
    _agent_work(wt)
    details = {"ymd": "20261121", "checked_blobs": rcheck.blob_ids(wt, rcheck.changed_files(wt))}
    after_check(wt)
    calls = _gh(monkeypatch)
    with pytest.raises(flow.StepError, match="検査のあと"):
        _publish(wt, details)
    assert not any(" push " in " ".join(c) for c in calls)
    assert subprocess.run(["git", "-C", str(origin), "rev-parse", "--verify", "-q", "repair/a"], capture_output=True,
                          check=False).returncode != 0


def test_publish_pr_refuses_without_a_check_record(repo, monkeypatch):
    _, wt = repo
    _agent_work(wt)
    _gh(monkeypatch)
    with pytest.raises(flow.StepError, match="検査の記録"):
        _publish(wt, {"ymd": "20261121"})


def test_publish_pr_skips_when_open_pr_exists(monkeypatch, tmp_path):
    def fake(cmd, **kw):
        if cmd[:3] == ["gh", "pr", "list"]:
            return _P("https://github.test/pull/3\n")
        return _P()

    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(flow.StepError, match="open な PR"):
        flow.publish_pr(slug="a", name="a市", wt=tmp_path, sel=_sel("a"), runner="agy", seconds=5, details={}, manual_ver="m",
                        summary="s", fallback_from=None)


def test_ai_review_runs_in_its_own_process_group(monkeypatch, tmp_path):
    from collector import repair_sandbox as sb

    seen: list = []

    def fake_group(cmd, **kw):
        seen.append((list(cmd), kw))
        return subprocess.CompletedProcess(cmd, 0, '{"result": "問題なし"}', "")

    monkeypatch.setattr(sb, "run_group", fake_group)
    monkeypatch.setattr(flow, "_run", lambda cmd, cwd=None: "diff --git a/x b/x\n")
    assert flow.ai_review("https://github.test/pull/9", tmp_path, "claude") == "問題なし"
    cmd, kw = seen[0]
    assert cmd[0] == "agy" and "--sandbox" in cmd and kw["timeout"] == flow.REVIEW_TIMEOUT_S


def test_agent_summary_and_output_are_masked_before_the_pr_and_the_record(env, monkeypatch):
    orig = env._agent

    def chatty(runner, prompt, wt, e, remaining_s, run=None, **kw):
        return {**orig(runner, prompt, wt, e, remaining_s), "summary": "直した。連絡先 090-1234-5678・someone@gmail.com",
                "stdout": '{"result": "保護主 080-1111-2222"}', "stderr": "contact other@yahoo.co.jp"}

    monkeypatch.setattr(ra, "run_agent", chatty)
    env.process("a")
    summary = env.published[0]["summary"]
    assert "直した" in summary and "1234-5678" not in summary and "someone@gmail.com" not in summary
    saved = (env.tmp / "data" / "repair-attempts" / DATE / "a.json").read_text(encoding="utf-8")
    for leak in ("1234-5678", "someone@gmail.com", "1111-2222", "other@yahoo.co.jp"):
        assert leak not in saved, leak


def test_tokens_in_the_agent_summary_do_not_reach_the_pr_or_the_record(env, monkeypatch):
    # 2 回目のレビュー M-2: 秘密の形も伏せる（値は作り物。走査に当たらないよう分けて書く）
    token = "ghp_" + "Ab3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"
    orig = env._agent

    def leaky(runner, prompt, wt, e, remaining_s, run=None, **kw):
        return {**orig(runner, prompt, wt, e, remaining_s), "summary": f"直した。{token}", "stdout": token}

    monkeypatch.setattr(ra, "run_agent", leaky)
    env.process("a")
    assert token not in env.published[0]["summary"]
    assert token not in (env.tmp / "data" / "repair-attempts" / DATE / "a.json").read_text(encoding="utf-8")


def test_ai_review_comment_is_masked(monkeypatch, tmp_path):
    from collector import repair_sandbox as sb

    monkeypatch.setattr(sb, "run_group", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, '{"result": "fixture に 090-1234-5678 が残っている"}', ""))
    posted: list[str] = []

    def fake_run(cmd, cwd=None):
        if cmd[:3] == ["gh", "pr", "comment"]:
            posted.append(Path(cmd[cmd.index("--body-file") + 1]).read_text(encoding="utf-8"))
        return "diff --git a/x b/x\n"

    monkeypatch.setattr(flow, "_run", fake_run)
    text = flow.ai_review("https://github.test/pull/9", tmp_path, "claude")
    assert posted and "1234-5678" not in posted[0] and "1234-5678" not in (text or "")


def test_review_commands_are_read_only():
    a = ra.review_command("agy", "P")
    assert a[a.index("--mode") + 1] == "plan" and "auto" not in a
    c = ra.review_command("claude", "P")
    assert c[c.index("--permission-mode") + 1] == "plan" and "Edit" not in c[c.index("--allowedTools") + 1]


def test_night_message_counts_and_reasons():
    msg = flow.night_message(DATE, [
        {"slug": "a", "outcome": "pr_created", "pr_url": "https://github.test/pr/a"},
        {"slug": "b", "outcome": "failed", "reason": "退行: 過去の fixture で頭数 2→0"},
        {"slug": "c", "outcome": "skipped", "reason": "1 晩の予算（60 分）を使い切った"},
    ])
    assert "直した PR 1 件" in msg and "直せなかった slug 2 件" in msg and "https://github.test/pr/a" in msg
    assert "b（退行" in msg and "c（1 晩の予算" in msg


def _night_env(env: Env, monkeypatch, tmp_path: Path, slugs: list[str]) -> Path:
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / f"report-{DATE}.json").write_text(json.dumps([
        {"slug": s, "name": s, "status": "failed", "count": 0, "error": "0 頭で empty_text も無い",
         "error_info": {"kind": "parser", "status": None, "host": f"{s}.example", "url": None}} for s in slugs]), encoding="utf-8")
    monkeypatch.setattr(flow, "unmerged_repair_branches", lambda: (set(), None))
    monkeypatch.setattr(flow, "load_state", lambda *a, **k: {"sources": {}, "repair_hosts": {}})
    monkeypatch.setattr(flow, "save_state", lambda *a, **k: None)
    return data


def test_night_runs_each_selected_slug_and_sends_one_message(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, ["a", "b", "c"])
    env.agent_ok = {"b": False}
    assert flow.night(DATE, data_dir=data) == 0
    assert (data / f"repair-plan-{DATE}.json").exists()
    assert [p["slug"] for p in env.published] == ["a", "c"]
    assert len(env.sent) == 1 and "直した PR 2 件" in env.sent[0] and "直せなかった slug 1 件" in env.sent[0]


def test_night_sends_nothing_when_nothing_selected(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, [])
    assert flow.night(DATE, data_dir=data) == 0 and env.sent == []


def test_night_without_report_returns_0_and_does_nothing(env, monkeypatch, tmp_path):
    monkeypatch.setattr(flow, "unmerged_repair_branches", lambda: (set(), None))
    assert flow.night(DATE, data_dir=tmp_path / "empty") == 0 and env.sent == []


def test_night_stops_new_slugs_when_night_budget_is_gone(env, monkeypatch, tmp_path):
    data = _night_env(env, monkeypatch, tmp_path, ["a", "b", "c"])
    monkeypatch.setattr(ra, "NIGHT_BUDGET_S", 150)
    flow.night(DATE, data_dir=data)
    agents = [c for c in env.calls if c[0] == "agent"]
    assert len(agents) == 1      # 150 秒の予算で、1 件目が 100 秒使うと残り 50 秒（猶予 30 秒を引くと足りない）
    assert "予算" in env.sent[0]


# --- collect.sh の分岐 ---------------------------------------------------------
COLLECT = Path(__file__).resolve().parent.parent / "ops" / "collect.sh"


def _run_collect(tmp_path: Path, **extra: str) -> str:
    fake = tmp_path / "py"
    log = tmp_path / "args.log"
    fake.write_text(f'#!/bin/bash\necho "$@" >> {log}\nexit 0\n', encoding="utf-8")
    fake.chmod(0o755)
    base = {k: v for k, v in os.environ.items() if not k.startswith(("ONECO_", "DISCORD", "HEALTHCHECK", "CLOUDFLARE"))}
    env = {**base, "ONECO_V2_DIR": str(tmp_path / "v2"), "ONECO_PY": str(fake), "ONECO_LOG_DIR": str(tmp_path / "logs"), **extra}
    (tmp_path / "v2").mkdir(exist_ok=True)
    p = subprocess.run(["bash", str(COLLECT)], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert p.returncode == 0, p.stdout + p.stderr
    return log.read_text(encoding="utf-8")


def test_collect_sh_agent_mode_skips_old_repair_and_propose(tmp_path):
    out = _run_collect(tmp_path, ONECO_REPAIR_AGENT="1", ONECO_AI_REPAIR="1")
    assert "-m collector run --no-ai-repair" in out
    assert "-m collector repair-night" in out
    assert "-m collector propose" not in out
    # 順序（reviewer M1）: 修復は時間がかかるので、build・deploy・死活監視の ping の後ろ（公開と ping を遅らせない）
    assert out.index("collector notify") < out.index("build.py") < out.index("repair-night")


def test_collect_sh_runs_repair_after_deploy_and_healthcheck(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "args.log"
    for name in ("wrangler", "curl"):
        (bin_dir / name).write_text(f'#!/bin/bash\necho "{name} $@" >> {log}\nexit 0\n', encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "v2" / "site" / "dist").mkdir(parents=True)
    out = _run_collect(tmp_path, ONECO_REPAIR_AGENT="1", ONECO_PAGES_PROJECT="oneco-test", WRANGLER=str(bin_dir / "wrangler"),
                       HEALTHCHECK_URL="https://hc.invalid/x", PATH=f"{bin_dir}:{os.environ.get('PATH', '')}")
    deploy, ping, repair = out.index("wrangler deploy"), out.index("curl "), out.index("repair-night")
    assert out.index("build.py") < deploy < ping < repair


def test_collect_sh_old_mode_without_agent_flag(tmp_path):
    out = _run_collect(tmp_path, ONECO_AI_REPAIR="1")
    assert "-m collector run\n" in out and "--no-ai-repair" not in out
    assert "-m collector propose" in out and "repair-night" not in out


def test_collect_sh_neither(tmp_path):
    out = _run_collect(tmp_path)
    assert "repair-night" not in out and "-m collector propose" not in out


def test_collect_sh_repair_failure_does_not_stop_build_or_fail_the_day(tmp_path):
    fake = tmp_path / "py"
    log = tmp_path / "args.log"
    fake.write_text(f'#!/bin/bash\necho "$@" >> {log}\ncase "$*" in *repair-night*) exit 5;; esac\nexit 0\n', encoding="utf-8")
    fake.chmod(0o755)
    base = {k: v for k, v in os.environ.items() if not k.startswith(("ONECO_", "DISCORD", "HEALTHCHECK", "CLOUDFLARE"))}
    (tmp_path / "v2").mkdir(exist_ok=True)
    env = {**base, "ONECO_V2_DIR": str(tmp_path / "v2"), "ONECO_PY": str(fake), "ONECO_LOG_DIR": str(tmp_path / "logs"),
           "ONECO_REPAIR_AGENT": "1"}
    p = subprocess.run(["bash", str(COLLECT)], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert p.returncode == 0, p.stdout
    assert "build.py" in log.read_text(encoding="utf-8")
