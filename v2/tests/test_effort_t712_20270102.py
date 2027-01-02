"""W006 T712: AI の考える深さ（effort）は、ふだん high。直せなかったあとの 1 回だけ max にする（2027-01-02 運営者の決定）。

- 12/13 からは全部 max だった。1/2 の晩、直しの答えが出力の上限（64,000 トークン）で切れて、直らないまま $1.40 かかった。
- 過去の失敗 15 件は high で全部正しく直り、額は 3 分の 1 ほどだった。
- 答えが届かなかった回（上限で切れた・時間切れ・断られた）は、深くしてもまた切れるだけなので、その晩はもう頼まない。
本物の API は呼ばない。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from collector import ai_repair, claude_fallback, night_ask
from collector.ai_repair import RepairResult
from collector.claude_fallback import PaidRepairError, RepairError
from test_claude_fallback_1211 import FakeClient, _factory, _ledger, _message
from test_night_ask_t704_20261230 import ANIMALS, _answer, _page
from test_night_fix_run_t704_20261231 import (
    FIXED,
    GIVE_UP,
    RECIPE,
    FixNight,
    _cards,
    _draft,
    _found,
)


@pytest.fixture
def night(tmp_path, monkeypatch) -> FixNight:
    return FixNight(tmp_path, monkeypatch)


# --- API への渡し方 -----------------------------------------------------------------------------
def test_a_call_asks_at_high_and_only_the_next_try_at_max(tmp_path, monkeypatch):
    client = FakeClient(_message({"recipe_yaml": "r", "note": "n"}))
    monkeypatch.setattr(claude_fallback, "_anthropic_client", _factory(client))
    monkeypatch.setattr(claude_fallback, "keychain_key", lambda: "test-key")
    monkeypatch.setattr(claude_fallback, "USAGE_FILE", tmp_path / "claude_usage.json")
    ask = claude_fallback.make_ask()
    ask("S", "U", "w1")
    ask("S", "U", "w1", claude_fallback.EFFORT_AGAIN)
    claude_fallback.make_ask(night_ask.SCHEMA, "読んだ", night_ask.TIMEOUT_S)("S", "U", "w1")
    assert [kw["output_config"]["effort"] for kw in client.calls] == ["high", "max", "high"]
    # どちらで呼んだかを、使った額と並べて残す
    (month,) = _ledger(tmp_path).values()
    assert [c["effort"] for c in month["calls"]] == ["high", "max", "high"]


def test_the_effort_of_a_call_that_did_not_come_back_is_kept(tmp_path):
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: 1 / 0)))
    with pytest.raises(ZeroDivisionError):
        claude_fallback.ask("S", "U", label="w1", key="k", client_factory=lambda **kw: client, usage_file=tmp_path / "claude_usage.json", effort="max")
    (month,) = _ledger(tmp_path).values()
    assert month["calls"][0]["reserved"] is True and month["calls"][0]["effort"] == "max"


# --- 同じ晩に直して載せる（night_fix） -------------------------------------------------------------
def test_the_first_draft_is_written_at_high(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft())
    assert night.efforts == ["high"] and night.numbers("2026-12-02") == ["26-0102"]


def test_drafts_after_a_refused_one_are_written_at_max(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft(RECIPE), _draft(RECIPE), _draft())
    assert night.efforts == ["high", "max", "max"] and night.numbers("2026-12-02") == ["26-0102"]
    rec = yaml.safe_load(next((night.data / "repair_attempts" / "2026-12-02").glob("w1-fix-*.yaml")).read_text(encoding="utf-8"))
    assert [t["effort"] for t in rec["tries"]] == ["high", "max", "max"]


def test_an_ai_that_gave_up_at_high_is_asked_once_more_at_max(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), GIVE_UP, _draft())
    assert night.efforts == ["high", "max"] and night.numbers("2026-12-02") == ["26-0102"]
    assert night.wrote[1] == night.wrote[0]   # 前の答えに引きずられないよう、同じ文で頼む


def test_an_ai_that_gave_up_at_max_is_not_asked_again(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), GIVE_UP, GIVE_UP)
    assert night.efforts == ["high", "max"] and "直せないと答えた" in night.refused("2026-12-02")
    night.run("2026-12-03", _cards("26-0102"), _found("26-0102"), _draft(RECIPE), GIVE_UP)
    assert night.efforts == ["high", "max"] and "直せないと答えた" in night.refused("2026-12-03")   # 次の晩は、また high から


def test_an_answer_that_did_not_arrive_is_not_asked_again_at_max(night):
    """上限で切れた・時間切れ・断られた・通信が切れた。深くすると、もっと切れやすい。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), PaidRepairError("Claude API の返答が上限（64,000 トークン）で切れた"))
    assert night.efforts == ["high"] and "上限" in night.refused("2026-12-02")
    night.run("2026-12-03", _cards("26-0102"), _found("26-0102"), RepairError("途中で切れた"))
    assert night.efforts == ["high"]


def test_a_saved_draft_that_stopped_working_is_repaired_at_high_first(night):
    """前の晩に使えた案が合わなくなっただけでは、今夜の AI はまだ失敗していない。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft())
    night.run("2026-12-03", _cards("26-0102").replace("'cards'", "'boxes'"), _found("26-0102"), _draft(FIXED.replace("ul.cards", "ul.boxes")))
    assert night.efforts == ["high"] and night.numbers("2026-12-03") == ["26-0102"]


# --- 前からの修復（下書きの案だけ。1 晩に 1 回） ---------------------------------------------------------
def test_the_draft_only_repair_goes_to_max_the_night_after_it_failed(night, monkeypatch):
    efforts: list[str] = []
    results: list[Any] = [RepairResult("w1", "failed", error="試験"), RepairResult("w1", "failed", error="試験"), RepairResult("w1", "failed", error="試験")]

    def ask(system: str, user: str, label: str, effort: str = claude_fallback.EFFORT) -> dict:
        efforts.append(effort)
        return {}

    def repair(source: Any, *, claude_ask: Any, attempt: dict, **kw: Any) -> RepairResult:
        claude_ask("S", "U", source.slug)
        attempt["reached"] = "answered"
        return results.pop(0)

    monkeypatch.setattr(claude_fallback, "default_ask", lambda: ask)
    monkeypatch.setattr(ai_repair, "repair", repair)
    partly = _found("26-0102", need=("/p2.html",))   # 一覧が途中までの晩は、前からの修復だけが動く
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102", text="12月2日 更新"), partly)
    night.run("2026-12-03", _cards("26-0102", text="12月3日 更新"), partly)   # 毎晩変わるページでも、直せなかった次の晩は深くする
    night.run("2026-12-04", ANIMALS)   # 読めた
    night.run("2026-12-05", _cards("26-0102", text="12月5日 更新"), partly)
    assert efforts == ["high", "max", "high"] and results == []
    kept = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((night.data / "repair_attempts").glob("*/w1-*.yaml"))]
    assert [(k["date"], k["effort"]) for k in kept if k.get("called")] == [("2026-12-02", "high"), ("2026-12-03", "max"), ("2026-12-05", "high")]


def test_the_draft_only_repair_without_a_key_is_called_as_before(night, monkeypatch):
    """AI が無い晩（default_ask が None）も、隔離の前の晩に失敗していても、止まらない。"""
    got: list[Any] = []

    def repair(source: Any, *, claude_ask: Any, attempt: dict, **kw: Any) -> RepairResult:
        got.append(claude_ask)
        attempt["reached"] = "answered"
        return RepairResult("w1", "failed", error="試験")

    monkeypatch.setattr(ai_repair, "repair", repair)
    night.run("2026-12-01", ANIMALS)
    for day in ("02", "03"):
        night.run(f"2026-12-{day}", _cards("26-0102"), _found("26-0102", need=("/p2.html",)))
    assert got == [None, None]


def test_the_question_is_always_asked_at_high(night):
    """問いの偽物は 3 つの引数しか受け取らない。深さを渡すと TypeError になり、聞けなかった晩になる。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _page(ul="cards", text="現在、保護している犬はいません。"), _answer("none", "現在、保護している犬はいません。"))
    assert night.row("2026-12-02")["ai_read"]["state"] == "none"
