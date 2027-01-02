"""今いる施設や預かり先の名前は「今いる場所」（kept_at）に出し、「保護・発見場所」（location）に入れない（T690。POLICY.md 方針 70）。

- 見つかった場所か、今いる場所の片方だけを書く掲載元があるので、捨てる行の判定と ID では、2 つで 1 つの場所として数える。
  施設の名前を location から kept_at に移しても、載る子と ID は変わらない。
- 夜に AI が直した案の晩は、AI の一覧と比べられないので、備考と同じく出さない。
ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.ai_repair import _diff_animals, heading_in_values
from collector.extract import build
from collector.members import split_members
from collector.recipe import Doc, Recipe
from collector.registry import ROOT, Source
from test_night_ask_t704_20261230 import RECIPE, URL, _li, _page, _src
from test_night_fix_run_t704_20261231 import FIXED, FixNight, _cards, _draft, _found


def _build(html: str, source: Source, recipe: Recipe) -> list[dict[str, Any]]:
    return build(source, recipe, [Doc(url=source.url, html=html, soup=BeautifulSoup(html, "lxml"))]).animals


def _rows(html: str, species: str = "dog", **fields: str) -> list[dict[str, Any]]:
    """項目ごとの正規表現を書いたレシピで、ul の li を読む。"""
    src = Source(slug="x", name="x", municipality="x", prefecture="東京都", url=URL, kind="sheltered", species=species)
    return _build(f"<ul>{html}</ul>", src, Recipe.from_dict({"rows": "li", "fields": {k: {"regex": v} for k, v in fields.items()}}))


# ---------------------------------------------------------------- 読み取り

DAY = r"(\d+月\d+日)"
SAME_DAY = "<li>11月1日 収容先 A保健所</li><li>11月1日 収容先 B保健所</li><li>11月1日 収容先 B保健所</li>"   # 写真も番号も無い


def test_moving_the_facility_out_of_the_place_keeps_the_animals_and_their_ids() -> None:
    before = _rows(SAME_DAY, shelter_date=DAY, location=r"収容先 (\S+)")
    after = _rows(SAME_DAY, shelter_date=DAY, kept_at=r"収容先 (\S+)")
    assert [(a["location"], a["kept_at"]) for a in before] == [("A保健所", None), ("B保健所", None)]
    assert [(a["location"], a["kept_at"]) for a in after] == [(None, "A保健所"), (None, "B保健所")]
    assert [a["id"] for a in before] == [a["id"] for a in after] and len({a["id"] for a in after}) == 2


def test_reading_the_facility_as_well_does_not_change_ids() -> None:
    page = "<li>11月1日 場所 北町 収容先 本所</li><li>11月1日 場所 南町 収容先 本所</li>"
    before = _rows(page, shelter_date=DAY, location=r"場所 (\S+)")
    after = _rows(page, shelter_date=DAY, location=r"場所 (\S+)", kept_at=r"収容先 (\S+)")
    assert [a["id"] for a in before] == [a["id"] for a in after] and [a["kept_at"] for a in after] == ["本所", "本所"]


@pytest.mark.parametrize(("words", "n"), [
    ("種類 雑種 収容先 本所", 1),
    ("収容先 本所", 0),
    ("場所 北町 収容先 本所", 0),   # 2 つとも場所。0 頭の雛形に残った行を、動物として載せない
])
def test_the_two_places_count_as_one_when_rows_that_are_not_animals_are_dropped(words: str, n: int) -> None:
    got = _rows(f"<li>番号 26-0101 {words}</li>", species="mixed",
                management_no=r"番号 (\S+)", breed=r"種類 (\S+)", location=r"場所 (\S+)", kept_at=r"収容先 (\S+)")
    assert len(got) == n


def test_animals_of_one_post_each_get_their_own_facility() -> None:
    got = split_members({"name": "みき、まる", "kept_at": "みき→本所　まる→支所"}, "")
    assert got is not None and [(m.fields["name"], m.fields["kept_at"]) for m in got] == [("みき", "本所"), ("まる", "支所")]


# ---------------------------------------------------------------- サイト

def test_the_site_shows_it_under_its_own_name() -> None:
    spec = importlib.util.spec_from_file_location("oneco_site_build_t690", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cfg = json.loads((ROOT / "site" / "config.json").read_text(encoding="utf-8"))
    a = {"id": "k00000000001", "source": "x", "municipality": "熊本県", "prefecture": "熊本県", "kind": "sheltered", "species": "dog",
         "source_url": "https://x.example/", "location": "山鹿市", "kept_at": "山鹿保健所", "shelter_date": "2026年10月30日"}

    def table(**change: Any) -> dict[str, str]:
        soup = BeautifulSoup(mod.build_animal(cfg, {"date": "2027-01-02"}, {**a, **change}), "lxml")
        return {d.dt.get_text(): d.dd.get_text() for d in soup.select("div:has(> dt)")}

    got = table()
    assert list(got)[:3] == ["保護日", "保護・発見場所", "今いる場所"]
    assert (got["保護・発見場所"], got["今いる場所"]) == ("山鹿市", "山鹿保健所")
    assert "今いる場所" not in table(kept_at=None) and "保護・発見場所" not in table(location=None)


# ---------------------------------------------------------------- 夜に AI が直す案

KEPT = RECIPE.replace("fields:", 'fields:\n  kept_at: {regex: "収容先 (\\\\S+)"}')
BOTH = '"ul.animals li, ul.cards li"'   # 前の作りと今夜の作り


def _night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recipe: str) -> FixNight:
    n = FixNight(tmp_path, monkeypatch, _src(tmp_path, recipe=recipe))
    n.run("2026-12-01", _page(_li("26-0101", "/img/a1.jpg", "収容先 本所")))
    return n


def test_a_night_read_by_a_draft_leaves_it_blank_and_keeps_it_in_the_draft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    n = _night(tmp_path, monkeypatch, KEPT)
    assert n.animals("2026-12-01")[0]["kept_at"] == "本所"
    n.run("2026-12-02", _cards("26-0102", more="収容先 支所"), _found("26-0102"), _draft(KEPT.replace('"ul.animals li"', BOTH)))
    assert [(a["management_no"], a["kept_at"]) for a in n.animals("2026-12-02")] == [("26-0102", None)]
    assert "kept_at" in yaml.safe_load((n.data / "proposals" / "w1.yaml").read_text(encoding="utf-8"))["fields"]


def test_a_draft_that_drops_it_is_sent_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    n = _night(tmp_path, monkeypatch, KEPT)
    n.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft(FIXED), _draft(KEPT.replace('"ul.animals li"', BOTH)))
    assert "項目が空になる: kept_at（1 頭）" in n.wrote[1] and n.numbers("2026-12-02") == ["26-0102"]


def test_a_draft_that_reads_it_another_way_is_told_to_people(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    n = _night(tmp_path, monkeypatch, KEPT)
    other = KEPT.replace('"ul.animals li"', BOTH).replace("収容先 ", "(?:収容先|いる所) ")
    n.run("2026-12-02", _cards("26-0102", more="いる所 支所"), _found("26-0102"), _draft(other))
    assert n.numbers("2026-12-02") == ["26-0102"] and n.animals("2026-12-02")[0]["kept_at"] is None
    assert "kept_at の読み方を変えた（一覧とは比べられない）" in n.message("2026-12-02")


def test_a_draft_cannot_add_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    n = _night(tmp_path, monkeypatch, RECIPE)
    n.run("2026-12-02", _cards("26-0102", more="収容先 支所"), _found("26-0102"), _draft(KEPT.replace('"ul.animals li"', BOTH)), _draft())
    assert "項目 kept_at は足せない（一覧と比べられない）" in n.wrote[1] and n.numbers("2026-12-02") == ["26-0102"]


def test_the_checks_of_the_place_see_it_too() -> None:
    assert heading_in_values([{"kept_at": "収容日"}]) and not heading_in_values([{"kept_at": "保護主宅(坂井エリア) 問い合わせ先:本所"}])
    a = {"id": "1", "kept_at": "本所"}
    assert _diff_animals([a], [{"id": "1", "kept_at": None}]) and _diff_animals([a], [{"id": "1", "kept_at": "支所"}]) and not _diff_animals([a], [dict(a)])
