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
from collector.registry import ROOT, Source, load_sources
from test_night_ask_t704_20261230 import RECIPE, URL, _li, _page, _src
from test_night_fix_run_t704_20261231 import FIXED, FixNight, _cards, _draft, _found

FIX = ROOT / "tests" / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _build(html: str, source: Source, recipe: Recipe) -> list[dict[str, Any]]:
    return build(source, recipe, [Doc(url=source.url, html=html, soup=BeautifulSoup(html, "lxml"))]).animals


def _rows(html: str, species: str = "dog", **fields: str) -> list[dict[str, Any]]:
    """項目ごとの正規表現を書いたレシピで、ul の li を読む。"""
    src = Source(slug="x", name="x", municipality="x", prefecture="東京都", url=URL, kind="sheltered", species=species)
    return _build(f"<ul>{html}</ul>", src, Recipe.from_dict({"rows": "li", "fields": {k: {"regex": v} for k, v in fields.items()}}))


def _read(slug: str, html: str) -> list[dict[str, Any]]:
    src = SOURCES[slug]
    return _build(html, src, Recipe.load(src.recipe_path))


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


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


@pytest.mark.parametrize(("words", "n"), [("種類 雑種 収容先 本所", 1), ("場所 北町 収容先 本所", 0)])
def test_the_place_also_counts_once_for_a_page_of_its_own(words: str, n: int) -> None:
    """一覧から辿った 1 頭 1 枚のページ。写真も番号も日も無くても、種類と場所（今いる場所でもよい）が読めれば載せる。"""
    src = Source(slug="x", name="x", municipality="x", prefecture="東京都", url=URL, kind="sheltered", species="dog")
    recipe = Recipe.from_dict({"rows": "body", "fields": {k: {"regex": v} for k, v in (
        ("breed", r"種類 (\S+)"), ("location", r"場所 (\S+)"), ("kept_at", r"収容先 (\S+)"))}})
    html = f"<html><body><p>{words}</p></body></html>"
    got = build(src, recipe, [Doc(url=f"{URL}1.html", html=html, soup=BeautifulSoup(html, "lxml"), parent_url=URL)]).animals
    assert [(a["source_url"], a["kept_at"]) for a in got] == [(f"{URL}1.html", "本所")] * n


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


# ---------------------------------------------------------------- 施設の名前を「保護・発見場所」に入れていた掲載元

@pytest.mark.parametrize("slug", [f"kumamoto_doubutuaigo-{i}" for i in (1, 2, 7, 8, 9, 10)])
def test_kumamoto(slug: str) -> None:
    # 2027-01-03 から 1 頭ずつのページを読む（T715）。施設の名前は、一覧の「保健所」がそのページでは「連絡先」
    html = ('<dl class="animal-detail"><dt>ナンバー</dt><dd>AM00199</dd><dt>写真</dt><dd><img class="sp-image" src="/a.jpg"></dd><dt>種類</dt><dd>雑種</dd>'
            "<dt>性別</dt><dd>オス</dd><dt>保護した日</dt><dd>2026年10月30日</dd><dt>連絡先</dt><dd>天草保健所</dd><dt>電話番号</dt><dd>0969-23-0299</dd></dl>")
    (a,) = _read(slug, html)
    assert (a["location"], a["kept_at"], a["phone"]) == (None, "天草保健所", "0969-23-0299")


def test_fukui_tells_where_it_was_found_and_where_it_is() -> None:
    page = _fx("t519v_g3_fapscsite1_today.html")
    assert [(a["management_no"], a["location"], a["kept_at"]) for a in _read("fapscsite-1", page)[:2]] == [
        ("HD26378", "坂井市 坂井町田島窪", "本所"), ("No.8T-10-4", None, "保護主宅(丹南エリア) 問い合わせ先:本所")]
    assert [(a["location"], a["kept_at"]) for a in _read("fapscsite-1_reinan", page)] == [("敦賀市 沢", "嶺南支所(敦賀市)")]
    page = _fx("w006_fapscsite-2_p2_20261107.html")
    both = _read("fapscsite-2", page) + _read("fapscsite-2_reinan", page)
    assert both and all(a["location"] is None and a["kept_at"] for a in both)


@pytest.mark.parametrize(("slug", "office"), [("fapscsite-1", "本所"), ("fapscsite-1_reinan", "嶺南支所(敦賀市)")])
def test_fukui_leaves_the_place_blank_when_only_the_facility_is_written(slug: str, office: str) -> None:
    html = ('<article class="animal-item animal_kind-dog"><h2 class="entry-title">管理番号:HD26001</h2><dl class="spec">'
            f"<dt>収容場所</dt><dd>{office}</dd><dt>品種</dt><dd>雑種</dd></dl></article>")
    assert [(a["location"], a["kept_at"]) for a in _read(slug, html)] == [(None, office)]


def test_aichi() -> None:
    html = ('<html><body><div>No . 尾263012 尾張支所(一宮市) 雑種 白黒 オス 4.20kg 10歳5ヵ月 特徴 人なつこい 管理番号 x</div>'
            '<img src="https://x.example/y.jpg?w=1024"><a>猫の飼い方講習会へ</a></body></html>')
    (a,) = _read("wannyan_navi_aichi", html)
    assert (a["location"], a["kept_at"], a["breed"], a["management_no"]) == (None, "尾張支所(一宮市)", "雑種", "尾263012")


@pytest.mark.parametrize("slug", ["yokosuka_doubutu-4", "yokosuka_doubutu-5", "yokosuka_doubutu-6"])
@pytest.mark.parametrize("found", [None, "本町"])
def test_yokosuka(slug: str, found: str | None) -> None:
    # 同じサイトの保護のページでは「収容場所」は見つかった場所（本町など）。譲渡のページには今この欄が無い
    cells = [("整理番号", "26-111"), ("分類", "猫(譲渡)"), ("種類", "MIX"), ("性別", "オス"), *([("収容場所", found)] if found else [])]
    rows = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in cells)
    (a,) = _read(slug, f'<html><body><div id="photos"><img src="a.jpg"></div><table>{rows}</table></body></html>')
    assert (a["location"], a["kept_at"]) == (found, "横須賀市動物愛護センター")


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
