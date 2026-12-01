"""T660: 仙台市アニパル（city_sendai-1〜-3）を photo: ok・license: cc-by-4.0 にして写真を出す。

11/25 に仙台市動物管理センターから「CC BY に基づく条件つきで可」の返事があり、11/30 に子のページと情報源の一覧に
出典と CC BY 4.0 の表示を入れた。仕組みは別の PR（試験は test_photo_license_sendai_20261130.py）。
12/1 に同センターから、仙台市 HP の明記と該当ページのリンクがあれば CC BY のライセンス表示やリンク表示は求めない、
リンクは続けてほしいと返事が来た（子のページの写真の下の出典の行はそのまま出す）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
SENDAI = ["city_sendai-1", "city_sendai-2", "city_sendai-3"]


@pytest.mark.parametrize("slug", SENDAI)
def test_real_registry_sendai_photo_ok_with_cc_by(slug: str):
    s = {x.slug: x for x in load_sources()}[slug]
    assert (s.photo, s.license, s.attribution, s.enabled) == ("ok", "cc-by-4.0", "仙台市", True)
    raw = {d["slug"]: d for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
    note = raw[slug]["note"]
    assert "2026-11-25" in note and "CC BY" in note and "返事" in note and "2026-11-30" in note and "2026-12-01" in note
    assert "pending" not in note
