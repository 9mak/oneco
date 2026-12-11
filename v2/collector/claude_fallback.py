"""agy が答えられなかった日だけ、Claude API にレシピ案を書かせる（2026-12-11 運営者の決定。W006）。

- 運営者の API クレジットの中で使い、oneco の分は月 MONTHLY_CAP_USD までに抑える。
- モデルは MODEL に固定し、effort も EFFORT に固定する（運営者「モデルはちゃんと指定して」）。安全の判定で断られたときだけ、
  API 側で FALLBACK_MODEL がやり直す（server-side fallback。どちらのモデルが答えたかは記録に残す）。
- 使った額は data/claude_usage.json に月ごとに残す。呼ぶ前に「この 1 回の最悪の額」を足して上限を超えるなら呼ばない。
- 本番でだけ動く: 環境変数 ONECO_CLAUDE_FALLBACK=1（collect.env）と、macOS の Keychain の oneco-anthropic-api-key。
  鍵は呼ぶ直前に Keychain から読み、環境変数には置かない（agy などの子プロセスに渡らない）。
- 入力（自治体ページの本文）は信頼できない。指示の扱いは ai_repair.SYSTEM_PROMPT と <untrusted_html> の囲みのとおりで、
  返ってきた案は agy の案と同じ検査（schema・試しの実行・採用条件）を通ったものだけが data/proposals/ に残る。
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .registry import ROOT


class RepairError(Exception):
    """ai_repair.RepairError と同じもの（循環 import を避けて ai_repair から再公開する）。"""


MODEL = "claude-opus-5-5"
FALLBACK_MODEL = "claude-opus-4-8"
EFFORT = "high"
MAX_TOKENS = 32_000
TIMEOUT_S = 900
MONTHLY_CAP_USD = 50.0
FALLBACK_BETA = "server-side-fallback-2026-07-01"
KEYCHAIN_SERVICE = "oneco-anthropic-api-key"
USAGE_FILE = ROOT / "data" / "claude_usage.json"  # data/ は .gitignore 済み

# $/100 万トークン: 入力・出力・キャッシュ書き込み（5 分）・キャッシュ読み（2026-12 の公式の価格）
PRICES: dict[str, tuple[float, float, float, float]] = {
    MODEL: (4.00, 20.00, 5.00, 0.20),
    FALLBACK_MODEL: (5.00, 25.00, 6.25, 0.50),
}
_MAX_PRICE = tuple(max(p[i] for p in PRICES.values()) for i in range(4))  # 知らないモデルが答えたときの安全側の値

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"recipe_yaml": {"type": "string"}, "note": {"type": "string"}},
    "required": ["recipe_yaml", "note"],
    "additionalProperties": False,
}

Ask = Callable[[str, str, str], dict]


def keychain_key() -> str | None:
    """Keychain の oneco-anthropic-api-key を読む。無い・読めないときは None（値はログに出さない）。"""
    try:
        p = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    key = p.stdout.strip() if p.returncode == 0 else ""
    return key or None


def default_ask() -> Ask | None:
    """ONECO_CLAUDE_FALLBACK=1 のときだけ、本物の Claude API に問い合わせる関数を返す。それ以外は None（呼ばない）。"""
    if os.environ.get("ONECO_CLAUDE_FALLBACK", "") != "1":
        return None

    def _ask(system: str, user: str, label: str) -> dict:
        return ask(system, user, label=label, key=keychain_key())

    return _ask


def _anthropic_client(**kw: Any) -> Any:
    import anthropic

    return anthropic.Anthropic(**kw)


def _worst_case_usd(prompt_chars: int) -> float:
    """1 回の最悪の額。入力は 1 文字 = 1 トークン以上には数えない（日本語でも 1 字 1 トークン前後、HTML はもっと少ない）。
    断られて FALLBACK_MODEL がやり直す回は両方のモデルの分がかかるので、両方を足す。"""
    in_price = sum(p[2] for p in PRICES.values())  # キャッシュ書き込みの値（入力より高い）で数える
    out_price = sum(p[1] for p in PRICES.values())
    return (prompt_chars * in_price + MAX_TOKENS * out_price) / 1e6


def _tokens(u: Any) -> tuple[int, int, int, int]:
    def n(name: str) -> int:
        v = getattr(u, name, None)
        return int(v) if isinstance(v, int) else 0

    return n("input_tokens"), n("output_tokens"), n("cache_creation_input_tokens"), n("cache_read_input_tokens")


def _price(model: str | None, toks: tuple[int, int, int, int]) -> float:
    p = PRICES.get(model or "", _MAX_PRICE)
    return sum(t * price for t, price in zip(toks, p, strict=True)) / 1e6


def _cost(msg: Any) -> tuple[float, str, tuple[int, int, int, int]]:
    """(額, 答えたモデル, 合計トークン)。fallback が動いた回は usage.iterations のモデルごとの値で数える。"""
    usage = getattr(msg, "usage", None)
    its = [i for i in (getattr(usage, "iterations", None) or []) if getattr(i, "type", "") in ("message", "fallback_message")]
    if its:
        usd = sum(_price(getattr(i, "model", None), _tokens(i)) for i in its)
        totals = tuple(sum(t) for t in zip(*(_tokens(i) for i in its), strict=True))
        model = getattr(its[-1], "model", None) or getattr(msg, "model", MODEL)
        return round(usd, 6), str(model), totals  # type: ignore[return-value]
    model = str(getattr(msg, "model", None) or MODEL)
    toks = _tokens(usage)
    return round(_price(model, toks), 6), model, toks


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        # 記録が読めないときは使った額が分からないので呼ばない（上限を守る側に倒す）
        raise RepairError(f"Claude API の使用額の記録が読めない: {e}") from e
    return data if isinstance(data, dict) else {}


def _record(path: Path, month: str, entry: dict[str, Any]) -> float:
    ledger = _load(path)
    m = ledger.setdefault(month, {"usd": 0.0, "calls": []})
    m["usd"] = round(float(m.get("usd", 0.0)) + float(entry["usd"]), 6)
    m.setdefault("calls", []).append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return float(m["usd"])


def ask(system: str, user: str, *, label: str, key: str | None,
        client_factory: Callable[..., Any] | None = None, usage_file: Path | None = None,
        now: datetime | None = None) -> dict:
    """Claude API にレシピ案を 1 回だけ書かせ、{"recipe_yaml", "note", "_usage_note"} を返す。
    _usage_note は通知と PR に出す 1 行（モデル・その回の額・今月の合計と上限）。"""
    if not key:
        raise RepairError(f"Claude API の鍵が無い（Keychain の {KEYCHAIN_SERVICE}）")
    now = now or datetime.now()
    month = now.strftime("%Y-%m")
    path = usage_file or USAGE_FILE
    spent = float(_load(path).get(month, {}).get("usd", 0.0))
    worst = _worst_case_usd(len(system) + len(user))
    if spent + worst > MONTHLY_CAP_USD:
        raise RepairError(
            f"Claude API の今月の上限（${MONTHLY_CAP_USD:g}）に届くので呼ばない（今月 ${spent:.2f}・この 1 回は最大 ${worst:.2f}）")

    import anthropic

    client = (client_factory or _anthropic_client)(api_key=key, max_retries=2, timeout=TIMEOUT_S)
    try:
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=[FALLBACK_BETA],
            fallbacks=[{"model": FALLBACK_MODEL}],
        ) as stream:
            msg = stream.get_final_message()
    except anthropic.APIError as e:
        raise RepairError(f"Claude API に問い合わせられない: {type(e).__name__}: {str(e)[:200]}") from e

    usd, model, (inp, out, cw, cr) = _cost(msg)
    total = _record(path, month, {
        "at": now.isoformat(timespec="seconds"), "label": label, "model": model, "stop": msg.stop_reason,
        "input_tokens": inp, "output_tokens": out, "cache_write": cw, "cache_read": cr, "usd": usd,
    })
    if msg.stop_reason == "refusal":
        category = getattr(getattr(msg, "stop_details", None), "category", None)
        raise RepairError(f"Claude API が断った（{category or '理由なし'}。{FALLBACK_MODEL} でも断られた）")
    if msg.stop_reason == "max_tokens":
        raise RepairError(f"Claude API の返答が上限（{MAX_TOKENS:,} トークン）で切れた")
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text" and getattr(b, "text", "")), None)
    if not text:
        raise RepairError("Claude API の返答に本文が無い")
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as e:
        raise RepairError(f"Claude API の返答が JSON でない: {text[:200]}") from e
    if not isinstance(answer, dict):
        raise RepairError("Claude API の返答が JSON オブジェクトでない")
    answer["_usage_note"] = f"Claude API（{model}）で書いた（${usd:.2f}・今月 ${total:.2f} / ${MONTHLY_CAP_USD:g}）"
    return answer
