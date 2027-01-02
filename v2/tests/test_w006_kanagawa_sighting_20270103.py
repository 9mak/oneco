"""神奈川県 当所以外で保護されている犬・猫: 「保護/目撃」の欄が「目撃情報」の行は載せない（保護した子だけを載せる）。

特徴に「保護する前から見かけていた」と書いてある保護の子は残す。全部が目撃情報の日は 0 頭と決める（PDF の表の見出しを根拠にする）。
"""

from __future__ import annotations

from typing import Any

import pytest
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import ROOT, load_sources

SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUGS = ("pref_kanagawa-4", "pref_kanagawa-5")
HEAD = ["受付番号", "受付日", "保護/目撃日", "保護/目撃", "場所", "品種", "毛色", "体格", "性別", "首輪", "特徴"]


def row(no: str, kind: str, note: str = "") -> list[str]:
    return [no, "12月24日", "12月23日", kind, "試験市中央", "雑種", "茶", "中", "オス", "無", note]


def read(slug: str, *rows: list[str], head: list[str] = HEAD) -> Any:
    return read_pages(slug, [head, *rows])


def read_pages(slug: str, *pages: list[list[str]]) -> Any:
    """ページごとに 1 つの表がある PDF。"""
    src = SOURCES[slug]
    return build(src, Recipe.load(ROOT / src.recipe), [Doc(url="https://example.invalid/x.pdf", pdf_text="x", pdf_tables=list(pages))])


@pytest.mark.parametrize("slug", SLUGS)
def test_only_the_protected_animals_are_listed(slug: str) -> None:
    res = read(slug, row("3", "保護"), row("120", "目撃情報"), row("66", "保護", "保護する1週間ほど前から見かけていた。目撃情報もあり"))
    assert [a["management_no"] for a in res.animals] == ["3", "66"] and [d.reason for d in res.dropped] == ["除外語（sighting: 目撃）"]


@pytest.mark.parametrize("slug", SLUGS)
def test_a_new_column_does_not_bring_the_sightings_back(slug: str) -> None:
    """列の番号ではなく見出しの言葉で読む。左の「保護/目撃日」にも「保護/目撃」が含まれるので、丸ごと同じ見出しの列を先に読む。"""
    rows = [["更新", *r] for r in (row("3", "保護"), row("120", "目撃情報"))]
    res = read(slug, *rows, head=["区分", *HEAD])
    assert [(a["management_no"], a["shelter_date"]) for a in res.animals] == [("3", "12月23日")]


@pytest.mark.parametrize("slug", SLUGS)
def test_a_day_with_only_sightings_is_zero(slug: str) -> None:
    res = read(slug, row("120", "目撃情報"), row("119", "目撃情報"))
    assert res.animals == [] and res.empty_confirmed and res.empty_evidence == "all_excluded+headings" and not res.ambiguous_empty


@pytest.mark.parametrize("slug", SLUGS)
def test_every_page_must_show_its_headings_to_be_zero(slug: str) -> None:
    """2 ページ目の表に見出しの行が無いと、その 1 行目の子が見出しとして消える。1 ページ目が全部目撃情報でも、0 頭とは決めない。"""
    first = [HEAD, row("120", "目撃情報")]
    res = read_pages(slug, first, [HEAD, row("119", "目撃情報")])
    assert res.animals == [] and res.empty_confirmed
    res = read_pages(slug, first, [row("4", "保護")])
    assert res.animals == [] and not res.empty_confirmed and res.ambiguous_empty and "見出しの行が無い表" in (res.ambiguous_reason or "")


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("name", ["区分", "保護・目撃", ""])
def test_when_the_column_is_renamed_or_gone_nothing_is_listed_and_it_is_not_zero(slug: str, name: str) -> None:
    """「保護/目撃」の列の名前が変わった日と消えた日。部分一致で左の「保護/目撃日」の日付を読み、目撃情報も保護中として載せてしまわない。"""
    res = read(slug, row("3", "保護"), row("120", "目撃情報"), head=[name if h == "保護/目撃" else h for h in HEAD])
    assert res.animals == [] and not res.empty_confirmed


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("cell", ["", "―", "目 撃 情 報"])
def test_a_row_whose_kind_cannot_be_read_is_not_listed(slug: str, cell: str) -> None:
    res = read(slug, row("3", "保護"), row("120", cell))
    assert [a["management_no"] for a in res.animals] == ["3"]


OTHER = ["番号", "日付1", "日付2", "区分", "所", "種", "色", "大きさ", "雌雄", "首輪", "備考"]


@pytest.mark.parametrize("slug", SLUGS)
def test_a_day_with_other_headings_is_not_zero(slug: str) -> None:
    """見出しの言葉が変わって読めない日と、「保護/目撃」の列だけが残った日。全部が目撃情報でも、0 頭とは決めない。"""
    res = read(slug, row("120", "目撃情報"), head=OTHER)
    assert res.animals == [] and not res.empty_confirmed
    res = read(slug, row("120", "目撃情報"), head=["保護/目撃" if h == "区分" else h for h in OTHER])
    assert res.animals == [] and not res.empty_confirmed and res.ambiguous_empty
    assert "見出しの項目名が一致しない" in (res.ambiguous_reason or "") and "雌雄" in (res.ambiguous_reason or "")
