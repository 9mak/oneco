"""動物とみなす条件: 受付番号が 1 桁（番号が 1 から始まる掲載元）で、保護日が日まで決まらない子を捨てない（神奈川県 2027-01）。"""

from __future__ import annotations

import dataclasses

import pytest
from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

SRC = dataclasses.replace(load_sources()[0], slug="t-numbered", species="dog", kind="stray")
RECIPE = {"pdf": {"mode": "table"}, "fields": {"management_no": {"header": "番号"}, "shelter_date": {"header": "保護日"},
                                                "breed": {"header": "品種"}, "color": {"header": "毛色"}, "location": {"header": "場所"}}}


def _read(*rows: list[str]):
    doc = Doc(url="https://example.invalid/x.pdf", pdf_text="x", pdf_tables=[[["番号", "保護日", "品種", "毛色", "場所"], *rows]])
    return build(SRC, Recipe.from_dict(RECIPE), [doc])


@pytest.mark.parametrize("day", ["3月下旬", "3月末", "3週間ほど前から", ""])
def test_a_one_digit_number_is_enough_when_two_items_are_read(day: str) -> None:
    res = _read(["3", day, "雑種", "茶", "試験市"])
    assert [(a["management_no"], a["shelter_date"] or "") for a in res.animals] == [("3", day)] and res.dropped == []


@pytest.mark.parametrize("row", [["3", "", "", "", ""], ["3", "", "", "", "試験市"], ["", "3月下旬", "雑種", "茶", "試験市"], ["未定", "3月下旬", "雑種", "茶", "試験市"]])
def test_a_row_with_only_a_number_or_without_a_number_is_still_not_an_animal(row: list[str]) -> None:
    res = _read(row)
    assert res.animals == [] and [d.reason for d in res.dropped] == ["写真も管理番号も収容日も個体ページも無い"]


def test_a_finished_row_is_not_listed_again_by_its_number() -> None:
    """掲載が終わって、番号と項目だけが残った行。番号が 1 桁なら、これまでどおり載せない。"""
    res = _read(["3", "", "雑種", "茶（3月5日に飼い主へ返還しました）", "試験市"])
    assert res.animals == [] and [d.reason for d in res.dropped] == ["写真も管理番号も収容日も個体ページも無い"]


@pytest.mark.parametrize(("no", "kept"), [("9-3-5", True), ("3", True), ("9-3-", False), ("R4-", False), ("R4", False), ("c-1", False), ("n--1", False)])
def test_html_rows_follow_the_same_rule(no: str, kept: bool) -> None:
    """0 頭の雛形には、番号の頭（9-3-・R4-）や「c-1」「n--1」と前の子の項目が残る（山口県・秋田市・福島県）。数字とハイフンだけで数字で終わる番号だけを認める。"""
    cells = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in (("番号", no), ("保護日", ""), ("品種", "雑種"), ("毛色", "茶"), ("場所", "試験市")))
    html = f"<html><body><table>{cells}</table></body></html>"
    recipe = {"rows": "table", "fields": {k: {"label": v["header"]} for k, v in RECIPE["fields"].items()}}
    res = build(SRC, Recipe.from_dict(recipe), [Doc(url="https://example.invalid/", html=html, soup=BeautifulSoup(html, "lxml"))])
    assert [a["management_no"] for a in res.animals] == ([no] if kept else [])
