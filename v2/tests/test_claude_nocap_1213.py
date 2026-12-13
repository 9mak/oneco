"""Claude API の月の上限を無くす（2026-12-13 夜の運営者の決定「上限なくていいんじゃ？今の所使える分だけで自動課金されないっしょ？」）。

- 公式の説明（API credits for Max, Ultra, and Team plans）: Max プランの API クレジットは月 $100 で、繰り越さない。含まれる分を先に使い、
  次に買った分を使う。尽きると API の呼び出しは次の月のクレジットまで止まり、プランに課金されることは無い。自動チャージ（auto-reload）は
  入れたときだけ買った分を足す（運営者の設定はオフ。12/11 にスクリーンショットで確認）。
- そこで oneco 側の月 $50 の上限は無くす。使った額の記録（data/claude_usage.json。呼ぶ前に最悪の額を予約し、答えが返ったら実額に置き換える）は続ける。
- クレジットが尽きた日は、API の断り（400「Your credit balance is too low …」か 402 billing_error）を「クレジットが足りない」とはっきり出し、
  生成は始まっていないので予約を 0 に戻す。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from collector import claude_fallback
from collector.ai_repair import RepairError

NOW = datetime(2026, 12, 20, 0, 10)
REQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
CREDIT_LOW = ("Your credit balance is too low to access the Anthropic API. "
              "Please go to Plans & Billing to upgrade or purchase credits.")


def _message(payload: dict) -> Any:
    usage = SimpleNamespace(input_tokens=10_000, output_tokens=2_000, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0, iterations=None)
    content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=json.dumps(payload))]
    return SimpleNamespace(content=content, stop_reason="end_turn", stop_details=None, model="claude-opus-5-5", usage=usage)


class _Stream:
    def __init__(self, msg: Any):
        self.msg = msg

    def __enter__(self) -> _Stream:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def get_final_message(self) -> Any:
        return self.msg


class FakeClient:
    def __init__(self, msg: Any = None, error: Exception | None = None):
        self.calls: list[dict] = []
        self._msg, self._error = msg, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kw: Any) -> _Stream:
        self.calls.append(kw)
        if self._error is not None:
            raise self._error
        return _Stream(self._msg)


def _ask(client: FakeClient, tmp_path: Path) -> dict:
    return claude_fallback.ask("SYSTEM", "USER", label="x_test", key="test-key", client_factory=lambda **kw: client,
                               usage_file=tmp_path / "claude_usage.json", now=NOW)


def _month(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "claude_usage.json").read_text(encoding="utf-8"))["2026-12"]


def test_there_is_no_monthly_cap_any_more(tmp_path):
    (tmp_path / "claude_usage.json").write_text(json.dumps({"2026-12": {"usd": 150.0, "calls": []}}), encoding="utf-8")
    client = FakeClient(_message({"recipe_yaml": "rows: tr\n", "note": "n"}))
    out = _ask(client, tmp_path)
    assert len(client.calls) == 1
    assert _month(tmp_path)["usd"] == pytest.approx(150.08)   # 記録は続ける（入力 1 万×$4・出力 2,000×$20）
    assert out["_usage_note"] == "Claude API（claude-opus-5-5）で書いた（$0.08・今月 $150.08）"


def test_cap_constant_says_none():
    assert claude_fallback.MONTHLY_CAP_USD is None


def test_credit_too_low_is_said_plainly_and_the_reservation_is_released(tmp_path):
    err = anthropic.BadRequestError(CREDIT_LOW, response=httpx2.Response(400, request=REQ), body=None)
    with pytest.raises(RepairError, match="クレジットが足りない") as e:
        _ask(FakeClient(error=err), tmp_path)
    assert "自動では課金されない" in str(e.value)
    assert _month(tmp_path)["usd"] == 0


def test_billing_error_402_is_said_plainly_and_the_reservation_is_released(tmp_path):
    err = anthropic.APIStatusError("billing", response=httpx2.Response(402, request=REQ), body=None)
    with pytest.raises(RepairError, match="クレジットが足りない"):
        _ask(FakeClient(error=err), tmp_path)
    assert _month(tmp_path)["usd"] == 0


def test_other_server_errors_still_keep_the_worst_case(tmp_path):
    """500 など（生成が始まっていたかもしれない）は、今までどおり最悪の額の予約を残す（多めに数える）。"""
    err = anthropic.InternalServerError("boom", response=httpx2.Response(500, request=REQ), body=None)
    with pytest.raises(RepairError, match="途中で止まった"):
        _ask(FakeClient(error=err), tmp_path)
    assert _month(tmp_path)["usd"] == pytest.approx(claude_fallback.worst_case_usd("SYSTEM", "USER"))
