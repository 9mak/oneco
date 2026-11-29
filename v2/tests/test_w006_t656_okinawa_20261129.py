"""T656（2026-11-29 の確かめ）の直し: 沖縄県 迷い込み保護（aniwel_okinawa-5・-6）。「保護はできていません」など保護していないと書いた投稿を載せない。-5 と -6 で外す語をそろえる（POLICY.md 方針 22）。ネットワークなし。"""

from dataclasses import replace
from pathlib import Path

from bs4 import BeautifulSoup

from collector.extract import build, empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _run(slug: str, html: str, url: str | None = None) -> Collected:
    s = SOURCES[slug]
    return collect_one(replace(s, enabled=True), FakeFetcher({url or s.url: html}))


def _hits(slug: str, html: str):
    s = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return empty_hits(recipe, [Doc(url=s.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _zero(c: Collected) -> bool:
    return c.status == "empty" and c.result is not None and c.result.animals == []


# --- 沖縄県 迷い込み保護（犬・猫の掲示板）-----------------------------------------------------------------------


def _okinawa(slug: str, html: str):
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    url = "https://www.aniwel-pref.okinawa/animals/protection_view/26131"
    return build(SOURCES[slug], recipe, [Doc(url=url, html=html, soup=BeautifulSoup(html, "lxml"))])


def test_okinawa_post_that_says_it_is_not_protected_is_not_listed():
    html = _fx("t656_aniwel_okinawa-5_26131_20261129.html")
    assert "保護はできていません" in html
    assert _okinawa("aniwel_okinawa-5", html).animals == []
    assert _okinawa("aniwel_okinawa-6", html).animals == []
    # 保護したと書けば載る（この投稿の書き換え）
    (a,) = _okinawa("aniwel_okinawa-5", html.replace("保護はできていません", "保護しました")).animals
    assert a["management_no"].endswith("No.309") and a["location"] == "うるま市東恩名"


def test_okinawa_not_protected_wordings_are_dropped_in_both_boards():
    html = _fx("t656_aniwel_okinawa-5_26131_20261129.html")
    for phrase in ("保護はできていません", "保護できていません", "保護は出来ていません", "保護出来ていません",
                   "保護はできておりません", "保護できておりません", "保護は出来ておりません", "保護出来ておりません",
                   "保護はしていません", "保護していません", "保護はしておりません", "保護しておりません",
                   "保護はできなかった", "保護は出来なかった", "保護できなかった", "保護出来なかった",
                   "目撃情報です", "保護ではなく"):
        for slug in ("aniwel_okinawa-5", "aniwel_okinawa-6"):
            assert _okinawa(slug, html.replace("保護はできていません", phrase)).animals == [], (slug, phrase)


def test_okinawa_protection_boards_share_the_same_words_to_drop():
    lacks = {}
    for n in (5, 6):
        recipe = (ROOT / "recipes" / f"aniwel_okinawa-{n}.yaml").read_text(encoding="utf-8")
        import yaml

        lacks[n] = yaml.safe_load(recipe)["row_filter"]["text_lacks"]
    assert lacks[5] == lacks[6]
    assert "保護はできていません" in lacks[5] and "保護はできておりません" in lacks[5]
