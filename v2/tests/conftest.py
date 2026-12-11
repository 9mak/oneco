import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _no_real_claude_api(monkeypatch):
    """試験から本物の Claude API（Keychain の鍵・課金）に届かないように、夜の収集の切り替えを外しておく（2026-12-11）。"""
    monkeypatch.delenv("ONECO_CLAUDE_FALLBACK", raising=False)
