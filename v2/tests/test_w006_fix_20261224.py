"""W006 2026-12-24 の通知の直し: 仙台市の譲渡猫（city_sendai-2）と譲渡子猫（city_sendai-3）の 0 頭の日（ネットワークなし）。

12/24 の 0:05 の収集で、譲渡猫が「0 頭で empty_text も無い（行 2・捨てた 2）」（failed）。猫は本当に 0 頭で、ページには
「現在、譲渡可能な猫はおりません。」と出ている。レシピの empty_text は「…いません」の言い方だけで、この文に当たらなかった。
捨てた 2 行は表の見出しの行と、値が全部 &nbsp; の雛形の行。
同じ書き方の譲渡子猫も、0 頭の日（Wayback 2025-04-11・2026-05-12）は「…子猫はおりません。」で、同じ形で failed になる。

直し: 0 頭の日にだけ出る文を empty_text に足す。子のいる日の版には出ないことを確かめる。
fixture は script・style を落とした実ページ（12/24 の 0 頭の日、Wayback の 0 頭の日と子のいる日）。
子猫の子のいる日は既存の fixture（w006_city_sendai-3_20261121.html）。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
CAT, KITTEN = "city_sendai-2", "city_sendai-3"
CAT_ZERO = "w006_city_sendai-2_zero_20261224.html"
CAT_DAY = "w006_city_sendai-2_wb20260713.html"
KITTEN_ZERO = ["w006_city_sendai-3_zero_wb20260512.html", "w006_city_sendai-3_zero_wb20250411.html"]
KITTEN_DAY = "w006_city_sendai-3_20261121.html"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _hits(slug: str, html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    doc = Doc(url=SOURCES[slug].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


# --- 実ページ ----------------------------------------------------------------------------------------------------------
def test_dec24_cat_page_says_no_cat_and_has_only_the_blank_row() -> None:
    soup = BeautifulSoup(_fx(CAT_ZERO), "lxml")
    assert "現在、譲渡可能な猫はおりません。" in soup.get_text()
    rows = soup.select("table.datatable:nth-of-type(1) tr")
    assert [r.get_text(strip=True).replace("\xa0", "") for r in rows] == ["管理番号猫の種類性別体格毛色その他", ""]


# --- 譲渡猫（city_sendai-2） --------------------------------------------------------------------------------------------
def test_cat_zero_day_is_empty() -> None:
    c = _collect(CAT, _fx(CAT_ZERO))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


def test_cat_day_reads_the_six_cats_and_has_no_zero_evidence() -> None:
    html = _fx(CAT_DAY)
    assert _hits(CAT, html) == []
    c = _collect(CAT, html)
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == ["C25093", "C25103", "C25113", "C25114", "C25115", "C26004"]


# --- 譲渡子猫（city_sendai-3） ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", KITTEN_ZERO)
def test_kitten_zero_day_is_empty(name: str) -> None:
    c = _collect(KITTEN, _fx(name))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


def test_kitten_day_has_no_zero_evidence() -> None:
    html = _fx(KITTEN_DAY)
    assert _hits(KITTEN, html) == []
    c = _collect(KITTEN, html)
    assert c.status == "ok" and c.result is not None and c.result.animals
