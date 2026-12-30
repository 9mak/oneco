"""T706（2026-12-30）: 川越市の保護犬・保護猫（city_kawagoe-1・-2）で、2 頭目から後ろの子を読み落としていた直し。

2026-11-06 の実ページは、1 頭ごとに ul が分かれ、間に PDF のリンクの ul が入っていた（猫 No005・No008）。見出し直後の ul だけを読んでいたので No008 が出なかった。
No008 の行は品種と毛色の間に性別（おす）が書かれていた。ネットワークなし。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import Result, build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _build(slug: str, html: str) -> Result:
    src = SOURCES[slug]
    return build(src, Recipe.load(ROOT / str(src.recipe)), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _nos(res: Result) -> list[str | None]:
    return [a["management_no"] for a in res.animals]


REAL = "t706_kawagoe_hogo_20261106.html"   # 2026-11-06 の実ページ（本文の枠だけ）。保護犬は 0 頭、保護猫は 2 頭


def _kawagoe(dogs: list[str], cats: list[str]) -> str:
    """実ページと同じ作りで、頭数だけを変えたページ。0 頭の節は文だけ。"""
    def section(name: str, nos: list[str]) -> str:
        body = "".join(
            f"<ul>\n<li>{no} 11月2日収容（竹野）　雑種　おす　キジ白　年齢不明</li>\n</ul>\n"
            f'<ul class="objectlink">\n<li class="pdf"><a href="r8{no[2:]}.pdf">{no} 11月2日収容（竹野） （PDF 201.2KB）</a></li>\n</ul>\n'
            for no in nos)
        return f"<h2>{name}</h2>\n" + (body or "<p>現在、情報はございません。</p>\n")
    return (
        '<html><body><div id="content"><ol><li>返還手数料：1頭につき3,500円</li></ol>\n'
        + section("保護犬情報", dogs) + section("保護猫情報", cats)
        + '<h2>川越市以外の情報についてはこちらをご覧ください。</h2>\n<ul class="objectlink"><li><a href="http://example.jp/">越谷市保健所の収容情報</a></li></ul>'
        "</div></body></html>")


def test_kawagoe_reads_both_cats_of_the_real_page() -> None:
    dogs, cats = _build("city_kawagoe-1", _fx(REAL)), _build("city_kawagoe-2", _fx(REAL))
    assert _nos(dogs) == [] and dogs.empty_confirmed
    assert [{k: a[k] for k in ("management_no", "shelter_date", "location", "breed", "sex", "color", "age")} for a in cats.animals] == [
        {"management_no": "No005", "shelter_date": "8月24日", "location": "鯨井", "breed": "雑種", "sex": None, "color": "白に茶混じり", "age": "年齢不明"},
        {"management_no": "No008", "shelter_date": "11月2日", "location": "竹野", "breed": "雑種", "sex": "おす", "color": "キジ白", "age": "年齢不明"}]


def test_kawagoe_reads_every_animal_when_each_one_has_its_own_list() -> None:
    html = _kawagoe(["No011", "No012", "No013"], ["No005", "No008"])
    assert _nos(_build("city_kawagoe-1", html)) == ["No011", "No012", "No013"]
    assert _nos(_build("city_kawagoe-2", html)) == ["No005", "No008"]


def test_kawagoe_sex_is_not_read_as_the_color_when_the_age_is_missing() -> None:
    short = _build("city_kawagoe-2", _kawagoe([], ["No008"]).replace("おす　キジ白　年齢不明", "おす　キジ白")).animals[0]
    assert (short["sex"], short["color"], short["age"]) == ("おす", None, None)


@pytest.mark.parametrize("dogs,cats", [(["No011", "No012"], []), ([], ["No005", "No008"])])
def test_kawagoe_animals_of_the_other_section_are_not_mixed(dogs: list[str], cats: list[str]) -> None:
    html = _kawagoe(dogs, cats)
    for slug, nos in (("city_kawagoe-1", dogs), ("city_kawagoe-2", cats)):
        res = _build(slug, html)
        assert _nos(res) == nos
        assert res.empty_confirmed == (not nos)
