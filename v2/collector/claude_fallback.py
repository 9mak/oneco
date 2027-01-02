"""Claude API にレシピ案を書かせる（W006）。夜の AI 修復は Claude API だけを使う（2026-12-13 運営者の決定）。
12/11 に「agy が答えられなかった日だけ」の予備として足したので、名前は claude_fallback のまま。

- 運営者の Max プランの API クレジット（月 $100、繰り越さない）の中で使う。12/11 は oneco の分を月 $50 までにしたが、2026-12-13 の
  運営者の決定で上限は無くした（MONTHLY_CAP_USD = None）。クレジットが尽きると API が断るだけで、自動では課金されない（自動チャージは
  オフ。公式の API credits for Max, Ultra, and Team plans）。断られた日は「クレジットが足りない」と出し、翌月のクレジットまで呼べない。
  Console で自動チャージを入れるときは、先に MONTHLY_CAP_USD に上限の額を戻す（上限が無いまま入れると、使った分だけ課金され続ける）。
- モデルは MODEL に固定する。effort はふだん EFFORT で、直せなかったあとの次の回だけ EFFORT_AGAIN にする（2027-01-02 の運営者の決定）。
  安全の判定で断られたときだけ、API 側で FALLBACK_MODEL がやり直す（server-side fallback。どちらのモデルが答えたかは記録に残す）。
- 使った額は data/claude_usage.json に月ごとに残す。呼ぶ前に「この 1 回の最悪の額」を予約として書き込み（書けなければ呼ばない）、
  答えが返ったら実際の額に置き換える。途中で切れた回・記録を直せなかった回は、最悪の額のまま残す（多めに数える側）。
  読み・書きは flock で 1 つずつ（夜の収集と手で流した repair が重なっても足し算が消えない）。
- 呼び方は 2 つ: レシピ案を書かせる（ai_repair）と、「いま載せるべき子がいるか」を聞く（night_ask。W006 T704）。答えの形（schema）だけが違う。
- 本物を呼ぶのは、呼び出し元が claude_ask を渡したときだけ: 夜の収集（run.py。ONECO_AI_REPAIR=1 で AI 修復が動く日）と、
  --claude を付けて手で流す `collector repair`。鍵は呼ぶ直前に macOS の Keychain（oneco-anthropic-api-key）から読み、
  環境変数には置かない（子プロセスに渡らない）。
- 入力（自治体ページの本文）は信頼できない。指示の扱いは ai_repair.SYSTEM_PROMPT と <untrusted_html> の囲みのとおりで、
  返ってきた案は検査（schema・試しの実行・採用条件）を通ったものだけが data/proposals/ に残る。
"""

from __future__ import annotations

import fcntl
import json
import logging
import math
import queue
import re
import subprocess
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from .registry import ROOT

log = logging.getLogger("collector.repair")


class RepairError(Exception):
    """ai_repair.RepairError と同じもの（循環 import を避けて ai_repair から再公開する）。"""


class PaidRepairError(RepairError):
    """課金されたのに案にならなかった失敗（断られた・上限で切れた・本文が無い・JSON でない・待ちきれなかった）。
    usage_note はその回の額と今月の合計の 1 行（通知と PR に出す）。夜の収集は「同じ失敗で直らなかった」試行に数え、
    3 回で隔離する（直せないページに毎晩払い続けない。2026-12-13 reviewer major 1・2）。鍵が無い・クレジット切れ・受け付けで
    断られた・通信が切れた回は RepairError のまま（数えない）。"""

    def __init__(self, message: str, usage_note: str = "") -> None:
        super().__init__(message)
        self.usage_note = usage_note


MODEL = "claude-opus-5-5"
FALLBACK_MODEL = "claude-opus-4-8"
EFFORT = "high"   # 2027-01-02 の運営者の決定（12/13 夜から 1/2 までは max）。過去の失敗 15 件は high で全部正しく直り、額は 3 分の 1 ほどだった
EFFORT_AGAIN = "max"   # 直せなかったあとの、次の回。考える量に上限が無い（1/2 の晩は、上限の 64,000 トークンで切れた）
MAX_TOKENS = 64_000   # 考える分も出力に数えるので、答えの分と合わせた余裕を取る（公式の目安 64K。12/11 は 32,000）
TIMEOUT_S = 900   # 1 回の上限。出力の上限まで使った修復は約 10 分かかる（2026-12 の本番）
MAX_RETRIES = 0  # SDK の自動の再試行は、課金されうる呼び出しを増やすので使わない（翌日の収集でまた試す）
MONTHLY_CAP_USD: float | None = None   # oneco の分の月の上限。None は上限なし（2026-12-13 運営者の決定。12/11 は 50.0）
FALLBACK_BETA = "server-side-fallback-2026-07-01"
KEYCHAIN_SERVICE = "oneco-anthropic-api-key"
USAGE_FILE = ROOT / "data" / "claude_usage.json"  # data/ は .gitignore 済み
FRAMING_TOKENS = 2_000  # system・messages の枠や JSON の形の指定に足される分の見込み（余裕を見て多めに）

# $/100 万トークン: 入力・出力・キャッシュ書き込み（5 分）・キャッシュ読み（2026-12 の公式の価格。
# claude-opus-5-5 のキャッシュ読みは入力の 0.05 倍、claude-opus-4-8 は 0.1 倍）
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

Ask = Callable[..., dict]   # (system, user, label[, effort])。effort を渡さなければ EFFORT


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


def make_ask(schema: dict[str, Any] = SCHEMA, done: str = "書いた", timeout_s: float = TIMEOUT_S) -> Ask:
    """本物の Claude API に問い合わせる関数（鍵は呼ぶたびに Keychain から読む）。schema は答えの形、done は額の 1 行の動詞。"""

    def _ask(system: str, user: str, label: str, effort: str = EFFORT) -> dict:
        return ask(system, user, label=label, key=keychain_key(), schema=schema, done=done, timeout_s=timeout_s, effort=effort)

    return _ask


def default_ask() -> Ask | None:
    """夜の収集が repair に渡す AI。いつも Claude API（make_ask。2026-12-13 から agy は使わない）。
    試験では conftest が None に差し替える（本物の API に届かないように）。"""
    return make_ask()


def _anthropic_client(**kw: Any) -> Any:
    import anthropic

    return anthropic.Anthropic(**kw)


def worst_case_usd(system: str, user: str) -> float:
    """1 回の最悪の額。入力のトークン数は UTF-8 のバイト数より多くならない（1 トークンは 1 バイト以上）ので、
    バイト数と枠の分を上限にする。断られて FALLBACK_MODEL がやり直す回は両方のモデルの分がかかるので、両方を足す。"""
    tokens_in = len((system + user).encode("utf-8")) + FRAMING_TOKENS
    in_price = sum(p[2] for p in PRICES.values())  # 入力より高いキャッシュ書き込みの値で数える
    out_price = sum(p[1] for p in PRICES.values())
    return round((tokens_in * in_price + MAX_TOKENS * out_price) / 1e6, 6)


def _tokens(u: Any) -> tuple[int, int, int, int]:
    def n(name: str) -> int:
        v = getattr(u, name, None)
        return int(v) if isinstance(v, int) else 0

    return n("input_tokens"), n("output_tokens"), n("cache_creation_input_tokens"), n("cache_read_input_tokens")


def _price(model: str | None, toks: tuple[int, int, int, int]) -> float:
    p = PRICES.get(model or "", _MAX_PRICE)
    return sum(t * price for t, price in zip(toks, p, strict=True)) / 1e6


def _iterations(msg: Any) -> list[Any]:
    usage = getattr(msg, "usage", None)
    return [i for i in (getattr(usage, "iterations", None) or []) if getattr(i, "type", "") in ("message", "fallback_message")]


def _iteration_model(i: Any) -> str | None:
    """iteration を答えたモデル。fallback が動かない通常の回にも usage.iterations は 1 件入り、その message の model は null で
    返る（2026-12-14 の本物の応答で確認）。この呼び出しは道具を渡さないので、message は頼んだモデルの回だけ（通常の回か、断られた
    回）。model が無い message は MODEL として数える（12/14 までは「知らないモデル」として高い方の単価で数え、記録が 25% 多かった）。
    fallback_message に model が無いときは、どのモデルか決められないので None（_price が高い方の単価で数える）。"""
    model = getattr(i, "model", None)
    if model:
        return str(model)
    return MODEL if getattr(i, "type", "") == "message" else None


def _cost(msg: Any) -> tuple[float, str, tuple[int, int, int, int]]:
    """(額, 答えたモデル, 合計トークン)。usage.iterations があれば、iteration ごとにそのモデルの単価で数える
    （通常の回は頼んだモデルの 1 件。fallback が動いた回は、断られた回とやり直した回の 2 件）。"""
    its = _iterations(msg)
    if its:
        usd = sum(_price(_iteration_model(i), _tokens(i)) for i in its)
        totals = tuple(sum(t) for t in zip(*(_tokens(i) for i in its), strict=True))
        model = getattr(its[-1], "model", None) or getattr(msg, "model", MODEL)
        return round(usd, 6), str(model), totals  # type: ignore[return-value]
    model = str(getattr(msg, "model", None) or MODEL)
    toks = _tokens(getattr(msg, "usage", None))
    return round(_price(model, toks), 6), model, toks


# --- 使用額の記録（data/claude_usage.json） --------------------------------------------------
def _finite(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def _load(path: Path) -> dict[str, Any]:
    """記録を読む。形が違う・読めないときは RepairError（使った額が分からないので呼ばない）。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise RepairError(f"Claude API の使用額の記録が読めない: {e}") from e
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise RepairError(f"Claude API の使用額の記録が JSON でない: {e}") from e
    if not isinstance(data, dict):
        raise RepairError("Claude API の使用額の記録の形が違う（月ごとの表でない）")
    for month, m in data.items():
        if not isinstance(m, dict) or not _finite(m.get("usd")) or not isinstance(m.get("calls"), list):
            raise RepairError(f"Claude API の使用額の記録の {month} の形が違う")
    return data


def _write(path: Path, ledger: dict[str, Any]) -> None:
    try:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        raise RepairError(f"Claude API の使用額の記録を書けない: {e}") from e


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    """記録の読み書きを 1 つずつにする（別のプロセスが書いている間は待つ）。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path.with_name(path.name + ".lock"), "a+")  # noqa: SIM115（flock の間だけ開いておく）
    except OSError as e:
        raise RepairError(f"Claude API の使用額の記録を開けない: {e}") from e
    with fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _reserve(path: Path, month: str, entry: dict[str, Any]) -> float:
    """最悪の額を予約として書く。上限（MONTHLY_CAP_USD。None なら無い）を超えるなら書かずに RepairError。書いた後の今月の合計を返す。"""
    with _locked(path):
        ledger = _load(path)
        m = ledger.setdefault(month, {"usd": 0.0, "calls": []})
        spent = float(m["usd"])
        if MONTHLY_CAP_USD is not None and spent + float(entry["usd"]) > MONTHLY_CAP_USD:
            raise RepairError(
                f"Claude API の今月の上限（${MONTHLY_CAP_USD:g}）に届くので呼ばない（今月 ${spent:.2f}・この 1 回は最大 ${entry['usd']:.2f}）")
        m["usd"] = round(spent + float(entry["usd"]), 6)
        m["calls"].append(entry)
        _write(path, ledger)
        return float(m["usd"])


def _settle(path: Path, month: str, rid: str, actual: dict[str, Any]) -> float:
    """予約を実際の額に置き換える。予約が見つからないときは実際の額を足す。置き換えた後の今月の合計を返す。"""
    with _locked(path):
        ledger = _load(path)
        m = ledger.setdefault(month, {"usd": 0.0, "calls": []})
        old = next((c for c in m["calls"] if isinstance(c, dict) and c.get("id") == rid), None)
        before = float(old["usd"]) if old is not None and _finite(old.get("usd")) else 0.0
        if old is None:
            old = {"id": rid}
            m["calls"].append(old)
        old.update(actual)
        old.pop("reserved", None)
        m["usd"] = round(max(0.0, float(m["usd"]) - before + float(actual["usd"])), 6)
        _write(path, ledger)
        return float(m["usd"])


def _cap_note() -> str:
    return f" / ${MONTHLY_CAP_USD:g}" if MONTHLY_CAP_USD is not None else ""


CREDIT_LOW = "Claude API のクレジットが足りない（Max プランの月の分と買った分を使い切った。翌月のクレジットが入るまで呼べない。自動では課金されない）"


def total(costs: list[str]) -> str:
    """何回かに分けた額の文（_usage_note・usage_note）を合わせて 1 行にする。「今月」は最後の回のもの。"""
    paid = [(c, m) for c in costs if (m := re.search(r"\$([\d.]+)(?=・)", c))]
    if not paid:
        return ""
    last, m = paid[-1]
    return f"{last[:m.start(1)]}{sum(float(x.group(1)) for _, x in paid):.2f}{last[m.end(1):]}"


def _credit_exhausted(e: Exception) -> bool:
    """API のクレジットが尽きた断り（402 billing_error か、400 の「credit balance is too low」）。生成は始まっていない。"""
    return getattr(e, "status_code", None) == 402 or "credit balance is too low" in str(e).lower()


def _within(seconds: float, fn: Callable[[], Any]) -> Any:
    """fn の答えを seconds 秒だけ待つ。過ぎたら TimeoutError（走っている分は裏に残り、プロセスが終われば消える）。
    SDK の timeout は「次の 1 バイトを待つ時間」で、少しずつ届く間は全体の時間を縛れないため。"""
    box: queue.Queue[tuple[Any, BaseException | None]] = queue.Queue(1)

    def work() -> None:
        try:
            box.put((fn(), None))
        except BaseException as e:  # 呼んだ側のスレッドで投げ直す
            box.put((None, e))

    threading.Thread(target=work, daemon=True).start()
    try:
        value, error = box.get(timeout=seconds)
    except queue.Empty:
        raise TimeoutError from None
    if error is not None:
        raise error
    return value


def ask(system: str, user: str, *, label: str, key: str | None,
        client_factory: Callable[..., Any] | None = None, usage_file: Path | None = None,
        now: datetime | None = None, schema: dict[str, Any] = SCHEMA, done: str = "書いた",
        timeout_s: float = TIMEOUT_S, effort: str = EFFORT) -> dict:
    """Claude API に 1 回だけ聞き、schema の形の答え（既定はレシピ案 {"recipe_yaml", "note"}）に "_usage_note" と "_model" を足して返す。
    _usage_note は通知と PR に出す 1 行（モデル・その回の額・今月の合計。上限を置いたときは上限も）、_model は答えたモデル。"""
    if not key:
        raise RepairError(f"Claude API の鍵が無い（Keychain の {KEYCHAIN_SERVICE}）")
    now = now or datetime.now()
    month = now.strftime("%Y-%m")
    path = usage_file or USAGE_FILE
    rid = uuid.uuid4().hex
    worst = worst_case_usd(system, user)
    at = now.isoformat(timespec="seconds")
    # 1. 最悪の額を予約（上限を超える・記録を書けないなら、ここで止まって呼ばない）
    reserved = _reserve(path, month, {"id": rid, "at": at, "label": label, "model": MODEL, "effort": effort, "stop": "reserved", "usd": worst,
                                      "reserved": True})

    import anthropic

    client = (client_factory or _anthropic_client)(api_key=key, max_retries=MAX_RETRIES, timeout=timeout_s)

    def call() -> Any:
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            betas=[FALLBACK_BETA],
            fallbacks=[{"model": FALLBACK_MODEL}],
        ) as stream:
            return stream.get_final_message()

    try:
        msg = _within(timeout_s, call)
    except TimeoutError as e:
        raise PaidRepairError(f"Claude API の答えが時間切れ（{timeout_s / 60:g} 分。最悪の額 ${worst:.2f} で数える）",
                              usage_note=f"Claude API（{MODEL}）の額 ${worst:.2f}・今月 ${reserved:.2f}{_cap_note()}") from e
    except (anthropic.BadRequestError, anthropic.AuthenticationError, anthropic.PermissionDeniedError,
            anthropic.NotFoundError, anthropic.RateLimitError) as e:
        # 受け付けの段階で断られた（生成は始まっていない）ので予約を 0 に戻す。戻せなければ最悪の額のまま
        try:
            _settle(path, month, rid, {"stop": f"error {type(e).__name__}", "usd": 0.0})
        except RepairError as e2:
            log.warning("%s: Claude API の予約を戻せない（最悪の額のまま残す）: %s", label, e2)
        if _credit_exhausted(e):
            raise RepairError(CREDIT_LOW) from e
        raise RepairError(f"Claude API に問い合わせられない: {type(e).__name__}: {str(e)[:200]}") from e
    except anthropic.APIStatusError as e:
        if _credit_exhausted(e):   # 402 billing_error（SDK に専用の型が無い）。生成は始まっていないので予約を 0 に戻す
            try:
                _settle(path, month, rid, {"stop": "error billing", "usd": 0.0})
            except RepairError as e2:
                log.warning("%s: Claude API の予約を戻せない（最悪の額のまま残す）: %s", label, e2)
            raise RepairError(CREDIT_LOW) from e
        raise RepairError(f"Claude API の問い合わせが途中で止まった（最悪の額 ${worst:.2f} で数える）: "
                          f"{type(e).__name__}: {str(e)[:200]}") from e
    except anthropic.APIError as e:
        # 途中で切れた・時間切れなど。課金されたかもしれないので最悪の額の予約を残す
        raise RepairError(f"Claude API の問い合わせが途中で止まった（最悪の額 ${worst:.2f} で数える）: "
                          f"{type(e).__name__}: {str(e)[:200]}") from e

    usd, model, (inp, out, cw, cr) = _cost(msg)
    # iteration の type と model を収集ログに残す（断られてやり直した回の本物の形は未確認。起きた日にここで確かめる）
    log.info("%s: Claude API の usage.iterations: %s", label,
             [(getattr(i, "type", None), getattr(i, "model", None)) for i in _iterations(msg)])
    try:
        total = _settle(path, month, rid, {
            "model": model, "stop": msg.stop_reason, "input_tokens": inp, "output_tokens": out,
            "cache_write": cw, "cache_read": cr, "usd": usd,
        })
        month_note = f"今月 ${total:.2f}{_cap_note()}"
    except RepairError as e:
        log.warning("%s: Claude API の使用額を記録し直せない（最悪の額 $%.2f のまま残す）: %s", label, worst, e)
        month_note = f"記録は最悪の額 ${worst:.2f} のまま{_cap_note()}"
    paid = f"Claude API（{model}）の額 ${usd:.2f}・{month_note}"   # 案にならなかった回の通知の 1 行
    if msg.stop_reason == "refusal":
        category = getattr(getattr(msg, "stop_details", None), "category", None)
        retried = any(getattr(i, "type", "") == "fallback_message" for i in _iterations(msg))
        raise PaidRepairError(f"Claude API が断った（{category or '理由なし'}"
                              + (f"。{FALLBACK_MODEL} でも断られた）" if retried else "）"), usage_note=paid)
    if msg.stop_reason == "max_tokens":
        raise PaidRepairError(f"Claude API の返答が上限（{MAX_TOKENS:,} トークン）で切れた", usage_note=paid)
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text" and getattr(b, "text", "")), None)
    if not text:
        raise PaidRepairError("Claude API の返答に本文が無い", usage_note=paid)
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as e:
        raise PaidRepairError(f"Claude API の返答が JSON でない: {text[:200]}", usage_note=paid) from e
    if not isinstance(answer, dict):
        raise PaidRepairError("Claude API の返答が JSON オブジェクトでない", usage_note=paid)
    clean: dict[str, Any] = json.loads(json.dumps(answer, ensure_ascii=False).encode("utf-8", "replace"))   # 絵文字の半分だけの字は、どのファイルにも書けない
    clean["_usage_note"] = f"Claude API（{model}）で{done}（${usd:.2f}・{month_note}）"
    clean["_model"] = model
    return clean
