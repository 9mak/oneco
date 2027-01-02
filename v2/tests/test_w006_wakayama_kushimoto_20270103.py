"""W006 T672 和歌山県 新宮保健所 串本支所（pref_wakayama_shingu_kushimoto）も、案内ページのリンクから収容一覧を辿る（2027-01-03。ネットワークなし）。

今まで直接読んでいた一覧（d00156928.html）の題名は「串本支所 収容犬・猫の情報（情報なし）」で、10/04 から 91 日続けて 0 頭だった。
新宮保健所は、子のいる日は「（情報あり）」の別の URL に一覧を出し、案内ページのリンクを付け替える（2026-12-25 の直し）。串本支所の案内ページも
同じ作りなので、今のままだと子のいる日も 0 頭と出る。案内ページ「串本支所 犬・猫に関すること」の「現在、新宮保健所串本支所に収容されている
犬・猫の情報は こちら」のリンクを辿って読む。
子のいる日の URL はまだ見ていない（新宮と違って既知の 2 つに絞れない）ので、同じ置き場の一覧なら読み、作りが違えば failed にする。

fixture は 2027-01-03 に取った案内ページと「情報なし」の一覧から script・style を落としたもの。子のいる日は、新宮の「情報あり」（2026-12-25）の
ページの名前を串本支所に替えた合成。
"""

from __future__ import annotations

import sys
from pathlib import Path

from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ops"))

import verify_registry as vr

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "pref_wakayama_shingu_kushimoto"
BASE = "https://www.pref.wakayama.lg.jp/prefg/130700/kenkou"
OVERVIEW = f"{BASE}/kenkou/d00156924.html"   # 案内ページ「串本支所 犬・猫に関すること」（台帳の url）
NASHI = f"{BASE}/hukushi/eisei/d00156928.html"   # 子のいない日の一覧（情報なし）
ARI = f"{BASE}/hukushi/eisei/d00999999.html"   # 子のいる日の一覧（試験で作った URL。本物はまだ見ていない）
LINK = '<a href="/prefg/130700/kenkou/hukushi/eisei/d00156928.html">こちら</a>'


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


OV = _fx("w006_pref_wakayama_shingu_kushimoto_overview_20270103.html")
NASHI_0103 = _fx("w006_pref_wakayama_shingu_kushimoto_nashi_20270103.html")
OV_ARI = _swap(OV, LINK, LINK.replace("d00156928.html", "d00999999.html"))   # リンクが「情報あり」の一覧に替わった日
ARI_PAGE = _swap(_fx("w006_pref_wakayama_shingu_ari_20261225.html"), "新宮保健所", "新宮保健所串本支所")


def _collect(pages: dict[str, str], status: dict[str, int] | None = None) -> Collected:
    return collect_one(SOURCES[SLUG], FakeFetcher(pages, status=status))


def test_registry_entry_is_the_overview_page_with_the_contact() -> None:
    s = SOURCES[SLUG]
    assert (s.url, s.verified_phone_url, s.verified_address_url, s.verified_at) == (OVERVIEW, OVERVIEW, OVERVIEW, "2027-01-03")
    assert s.mode == "recipe" and s.enabled and s.photo == "ok"

    def fetch(url: str) -> vr.Fetched:
        return vr.Fetched(url=url, html=OV, error=None) if url == OVERVIEW else vr.Fetched(url=url, html=None, error="HTTP 404")

    g = vr.verify_group(fetch, str(s.verified_phone_url), s.phone, s.address)
    assert g.phone_found and g.address_found and g.address_match == "full", g.reason


def test_day_without_animals_is_zero_by_the_list_page() -> None:
    c = _collect({OVERVIEW: OV, NASHI: NASHI_0103})
    assert c.status == "empty", (c.status, c.error)
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {NASHI}"]
    assert c.result is not None and c.result.empty_evidence == "empty_text_each"


def test_day_with_an_animal_is_read_from_the_page_the_link_points_to_synthetic() -> None:
    c = _collect({OVERVIEW: OV_ARI, ARI: ARI_PAGE, NASHI: NASHI_0103})
    assert c.status == "ok" and c.result is not None, (c.status, c.error)
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {ARI}"]
    (a,) = c.result.animals
    assert {k: a.get(k) for k in ("species", "sex", "location", "shelter_date", "breed", "age", "size", "color", "note")} == {
        "species": "dog", "sex": "オス", "location": "新宮市 熊野川町", "shelter_date": "令和8年12月23日",
        "breed": "雑種", "age": "成", "size": "中", "color": "茶", "note": "赤の 首輪"}
    assert a["source_url"] == ARI


def test_overview_without_the_link_is_failed_not_empty() -> None:
    c = _collect({OVERVIEW: _swap(OV, LINK, "こちら"), NASHI: NASHI_0103})
    assert c.status == "failed", c.status


def test_a_link_to_another_place_is_not_followed() -> None:
    # 一覧の置き場（/130700/kenkou/hukushi/eisei/）でないページへ替わった日は、読まずに failed
    ov = _swap(OV, LINK, '<a href="/prefg/031601/animal.html">こちら</a>')
    c = _collect({OVERVIEW: ov, "https://www.pref.wakayama.lg.jp/prefg/031601/animal.html": ARI_PAGE})
    assert c.status == "failed", c.trace


def test_list_page_404_is_failed_not_empty() -> None:
    c = _collect({OVERVIEW: OV_ARI}, status={ARI: 404})
    assert c.status == "failed", c.status


def test_a_list_written_in_another_way_is_failed_not_empty_synthetic() -> None:
    page = _swap(NASHI_0103, "現在、収容情報はありません。", "茶色の中型犬を1頭保護しています。")
    c = _collect({OVERVIEW: OV_ARI, ARI: page})
    assert c.status == "failed", c.status
