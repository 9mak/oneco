"""神奈川県 当所以外で保護されている犬・猫（pref_kanagawa-4・-5）の「保護日」は、PDF の「保護/目撃日」の欄から読む（受付日ではない）。

表は作り物（県の PDF の写しは公開リポジトリに置かない）。見出しの言葉と列の並びだけ 2027-01-02 の PDF と同じ。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
from datetime import date
from typing import Any

import pytest
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import ROOT, load_sources

_spec = importlib.util.spec_from_file_location("oneco_site_build_kanagawa_0103", ROOT / "site" / "build.py")
assert _spec and _spec.loader
site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site)
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUGS = ("pref_kanagawa-4", "pref_kanagawa-5")


def table(slug: str, *rows: list[str]) -> list[list[str]]:
    place = "場所" if slug == "pref_kanagawa-4" else "保護（目撃）した\n場所"
    head = ["受付番号", "受付日", "保護/目撃日", "保護/目撃", place, "品種", "毛色", "体格", "性別", "首輪", "特徴"]
    return [head, *rows]


def row(no: str, got: str, day: str, kind: str = "保護") -> list[str]:
    return [no, got, day, kind, "試験市中央", "雑種", "茶", "中", "オス", "無", ""]


def read(slug: str, *pages: list[list[str]]) -> Any:
    src = SOURCES[slug]
    return build(src, Recipe.load(ROOT / src.recipe), [Doc(url="https://example.invalid/x.pdf", pdf_text="x", pdf_tables=list(pages))])


@pytest.mark.parametrize("slug", SLUGS)
def test_the_date_is_when_the_animal_was_found_not_when_it_was_received(slug: str) -> None:
    res = read(slug, table(slug, row("120", "12月24日", "12月23日")), table(slug, row("93", "11月10日", "10月下旬")))   # 2 ページ目にも見出しの行がある
    assert [(a["management_no"], a["shelter_date"]) for a in res.animals] == [("120", "12月23日"), ("93", "10月下旬")]


@pytest.mark.parametrize("slug", SLUGS)
def test_the_page_of_the_animal_does_not_move_when_the_date_changes(slug: str) -> None:
    a, b = (read(slug, table(slug, row("120", "12月24日", d))).animals[0]["id"] for d in ("12月23日", "10月下旬"))
    assert a == b


def test_a_value_without_a_day_is_shown_as_written_after_the_dated_ones(tmp_path: Any) -> None:
    slug = "pref_kanagawa-5"
    animals = read(slug, table(slug, row("93", "11月10日", "10月下旬"), row("85", "11月2日", "10月31日"), row("120", "12月24日", "12月23日"))).animals
    site.build_site({"date": "2027-01-02", "animals": animals, "sources": []}, site.load_config(site.DEFAULT_CONFIG), tmp_path)
    page = (tmp_path / "pref" / "神奈川県" / "index.html").read_text(encoding="utf-8")
    assert sorted(animals, key=lambda a: page.index(a["id"])) == [animals[2], animals[1], animals[0]]
    assert "<dt>保護日</dt><dd>10月下旬</dd>" in (tmp_path / "animals" / animals[0]["id"] / "index.html").read_text(encoding="utf-8")
    assert site.parse_shelter_date("10月31日", date(2027, 1, 2)) == date(2026, 10, 31)   # 年の無い 10 月は来年と読まない
