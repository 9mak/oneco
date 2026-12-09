"""滋賀県動物保護管理協会の「譲渡候補およびお見合い中の犬・猫」（sapca.jp/handover）を新しい掲載元（spec_sapca-2）として足す（POLICY.md 方針 13）。

台帳には同じサイトの迷い犬猫（spec_sapca。/lost）と大津市（city_otsu）の迷子だけで、里親募集のページが無かった。
一覧（ul.list の li）が個体ページ（/handover/<番号>.html）へ案内し、1 頭 = 1 ページ（table.dogcat）。決まった子は li.sumi・
個体ページの枠 div.sumidetail・「譲渡が決まりました」。一覧の画像は detail_dog.gif / detail_cat.gif で犬猫を分けるが、個体ページには
その印が無く、「犬の大きさ・年齢ごとの譲渡待ち状況は…」「子猫・成猫別の譲渡待ち状況は…」の案内文が犬猫で違う（18 件で一覧の印と一致を確認）。
ネットワークなし。fixture は 2026-11-29 の実ページの本文の枠（協会のメールアドレスなし）。
"""

import re
from pathlib import Path

import yaml
from bs4 import BeautifulSoup
from collector.fetch import FakeFetcher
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
URL = "https://www.sapca.jp/handover"
ALL = [
    22159,
    22156,
    22106,
    22104,
    22102,
    22100,
    22098,
    22094,
    22092,
    22096,
    22089,
    22086,
    22083,
    21915,
    21574,
    21372,
    21362,
    21290,
]
DECIDED = {22089, 21574}
DOGS = {22159, 22156, 21915, 21290}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _pages(mutate=None) -> dict[str, str]:
    pages = {URL: _fx("w006_spec_sapca-2_list_20261129.html")}
    for n in ALL:
        pages[f"https://www.sapca.jp/handover/{n}.html"] = _fx(
            f"w006_spec_sapca-2_{n}_20261129.html"
        )
    return mutate(pages) if mutate else pages


def _collect(pages: dict[str, str]) -> Collected:
    return collect_one(SOURCES["spec_sapca-2"], FakeFetcher(pages))


def test_new_source_is_an_adoption_recipe_with_photos_held() -> None:
    s = SOURCES["spec_sapca-2"]
    assert (s.mode, s.enabled, s.kind, s.species, s.photo) == (
        "recipe",
        True,
        "adoption",
        "mixed",
        "pending",
    )
    assert s.url == URL
    # 電話・所在地は掲載元のページの下の欄（協会の住所・TEL）に書いてある値だけ（POLICY.md 方針 17）
    assert s.phone == "0748-75-6522"
    assert s.address == "滋賀県湖南市岩根136-98"
    assert s.verified_phone_url == URL and s.verified_address_url == URL
    assert (ROOT / s.recipe).exists()


def test_page_does_not_overlap_the_existing_shiga_sources() -> None:
    old = {s.url for s in SOURCES.values() if s.prefecture == "滋賀県" and s.slug != "spec_sapca-2"}
    assert old and URL not in old
    # 既存の sapca.jp は /lost（迷い犬猫）、大津市は市のサイト。里親募集は /handover
    assert all(
        u.startswith(("https://www.sapca.jp/lost", "https://www.city.otsu.lg.jp/")) for u in old
    )


def test_lists_the_sixteen_open_cases_and_drops_the_two_decided() -> None:
    c = _collect(_pages())
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.docs, res.rows, len(res.animals), len(res.dropped)) == (18, 18, 16, 2)
    assert {d.reason for d in res.dropped} == {"除外語（status: 決まりました）"}
    assert len({a["id"] for a in res.animals}) == 16
    # 掲載元のページのリンク先は個体ページ（detail が無いので読んだ文書の URL）
    assert {a["source_url"] for a in res.animals} == {
        f"https://www.sapca.jp/handover/{n}.html" for n in set(ALL) - DECIDED
    }


def test_species_follow_the_list_icons_for_all_eighteen() -> None:
    # 一覧の detail_dog.gif / detail_cat.gif と、個体ページの案内文から決めた種別が全件一致する
    soup = BeautifulSoup(_fx("w006_spec_sapca-2_list_20261129.html"), "lxml")
    icon = {
        int(re.search(r"/(\d+)\.html", li.a["href"]).group(1)): re.search(
            r"detail_(\w+)\.gif", li.select_one("img[src*='detail_']")["src"]
        ).group(1)
        for li in soup.select("ul.list li")
    }
    assert set(icon) == set(ALL) and {n for n, k in icon.items() if k == "dog"} == DOGS
    res = _collect(_pages()).result
    assert res is not None
    got = {
        int(re.search(r"/(\d+)\.html", a["source_url"]).group(1)): a["species"] for a in res.animals
    }
    assert got == {n: icon[n] for n in set(ALL) - DECIDED}


def test_fields_of_a_dog_and_a_cat() -> None:
    res = _collect(_pages()).result
    assert res is not None
    by = {a["source_url"].rsplit("/", 1)[1]: a for a in res.animals}
    gonta = by["22159.html"]
    assert (
        gonta["name"],
        gonta["management_no"],
        gonta["species"],
        gonta["breed"],
        gonta["sex"],
        gonta["color"],
        gonta["size"],
        gonta["age"],
    ) == ("ゴンタ", "38", "dog", "柴", "オス", "茶", "中(12Kg)", "1歳4ヶ月")
    assert "只今トライアル検討中" in gonta["note"] and "甘噛みあり。興奮しやすい。" in gonta["note"]
    kirita = by["22106.html"]
    assert (
        kirita["name"],
        kirita["management_no"],
        kirita["species"],
        kirita["sex"],
        kirita["color"],
        kirita["age"],
    ) == ("きりた", "178", "cat", "オス", "サバ", "推定1歳")
    assert "FeLV(-)" in kirita["note"]
    kurumi_like = by["22092.html"]  # 名前が「№135 はるた」型（かっこなし）、毛色の欄が空
    assert (kurumi_like["name"], kurumi_like["management_no"], kurumi_like["color"]) == (
        "はるた",
        "135",
        None,
    )
    assert all(
        a["image_url"].startswith("https://www.sapca.jp/wp-content/uploads/") for a in res.animals
    )


def test_a_day_when_only_decided_pages_are_left_is_zero_by_the_done_frame() -> None:
    # 一覧に残るのが決まった子だけの日は、個体ページの済みの枠（div.sumidetail > table.dogcat）で 0 頭と確定する
    def only_decided(pages: dict[str, str]) -> dict[str, str]:
        soup = BeautifulSoup(pages[URL], "lxml")
        for li in soup.select("ul.list li:not(.sumi)"):
            li.decompose()
        return {**pages, URL: str(soup)}

    c = _collect(_pages(only_decided))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_done_frame_renamed_is_not_zero() -> None:
    def only_decided_renamed(pages: dict[str, str]) -> dict[str, str]:
        out = dict(pages)
        soup = BeautifulSoup(pages[URL], "lxml")
        for li in soup.select("ul.list li:not(.sumi)"):
            li.decompose()
        out[URL] = str(soup)
        for n in DECIDED:
            u = f"https://www.sapca.jp/handover/{n}.html"
            out[u] = pages[u].replace("sumidetail", "donedetail")
        return out

    c = _collect(_pages(only_decided_renamed))
    assert c.status not in {"empty", "ok"}


def test_old_wording_of_a_decided_case_is_dropped_too() -> None:
    # 2019・2023 の版の一覧は、決まった子を「引き取り先が見つかりました」と書いていた（Wayback）。今の「譲渡が決まりました」と同じく載せない
    def old_wording(pages: dict[str, str]) -> dict[str, str]:
        u = "https://www.sapca.jp/handover/22100.html"
        assert "只今トライアル中" in pages[u]
        return {
            **pages,
            u: pages[u]
            .replace("飼い主候補さんと", "引き取り先が")
            .replace("只今トライアル中", "見つかりました"),
        }

    res = _collect(_pages(old_wording)).result
    assert res is not None and len(res.animals) == 15
    assert not any(a["source_url"].endswith("/22100.html") for a in res.animals)


def test_note_has_no_contact_and_text_is_the_source_wording() -> None:
    res = _collect(_pages()).result
    assert res is not None
    for a in res.animals:
        assert "@" not in (a["note"] or "")
