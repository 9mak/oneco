"""京都府の保健所の迷子のページで、子のいる日の表を読む（pref_kyoto-1〜5。W006 T689。ネットワークなし）。

表の項目名は「保護日・保護された場所・種類・性別・色・体格・その他・掲載日」だった。レシピの項目名（収容日・毛色 等）は、0 頭の日しか見られなかった
ときの想定で、2026-12-29 0:05 の収集で山城南保健所（pref_kyoto-3）に犬が載った日に 1 頭も読めなかった。Wayback に残る山城北保健所（-1・-2）の
子のいる日（2015-09・2017-07・2017-08・2022-07）も同じ項目名。南丹保健所（-4・-5）の子のいる日は見つからず、同じ府のページとして同じ読み方にした。
表の中身は作り物（作りだけを実物に合わせた）。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _animals(c: Collected) -> list[dict[str, object]]:
    assert c.result is not None
    return c.result.animals


KYOTO = ["pref_kyoto-1", "pref_kyoto-2", "pref_kyoto-3", "pref_kyoto-4", "pref_kyoto-5"]


def _kyoto_table(kind: str, look: str = "黒、茶・大型", day: str = "令和8年12月27日", place: str = "見本町一丁目") -> str:
    """実際の表と同じ作りで、中身は作り物。"""
    rows = [("保護日", day), ("保護された場所", place), ("種類・性別", kind), ("色・体格", look), ("その他", "首輪あり"), ("掲載日", "<p>令和8年12月28日</p>")]
    return "<table><tbody>" + "".join(f"<tr>\n<td>{k}</td>\n<td>{v}</td>\n</tr>" for k, v in rows) + "</tbody></table>"


def _kyoto(slug: str, body: str) -> Collected:
    html = f'<html><body><div id="tmp_contents"><h1>飼い主さんを探しています</h1>{body}<p>この他、警察署など保健所以外でも保護されることがあります。</p></div></body></html>'
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


@pytest.mark.parametrize("slug", KYOTO)
def test_kyoto_animal_in_the_real_table_is_read(slug: str) -> None:
    c = _kyoto(slug, _kyoto_table("成犬（雑種）・メス"))
    assert c.status == "ok", c.error
    (a,) = _animals(c)
    assert (a["breed"], a["sex"], a["color"], a["size"]) == ("成犬(雑種)", "メス", "黒、茶", "大型")   # 丸かっこは収集の共通の処理で半角になる
    assert (a["shelter_date"], a["location"], a["note"]) == ("令和8年12月27日", "見本町一丁目", "首輪あり")
    assert a["management_no"] is None and a["image_url"] is None


def test_kyoto_page_for_both_kinds_tells_dog_from_cat_by_the_kind_line() -> None:
    c = _kyoto("pref_kyoto-3", _kyoto_table("成犬（雑種）・メス") + _kyoto_table("子猫（雑種）・不明", "白・黒・小", "令和8年12月26日"))
    assert [(a["species"], a["sex"], a["color"], a["size"]) for a in _animals(c)] == [("dog", "メス", "黒、茶", "大型"), ("cat", "不明", "白・黒", "小")]


def test_kyoto_two_dogs_found_on_the_same_day_are_both_listed() -> None:
    c = _kyoto("pref_kyoto-1", _kyoto_table("柴犬・オス", "茶・中") + _kyoto_table("雑種・オス", "茶・小", place="見本町二丁目"))
    assert [a["breed"] for a in _animals(c)] == ["柴犬", "雑種"]


@pytest.mark.parametrize(("slug", "sentence"), [
    ("pref_kyoto-1", "令和8年6月4日現在、当所で保護されている犬はありません。"), ("pref_kyoto-2", "現在、当所で保護されている猫はありません。"),
    ("pref_kyoto-3", "現在、当所で保護されている動物はありません。"), ("pref_kyoto-4", "現在、当所犬舎に収容されている動物はいません。"),
    ("pref_kyoto-5", "現在、当所で保護されている猫はありません。")])
def test_kyoto_day_without_animals_is_still_zero(slug: str, sentence: str) -> None:
    assert _kyoto(slug, f"<p>{sentence}</p>").status == "empty"
    assert _kyoto(slug, "<p>お知らせ</p>").status == "failed"
