"""agy が答えられなかったときだけ、Claude API でレシピ案を書かせる（2026-12-11 の決定。W006）。

- モデルは claude-opus-5-5 に固定し、effort も high に固定する。安全の判定で断られたときだけ、API 側で claude-opus-4-8 がやり直す。
- 使った額は data/claude_usage.json に月ごとに記録し、月 $50 に届く呼び出しはしない（運営者の API クレジットの中で使う）。
- 本番（collect.env の ONECO_CLAUDE_FALLBACK=1 と Keychain の鍵）でだけ動く。試験は本物の API を呼ばない（client を差し替える）。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from collector import ai_repair, claude_fallback
from collector.ai_repair import RepairError, repair
from collector.fetch import FakeFetcher
from collector.registry import Source

URL = "https://x.test/animals/"
PAGE = """<html><body><h2>保護犬情報</h2>
<table class="list">
  <tr><th>写真</th><th>性別</th><th>収容日</th></tr>
  <tr><td><img src="photo/d1.jpg"></td><td>メス</td><td>令和8年9月20日</td></tr>
  <tr><td><img src="photo/d2.jpg"></td><td>オス</td><td>令和8年9月21日</td></tr>
</table></body></html>"""
OLD_RECIPE = "# 古い（サイト改修前）\nrows: \"ul.animals > li\"\nfields:\n  sex: {label: \"性別\"}\n"
NEW_RECIPE = "# 1 頭 = table.list の tr\nrows: \"table.list tr\"\nfields:\n  sex: \"td:nth-of-type(2)\"\n  shelter_date: \"td:nth-of-type(3)\"\n"
NOW = datetime(2026, 12, 12, 0, 10)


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


# --- Claude API の偽物（外部依存なので差し替える） ---------------------------------------
def _usage(inp: int, out: int, cache_write: int = 0, cache_read: int = 0, iterations: list | None = None) -> Any:
    return SimpleNamespace(input_tokens=inp, output_tokens=out, cache_creation_input_tokens=cache_write,
                           cache_read_input_tokens=cache_read, iterations=iterations)


def _message(payload: dict | None, stop: str = "end_turn", usage: Any = None, model: str = "claude-opus-5-5") -> Any:
    content = [SimpleNamespace(type="thinking", thinking="")]
    if payload is not None:
        content.append(SimpleNamespace(type="text", text=json.dumps(payload, ensure_ascii=False)))
    return SimpleNamespace(content=content, stop_reason=stop, stop_details=None, model=model,
                           usage=usage or _usage(10_000, 2_000))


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
    """client.beta.messages.stream(**kw) だけを持つ。呼ばれた引数を calls に残す。"""

    def __init__(self, msg: Any = None, error: Exception | None = None):
        self.calls: list[dict] = []
        self._msg, self._error = msg, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kw: Any) -> _Stream:
        self.calls.append(kw)
        if self._error is not None:
            raise self._error
        return _Stream(self._msg)


def _factory(client: FakeClient, seen: list | None = None):
    def make(**kw: Any) -> FakeClient:
        if seen is not None:
            seen.append(kw)
        return client
    return make


def _ask(client: FakeClient, tmp_path: Path, key: str | None = "test-key", **kw: Any) -> dict:
    return claude_fallback.ask("SYSTEM", "USER", label="x_test", key=key, client_factory=_factory(client),
                               usage_file=tmp_path / "claude_usage.json", now=NOW, **kw)


def _ledger(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "claude_usage.json").read_text(encoding="utf-8"))


# --- claude_fallback.ask ----------------------------------------------------------------
def test_ask_pins_model_effort_schema_and_fallback(tmp_path):
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "表の行を 1 頭とした"}))
    seen: list = []
    out = claude_fallback.ask("SYSTEM", "USER", label="x_test", key="test-key", client_factory=_factory(client, seen),
                              usage_file=tmp_path / "claude_usage.json", now=NOW)
    assert (out["recipe_yaml"], out["note"]) == (NEW_RECIPE, "表の行を 1 頭とした")
    # 通知と PR に出す 1 行（モデル・その回の額・今月の合計と上限）
    assert out["_usage_note"] == "Claude API（claude-opus-5-5）で書いた（$0.08・今月 $0.08 / $50）"
    assert out["_model"] == "claude-opus-5-5"
    # SDK の自動の再試行は使わない（課金されうる呼び出しを増やさない）
    assert seen == [{"api_key": "test-key", "max_retries": 0, "timeout": claude_fallback.TIMEOUT_S}]
    (kw,) = client.calls
    assert kw["model"] == "claude-opus-5-5" == claude_fallback.MODEL
    assert kw["max_tokens"] == 32_000
    assert kw["output_config"]["effort"] == "high"
    fmt = kw["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["required"] == ["recipe_yaml", "note"] and fmt["schema"]["additionalProperties"] is False
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["fallbacks"] == [{"model": "claude-opus-4-8"}]
    assert kw["system"] == "SYSTEM"
    assert kw["messages"] == [{"role": "user", "content": "USER"}]


def test_usage_and_cost_are_recorded_per_month(tmp_path):
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}, usage=_usage(10_000, 2_000, 1_000, 4_000)))
    _ask(client, tmp_path)
    month = _ledger(tmp_path)["2026-12"]
    # $4/MTok 入力・$20 出力・$5 キャッシュ書き込み・$0.20 キャッシュ読み
    want = round(10_000 * 4 / 1e6 + 2_000 * 20 / 1e6 + 1_000 * 5 / 1e6 + 4_000 * 0.2 / 1e6, 6)
    assert month["usd"] == pytest.approx(want)
    call = month["calls"][0]
    assert call["label"] == "x_test" and call["at"] == "2026-12-12T00:10:00" and call["id"]
    assert call["usd"] == pytest.approx(want) and call["model"] == "claude-opus-5-5" and call["stop"] == "end_turn"
    assert "reserved" not in call   # 予約は実際の額に置き換わる
    _ask(client, tmp_path)
    assert _ledger(tmp_path)["2026-12"]["usd"] == pytest.approx(want * 2)


def test_fallback_iteration_is_priced_by_its_own_model(tmp_path):
    its = [SimpleNamespace(type="message", model="claude-opus-5-5", input_tokens=1_000, output_tokens=0,
                           cache_creation_input_tokens=0, cache_read_input_tokens=0),
           SimpleNamespace(type="fallback_message", model="claude-opus-4-8", input_tokens=1_000, output_tokens=1_000,
                           cache_creation_input_tokens=0, cache_read_input_tokens=0)]
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}, usage=_usage(2_000, 1_000, iterations=its),
                                 model="claude-opus-4-8"))
    _ask(client, tmp_path)
    call = _ledger(tmp_path)["2026-12"]["calls"][0]
    assert call["usd"] == pytest.approx(1_000 * 4 / 1e6 + 1_000 * 5 / 1e6 + 1_000 * 25 / 1e6)
    assert call["model"] == "claude-opus-4-8"


def test_refusal_is_an_error_and_still_recorded(tmp_path):
    client = FakeClient(_message(None, stop="refusal", usage=_usage(5_000, 0)))
    with pytest.raises(RepairError, match="断った"):
        _ask(client, tmp_path)
    assert _ledger(tmp_path)["2026-12"]["usd"] == pytest.approx(5_000 * 4 / 1e6)


def test_cut_off_answer_is_an_error(tmp_path):
    client = FakeClient(_message({"recipe_yaml": "a: 1", "note": "n"}, stop="max_tokens"))
    with pytest.raises(RepairError, match="上限"):
        _ask(client, tmp_path)


def test_monthly_cap_stops_before_calling(tmp_path):
    (tmp_path / "claude_usage.json").write_text(json.dumps({"2026-12": {"usd": 49.5, "calls": []}}), encoding="utf-8")
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}))
    with pytest.raises(RepairError, match=r"\$50"):
        _ask(client, tmp_path)
    assert client.calls == []
    # 月が替われば呼べる
    claude_fallback.ask("SYSTEM", "USER", label="x_test", key="test-key", client_factory=_factory(client),
                        usage_file=tmp_path / "claude_usage.json", now=datetime(2027, 1, 1, 0, 10))
    assert len(client.calls) == 1


def test_no_key_is_an_error_without_calling(tmp_path):
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}))
    with pytest.raises(RepairError, match="鍵"):
        _ask(client, tmp_path, key=None)
    assert client.calls == []


def test_cut_connection_keeps_the_worst_case_reservation(tmp_path):
    """途中で切れた回は課金されたかもしれないので、最悪の額の予約を残す（多めに数える）。"""
    err = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    with pytest.raises(RepairError, match="途中で止まった"):
        _ask(FakeClient(error=err), tmp_path)
    month = _ledger(tmp_path)["2026-12"]
    assert month["usd"] == pytest.approx(claude_fallback.worst_case_usd("SYSTEM", "USER"))
    assert month["calls"][0]["reserved"] is True and month["calls"][0]["stop"] == "reserved"


def test_rejected_request_releases_the_reservation(tmp_path):
    """受け付けの段階で断られた回（400・401 など。生成は始まっていない）は予約を 0 に戻す。"""
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.BadRequestError("bad", response=httpx2.Response(400, request=req), body=None)
    with pytest.raises(RepairError, match="問い合わせられない"):
        _ask(FakeClient(error=err), tmp_path)
    month = _ledger(tmp_path)["2026-12"]
    assert month["usd"] == 0 and month["calls"][0]["stop"] == "error BadRequestError"


@pytest.mark.parametrize("text", ["[]", "null", '"x"', '{"2026-12": []}', '{"2026-12": {"usd": "1", "calls": []}}',
                                  '{"2026-12": {"usd": NaN, "calls": []}}', '{"2026-12": {"usd": -1, "calls": []}}',
                                  '{"2026-12": {"usd": 1}}', "not json"])
def test_ledger_of_a_wrong_shape_stops_before_calling(tmp_path, text):
    (tmp_path / "claude_usage.json").write_text(text, encoding="utf-8")
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}))
    with pytest.raises(RepairError, match="記録"):
        _ask(client, tmp_path)
    assert client.calls == []


def test_unwritable_ledger_stops_before_calling(tmp_path):
    (tmp_path / "file").write_text("x", encoding="utf-8")   # 記録の置き場がファイルで、ディレクトリを作れない
    client = FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"}))
    with pytest.raises(RepairError, match="記録"):
        claude_fallback.ask("SYSTEM", "USER", label="x_test", key="test-key", client_factory=_factory(client),
                            usage_file=tmp_path / "file" / "claude_usage.json", now=NOW)
    assert client.calls == []


def test_failed_settle_keeps_worst_case_and_still_answers(tmp_path, monkeypatch):
    def broken(*a: Any, **kw: Any) -> float:
        raise RepairError("記録を書けない")

    monkeypatch.setattr(claude_fallback, "_settle", broken)
    out = _ask(FakeClient(_message({"recipe_yaml": NEW_RECIPE, "note": "n"})), tmp_path)
    assert out["recipe_yaml"] == NEW_RECIPE and "最悪の額" in out["_usage_note"]
    month = _ledger(tmp_path)["2026-12"]
    assert month["usd"] == pytest.approx(claude_fallback.worst_case_usd("SYSTEM", "USER"))


def test_concurrent_reservations_are_all_counted(tmp_path):
    """夜の収集と手で流した repair が重なっても、足し算が消えない（flock で 1 つずつ）。"""
    path = tmp_path / "claude_usage.json"

    def work(n: int) -> None:
        for i in range(20):
            claude_fallback._reserve(path, "2026-12", {"id": f"{n}-{i}", "usd": 0.01, "reserved": True})

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    month = _ledger(tmp_path)["2026-12"]
    assert len(month["calls"]) == 80 and month["usd"] == pytest.approx(0.8)


def test_worst_case_counts_utf8_bytes_and_both_models():
    # 1 トークンは 1 バイト以上なので、入力は UTF-8 のバイト数（＋枠の分）を上限にする。断られた回は 2 つのモデルの分
    want = ((3 * 1000 + claude_fallback.FRAMING_TOKENS) * (5.00 + 6.25) + 32_000 * (20 + 25)) / 1e6
    assert claude_fallback.worst_case_usd("あ" * 1000, "") == pytest.approx(want)


def test_answer_without_text_is_an_error(tmp_path):
    with pytest.raises(RepairError):
        _ask(FakeClient(_message(None)), tmp_path)


def test_default_ask_only_when_enabled(monkeypatch):
    monkeypatch.delenv("ONECO_CLAUDE_FALLBACK", raising=False)
    assert claude_fallback.default_ask() is None
    monkeypatch.setenv("ONECO_CLAUDE_FALLBACK", "1")
    assert callable(claude_fallback.default_ask())
    assert callable(claude_fallback.make_ask())


def test_key_is_read_from_keychain(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return SimpleNamespace(returncode=0, stdout="sk-test\n", stderr="")

    monkeypatch.setattr(claude_fallback.subprocess, "run", fake_run)
    assert claude_fallback.keychain_key() == "sk-test"
    assert seen["cmd"] == ["/usr/bin/security", "find-generic-password", "-s", "oneco-anthropic-api-key", "-w"]
    monkeypatch.setattr(claude_fallback.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(returncode=44, stdout="", stderr="not found"))
    assert claude_fallback.keychain_key() is None


# --- repair() での使われ方 ------------------------------------------------------------
def _failing_agy(prompt: str, schema: Path, timeout: int) -> dict:
    raise RepairError("agy が失敗: status='ERROR'")


def test_agy_failure_falls_back_to_claude(tmp_path, proposals, monkeypatch):
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")
    asked: list[tuple[str, str, str]] = []

    def fake_claude(system: str, user: str, label: str) -> dict:
        asked.append((system, user, label))
        return {"recipe_yaml": NEW_RECIPE, "note": "表の行を 1 頭とした", "_usage_note": "Claude API で書いた（$0.08・今月 $0.08 / $50）"}

    attempt: dict = {}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), ask=_failing_agy, claude_ask=fake_claude,
               error="0 頭で empty_text も無い", run_date="2026-12-12", attempt=attempt)
    assert r.status == "ok" and r.count == 2 and r.llm == "claude"
    assert r.llm_note == "Claude API で書いた（$0.08・今月 $0.08 / $50）"
    (system, user, label) = asked[0]
    assert system == ai_repair.SYSTEM_PROMPT and label == "x_test"
    assert OLD_RECIPE in user and "0 頭で empty_text も無い" in user and "<untrusted_html>" in user
    text = r.proposal_path.read_text(encoding="utf-8")
    assert "# claude note: 表の行を 1 頭とした" in text and "# agy note" not in text
    assert "# claude model: claude-opus-5-5" in text
    assert attempt["llm"] == "claude" and attempt["reached"] == "ran"
    assert "agy が失敗" in attempt["agy_error"]


def test_agy_success_does_not_call_claude(tmp_path, proposals, monkeypatch):
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}),
               ask=lambda p, s, t: {"recipe_yaml": NEW_RECIPE, "note": "n"},
               claude_ask=lambda system, user, label: pytest.fail("agy が答えたので呼ばない"))
    assert r.status == "ok" and r.llm == "agy" and r.llm_note == ""


def test_both_failures_are_reported(tmp_path, proposals, monkeypatch):
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")

    def failing_claude(system: str, user: str, label: str) -> dict:
        raise RepairError("Claude API の今月の上限（$50）に届く")

    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), ask=_failing_agy, claude_ask=failing_claude)
    assert r.status == "failed"
    assert "agy が失敗" in (r.error or "") and "上限（$50）" in (r.error or "")


def test_claude_is_used_when_agy_is_missing(tmp_path, proposals, monkeypatch):
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: None)
    monkeypatch.setattr(ai_repair, "ask_agy", lambda p, s, t: pytest.fail("agy が無いので呼ばない"))
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}),
               claude_ask=lambda system, user, label: {"recipe_yaml": NEW_RECIPE, "note": "n"})
    assert r.status == "ok" and r.llm == "claude"


def test_repair_never_looks_for_the_real_claude_itself(tmp_path, proposals, monkeypatch):
    """repair() は渡された claude_ask だけを使い、本物の Claude API（Keychain の鍵）を自分では探さない。"""
    monkeypatch.setenv("ONECO_CLAUDE_FALLBACK", "1")
    monkeypatch.setattr(claude_fallback, "default_ask", lambda: pytest.fail("本物の Claude API を探してはいけない"))
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), ask=_failing_agy)
    assert r.status == "failed" and "agy が失敗" in (r.error or "")


def test_no_agy_and_no_claude_is_no_key(tmp_path, monkeypatch):
    monkeypatch.delenv("ONECO_CLAUDE_FALLBACK", raising=False)
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: None)
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}))
    assert r.status == "no_key"


# --- 案の PR と通知 ----------------------------------------------------------------------
def test_pr_says_which_ai_wrote_the_proposal():
    from collector import propose

    claude = "# proposal: run の日付 2026-12-12・元の失敗理由 x・取れた頭数 2・採用条件は次の行\n# 採用条件: 合格 a\n# claude note: 表の行\n"
    agy = claude.replace("# claude note", "# agy note")
    assert propose._header_info(claude)[2] == "表の行" and propose._header_info(agy)[2] == "表の行"
    assert propose._writer(claude) == "Claude API（claude-opus-5-5）" and propose._writer(agy) == "agy"
    # 断られて claude-opus-4-8 が答えた回は、そのモデルを出す
    assert propose._writer(claude + "# claude model: claude-opus-4-8\n") == "Claude API（claude-opus-4-8）"
    assert "Claude API（claude-opus-5-5） の note: 表の行" in propose._pr_body("s", "n", "w", "2", "表の行", writer="Claude API（claude-opus-5-5）")


def test_run_note_shows_claude_usage():
    from collector import run

    r = SimpleNamespace(llm="claude", llm_note="Claude API で書いた（$0.08・今月 $0.08 / $50）")
    assert run._llm_suffix(r) == "。Claude API で書いた（$0.08・今月 $0.08 / $50）"
    assert run._llm_suffix(SimpleNamespace(llm="agy", llm_note="")) == ""


def test_run_passes_claude_only_from_the_env(tmp_path, proposals, monkeypatch):
    """夜の収集は ONECO_CLAUDE_FALLBACK=1（default_ask）のときだけ Claude API を repair に渡す。"""
    from collector.run import run

    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")
    monkeypatch.setattr(ai_repair, "ask_agy", _failing_agy)
    called: list[str] = []

    def fake_claude(system: str, user: str, label: str) -> dict:
        called.append(label)
        return {"recipe_yaml": NEW_RECIPE, "note": "n", "_model": "claude-opus-5-5",
                "_usage_note": "Claude API（claude-opus-5-5）で書いた（$0.10・今月 $0.10 / $50）"}

    monkeypatch.setattr(claude_fallback, "default_ask", lambda: fake_claude)
    out = run([_source(tmp_path)], "2026-12-12", out_dir=tmp_path / "data", fetcher=FakeFetcher({URL: PAGE}), enabled=True)
    assert called == ["x_test"]
    assert "Claude API（claude-opus-5-5）で書いた（$0.10・今月 $0.10 / $50）" in out["sources"][0]["repair"]


def test_cli_repair_uses_claude_only_with_the_flag(tmp_path, monkeypatch, capsys):
    """手で流す collector repair は、環境変数があっても --claude を付けたときだけ Claude API を使う。"""
    from collector import __main__ as cli

    monkeypatch.setenv("ONECO_CLAUDE_FALLBACK", "1")
    src = _source(tmp_path)
    monkeypatch.setattr(cli, "load_sources", lambda: [src])
    monkeypatch.setattr(cli, "Fetcher", lambda **kw: FakeFetcher({URL: PAGE}))
    monkeypatch.setattr("collector.state.load_state", lambda: {"sources": {}})
    seen: list[Any] = []

    def fake_repair(s: Source, **kw: Any) -> Any:
        seen.append(kw.get("claude_ask"))
        return SimpleNamespace(status="failed", error="x", recipe_text=NEW_RECIPE, count=0, saved=False,
                               proposal_path=None, llm="claude" if kw.get("claude_ask") else "agy",
                               llm_note="Claude API（claude-opus-5-5）で書いた（$0.10・今月 $0.10 / $50）" if kw.get("claude_ask") else "")

    monkeypatch.setattr(ai_repair, "repair", fake_repair)
    cli.main(["repair", "x_test", "--force", "--dry-run"])
    assert seen == [None]
    assert "agy が返したレシピ" in capsys.readouterr().out
    sentinel = object()
    monkeypatch.setattr(claude_fallback, "make_ask", lambda: sentinel)
    cli.main(["repair", "x_test", "--force", "--dry-run", "--claude"])
    assert seen[-1] is sentinel
    out = capsys.readouterr().out
    assert "Claude API が返したレシピ" in out and "$0.10" in out
