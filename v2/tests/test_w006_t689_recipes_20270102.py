"""T689: 大阪府の猫の節の名前を note に出す・新着の印（new.gif）を写真にしない・町田市の場所を空白で切らない（2027-01-02・ネットワークなし）。"""

from pathlib import Path

import collector
import pytest
from bs4 import BeautifulSoup
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe, extract_rows, image_url
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(collector.__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _animals(slug: str, html: str) -> list[dict]:
    c = collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))
    assert c.status == "ok" and c.result is not None, c.error
    return c.result.animals


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_osaka_cat_in_the_care_section_says_so_in_note() -> None:
    # 2027-01-02 は「持続的なケアが必要な猫」の節に 2 頭いて、性別も年齢も note も空だった。11/17 の版では節に子がいないので、写真を 1 枚その節へ移して同じ形を作る
    soup = BeautifulSoup(_fx("w006_pref_osaka_joto-2_20261117.html"), "lxml")
    head = soup.select_one("#tmp_contents h3:-soup-contains('持続的なケアが必要な猫')")
    link = soup.select_one("#tmp_contents a[href$='.pdf']:has(> img)")
    assert head is not None and link is not None
    moved = link.img["src"]
    head.insert_after(link.extract())
    animals = _animals("pref_osaka_joto-2", str(soup))
    by = {a["image_url"].rsplit("/", 1)[-1]: a for a in animals}
    one = by[moved.rsplit("/", 1)[-1]]
    assert one["note"] == "持続的なケアが必要な猫(10歳齢以上の猫、または持病のある猫)"
    assert one["sex"] is None and one["age"] is None
    # 性別と年齢だけの節（「1歳齢以上の雄(オス)猫」「雌（メス）」）の子の note には、見出しを入れない
    assert len(animals) == 15 and [a["note"] for a in animals if a is not one] == [None] * 14


def test_new_mark_gif_is_not_a_photo() -> None:
    # 鳥取県は新しい届け出の見出しに new.gif を付ける。写真として読むと、ID が new.gif から作られ、別の子が同じ URL になり、印が消えた日に URL が変わる
    animals = _animals("pref_tottori-2", _fx("w006_pref_tottori-2_child_wb20260215.html"))
    one = next(a for a in animals if a["management_no"] == "M07-022")
    assert one["image_url"] is None and one["id"] == "b9423a244845"   # 番号から作った ID（印が消えた後と同じ）
    assert not [a for a in animals if a["image_url"]]


@pytest.mark.parametrize(
    ("src", "photo"),
    [("/css/Browser/ItemList/new.gif", False), ("/shared_images/new.gif", False), ("new.gif", False),
     ("/aigo/images/25198makoto.new2.jpg", True), ("/aigo/images/26017syui.new.jpg", True), ("/img/renew.gif", True), ("/photos/new.jpg", True)],
)
def test_only_a_file_named_new_gif_is_junk(src: str, photo: bool) -> None:
    html = f'<div class="a"><img src="{src}"><p>ポチ</p></div>'
    recipe = Recipe.from_dict({"rows": "div.a", "fields": {"name": {"selector": "p"}}})
    doc = Doc(url="http://x.jp/a.html", html=html, soup=BeautifulSoup(html, "lxml"))
    assert (image_url(recipe, extract_rows(recipe, doc)[0])[1] is not None) is photo


@pytest.mark.parametrize(
    ("slug", "aid", "location"),
    [("city_machida-4", "0c0a7ca8c0ff", "町田市つくし野 東急田園都市線すずかけ台駅付近"),
     ("city_machida-4", "98df0840a314", "多摩市永山 貝取付近"),
     ("city_machida-3", "7986ba4a314c", "町田市原町田1丁目1-3 横浜線町田南口ローソン前")],
)
def test_machida_place_is_read_past_a_space(slug: str, aid: str, location: str) -> None:
    animals = _animals(slug, _fx(f"w006c_{slug}_20261107.html"))
    assert next(a for a in animals if a["id"] == aid)["location"] == location
    assert all(a["location"] for a in animals)
    # 同じ li の外（次の項目）までは読まない
    assert not [a for a in animals if any(w in a["location"] for w in ("：", ":", "特徴", "種類"))]
