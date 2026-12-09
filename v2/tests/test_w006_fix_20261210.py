"""W006 2026-12-10 の通知の直し（ネットワークなし）。

長野市保健所（保護している犬猫・迷い犬と負傷猫など）city_nagano-2: 12/10 0:05 の収集で「0 頭で empty_text も無い」（新たに読めなくなった）。
  12/5〜12/9 に載っていた犬 1 頭（抑留犬／第6号）が外れ、本文に h2「現在、迷い犬や負傷動物の収容はありません」が出た（実ページに子はいない）。
  レシピの empty_text は、これまでに出た 4 つの言い方（「現在、迷い犬は収容していません」ほか）で、この言い方は初めて
  （POLICY.md 方針 52: 新しい書き方で読めなくなったら朝の直しで足す）。子のいる日（12/9 の第6号、2025-09・2026-10-30 の保存版）には
  出ない文なので empty_text に足す。また別の言い方に変わった日は、今までどおり failed で通知される。
fixture は 12/10 の入口 HTML と、12/9 0:05 の収集が保存した入口（data/last_ok）から、本文（#tmp_contents）だけを切り出したもの。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

NAGANO = "city_nagano-2"
ZERO_SENTENCE = "迷い犬や負傷動物の収容はありません"   # ページの h2 は「現在、迷い犬や負傷動物の収容はありません」
ZERO_DAY = "w006_city_nagano-2_zero_20261210.html"
CHILD_DAYS = ["w006_city_nagano-2_20261209.html", "t519v_g5_nagano2_20250909.html", "w006_city_nagano-2_last_ok_20261030.html"]


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _hits(html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{NAGANO}.yaml")
    doc = Doc(url=SOURCES[NAGANO].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def test_nagano_new_zero_sentence_confirms_zero() -> None:
    html = _fx(ZERO_DAY)
    assert ZERO_SENTENCE in html
    c = collect_one(SOURCES[NAGANO], FakeFetcher({SOURCES[NAGANO].url: html}))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


@pytest.mark.parametrize("name", CHILD_DAYS)
def test_nagano_zero_sentence_is_absent_on_days_with_animals(name: str) -> None:
    html = _fx(name)
    assert ZERO_SENTENCE not in html
    assert _hits(html) == []
    c = collect_one(SOURCES[NAGANO], FakeFetcher({SOURCES[NAGANO].url: html}))
    assert c.status == "ok", c.error
    assert c.result is not None and len(c.result.animals) >= 1


def test_nagano_dec9_child_is_the_detained_dog_no6() -> None:
    c = collect_one(SOURCES[NAGANO], FakeFetcher({SOURCES[NAGANO].url: _fx("w006_city_nagano-2_20261209.html")}))
    assert c.result is not None
    assert [a.get("management_no") for a in c.result.animals] == ["第6号"]


def test_nagano_keeps_the_earlier_zero_sentences() -> None:
    recipe = Recipe.load(ROOT / "recipes" / f"{NAGANO}.yaml")
    earlier = {"現在、迷い犬は収容していません", "保護している迷い犬・負傷猫などはいません", "迷い犬、負傷動物は保護していません", "迷い犬や負傷動物等は保護していません"}
    assert earlier | {ZERO_SENTENCE} <= set(recipe.empty_text)
