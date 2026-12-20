"""W006 2026-12-21 の通知の直し: 鹿児島市（保護犬）city_kagoshima-1 の「載っている子が全員返還済み」の日（ネットワークなし）。

12/18 から「0 頭で empty_text も無い（行 0・捨てた 0）」（failed）。ページに載っているのは 2 頭（No.260082・No.261522）で、
どちらも見出し（h2）に「（飼い主のもとへ戻りました）」が付いている。0 頭の日の文はページに無い。
返還済みの子は row_filter の text_lacks が行を数える前に落とすので、「行 0・捨てた 0」になり 0 頭の根拠が無かった。
0 頭の根拠を「子の見出し（#tmp_contents > h2）があり、返還済みの印の無い見出しが 1 つも無い」日（empty_absent）にする。
鹿児島県（犬）pref_kagoshima-1 の 2026-11-25 の直し（test_w006_fix_20261125.py）と同じ形。
印の無い見出しが 1 つでもある日・見出しの作りが変わった日は、今までどおり 0 頭にしない（failed で通知される）。
fixture は script・style を落とした実ページ: 12/21 の全員返還済みの日と、12/17 の収集が保存した「返還済みの 5 頭の中に子が 1 頭いる日」。
11/7 の子のいる日は既存の fixture（w006a_city_kagoshima-1_20261107.html）。見出しを変えた日は、12/21 のページから作った合成。
"""

import re
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "city_kagoshima-1"
ALL_RETURNED = "w006_city_kagoshima-1_all_returned_20261221.html"
CHILD_DAYS = {   # 子のいる日 → 読める子の管理番号
    "w006_city_kagoshima-1_one_live_20261217.html": ["261529"],                # 6 頭のうち 5 頭が返還済み
    "w006a_city_kagoshima-1_20261107.html": ["260039", "260075", "260073"],    # 6 つの見出しのうち 2 つが返還済み・1 つが重複
}
MARK = "（飼い主のもとへ戻りました）"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(html: str) -> Collected:
    return collect_one(SOURCES[SLUG], FakeFetcher({SOURCES[SLUG].url: html}))


def _hits(html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{SLUG}.yaml")
    doc = Doc(url=SOURCES[SLUG].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def _swap(html: str, old: str, new: str, count: int = -1) -> str:
    assert old in html, old
    return html.replace(old, new, count)


def _headings(html: str) -> list[str]:
    return [h.get_text(" ", strip=True) for h in BeautifulSoup(html, "lxml").select("#tmp_contents > h2")]


def test_dec21_page_lists_two_dogs_and_both_are_returned() -> None:
    heads = _headings(_fx(ALL_RETURNED))
    assert len(heads) == 2 and all("戻りました" in h for h in heads), heads
    assert [re.search(r"No\.(\d+)", h).group(1) for h in heads] == ["260082", "261522"]  # type: ignore[union-attr]


def test_all_listed_dogs_returned_confirms_zero() -> None:
    c = _collect(_fx(ALL_RETURNED))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_absent"


@pytest.mark.parametrize("name,want", list(CHILD_DAYS.items()))
def test_days_with_a_live_dog_are_read_as_before_and_are_not_zero(name: str, want: list[str]) -> None:
    html = _fx(name)
    assert any("戻りました" in h for h in _headings(html))   # 返還済みの子も同じページに載っている日
    assert _hits(html) == []
    c = _collect(html)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == want


def test_new_dog_under_an_unusual_heading_is_not_zero() -> None:
    """返還済みの 2 頭の上に、「No」の無い見出しで新しい子が載った日（合成）。行には読めないが、0 頭にもしない。"""
    html = _fx(ALL_RETURNED)
    new_dog = "<h2>保護犬 260099</h2><p>保護日：令和8年12月19日（土曜日）</p><p>保護場所：宇宿町</p><p>種類：雑種</p>"
    c = _collect(_swap(html, "<h2>No.260082", new_dog + "<h2>No.260082", 1))
    assert c.status == "failed", (c.status, c.error)


def test_returned_mark_removed_from_one_dog_reads_that_dog() -> None:
    """片方の印が消えた日（合成）: その子は載っている子として読む。"""
    html = _fx(ALL_RETURNED)
    first = _headings(html)[0]
    assert MARK in first.replace(" ", "")
    c = _collect(_swap(html, 'No.260082<span class="txt_green">（飼い主のもとへ戻りました）</span>', "No.260082", 1))
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == ["260082"]


def test_returned_word_changed_on_every_dog_is_not_zero() -> None:
    """印が別の言い方に変わった日（合成）は、0 頭の根拠にならない（子として読まれる）。"""
    html = _swap(_fx(ALL_RETURNED), "飼い主のもとへ戻りました", "新しい飼い主が決まりました")
    c = _collect(html)
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None and len(c.result.animals) == 2


def test_heading_level_changed_is_not_zero() -> None:
    """見出しの作りが変わった日（合成: h2 → h3）は、子の見出しが見つからないので 0 頭にしない。"""
    html = _swap(_swap(_fx(ALL_RETURNED), "<h2>", "<h3>"), "</h2>", "</h3>")
    assert _headings(html) == []
    assert _collect(html).status == "failed"


def test_returned_words_match_between_text_lacks_and_empty_absent() -> None:
    """返還済みの語は text_lacks と empty_absent.none に二重に書く。片方だけ変えると 0 頭の根拠とずれるので、一致を固定する。"""
    raw = yaml.safe_load((ROOT / "recipes" / f"{SLUG}.yaml").read_text(encoding="utf-8"))
    lacks = raw["row_filter"]["text_lacks"]
    none = raw["empty_absent"]["none"]
    assert raw["empty_absent"]["page"] == "#tmp_contents > h2"
    assert re.findall(r"'([^']+)'", none) == lacks == ["戻りました"]
    assert none.startswith("#tmp_contents > h2:not(:-soup-contains(")


def test_zero_sentences_are_kept() -> None:
    """子が 1 頭も載っていない日の文（今までの根拠）は、そのまま残す。"""
    recipe = Recipe.load(ROOT / "recipes" / f"{SLUG}.yaml")
    assert set(recipe.empty_text) == {"現在、保護犬はいません", "保護している犬はいません", "現在いません"}
