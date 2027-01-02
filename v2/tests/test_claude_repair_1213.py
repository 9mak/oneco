"""夜の AI 修復を Claude API にする（2026-12-13 運営者の決定「自動修復は Claude の API に変更しよう、agy じゃなくて」。W006）。

- 夜の収集（run.py）は、読めなかったページのレシピ案を Claude API だけに書かせる。agy は呼ばない（予備にもしない）。
  12/11 の切り替えの環境変数（ONECO_CLAUDE_FALLBACK）は無くし、ONECO_AI_REPAIR=1 なら Claude API。
- repair() は、claude_ask を渡されたら Claude API だけを使う（agy を探さない・呼ばない）。渡されなければ agy
  （手で流す `collector repair` を --claude なしで使うときだけ）。
- モデル・使用額の記録は 12/11 のまま、月の上限は 12/13 夜に無くした（test_claude_fallback_1211.py・test_claude_nocap_1213.py）。effort は test_effort_t712_20270102.py。
- 試験は本物の Claude API に届かない（conftest が default_ask と Keychain の鍵を外す）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from collector import ai_repair, claude_fallback
from collector.ai_repair import RepairError, repair
from collector.fetch import FakeFetcher
from collector.registry import Source

DEFAULT_ASK = claude_fallback.default_ask  # conftest が試験ごとに差し替える前の本物（import の時点で取っておく）

URL = "https://x.test/animals/"
PAGE = """<html><body><h2>保護犬情報</h2>
<table class="list">
  <tr><th>写真</th><th>性別</th><th>収容日</th></tr>
  <tr><td><img src="photo/d1.jpg"></td><td>メス</td><td>令和8年9月20日</td></tr>
  <tr><td><img src="photo/d2.jpg"></td><td>オス</td><td>令和8年9月21日</td></tr>
</table></body></html>"""
OLD_RECIPE = "# 古い（サイト改修前）\nrows: \"ul.animals > li\"\nfields:\n  sex: {label: \"性別\"}\n"
NEW_RECIPE = "# 1 頭 = table.list の tr\nrows: \"table.list tr\"\nfields:\n  sex: \"td:nth-of-type(2)\"\n  shelter_date: \"td:nth-of-type(3)\"\n"
USAGE_NOTE = "Claude API（claude-opus-5-5）で書いた（$0.40・今月 $0.40）"


def _source(tmp_path: Path) -> Source:
    p = tmp_path / "x_test.yaml"
    p.write_text(OLD_RECIPE, encoding="utf-8")
    return Source(slug="x_test", name="テスト市", municipality="テスト市", prefecture="テスト県",
                  url=URL, kind="sheltered", species="dog", recipe=str(p))


@pytest.fixture
def proposals(tmp_path, monkeypatch) -> Path:
    d = tmp_path / "proposals"
    monkeypatch.setattr(ai_repair, "PROPOSALS_DIR", d)
    monkeypatch.setattr(ai_repair, "LAST_OK_DIR", tmp_path / "no_last_ok")
    return d


@pytest.fixture
def agy_must_not_run(monkeypatch):
    """agy が PATH にある Mac を装い、呼ばれたら落とす。"""
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")

    def fail(prompt: str, schema: Path, timeout: int) -> dict:
        pytest.fail("Claude API を使うときは agy を呼ばない")

    monkeypatch.setattr(ai_repair, "ask_agy", fail)
    return fail


def _claude(asked: list[str] | None = None):
    def ask(system: str, user: str, label: str) -> dict:
        if asked is not None:
            asked.append(label)
        return {"recipe_yaml": NEW_RECIPE, "note": "表の行を 1 頭とした", "_model": "claude-opus-5-5", "_usage_note": USAGE_NOTE}
    return ask


# --- repair() ----------------------------------------------------------------------------
def test_repair_with_claude_never_calls_agy(tmp_path, proposals, agy_must_not_run):
    asked: list[str] = []
    attempt: dict[str, Any] = {}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=_claude(asked),
               error="0 頭で empty_text も無い", run_date="2026-12-13", attempt=attempt)
    assert r.status == "ok" and r.count == 2 and r.llm == "claude" and r.llm_note == USAGE_NOTE
    assert asked == ["x_test"]
    assert attempt["llm"] == "claude" and "agy_error" not in attempt


def test_agy_passed_in_is_not_used_when_claude_is_given(tmp_path, proposals, agy_must_not_run):
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), ask=agy_must_not_run, claude_ask=_claude())
    assert r.status == "ok" and r.llm == "claude"


def test_claude_failure_is_not_retried_with_agy(tmp_path, proposals, agy_must_not_run):
    def no_key(system: str, user: str, label: str) -> dict:
        raise RepairError("Claude API の鍵が無い（Keychain の oneco-anthropic-api-key）")

    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=no_key)
    assert r.status == "failed" and r.error == "Claude API の鍵が無い（Keychain の oneco-anthropic-api-key）"
    assert r.llm == "claude"
    assert not proposals.exists()


def test_unexpected_claude_error_is_reported_without_agy(tmp_path, proposals, agy_must_not_run):
    def boom(system: str, user: str, label: str) -> dict:
        raise RuntimeError("接続が切れた")

    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=boom)
    assert r.status == "failed" and "RuntimeError: 接続が切れた" in (r.error or "")
    assert "agy" not in (r.error or "")


# --- 夜の収集 -----------------------------------------------------------------------------
def test_nightly_ai_is_claude_without_any_env_switch(monkeypatch):
    monkeypatch.delenv("ONECO_CLAUDE_FALLBACK", raising=False)
    monkeypatch.setattr(claude_fallback, "default_ask", DEFAULT_ASK)
    assert callable(claude_fallback.default_ask())


def test_nightly_run_uses_claude_and_never_agy(tmp_path, proposals, agy_must_not_run, monkeypatch):
    from collector.run import run

    asked: list[str] = []
    monkeypatch.setattr(claude_fallback, "default_ask", lambda: _claude(asked))
    out = run([_source(tmp_path)], "2026-12-13", out_dir=tmp_path / "data", fetcher=FakeFetcher({URL: PAGE}), enabled=True)
    assert asked == ["x_test"]
    assert out["sources"][0]["repair"].startswith("AI がレシピ案を書いた（2 頭")
    assert USAGE_NOTE in out["sources"][0]["repair"]


def test_nightly_run_without_the_key_says_so_and_does_not_call_agy(tmp_path, proposals, agy_must_not_run, monkeypatch):
    from collector.run import run

    monkeypatch.setattr(claude_fallback, "default_ask", DEFAULT_ASK)  # 鍵は conftest が外している
    out = run([_source(tmp_path)], "2026-12-13", out_dir=tmp_path / "data", fetcher=FakeFetcher({URL: PAGE}), enabled=True)
    assert out["sources"][0]["repair"] == "AI 修復に失敗: Claude API の鍵が無い（Keychain の oneco-anthropic-api-key）"


# --- 手で流す collector repair --claude -----------------------------------------------------
def test_cli_claude_flag_uses_claude_only(tmp_path, proposals, agy_must_not_run, monkeypatch, capsys):
    from collector import __main__ as cli

    src = _source(tmp_path)
    monkeypatch.setattr(cli, "load_sources", lambda: [src])
    monkeypatch.setattr(cli, "Fetcher", lambda **kw: FakeFetcher({URL: PAGE}))
    monkeypatch.setattr("collector.state.load_state", lambda: {"sources": {}})
    asked: list[str] = []
    monkeypatch.setattr(claude_fallback, "make_ask", lambda: _claude(asked))
    cli.main(["repair", "x_test", "--force", "--dry-run", "--show", "--claude"])  # --show: 成功した日も返ったレシピを出す
    out = capsys.readouterr().out
    assert asked == ["x_test"]
    assert "Claude API が返したレシピ" in out and USAGE_NOTE in out


# --- 試験の守り --------------------------------------------------------------------------
def test_tests_cannot_reach_the_real_claude_api():
    """conftest の守り: 夜の収集の AI は None、Keychain の鍵は読めない（本物の鍵で課金しない）。"""
    assert claude_fallback.default_ask() is None
    assert claude_fallback.keychain_key() is None


# --- 課金された失敗（12/13 reviewer major 1・2） ---------------------------------------------
PAID_NOTE = "Claude API（claude-opus-5-5）の額 $0.45・今月 $0.45"


def test_paid_failure_counts_toward_quarantine_and_shows_its_cost(tmp_path, proposals, agy_must_not_run):
    """答えは返った（課金された）が案にならなかった回は、同じ失敗で直らなかった試行に数え、額を通知に出す。"""
    def refused(system: str, user: str, label: str) -> dict:
        raise claude_fallback.PaidRepairError("Claude API が断った（cyber）", usage_note=PAID_NOTE)

    attempt: dict[str, Any] = {}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=refused, attempt=attempt)
    assert r.status == "failed" and r.error == "Claude API が断った（cyber）"
    assert r.llm == "claude" and r.llm_note == PAID_NOTE
    assert attempt["reached"] == "answered"


def test_unpaid_failure_is_not_counted(tmp_path, proposals, agy_must_not_run):
    """鍵が無い・上限・受け付けで断られた・通信が切れた回は数えない（直せないのは AI のせいではない）。"""
    def no_key(system: str, user: str, label: str) -> dict:
        raise RepairError("Claude API の鍵が無い（Keychain の oneco-anthropic-api-key）")

    attempt: dict[str, Any] = {}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=no_key, attempt=attempt)
    assert r.status == "failed" and attempt["reached"] == "entry" and r.llm_note == ""


def test_nightly_notice_shows_the_cost_of_a_paid_failure(tmp_path, proposals, agy_must_not_run, monkeypatch):
    from collector.run import run

    def cut(system: str, user: str, label: str) -> dict:
        raise claude_fallback.PaidRepairError("Claude API の返答が上限（32,000 トークン）で切れた", usage_note=PAID_NOTE)

    monkeypatch.setattr(claude_fallback, "default_ask", lambda: cut)
    out = run([_source(tmp_path)], "2026-12-13", out_dir=tmp_path / "data", fetcher=FakeFetcher({URL: PAGE}), enabled=True)
    assert out["sources"][0]["repair"] == f"AI 修復に失敗: Claude API の返答が上限（32,000 トークン）で切れた。{PAID_NOTE}"


def test_answer_without_a_recipe_is_counted_and_shows_its_cost(tmp_path, proposals, agy_must_not_run):
    """答えは返った（課金された）が recipe_yaml が空・無い回も、隔離に数えて額を出す（12/13 reviewer 2 回目の major）。"""
    def empty(system: str, user: str, label: str) -> dict:
        return {"recipe_yaml": "", "note": "このページからは直せない", "_model": "claude-opus-5-5", "_usage_note": USAGE_NOTE}

    attempt: dict[str, Any] = {}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=empty, attempt=attempt)
    assert r.status == "failed" and "recipe_yaml" in (r.error or "")
    assert r.llm == "claude" and r.llm_note == USAGE_NOTE
    assert attempt["reached"] == "answered"
