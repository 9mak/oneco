"""W006 T630: 千葉市 9 ページを「単なる事実の情報とリンク」に戻す（2026-11-30 の返事）。

返事: 千葉市に著作権のある情報（文章・イラスト・写真）以外の単なる事実としての情報とリンクだけならよい。
- mode は recipe に戻し、photo は no のまま（写真は出さない）。
- 事実の項目（管理番号・収容日・保護日・場所・種類・毛色・性別・年齢・体格・名前）だけ読む。
  自由記述（特徴・コメント・お見合いの見出しの文）は読まない。迷う項目は読まない側。
"""

from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
SLUGS = [f"city_chiba-{i}" for i in range(1, 10)]
FACT_FIELDS = {
    "management_no", "shelter_date", "location", "breed", "color", "sex", "size", "age", "name", "species",
}


@pytest.mark.parametrize("slug", SLUGS)
def test_chiba_is_recipe_again_without_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "no")
    note = str(RAW[slug].get("note") or "")
    assert "2026-11-30" in note and "単なる事実" in note and "自由記述" in note
    # 11/26 の「リンクだけ・聞き直す」の文は、11/30 の返事で置き換える
    assert "link_only" not in note and "聞き直す" not in note


@pytest.mark.parametrize("slug", SLUGS)
def test_chiba_recipes_read_only_fact_fields(slug: str) -> None:
    fields = yaml.safe_load((ROOT / "recipes" / f"{slug}.yaml").read_text(encoding="utf-8"))["fields"]
    assert set(fields) <= FACT_FIELDS, sorted(set(fields) - FACT_FIELDS)
    assert "note" not in fields


def _run(slug: str, html: str):
    src = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    doc = Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))
    return build(src, recipe, [doc])


def test_free_text_never_reaches_the_output() -> None:
    # 迷子犬 -1: 特徴（自由記述。「赤い首輪 人なれしている」）は取らない。色・性別・場所などの事実は取る
    html = (FIX / "t518_chiba-1.html").read_text(encoding="utf-8").replace("特徴：</p>", "特徴：赤い首輪　人なれしている</p>")
    assert "赤い首輪" in html
    a = _run("city_chiba-1", html).animals[0]
    assert a.get("note") is None
    assert "赤い首輪" not in str(a)
    assert a["management_no"] and a["sex"] and a["location"] and a["color"]
