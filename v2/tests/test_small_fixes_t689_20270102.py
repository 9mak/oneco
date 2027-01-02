"""小さな直し（T689。2026-12-29 の点検で見つけた分）。ネットワークなし。"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent


def _build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("oneco_site_build_t689", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _build()


def test_the_third_line_does_not_peek_out_below_a_note_cut_at_two_lines() -> None:
    # overflow: hidden は padding の外側で切る。2 行で切っても、下の padding の所に 3 行目の字の頭が見えていた（1 列表示）。
    # 余白を透明な枠線で取れば、字は 2 行目の下で切れて、大きさと背景は変わらない
    m = re.search(r"\.card-note\{([^}]*)\}", B.CSS)
    assert m
    rule = dict(d.split(":", 1) for d in m.group(1).split(";") if d)
    assert rule["-webkit-line-clamp"] == "2" and rule["overflow"] == "hidden"
    assert not [k for k in rule if k.startswith("padding")]
    assert rule["border"] == "solid transparent" and rule["border-width"] == "4px 8px"
    assert B.CSS.count("line-clamp") == 1   # 2 行で切る所はここだけ
