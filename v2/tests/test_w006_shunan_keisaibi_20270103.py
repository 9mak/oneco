"""山口県 周南健康福祉センターの「掲載年月日」は、ページに載せた日なので「保護日」に入れない。ほかのセンターの「保護収容年月日」は今までどおり読む。"""

from __future__ import annotations

from typing import Any

import pytest
from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import ROOT, load_sources

CENTERS = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml") if s.recipe == "recipes/pref_yamaguchi.yaml"}


def read(slug: str, heading: str, value: str, no: str = "9-9-101", photo: str = '<img src="/uploaded/image/900101.jpg">') -> Any:
    html = (f'<div id="main_body"><table><tr><td>管理番号</td><td>{no}</td><td rowspan="4">{photo}</td></tr>'
            f"<tr><td>{heading}</td><td>{value}</td></tr><tr><td>品種</td><td>雑種</td></tr><tr><td>毛色</td><td>茶</td></tr></table></div>")
    src = CENTERS[slug]
    return build(src, Recipe.load(ROOT / src.recipe), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))]).animals


def test_eight_centers_share_the_recipe() -> None:
    assert len(CENTERS) == 8


@pytest.mark.parametrize("slug", CENTERS)
def test_the_day_it_was_posted_is_not_the_day_it_was_found(slug: str) -> None:
    (a,) = read(slug, "掲載年月日", "R8.12.16")
    assert a["shelter_date"] is None and a["management_no"] == "9-9-101"
    (b,) = read(slug, "保護収容年月日", "令和8年12月24日")
    assert b["shelter_date"] == "令和8年12月24日" and a["id"] == b["id"]


def test_a_child_with_a_small_number_without_a_photo_is_still_listed() -> None:
    """年度の初めの番号（9-3-5）で写真がまだ無い子。保護日が空になっても捨てない。"""
    (a,) = read("pref_yamaguchi_shunan", "掲載年月日", "R9.4.8", no="9-3-5", photo="")
    assert a["management_no"] == "9-3-5" and a["shelter_date"] is None
