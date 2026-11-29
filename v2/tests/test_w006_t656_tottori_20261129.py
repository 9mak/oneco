"""T656（2026-11-29 の確かめ）の直し: 鳥取市 譲渡（city_tottori-2）。【募集停止中】の子を載せず、品種に【】の後ろの「◎…」の文を入れない（POLICY.md 方針 22）。ネットワークなし。"""

from dataclasses import replace
from pathlib import Path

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


def _run(slug: str, html: str, url: str | None = None) -> Collected:
    s = SOURCES[slug]
    return collect_one(replace(s, enabled=True), FakeFetcher({url or s.url: html}))


def _tottori(html: str, mgno: str | None = None, mark: str | None = None) -> Collected:
    """mgno の子の 1 つ目の p（状態の印）を mark に書き換えて読む。"""
    if mgno:
        soup = BeautifulSoup(html, "lxml")
        td = next(t for t in soup.select("div.detail_free table tr td:first-child") if mgno in t.get_text())
        td.find("p").string = mark
        html = str(soup)
    return _run("city_tottori-2", html)


def _hits(slug: str, html: str):
    s = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return empty_hits(recipe, [Doc(url=s.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _zero(c: Collected) -> bool:
    return c.status == "empty" and c.result is not None and c.result.animals == []


# --- 鳥取市 譲渡 -----------------------------------------------------------------------------------------------


def _reopen(html: str) -> str:
    return html.replace("<strong>【募集停止中】</strong>", "<strong>【里親募集中】</strong>").replace("<strong>【募集停止中</strong>】", "<strong>【里親募集中</strong>】")


def test_tottori_2_does_not_list_the_dogs_and_cats_whose_adoption_is_stopped():
    html = _fx("t656_city_tottori-2_20261129.html")
    assert "<strong>【募集停止中】</strong>" in html and "<strong>【募集停止中</strong>】" in html
    c = _tottori(html)
    assert c.status == "ok", c.error
    nos = [a["management_no"] for a in c.result.animals]
    assert len(nos) == 7 and "R8-TD23" not in nos and "R8-TC60" not in nos
    assert nos == ["R7−TD25", "R8-TD2", "R8-TD3", "R8-TC56", "R8-TC50", "R8-TC52", "R6_TC52"]
    assert all("停止" not in (a.get("breed") or "") for a in c.result.animals)


def test_tottori_2_stop_mark_beside_other_marks_and_old_wording_are_dropped_too():
    html = _fx("t656_city_tottori-2_20261129.html")
    for mark in ("【New!】【募集停止中】", "【募集停止中】【New!】", "【治療のため募集一時停止】", "【New!】【治療のため募集一時停止】"):
        c = _tottori(html, "R8-TC56", mark)
        assert "R8-TC56" not in [a["management_no"] for a in c.result.animals], mark
        assert len(c.result.animals) == 6, mark
    # 印が「里親募集中」に戻れば載る
    c = _tottori(_reopen(html))
    assert len(c.result.animals) == 9


def test_tottori_2_breed_does_not_take_the_sentence_after_the_mark():
    by_no = {a["management_no"]: a for a in _tottori(_reopen(_fx("t656_city_tottori-2_20261129.html"))).result.animals}
    assert by_no["R8-TD23"]["breed"] == "雑種"        # 「◎希望者多数のため、現在里親募集を停止しています」の後ろの 1 語
    assert "breed" not in by_no["R8-TC60"] or not by_no["R8-TC60"]["breed"]    # 品種の欄は無い。「◎希望者多数のため募集停止中」を品種にしない
    assert by_no["R8-TD2"]["breed"] == "雑種" and by_no["R7−TD25"]["breed"] == "雑種"
