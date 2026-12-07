"""W006 2026-12-08 の通知の直し（ネットワークなし）。

島根県 浜田保健所（譲渡動物情報）pref_shimane-6: 12/8 0:05 の収集で「0 頭で empty_text も無い」（新たに読めなくなった）。
  11/29〜12/7 に載っていた猫 1 頭（v26c021）が外れて「譲渡動物」の表が無くなり、ページに
  「現在、飼い主募集の犬猫はいません。」と書かれた（実ページに子はいない）。0 頭の日の書き方はこれまで未確認で、
  empty_text を書いていなかった（POLICY.md 方針 52: 新しい書き方で読めなくなったら朝の直しで足す）。
  子のいる日には出ない文なので empty_text に足す（fixture は 11/29 の v26c021 と Wayback 2025-03-24 の犬 2 頭。
  12/7 の v26c021 の版は、収集の保存ページ data/last_ok/pref_shimane-6/ で確かめた）。
  また別の言い方に変わった日は、今までどおり failed で通知される。
fixture は 12/8 0:05 の収集が保存した入口 HTML の <main> だけ（11/29 の fixture と同じ形）。
同じ通知の「0 頭のまま本文が変わった」3 件（旭川市あにまある 市民保護犬・鳥取市 その他の動物・大分県北部保健所）は、
実ページのとおり 0 頭だった（直しなし）。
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

HAMADA = "pref_shimane-6"
ZERO_SENTENCE = "飼い主募集の犬猫はいません"     # ページの文は「現在、飼い主募集の犬猫はいません。」
HAMADA_ZERO = "w006_pref_shimane-6_zero_20261208.html"
HAMADA_CHILD = {                                   # 子のいる日: 管理番号
    "w006_pref_shimane-6_20261129.html": ["v26c021"],
    "w006_pref_shimane-6_wb20250324.html": ["2024-18", "2024-30"],
}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _single(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _hits(slug: str, html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    doc = Doc(url=SOURCES[slug].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def test_hamada_new_zero_sentence_confirms_zero() -> None:
    c = _single(HAMADA, _fx(HAMADA_ZERO))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


@pytest.mark.parametrize("name,want", list(HAMADA_CHILD.items()))
def test_hamada_zero_sentence_is_absent_on_days_with_animals(name: str, want: list[str]) -> None:
    html = _fx(name)
    assert ZERO_SENTENCE not in html
    assert _hits(HAMADA, html) == []
    c = _single(HAMADA, html)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert sorted(a["management_no"] for a in c.result.animals) == want


def test_hamada_without_the_zero_sentence_is_not_zero() -> None:
    # また別の言い方に変わった日は、0 頭にせず failed で通知される
    html = _fx(HAMADA_ZERO).replace(ZERO_SENTENCE, "お知らせ")
    assert ZERO_SENTENCE not in html
    assert _single(HAMADA, html).status == "failed"
