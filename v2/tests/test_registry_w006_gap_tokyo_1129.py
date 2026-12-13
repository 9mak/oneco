"""東京都動物愛護相談センター「ワンニャンとうきょう 譲渡動物情報」（shuyojoho.metro.tokyo.lg.jp/generals）を新しい掲載元（tokyo_jouto-1・2）として足す（POLICY.md 方針 13）。

里親募集の掲載元が 1 つも無かった東京都。環境省リンク集の東京都のページ（動物愛護相談センター）が案内する「ワンニャンとうきょう」
（wannyan.metro.tokyo.lg.jp）の「譲渡動物情報」がこのページ。同じサイトの収容動物情報（shuyojoho_tokyo-1・2。/ と /cat）とはパスが違い、
管理番号も別の系列（譲渡は 26ネ24・25T84 など）。作りは収容動物情報と同じ（トップの #topMain の一覧から /generals/detail/<id> を辿る）。
ネットワークなし。fixture は 2026-11-29 の実ページ（犬タブは 0 頭の日）と、2024-04-21 の Wayback（犬のいる日。0 頭の文が出ないことの確認用）。
八王子市・町田市のページは、収容した動物を都の多摩支所へ移すと案内するだけで、市の一覧は無い（2026-11-29 に確認）。
"""

import dataclasses
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {
    d["slug"]: d
    for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))[
        "sources"
    ]
}
URL = {
    "tokyo_jouto-1": "https://shuyojoho.metro.tokyo.lg.jp/generals",
    "tokyo_jouto-2": "https://shuyojoho.metro.tokyo.lg.jp/generals/cat",
}
CATS = [8841, 8772, 8795, 8642, 8712, 8713, 8761, 8762]


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(slug: str, pages: dict[str, str]) -> Collected:
    # 2026-12-11 の東京都の返事で、台帳はリンクのみ・url はワンニャンとうきょうのトップになった
    # （test_registry_w006_replies_1211_tokyo.py）。レシピは残すので、一覧のページを recipe で読み続ける
    src = dataclasses.replace(SOURCES[slug], mode="recipe", url=URL[slug])
    return collect_one(src, FakeFetcher(pages))


def _cat_pages() -> dict[str, str]:
    pages = {URL["tokyo_jouto-2"]: _fx("w006_tokyo_jouto-2_list_20261129.html")}
    for n in CATS:
        pages[f"https://shuyojoho.metro.tokyo.lg.jp/generals/detail/{n}"] = _fx(
            f"w006_tokyo_jouto-2_{n}_20261129.html"
        )
    return pages


@pytest.mark.parametrize("slug", list(URL))
def test_new_sources_are_adoption_pages_with_the_center_contact(slug: str) -> None:
    # 2026-11-29 は recipe・photo pending で足した。2026-12-11 の東京都の返事で link_only・photo no・
    # url はワンニャンとうきょうのトップになった（test_registry_w006_replies_1211_tokyo.py）
    s = SOURCES[slug]
    assert (s.enabled, s.kind) == (True, "adoption")
    assert s.phone == "03-3302-3507"
    assert (
        s.address == "〒156-0056 東京都世田谷区八幡山二丁目9番地11号（東京都動物愛護相談センター）"
    )
    assert (ROOT / s.recipe).exists()
    assert s.verified_phone_url == URL[slug] and s.verified_address_url == URL[slug]


def test_species_follow_the_tabs() -> None:
    assert SOURCES["tokyo_jouto-1"].species == "dog"
    assert (
        SOURCES["tokyo_jouto-2"].species == "mixed"
    )  # 「猫・その他」のタブ。個体ページの動物名で決める


def test_pages_do_not_overlap_the_existing_tokyo_shelter_pages() -> None:
    # 収容動物情報（shuyojoho_tokyo-1・2）のレシピが読む一覧のページ。2026-12-11 から台帳の url は
    # 動物愛護相談センターのページ（リンクのみ）で、一覧のページは recipe に戻すときの url として note にある
    old = {"https://shuyojoho.metro.tokyo.lg.jp/", "https://shuyojoho.metro.tokyo.lg.jp/cat"}
    assert not (set(URL.values()) & old)


def test_dog_tab_zero_day_is_confirmed_by_its_own_sentence() -> None:
    c = _collect(
        "tokyo_jouto-1",
        {URL["tokyo_jouto-1"]: _fx("w006_tokyo_jouto-1_zero_20261129.html")},
    )
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_dog_tab_sentence_does_not_hold_on_a_day_with_a_dog() -> None:
    # 2024-04-21（犬のいる日）の一覧には 0 頭の文が出ない。出ていたら子のいる日を 0 頭と読む
    recipe = Recipe.load(ROOT / SOURCES["tokyo_jouto-1"].recipe)
    html = _fx("w006_tokyo_jouto-1_wb20240421.html")
    assert "generals/detail/" in html and "譲渡動物情報はありません" not in html
    doc = Doc(url=URL["tokyo_jouto-1"], html=html, soup=BeautifulSoup(html, "lxml"))
    assert empty_hits(recipe, [doc]) == []


def test_cat_tab_reads_the_eight_cats() -> None:
    c = _collect("tokyo_jouto-2", _cat_pages())
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.docs, len(res.animals), len(res.dropped)) == (
        8,
        8,
        0,
    )  # docs は rows を当てた個体ページ 8 枚（一覧は数えない）
    assert {a["species"] for a in res.animals} == {"cat"}
    assert len({a["id"] for a in res.animals}) == 8
    by = {a["management_no"]: a for a in res.animals}
    assert set(by) == {"26ネ24", "26N6", "26N5", "25-66", "25T84", "25T93", "25T77", "25T81"}
    shizuka = by["26ネ24"]
    assert (
        shizuka["name"],
        shizuka["breed"],
        shizuka["sex"],
        shizuka["color"],
        shizuka["size"],
        shizuka["age"],
    ) == ("しずか", "雑種", "メス", "キジトラ/白", "3.60kg", "16歳")
    assert shizuka["location"] == "本所" and by["26N6"]["location"] == "多摩支所"
    assert (
        shizuka["note"].startswith("◆センターネーム:しずか")
        and "マイクロチップ装着済" in shizuka["note"]
    )
    assert shizuka["source_url"] == "https://shuyojoho.metro.tokyo.lg.jp/generals/detail/8841"
    assert shizuka["image_url"].startswith("https://shuyojoho.metro.tokyo.lg.jp/img/upload/")
    assert by["25-66"]["sex"] == "オス(去勢含む)"


def test_animals_with_a_name_other_than_cat_are_kept_as_other() -> None:
    # 「猫・その他」のタブには、にわとり等が混ざることがある（収容動物情報の猫等と同じ）。動物名がネコ以外なら「その他」
    pages = _cat_pages()
    u = "https://shuyojoho.metro.tokyo.lg.jp/generals/detail/8841"
    pages[u] = pages[u].replace("ネコ", "ウサギ", 1)
    res = _collect("tokyo_jouto-2", pages).result
    assert res is not None
    assert {a["management_no"]: a["species"] for a in res.animals}["26ネ24"] == "other"


def test_no_private_contact_in_the_output() -> None:
    res = _collect("tokyo_jouto-2", _cat_pages()).result
    assert res is not None
    for a in res.animals:
        assert "@" not in (
            a["note"] or ""
        )  # 子ごとの問い合わせ先（施設の電話）は note に出る。メールは出ない


def test_discover_known_mentions_the_new_slugs() -> None:
    known = yaml.safe_load((ROOT / "registry" / "discover_known.yaml").read_text(encoding="utf-8"))
    for dom in ("hokeniryo.metro.tokyo.lg.jp", "shuyojoho.metro.tokyo.lg.jp"):
        assert {"tokyo_jouto-1", "tokyo_jouto-2"} <= set(known["domains"][dom]["slugs"]), dom


def test_note_keeps_each_cats_own_contact_of_the_branch() -> None:
    # 台帳の電話は本所。多摩支所の子は、子のページの問い合わせ先の枠（管理支所と電話）を note に残す
    res = _collect("tokyo_jouto-2", _cat_pages()).result
    assert res is not None
    by = {a["management_no"]: a for a in res.animals}
    assert "多摩支所" in by["26N6"]["note"] and "042-581-7435" in by["26N6"]["note"]
    assert "本所" in by["26ネ24"]["note"] and "03-3302-3507" in by["26ネ24"]["note"]
