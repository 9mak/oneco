"""W006 手放しの掲示板 2 つをリンクのみで台帳に足す（POLICY.md 方針 41・68。2026-12-08）。

- 高知県中央・中村小動物管理センター アニマルステーションの「猫を譲りたい人」「犬を譲りたい人」（kochi_apc-7・-8）
- 熊本市動物愛護センターの「市民から譲渡する動物」（city_kumamoto-8）
どれも写真も文字も載せない（mode: link_only・photo: "no"）。電話と所在地は、そのページのフッターに書いてあるものだけ。
"""

from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
RAW = {d["slug"]: d for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

KOCHI_ADDR = "〒780-8021 高知県高知市孕東町56-2（高知県中央小動物管理センター。中村小動物管理センターは別所在地）"
EXPECT = {
    "kochi_apc-7": ("https://kochi-apc.com/category/yuzuru-neko/", "cat", "088-831-7939", KOCHI_ADDR, "operator"),
    "kochi_apc-8": ("https://kochi-apc.com/category/yuzuru-inu/", "dog", "088-831-7939", KOCHI_ADDR, "operator"),
    "city_kumamoto-8": ("https://www.city.kumamoto.jp/doubutuaigo/list03642.html", "mixed", "096-380-2153",
                        "〒861-8045 熊本市東区小山2丁目11-1", "facility"),
}


@pytest.mark.parametrize("slug", list(EXPECT))
def test_board_is_link_only_with_page_facts(slug: str) -> None:
    url, species, phone, address, scope = EXPECT[slug]
    s = SOURCES[slug]
    assert (s.mode, s.photo, s.enabled, s.kind, s.species) == ("link_only", "no", True, "adoption", species)
    assert s.url == url and s.phone == phone and s.address == address and s.contact_scope == scope
    assert s.verified_phone_url == url and s.verified_address_url == url and s.verified_at == "2026-12-08"
    note = RAW[slug]["note"]
    assert "リンクのみ（POLICY.md 方針 41）" in note and "写真も文字も載せない" in note


@pytest.mark.parametrize("slug", list(EXPECT))
def test_board_does_not_fetch(slug: str) -> None:
    class NoFetch:
        def get(self, *a: object, **k: object) -> None:
            raise AssertionError("link_only のページを取得しようとした")

    assert collect_one(SOURCES[slug], NoFetch()).status == "link_only"  # type: ignore[arg-type]


def test_kochi_notes_keep_the_split_from_the_rescue_boards() -> None:
    for slug in ("kochi_apc-7", "kochi_apc-8"):
        n = RAW[slug]["note"]
        assert "kochi_apc-5" in n and "kochi_apc-6" in n and "方針 7" in n
    assert "2026-12-08" in RAW["kochi_apc-7"]["note"] and "08H01" in RAW["kochi_apc-7"]["note"] and "08J05" in RAW["kochi_apc-7"]["note"]


def test_kumamoto_note_records_the_evidence_and_the_policy_choice() -> None:
    n = RAW["city_kumamoto-8"]["note"]
    for w in ("list03642", "list03641", "list03643", "方針 68", "市民からの譲渡", "譲渡動物登録", "記事が 1 件も無い"):
        assert w in n, w


def test_neighbours_are_untouched() -> None:
    for slug in ("kochi_apc-3", "kochi_apc-4", "kochi_apc-5", "kochi_apc-6"):
        assert SOURCES[slug].mode == "recipe"
    for slug in ("city_kumamoto-1", "city_kumamoto-6", "city_kumamoto-7"):
        assert SOURCES[slug].mode == "recipe"
