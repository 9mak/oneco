"""Claude API の使用額の記録が、通常の回を高い方の単価で数えていたのを直す（2026-12-14）。

- 12/14 0:05 の収集で Claude API の修復が初めて動き、data/claude_usage.json に 3 回が残った。入力 23,664・出力 13,341 トークンの回の
  記録は $0.451845 で、claude-opus-5-5 の公式の単価（入力 $4・出力 $20／100 万トークン）で数えた $0.361476 より 25% 多い
  （$5・$25 で数えた額とちょうど一致する）。
- 原因: 本番と同じ呼び方（stream・server-side fallback の beta）の本物の応答では、fallback が動かない通常の回にも
  usage.iterations が 1 件入り、その要素（type は message）の model は null で返る（12/14 に小さい問い合わせを 1 回送って確かめた。
  下の REAL_PLAIN_USAGE がその応答の usage）。記録は iteration ごとの model で単価を決めるので、null を「知らないモデル」として
  高い方の単価（_MAX_PRICE）で数えていた。多めに数える側の誤りで、使いすぎにはつながらない。
- 直し: model が無い message の iteration は、頼んだモデル（MODEL）の単価で数える。この呼び出しは道具を渡さないので、message の
  iteration は頼んだモデルの回だけ（通常の回か、断られた回）。知らないモデル名が返った回は、今までどおり高い方の単価で数える。
- 断られて予備のモデルがやり直した回の形（message は model が null、fallback_message は model が必須）は SDK 1.11.0 の型定義から
  起こした。本物の応答ではまだ確かめていない（安全の判定で断られる入力を作れないため）。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from collector import claude_fallback

NOW = datetime(2026, 12, 14, 0, 25)

# 2026-12-14 の本物の応答の usage（anthropic 1.11.0。client.beta.messages.stream、betas は server-side-fallback-2026-07-01、
# fallbacks は claude-opus-4-8、output_config は effort low と json_schema。答えたのは claude-opus-5-5、stop_reason は end_turn）
REAL_PLAIN_USAGE: dict[str, Any] = {
    "cache_creation": {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 0},
    "cache_creation_input_tokens": 0,
    "cache_read_input_tokens": 0,
    "fallback_credit": None,
    "inference_geo": "global",
    "input_tokens": 257,
    "iterations": [
        {
            "cache_creation": {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 0},
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "input_tokens": 257,
            "model": None,
            "output_tokens": 21,
            "type": "message",
        }
    ],
    "output_tokens": 21,
    "output_tokens_details": {"thinking_tokens": 0},
    "server_tool_use": None,
    "service_tier": "standard",
    "speed": "standard",
}


def _ns(d: dict[str, Any]) -> Any:
    """応答の dict を、SDK の型と同じく属性で読める形にする（入れ子も）。"""
    return SimpleNamespace(**{k: ([_ns(x) for x in v] if isinstance(v, list) else _ns(v) if isinstance(v, dict) else v)
                              for k, v in d.items()})


def _usage(input_tokens: int, output_tokens: int, iterations: list[dict[str, Any]]) -> Any:
    """本物の応答の usage の形のまま、トークン数と iterations だけを差し替える。"""
    return _ns({**REAL_PLAIN_USAGE, "input_tokens": input_tokens, "output_tokens": output_tokens, "iterations": iterations})


def _iteration(kind: str, model: str | None, input_tokens: int, output_tokens: int) -> dict[str, Any]:
    return {**REAL_PLAIN_USAGE["iterations"][0], "type": kind, "model": model,
            "input_tokens": input_tokens, "output_tokens": output_tokens}


def _message(usage: Any, model: str = "claude-opus-5-5") -> Any:
    text = json.dumps({"recipe_yaml": "rows: \"table tr\"\n", "note": "n"})
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn", stop_details=None,
                           model=model, usage=usage)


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
    """client.beta.messages.stream(**kw) だけを持つ（外部依存なので差し替える）。"""

    def __init__(self, msg: Any):
        self._msg = msg
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: _Stream(self._msg)))


def _ask(msg: Any, tmp_path: Path) -> dict:
    return claude_fallback.ask("SYSTEM", "USER", label="x_test", key="test-key",
                               client_factory=lambda **kw: FakeClient(msg),
                               usage_file=tmp_path / "claude_usage.json", now=NOW)


def _call(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "claude_usage.json").read_text(encoding="utf-8"))["2026-12"]["calls"][0]


def test_real_plain_response_is_priced_as_the_requested_model(tmp_path):
    """12/14 の本物の応答そのまま（入力 257・出力 21。iteration の model は null）。claude-opus-5-5 の単価で数える。"""
    answer = _ask(_message(_ns(REAL_PLAIN_USAGE)), tmp_path)
    call = _call(tmp_path)
    assert call["usd"] == pytest.approx(257 * 4 / 1e6 + 21 * 20 / 1e6)
    assert call["model"] == "claude-opus-5-5" and call["input_tokens"] == 257 and call["output_tokens"] == 21
    assert answer["_model"] == "claude-opus-5-5"


def test_the_first_nightly_call_is_not_overcounted(tmp_path):
    """12/14 の夜の 1 回目（入力 23,664・出力 13,341）は $0.361476。$5・$25 で数えた $0.451845 にしない。"""
    usage = _usage(23_664, 13_341, [_iteration("message", None, 23_664, 13_341)])
    answer = _ask(_message(usage), tmp_path)
    assert _call(tmp_path)["usd"] == pytest.approx(0.361476)
    assert "$0.36" in answer["_usage_note"]   # 通知の行に出る額も同じ


def test_declined_attempt_without_model_is_priced_as_the_requested_model(tmp_path):
    """断られた回（message。model は null）は頼んだモデル、やり直した回（fallback_message）はそのモデルの単価で数える。"""
    usage = _usage(1_000, 1_000, [_iteration("message", None, 1_000, 0),
                                  _iteration("fallback_message", "claude-opus-4-8", 1_000, 1_000)])
    _ask(_message(usage, model="claude-opus-4-8"), tmp_path)
    call = _call(tmp_path)
    assert call["usd"] == pytest.approx(1_000 * 4 / 1e6 + 1_000 * 5 / 1e6 + 1_000 * 25 / 1e6)
    assert call["model"] == "claude-opus-4-8"


def test_unknown_model_name_is_still_priced_on_the_safe_side(tmp_path):
    """知らないモデル名が返った回は、今までどおり高い方の単価（$5・$25）で数える（多めに数える側）。"""
    usage = _usage(1_000, 1_000, [_iteration("message", "claude-some-new-model", 1_000, 1_000)])
    _ask(_message(usage, model="claude-some-new-model"), tmp_path)
    assert _call(tmp_path)["usd"] == pytest.approx(1_000 * 5 / 1e6 + 1_000 * 25 / 1e6)


def test_fallback_attempt_without_model_is_priced_on_the_safe_side(tmp_path):
    """やり直した回（fallback_message）に model が無いときは、どのモデルか決められないので高い方の単価で数える。"""
    usage = _usage(1_000, 1_000, [_iteration("fallback_message", None, 1_000, 1_000)])
    _ask(_message(usage, model="claude-opus-4-8"), tmp_path)
    assert _call(tmp_path)["usd"] == pytest.approx(1_000 * 5 / 1e6 + 1_000 * 25 / 1e6)
