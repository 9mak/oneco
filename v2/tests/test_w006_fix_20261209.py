"""W006 2026-12-09 の通知の直し（ネットワークなし）。

東京都収容動物情報（猫等）shuyojoho_tokyo-2: 12/9 0:05 の収集で「0 頭で empty_text も無い」（新たに読めなくなった）。
  12/8 に載っていた猫 1 頭（管理番号 26C17。収容期限 12/8）が外れ、一覧に「現在、猫 の収容情報はありません。」と書かれた
  （実ページに子はいない）。レシピの empty_text は「現在、猫・その他の収容情報はありません」「現在、収容動物情報はありません」で、
  この言い方は初めて（POLICY.md 方針 52: 新しい書き方で読めなくなったら朝の直しで足す）。子のいる日（12/8 の 26C17）には
  出ない文なので empty_text に足す。また別の言い方に変わった日は、今までどおり failed で通知される。
fixture は 12/9 の入口 HTML と、12/8 0:05 の収集が保存した入口と個体ページ（data/last_ok）から、一覧（#topMain）と
個体ページの本文（#tabTitle・#content）だけを切り出したもの。
"""

import dataclasses
from pathlib import Path

from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

TOKYO_CAT = "shuyojoho_tokyo-2"
ZERO_SENTENCE = "現在、猫 の収容情報はありません"   # ページの文は「現在、猫 の収容情報はありません。」（猫 と の の間に半角の空白）
ZERO_DAY = "w006_shuyojoho_tokyo-2_zero_20261209.html"
CHILD_DAY = "w006_shuyojoho_tokyo-2_20261208.html"
CHILD_DETAIL = ("https://shuyojoho.metro.tokyo.lg.jp/animals/detail/8845", "w006_shuyojoho_tokyo-2_8845_20261208.html")
# 2026-12-11 の東京都の返事で、台帳はリンクのみ・url は動物愛護相談センターのページになった
# （test_registry_w006_replies_1211_tokyo.py）。レシピは残すので、一覧のページを recipe で読み続ける
SRC = dataclasses.replace(SOURCES[TOKYO_CAT], mode="recipe", url="https://shuyojoho.metro.tokyo.lg.jp/cat")


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _hits(html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{TOKYO_CAT}.yaml")
    doc = Doc(url=SRC.url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def test_tokyo_cat_new_zero_sentence_confirms_zero() -> None:
    html = _fx(ZERO_DAY)
    assert ZERO_SENTENCE in html
    c = collect_one(SRC, FakeFetcher({SRC.url: html}))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


def test_tokyo_cat_zero_sentence_is_absent_on_a_day_with_a_cat() -> None:
    html = _fx(CHILD_DAY)
    detail_url, detail_fx = CHILD_DETAIL
    assert ZERO_SENTENCE not in html and ZERO_SENTENCE not in _fx(detail_fx)
    assert _hits(html) == []
    c = collect_one(SRC, FakeFetcher({SRC.url: html, detail_url: _fx(detail_fx)}))
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [(a["management_no"], a["species"]) for a in c.result.animals] == [("26C17", "cat")]


def test_tokyo_cat_keeps_the_earlier_zero_sentences() -> None:
    recipe = Recipe.load(ROOT / "recipes" / f"{TOKYO_CAT}.yaml")
    assert {"現在、猫・その他の収容情報はありません", "現在、収容動物情報はありません", ZERO_SENTENCE} <= set(recipe.empty_text)
