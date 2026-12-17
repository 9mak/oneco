"""W006 2026-12-17 の通知の直し（ネットワークなし）。

群馬県動物愛護センター東部出張所（保護犬）pref_gunma-2: 12/16・12/17 の 0:05 の収集で「0 頭で empty_text も無い」（failed）。
  「収容情報」の節に担当者が手で書く 0 頭の文が「現在、保管期間中の動物はいません。」になった（実ページに子はいない）。
  empty_text には「保管期間中の動物はおりません」（10/31）などがあるが、「いません」の言い方は初めて
  （POLICY.md 方針 52: 新しい書き方で読めなくなったら朝の直しで足す）。子のいる日（10/27 の 26-123、12/17 夕方の 26-152）には
  出ない文なので empty_text に足す。
福山市動物愛護センター（迷い犬）city_fukuyama-1: 12/17 0:05 の収集で同じく failed。12/16 に載っていた犬 1 頭（12-16）が外れ、
  一覧の表の下に「現在、迷い犬はいません。」が出た（掲載日 12/16 更新。実ページに子はいない）。empty_text は
  「現在、迷い犬の情報はありません」などで、この言い方は初めて。子のいる日（11/04 と 12/16 の last_ok）には出ない文なので足す。
どちらも、また別の言い方に変わった日は、今までどおり failed で通知される。
fixture は script・style を落とした実ページ: 群馬県は 12/16 朝に取った 0 頭の日と 12/17 夕方の子のいる日。
福山市は 12/17 夕方の 0 頭の日と、12/16 0:05 の収集が保存した入口と個別ページ（data/last_ok）。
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


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(slug: str, pages: dict[str, str | bytes]) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher(pages))


def _hits(slug: str, html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    doc = Doc(url=SOURCES[slug].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


# --- 群馬県動物愛護センター東部出張所（保護犬） ------------------------------------------------------------------------
GUNMA2 = "pref_gunma-2"
GUNMA2_SENTENCE = "保管期間中の動物はいません"   # 「収容情報」の節の p は「現在、保管期間中の動物はいません。」
GUNMA2_ZERO = "w006_pref_gunma-2_zero_20261216.html"
GUNMA2_DOG_DAYS = {
    "w006_pref_gunma-2_1dog_20261027.html": ["26-123"],
    "w006_pref_gunma-2_1dog_20261217.html": ["26-152"],
}


def test_gunma_east_dec16_zero_sentence_confirms_zero() -> None:
    html = _fx(GUNMA2_ZERO)
    assert "現在、保管期間中の動物はいません。" in html
    c = _collect(GUNMA2, {SOURCES[GUNMA2].url: html})
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


@pytest.mark.parametrize("name,want", list(GUNMA2_DOG_DAYS.items()))
def test_gunma_east_zero_sentence_is_absent_on_days_with_a_dog(name: str, want: list[str]) -> None:
    html = _fx(name)
    assert GUNMA2_SENTENCE not in html
    assert _hits(GUNMA2, html) == []
    c = _collect(GUNMA2, {SOURCES[GUNMA2].url: html})
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == want


def test_gunma_east_keeps_the_earlier_zero_sentences() -> None:
    recipe = Recipe.load(ROOT / "recipes" / f"{GUNMA2}.yaml")
    earlier = {"保管期間中の犬はおりません", "保管期間中の負傷猫はいません", "保管期間中の猫はいません",
               "保管期間中の動物はおりません", "保護している動物はいません", "保護している犬はいません"}
    assert earlier | {GUNMA2_SENTENCE} <= set(recipe.empty_text)


def test_gunma_east_without_any_zero_sentence_is_not_zero() -> None:
    # また別の言い方に変わった日は、0 頭にせず failed で通知される
    html = _swap(_fx(GUNMA2_ZERO), "現在、保管期間中の動物はいません。", "お知らせ")
    assert _collect(GUNMA2, {SOURCES[GUNMA2].url: html}).status == "failed"


# --- 福山市動物愛護センター（迷い犬） --------------------------------------------------------------------------------
FUKUYAMA1 = "city_fukuyama-1"
FUKUYAMA1_SENTENCE = "現在、迷い犬はいません"   # 一覧の表の下の p は「現在、迷い犬はいません。」
FUKUYAMA1_ZERO = "w006_city_fukuyama-1_zero_20261217.html"
FUKUYAMA1_CHILD_URL = "https://www.city.fukuyama.hiroshima.jp/soshiki/dobutsuaigo/{}.html"
FUKUYAMA1_DOG_DAYS = [   # （入口、個別ページの番号、個別ページ）
    ("w006_t634_city_fukuyama-1_entry_20261104.html", "416232", "w006_t634_city_fukuyama-1_child_20261104.html"),
    ("w006_city_fukuyama-1_entry_20261216.html", "420843", "w006_city_fukuyama-1_child_20261216.html"),
]


def test_fukuyama_dog_new_zero_sentence_confirms_zero() -> None:
    html = _fx(FUKUYAMA1_ZERO)
    assert "現在、迷い犬はいません。" in html
    c = _collect(FUKUYAMA1, {SOURCES[FUKUYAMA1].url: html})
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


@pytest.mark.parametrize("entry,page_id,child", FUKUYAMA1_DOG_DAYS)
def test_fukuyama_dog_zero_sentence_is_absent_on_days_with_a_dog(entry: str, page_id: str, child: str) -> None:
    html = _fx(entry)
    assert FUKUYAMA1_SENTENCE not in html
    assert _hits(FUKUYAMA1, html) == []
    c = _collect(FUKUYAMA1, {SOURCES[FUKUYAMA1].url: html, FUKUYAMA1_CHILD_URL.format(page_id): _fx(child)})
    assert c.status == "ok", c.error
    assert c.result is not None
    assert len(c.result.animals) == 1
    assert c.result.animals[0]["source_url"] == FUKUYAMA1_CHILD_URL.format(page_id)


def test_fukuyama_dog_keeps_the_earlier_zero_sentences() -> None:
    recipe = Recipe.load(ROOT / "recipes" / f"{FUKUYAMA1}.yaml")
    earlier = {"現在、迷い犬の情報はありません", "現在、迷い犬情報はありません", "現在迷い犬の情報はありません"}
    assert earlier | {FUKUYAMA1_SENTENCE} <= set(recipe.empty_text)


def test_fukuyama_dog_without_any_zero_sentence_is_not_zero() -> None:
    # また別の言い方に変わった日は、0 頭にせず failed で通知される
    html = _swap(_fx(FUKUYAMA1_ZERO), "現在、迷い犬はいません。", "お知らせ")
    assert _collect(FUKUYAMA1, {SOURCES[FUKUYAMA1].url: html}).status == "failed"
