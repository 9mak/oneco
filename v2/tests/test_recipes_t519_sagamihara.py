"""T519: 相模原市（譲渡対象猫 city_sagamihara-1・収容犬の公示 city_sagamihara-2）のテスト（ネットワークなし）。

fixture は、2026-10-09 に見た実ページの作りだけを残した作り物（市のページの写しは公開の場所に置かない。T679）。
本文「現在、◯頭の猫たちの新しい飼い主さんを募集しています。」と h3「譲渡対象猫」の数が一致する（実ページは 10、作り物は 3）。
1 頭ごとに h3 → p.imageright（写真）→ p（仮名・種類・性別・毛色・年齢・備考）→ h4「預かりサポーターさんからのメッセージ」→ p が平らに並ぶ。
0 頭の日の文言は未確認なので empty_text は入れず、h3 が無い日は「読めなかった」にする（0 頭に見せない）。
"""

import re
from pathlib import Path

from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SLUG = "city_sagamihara-1"


def _src(slug: str):
    return next(s for s in load_sources(ROOT / "registry" / "sources.yaml") if s.slug == slug)


def _run(html: str):
    src = _src(SLUG)
    recipe = Recipe.load(ROOT / "recipes" / f"{SLUG}.yaml")
    return build(src, recipe, [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _fixture() -> str:
    return (FIX / "t519_sagamihara-1_20261009.html").read_text(encoding="utf-8")


def test_registry_entries():
    cat = _src("city_sagamihara-1")
    dog = _src("city_sagamihara-2")
    assert (cat.kind, cat.species, cat.mode, cat.prefecture, cat.phone) == ("adoption", "cat", "recipe", "神奈川県", "042-769-8347")
    assert (dog.kind, dog.species, dog.mode, dog.prefecture) == ("stray", "dog", "recipe", "神奈川県")   # 2026-11-07 W006: 犬が載った日の作りが分かり recipe にした


def test_fixtures_are_made_up():
    # 実ページの作りが変わって fixture を直すときも、文と名前は架空にする（T679）
    pages = sorted(FIX.glob("*sagamihara*"))
    assert len(pages) == 4 and all("<!-- 作り物。" in p.read_text(encoding="utf-8") for p in pages)


def test_cats_match_the_page_text():
    html = _fixture()
    (n,) = re.findall(r"現在、(\d+)頭の猫たち", html)
    res = _run(html)
    assert len(res.animals) == int(n) == 3
    assert res.dropped == []
    assert [a["name"] for a in res.animals] == ["ためしちゃん", "みほん", "れいくん"]
    assert all(a["image_url"].startswith("https://www.city.sagamihara.kanagawa.jp/_res/") for a in res.animals)
    assert all(a["sex"] and a["age"] and a["breed"] and a["color"] for a in res.animals)
    first = res.animals[0]
    assert (first["breed"], first["sex"], first["color"], first["age"]) == ("チンチラ", "メス(避妊手術済み)", "ゴールデン", "2021年頃生まれ")
    assert first["note"].startswith("検査済(検査A-・検査B-)")


def test_each_cat_keeps_only_its_own_block():
    # row_until で次の h2/h3 の手前まで。隣の子の備考や預かりサポーターの文が混ざらない
    res = _run(_fixture())
    assert res.animals[1]["note"] == "検査済(検査A+・検査B-) 2 頭目の世話の説明(作り物)。 詳細の案内(作り物)。"
    assert res.animals[2]["note"] == "検査済(検査A-・検査B-)"


def test_a_day_without_h3_is_failed_not_zero():
    # 0 頭の日の文言が分からないので、h3 が消えた日は 0 頭に見せず「読めなかった」にする
    html = re.sub(r"<h3[^>]*>譲渡対象猫</h3>", "", _fixture())
    res = _run(html)
    assert res.animals == [] and not res.empty_confirmed
