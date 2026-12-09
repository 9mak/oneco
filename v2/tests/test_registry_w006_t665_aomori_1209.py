"""W006 T665（2026-12-09）: 青森県動物愛護センターの「譲渡犬」「譲渡ネコ」のページを、リンクのみで台帳に足す。ネットワークなし。

台帳には同じサイトの収容情報（aomori_animal）だけがあり、「譲渡」（adopt.html）から入る飼い主さん募集の犬・猫のページが無かった
（2026-12-08 に 12/11 の追伸の準備で見つかった掲載漏れの候補）。2026-12-09 の実ページは、譲渡犬 5 頭（うち決まった子 2）・
譲渡ネコ 13 頭（うち決まった子 8・譲渡の延期 1）。
1 頭ずつ読まない理由: 1 頭の箱（div.box_insta_2cols）にあるのは Instagram の埋め込みと、愛称・種類・毛色・性別・体格・備考の表だけで、
写真の URL・管理番号・収容日・個体ページのどれも無い。読み取りは、このどれかがある行だけを動物とみなす（v2/docs/RECIPE.md
「動物とみなす条件」）ので、1 頭も通らない。この掲載元だけの読み方の例外は足さず（POLICY.md 方針 68）、情報源の一覧に
ページへのリンクを載せる（link_only）。写真は県の返事待ちのまま（pending）。電話・所在地は同じページのフッター。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}

PAGES = {
    "aomori_animal-2": ("dog", "譲渡犬", "http://www.aomori-animal.jp/adopt_dog.html"),
    "aomori_animal-3": ("cat", "譲渡ネコ", "http://www.aomori-animal.jp/adopt_cat.html"),
}


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


@pytest.mark.parametrize("slug", list(PAGES))
def test_adopt_pages_are_link_only(slug: str) -> None:
    species, label, url = PAGES[slug]
    s = SOURCES[slug]
    assert (s.name, s.municipality, s.prefecture) == (f"青森県動物愛護センター（{label}）", "青森県動物愛護センター", "青森県")
    assert s.url == url
    assert (s.kind, s.species, s.mode, s.enabled, s.photo) == ("adoption", species, "link_only", True, "pending")
    assert (s.phone, s.address) == ("017-726-6100", "青森市大字宮田字玉水119-1")
    assert s.link_site == "青森県動物愛護センター"
    note = str(RAW[slug].get("note") or "")
    assert "方針 68" in note and "動物とみなす" in note
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_the_shelter_page_is_unchanged() -> None:
    s = SOURCES["aomori_animal"]
    assert (s.mode, s.kind, s.url) == ("recipe", "sheltered", "http://www.aomori-animal.jp/01_MAIGO/Shuyo.html")
