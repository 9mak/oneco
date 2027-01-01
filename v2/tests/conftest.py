import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _no_real_claude_api(monkeypatch):
    """試験から本物の Claude API（Keychain の鍵・課金）に届かないようにする（2026-12-11。12-13 に夜の AI 修復を Claude API に替えた）。

    - 夜の収集が repair に渡す AI（claude_fallback.default_ask）は None にする。夜の収集の流れ（呼ぶ・呼ばない・記録・隔離）の
      試験は、これまでどおり agy の偽物（ai_repair.ask_agy の差し替え）で試す。Claude API の使われ方の試験は偽物を渡す。
    - 「いま載せるべき子がいるか」の問い（night_ask.default_question。W006 T704）も None にする。None の晩は聞かず、今までどおり修復だけを呼ぶ。
    - その晩に載せるための直し（night_fix.default_fix。W006 T704）も None にする。None の晩は直さず、今までどおり修復だけを呼ぶ。
    - Keychain の鍵は読めないことにする（default_ask を本物に戻した試験でも、本物の鍵で API を呼ばない）。
    """
    from collector import claude_fallback

    monkeypatch.setattr(claude_fallback, "default_ask", lambda: None)
    monkeypatch.setattr(claude_fallback, "keychain_key", lambda: None)
    try:
        from collector import night_ask, night_fix
    except ModuleNotFoundError:   # CI の pii-scan は httpx などを入れずに、収集を動かさない試験だけを走らせる
        return
    monkeypatch.setattr(night_ask, "default_question", lambda: None)
    monkeypatch.setattr(night_fix, "default_fix", lambda: None)
