"""W006 T680（2026-12-27）: 四日市市の公示の PDF で、種類（犬種）が場所に入っていたのを直す（ネットワークなし）。

名前の長い種類は字が縮んで印刷され、pdfplumber では番号の行と高さがずれて、番号の行と町の名前の間の 1 行に出る。
レシピは番号の行のすぐ次の行を場所にしていたので、「保護・発見場所」に種類が出て、種類は空になっていた。
公示の本文は 2026-10-05 の PDF の文字（t518_yokkaichi_hiraotyoinu.txt）を使い、表の行だけを差し替える。
"""

from pathlib import Path
from typing import Any

import pytest
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
SLUG = "city_yokkaichi_pdf"
ENTRY = "https://www.city.yokkaichi.lg.jp/www/contents/1001000000924/index.html"
SOURCE = next(s for s in load_sources(ROOT / "registry" / "sources.yaml") if s.slug == SLUG)
NOTICE = (Path(__file__).resolve().parent / "fixtures" / "t518_yokkaichi_hiraotyoinu.txt").read_text(encoding="utf-8")

SHORT = "四日市市\n1 洋雑 茶 オス 中 91日以上\n平尾町\n"   # 2026-10-05 の公示の表の行。種類が番号の行に収まる
LONG = "四日市市\n1 黒 メス 大 91日以上\nラブラドール・レトリーバー\n六名町\n"   # 2026-12-27 に取った公示の表の行。種類が下の行に出る


def _one(rows: str, notice: str = NOTICE) -> dict[str, Any]:
    assert notice.count(SHORT) == 1
    recipe = Recipe.load(ROOT / "recipes" / f"{SLUG}.yaml")
    doc = Doc(url=ENTRY.replace("index.html", "simple/a.pdf"), pdf_text=notice.replace(SHORT, rows), pdf_tables=[])
    res = build(SOURCE, recipe, [doc])
    assert (len(res.animals), res.dropped) == (1, [])
    return res.animals[0]


def test_long_breed_below_the_number_line_is_the_breed_not_the_location():
    a = _one(LONG, NOTICE.replace("令和8年10月5日 、", "令和8年12月6日 、"))
    keys = ("species", "shelter_date", "breed", "color", "sex", "size", "age", "location", "source_url")
    assert {k: a[k] for k in keys} == {
        "species": "dog", "shelter_date": "令和8年12月6日", "breed": "ラブラドール・レトリーバー", "color": "黒", "sex": "メス",
        "size": "大", "age": "91日以上", "location": "六名町", "source_url": ENTRY}


# 町の名前が無い 3 つの形: 欄に市の名前と改行だけ・欄が空・市の名前だけ（1 行なので番号の行と同じ高さに並ぶ）
@pytest.mark.parametrize("row", [
    "四日市市\n1 黒 メス 大 91日以上\nラブラドール・レトリーバー\n",
    "1 黒 メス 大 91日以上\nラブラドール・レトリーバー\n",
    "1 四日市市 黒 メス 大 91日以上\nラブラドール・レトリーバー\n",
], ids=["city_and_blank", "empty_cell", "city_only"])
def test_location_is_empty_when_the_town_is_not_written(row: str):
    a = _one(row)
    assert a["location"] is None
    assert a["breed"] in (None, "ラブラドール・レトリーバー")   # 市の名前を種類に入れない
    assert (a["color"], a["sex"], a["size"], a["age"]) == ("黒", "メス", "大", "91日以上")


@pytest.mark.parametrize("row", [
    "四日市市\n1 洋雑 茶 オス 中 91日以上\n",
    "1 洋雑 茶 オス 中 91日以上\n",
    "1 四日市市 洋雑 茶 オス 中 91日以上\n",
], ids=["city_and_blank", "empty_cell", "city_only"])
def test_short_breed_is_still_read_when_the_town_is_not_written(row: str):
    a = _one(row)
    assert (a["breed"], a["color"], a["sex"], a["location"]) == ("洋雑", "茶", "オス", None)


def test_town_does_not_get_into_the_breed_when_the_breed_is_not_written():
    assert _one("四日市市\n1 黒 メス 大 91日以上\n六名町\n")["breed"] is None


@pytest.mark.parametrize(("row", "location"), [
    # 種類と色の両方が縮んで、番号の行の下に出た
    ("四日市市\n1 オス 中 91日以上\nラブラドール・レトリーバー ブラック・タン\n平尾町\n", "平尾町"),
    # ここから下は、行の数や並びが公示の 2 つの形と違う。どの行が町の名前か決められないので空にする
    ("四日市市 赤色の首輪あり、\n1 洋雑 茶 オス 中 91日以上\n平尾町 マイクロチップなし\n", None),
    ("四日市市 赤色の首輪あり、\n1 洋雑 茶 オス 中 91日以上\nマイクロチップなし\n", None),
    ("四日市市\n1 洋雑 茶 オス 中 91日以上\n赤色の首輪と青いリードを着けている。マイクロチップは入っていない。\n平尾町\n", None),
    ("四日市市 ラブラドール・\n1 茶 オス 中 91日以上\n平尾町 レトリーバー\n", None),
    ("四日市市\n1 ラブラドール・ 茶 オス 中 91日以上\nレトリーバー\n平尾町\n", None),
    ("四日市市\n1 下さざら 洋雑 茶 オス 中 91日以上\nい町\n", None),
], ids=["breed_and_color_below", "other_two_lines", "other_two_lines_no_town", "other_below", "breed_two_lines", "breed_two_lines_small",
        "town_two_lines"])
def test_other_columns_do_not_get_into_the_location(row: str, location: str | None):
    assert _one(row)["location"] == location


# 1 枚に 2 頭の公示は 1 頭目だけを読む（レシピの制約）。2 頭目の値を 1 頭目に混ぜない
@pytest.mark.parametrize(("first", "second", "want"), [
    (LONG, SHORT, ("ラブラドール・レトリーバー", "黒", "メス", "六名町")),
    (SHORT, LONG, ("洋雑", "茶", "オス", "平尾町")),
    ("四日市市\n1 黒 メス 大 91日以上\n六名町\n", SHORT, (None, "黒", "メス", None)),
], ids=["long_first", "short_first", "no_breed_first"])
def test_second_animal_on_one_notice_is_not_mixed_into_the_first(first: str, second: str, want: tuple[str | None, ...]):
    a = _one(first + second.replace("\n1 ", "\n2 "))
    assert (a["breed"], a["color"], a["sex"], a["location"]) == want


@pytest.mark.parametrize(("rows", "want"), [
    (SHORT, ("洋雑", "茶", "オス", "中", "平尾町")),
    (LONG, ("ラブラドール・レトリーバー", "黒", "メス", "大", "六名町")),
    (LONG.replace("メス", "不明"), ("ラブラドール・レトリーバー", "黒", "不明", "大", "六名町")),
], ids=["short", "long", "long_unknown_sex"])
def test_unknown_age_does_not_shift_the_columns(rows: str, want: tuple[str, ...]):
    a = _one(rows.replace("91日以上", "不明"))
    assert (a["breed"], a["color"], a["sex"], a["size"], a["location"]) == want
    assert a["age"] == "不明"


# 番号の行の「オス」を色と数えて、下に出た種類を場所に入れない（体格が空欄で、年齢が不明の日）
def test_sex_is_not_counted_as_a_color():
    a = _one("四日市市\n1 黒 オス 不明\n雑種（ラブラドール・レトリーバー系）\n")
    assert (a["breed"], a["color"], a["location"]) == (None, "黒", None)
