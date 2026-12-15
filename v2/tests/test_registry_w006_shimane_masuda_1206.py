"""島根県 益田保健所の収容動物・負傷動物の節を新しい掲載元（pref_shimane-19）として足す（POLICY.md 方針 13・26。W006 T662）。

益田保健所の「保護している動物の情報」（masuda_hoken/doubutuaigo/hogosyudoubutu.html）は、1 ページに「収容動物・負傷動物」の節
（迷子・収容）と「譲渡対象動物」の節（里親募集）が並ぶ。譲渡の節は pref_shimane-7 が読んでいて、収容の節は台帳に無かった。
区分が違うので、同じ URL で slug を分ける（docs/RECIPE.md「1 つのページに区分が混ざるとき」。岩手県の前例）。
収容の節は 1 頭 = caption「益公示2025-007」「管理番号：益公示2026-001（…）」の表 1 つ。0 頭の日は「現在、収容動物情報はありません。」
（Wayback 2024-05〜2025-11 の 0 頭の版と 2026-12-06 に出て、子のいた 2025-11-05・2026-05-18 の版には出ない）。

益田保健所の「住民の方からの譲渡希望動物の情報」（juuminnjoutoitiran.html）は pref_shimane-20 でリンクのみ（方針 41）。ページに
「住民の方が譲渡を希望されている動物」「譲受希望の方、譲渡希望の方どちらにもお相手の連絡先をお伝えします」とあり、飼い主の手放し
（2026-12-06 #194 reviewer m2。最初の版では「手放しか保護した子かが書いていない」として足していなかったが、事実と違った）。
隠岐保健所の「保護動物情報」（oki_hoken/hogo.html）は子のいない日にページが無くなる作りで、URL を直接は台帳に入れない（方針 61）。
ネットワークなし。fixture は 2026-12-06 の実ページの本文と Wayback の版。
"""

from pathlib import Path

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
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/"
URL = BASE + "masuda_hoken/doubutuaigo/hogosyudoubutu.html"
DATA = BASE + "masuda_hoken/doubutuaigo/hogosyudoubutu.data/"


def _fx(name: str) -> str:
    return (FIX / f"w006_pref_shimane-{name}.html").read_text(encoding="utf-8")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({URL: html}))


def _hits(html: str) -> list[object]:
    doc = Doc(url=URL, html=html, soup=BeautifulSoup(html, "lxml"))
    return list(empty_hits(Recipe.load(ROOT / SOURCES["pref_shimane-19"].recipe), [doc]))


def test_shelter_section_is_its_own_sheltered_slug_on_the_same_page() -> None:
    s = SOURCES["pref_shimane-19"]
    # 写真は 2026-12-14 の島根県の返事で ok（test_registry_w006_replies_1215.py）
    assert (s.kind, s.mode, s.photo, s.enabled, s.species) == (
        "sheltered",
        "recipe",
        "ok",
        True,
        "mixed",
    )
    assert (s.url, s.municipality, s.prefecture) == (URL, "島根県 益田保健所", "島根県")
    # 電話は同ページの「問い合わせ先：益田保健所衛生指導課（0856-31-9552）」（譲渡の節の pref_shimane-7 と同じ）、所在地はページ下の案内欄
    assert (s.phone, s.address) == ("0856-31-9552", "〒698-0007 島根県益田市昭和町13-1")
    assert s.verified_phone_url == URL and s.verified_address_url == URL
    assert (ROOT / s.recipe).exists()
    assert SOURCES["pref_shimane-7"].url == URL and SOURCES["pref_shimane-7"].kind == "adoption"


def test_zero_day_of_today_is_confirmed_by_its_sentence() -> None:
    c = _collect("pref_shimane-19", _fx("19_zero_20261206"))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_reads_the_two_animals_of_2025_11_and_the_sentence_does_not_hold_that_day() -> None:
    html = _fx("19_wb20251105")
    assert _hits(html) == []
    c = _collect("pref_shimane-19", html)
    assert c.status == "ok", c.error
    assert c.result is not None
    got = {
        a["management_no"]: (
            a["shelter_date"],
            a["location"],
            a["species"],
            a["breed"],
            a["size"],
            a["sex"],
            a["note"],
            a["image_url"],
            a["kind"],
        )
        for a in c.result.animals
    }
    assert got == {
        "益公示2025-007": (
            "10月29日",
            "益田市 遠田町",
            "cat",
            "雑種",
            "小",
            "不明",
            "負傷動物のため 画像は掲載しません",
            None,
            "sheltered",
        ),
        "益公示2025-008": (
            "10月29日",
            "鹿足郡吉賀町上高尻",
            "dog",
            "雑種",
            "中",
            "オス",
            None,
            DATA + "IMG_2025-10-29-12-23-51-942.jpg",
            "sheltered",
        ),
    }


def test_reads_the_cat_of_2026_05_whose_caption_carries_the_number() -> None:
    html = _fx("19_wb20260518")
    assert _hits(html) == []
    c = _collect("pref_shimane-19", html)
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = c.result.animals
    assert (
        a["management_no"],
        a["shelter_date"],
        a["location"],
        a["species"],
        a["breed"],
        a["size"],
        a["sex"],
    ) == ("益公示2026-001", "4月28日", "益田市西平原町", "cat", "雑種", "中", "不明")
    assert a["image_url"] == DATA + "260428-3-1.jpeg"


def test_the_two_slugs_do_not_read_each_others_section() -> None:
    # 2024-09 は収容 0 頭・譲渡 1 頭（譲犬2024-001）。収容の slug は 0 頭、譲渡の slug は 1 頭のまま
    html = _fx("7_wb20240916")
    assert _collect("pref_shimane-19", html).status == "empty"
    # 2025-11-05 は収容 2 頭・譲渡 0 頭（「現在、譲渡動物情報はありません。」）。譲渡の slug は 0 頭
    assert _collect("pref_shimane-7", _fx("19_wb20251105")).status == "empty"


def test_pages_not_added() -> None:
    urls = {s.url for s in SOURCES.values()}
    assert BASE + "oki_hoken/hogo.html" not in urls


JUUMIN = BASE + "masuda_hoken/doubutuaigo/juuminnjoutoitiran.html"


def test_residents_handover_page_is_link_only() -> None:
    s = SOURCES["pref_shimane-20"]
    assert (s.kind, s.mode, s.photo, s.enabled, s.species, s.recipe) == (
        "adoption",
        "link_only",
        "no",
        True,
        "mixed",
        None,
    )
    assert (s.url, s.municipality, s.prefecture) == (JUUMIN, "島根県 益田保健所", "島根県")
    # 電話は同ページの「益田保健所衛生指導課（0856-31-9552）」、所在地はページ下の案内欄
    assert (s.phone, s.address) == ("0856-31-9552", "〒698-0007 島根県益田市昭和町13-1")
    assert s.verified_phone_url == JUUMIN and s.verified_address_url == JUUMIN
    n = str(RAW["pref_shimane-20"].get("note") or "")
    assert "飼い主が自分のペットを手放すための掲示板なのでリンクのみ（POLICY.md 方針 41）" in n
    assert "2026-12-06" in n and "譲受希望の方、譲渡希望の方どちらにも" in n
    c = collect_one(s, FakeFetcher({}))
    assert c.status == "link_only" and c.result is None


def test_shelter_note_does_not_say_the_handover_page_is_unclear() -> None:
    # 最初の版の -19 の note は「手放しか住民が保護した子かがページに書いていない」としていたが、事実と違った
    n = str(RAW["pref_shimane-19"].get("note") or "")
    assert "書いていない" not in n
    assert "pref_shimane-20" in n
