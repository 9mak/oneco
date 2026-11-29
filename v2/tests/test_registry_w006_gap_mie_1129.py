"""三重県動物愛護推進センター（あすまいる）の譲渡の 3 ページを新しい掲載元（pref_mie-1〜3）として足す（POLICY.md 方針 13）。

里親募集の掲載元が 1 つも無かった三重県（台帳は四日市市の保護動物の公示と、三重県動物愛護管理センター mie_dakc の迷い犬情報だけ）。
mie_dakc のサイトの「犬の譲渡」「猫の譲渡」は 2017-05 から譲渡事業をあすまいるが実施すると案内するだけで、一覧は県のサイト（pref.mie.lg.jp/ASMILE/）にある。
ネットワークなし。fixture は 2026-11-29 の実ページの本文の枠（#section1）と、動物のいた日・0 頭の日の Wayback（wb<日付>）。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
URL = {
    "pref_mie-1": "http://www.pref.mie.lg.jp/ASMILE/70463044506_00001.htm",
    "pref_mie-2": "http://www.pref.mie.lg.jp/ASMILE/70463044506_00002.htm",
    "pref_mie-3": "http://www.pref.mie.lg.jp/douaigo/HP/m0306100035.htm",
}


def _fx(name: str) -> str:
    return (FIX / f"w006_{name}.html").read_text(encoding="utf-8")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({URL[slug]: html}))


@pytest.mark.parametrize("slug", list(URL))
def test_new_sources_are_adoption_recipes_with_photos_held(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.kind, s.photo) == ("recipe", True, "adoption", "pending")
    assert s.url == URL[slug]
    assert (s.phone, s.address) == ("059-253-1238", "〒514-1254 津市森町2438-2")
    assert s.verified_phone_url == URL[slug] and s.verified_address_url == URL[slug]
    assert (ROOT / s.recipe).exists()
    assert s.prefecture == "三重県"


def test_species_follow_the_pages() -> None:
    assert [SOURCES[s].species for s in ("pref_mie-1", "pref_mie-2", "pref_mie-3")] == [
        "dog",
        "cat",
        "mixed",
    ]


def test_pages_do_not_overlap_the_existing_mie_sources() -> None:
    old = {s.url for s in SOURCES.values() if s.prefecture == "三重県" and s.slug not in URL}
    assert old == {
        "http://mie-dakc.server-shared.com/maigoinujyouhou.html",
        "https://www.city.yokkaichi.lg.jp/www/contents/1001000000924/index.html",
    }
    assert not (set(URL.values()) & old)


def test_dog_page_reads_the_eight_dogs() -> None:
    c = _collect("pref_mie-1", _fx("pref_mie-1_20261129"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.rows, len(res.animals), len(res.dropped)) == (8, 8, 0)
    assert [a["name"] for a in res.animals] == [
        "ジョニー",
        "ききょう",
        "りんどう",
        "ぎんじ",
        "はるき",
        "りりこ",
        "ポッター",
        "小梅",
    ]
    assert {a["species"] for a in res.animals} == {"dog"} and len(
        {a["id"] for a in res.animals}
    ) == 8
    by = {a["name"]: a for a in res.animals}
    j = by["ジョニー"]
    assert (j["breed"], j["sex"], j["color"], j["age"], j["size"]) == (
        "雑種",
        "オス",
        "黒白",
        "2歳",
        "18.6kg",
    )
    # 「譲渡に向け調整中」は決まっていないので載せ、状態は note に残る
    assert "※ただいま譲渡に向け調整中です。" in j["note"]
    assert "※ただいま、新しい飼い主さんを募集中です。" in by["ききょう"]["note"]
    # 色の欄が無い子は、色に次の欄（推定年齢）を入れない
    g = by["ぎんじ"]
    assert (g["breed"], g["sex"], g["color"], g["age"], g["size"]) == (
        "雑種",
        "オス",
        None,
        "11歳",
        "15.8kg",
    )
    assert (by["小梅"]["breed"], by["小梅"]["color"]) == ("紀州犬", "黒")
    assert (
        by["ポッター"]["color"] == "白茶"
    )  # 名前の caption の「（写真をクリックすると動画をご覧いただけます。）」は名前に入れない
    assert j["source_url"] == URL["pref_mie-1"]
    assert j["image_url"] == "http://www.pref.mie.lg.jp/common/content/001284110.jpg"


def test_cat_page_drops_the_eight_whose_new_owner_was_found() -> None:
    c = _collect("pref_mie-2", _fx("pref_mie-2_20261129"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.rows, len(res.animals), len(res.dropped)) == (15, 7, 8)
    assert [a["name"] for a in res.animals] == [
        "なほ",
        "もっちゃ",
        "ビンゴ",
        "フーカ",
        "まっちゃ",
        "きよまさ",
        "きよ",
    ]
    assert {a["species"] for a in res.animals} == {"cat"}
    text = " ".join(str(v) for a in res.animals for v in a.values() if v)
    for gone in (
        "ルビー",
        "アクア",
        "ちぃちぃ",
        "こいちろう",
        "のぶかつ",
        "レム",
        "見つかりました",
    ):
        assert gone not in text
    by = {a["name"]: a for a in res.animals}
    assert (
        by["なほ"]["breed"],
        by["なほ"]["sex"],
        by["なほ"]["color"],
        by["なほ"]["age"],
        by["なほ"]["size"],
    ) == ("雑種", "メス(不妊手術済み)", "キジ白", "7歳齢", "3.22kg")
    # トライアル中（赤字の「※」と本文が別の strong に割れて書かれた子を含む）は決まっていないので載せ、note に出る
    assert (
        "ただいまトライアル中です" in by["ビンゴ"]["note"]
        and "ただいまトライアル中です" in by["フーカ"]["note"]
    )
    assert "譲渡に向け調整中" in by["きよまさ"]["note"]
    assert not any("つむぎちゃんのへや" in (a["name"] or "") for a in res.animals)


def test_health_center_page_zero_day_by_its_sentence_both_wordings() -> None:
    for name in ("pref_mie-3_zero_20261129", "pref_mie-3_zero_wb20260721"):
        c = _collect("pref_mie-3", _fx(name))
        assert c.status == "empty", (name, c.error)
        assert c.result is not None and c.result.animals == []


def test_health_center_page_reads_animals_of_the_older_layouts_and_drops_the_handed_over() -> None:
    c = _collect("pref_mie-3", _fx("pref_mie-3_wb20240523"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) >= 1
    assert all("譲渡しました" not in (a["note"] or "") for a in res.animals)
    assert len(res.dropped) >= 1 and all("status: 譲渡しました" in d.reason for d in res.dropped)
    first = res.animals[0]
    assert (first["breed"], first["sex"], first["age"], first["size"]) == (
        "雑種",
        "メス",
        "推定年齢6~7歳",
        "中型(10kgくらい)",
    )
    assert first["species"] is None and first["name"] is None
    c2 = _collect("pref_mie-3", _fx("pref_mie-3_wb20250120"))
    assert c2.status == "ok", c2.error
    assert c2.result is not None
    assert [(a["sex"], a["age"]) for a in c2.result.animals][:2] == [
        ("女の子", "10歳(推定)"),
        ("女の子", "5歳(推定)"),
    ]


def test_health_center_zero_sentence_does_not_hold_on_days_with_animals() -> None:
    recipe = Recipe.load(ROOT / SOURCES["pref_mie-3"].recipe)
    for name in ("pref_mie-3_wb20240523", "pref_mie-3_wb20250120"):
        html = _fx(name)
        assert "掲載可能な情報はありません" not in html
        doc = Doc(url=URL["pref_mie-3"], html=html, soup=BeautifulSoup(html, "lxml"))
        assert empty_hits(recipe, [doc]) == [], name


def test_no_contact_in_the_notes() -> None:
    for slug, name in (
        ("pref_mie-1", "pref_mie-1_20261129"),
        ("pref_mie-2", "pref_mie-2_20261129"),
    ):
        res = _collect(slug, _fx(name)).result
        assert res is not None
        assert all(
            "@" not in (a["note"] or "") and "059-253" not in (a["note"] or "") for a in res.animals
        )
