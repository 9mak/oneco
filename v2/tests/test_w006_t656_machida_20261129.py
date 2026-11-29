"""T656（2026-11-29 の確かめ）の直し: 町田市 収容動物のお知らせ（city_machida-5）。ページが戻ったので有効に戻す。今の 0 頭の文で 0 頭と確定する。ネットワークなし。"""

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


def _hits(slug: str, html: str):
    s = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return empty_hits(recipe, [Doc(url=s.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _zero(c: Collected) -> bool:
    return c.status == "empty" and c.result is not None and c.result.animals == []


# --- 町田市 収容動物のお知らせ ---------------------------------------------------------------------------------


def test_machida_5_is_enabled_again_and_today_is_zero():
    s = SOURCES["city_machida-5"]
    assert s.mode == "recipe" and s.enabled and s.kind == "sheltered" and s.species == "mixed"
    html = _fx("t656_city_machida-5_20261129.html")
    assert "現在、収容動物はありません" in html
    c = _run("city_machida-5", html)
    assert _zero(c), (c.status, c.error)


def test_machida_5_child_days_are_not_zero_and_the_old_zero_sentence_still_works():
    for name in ("w006_city_machida-5_20261117.html", "w006_city_machida-5_child_wb20221227.html", "w006_city_machida-5_child_wb20230322.html"):
        assert "現在、収容動物はありません" not in _fx(name), name
        c = _run("city_machida-5", _fx(name))
        assert c.status == "ok" and c.result.animals, name
    assert _zero(_run("city_machida-5", _fx("w006_city_machida-5_zero_wb20220829.html")))
