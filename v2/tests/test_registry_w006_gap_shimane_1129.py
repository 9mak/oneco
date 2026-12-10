"""島根県の保健所の「譲渡動物情報」5 ページを新しい掲載元（pref_shimane-3〜7）として足す（POLICY.md 方針 13）。

里親募集の掲載元が 1 つも無かった島根県（台帳は松江保健所の収容動物 2 ページ pref_shimane・-2 だけ）。環境省リンク集の島根県・松江市のページが案内する
県の保健所のページに、譲渡動物の一覧がある: 松江・雲南・出雲・浜田・益田。県央・隠岐は、譲渡動物のいない日はリンク先のページ自体が無くなる作りで
2026-11-29 は HTTP 404（足していない）。出雲市内・県央の「家庭で飼育中の動物の譲渡情報」は飼い主の手放しなので足していない（方針 41）。
ネットワークなし。fixture は 2026-11-29 の実ページの本文（main）と、子のいた日・列の作りが違う日の Wayback（wb<日付>）。
"""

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
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/"
URL = {
    "pref_shimane-3": BASE + "matsue_hoken/jyouto/jyotodobutujyoho.html",
    "pref_shimane-4": BASE + "unnan_hoken/hogo/jyouto-info.html",
    "pref_shimane-5": BASE + "izumo_hoken/zyoutodoubutuzyouhouitirann.html",
    "pref_shimane-6": BASE + "hamada_hoken/joutojouhou.html",
    "pref_shimane-7": BASE + "masuda_hoken/doubutuaigo/hogosyudoubutu.html",
}
CONTACT = {
    "pref_shimane-3": (
        "0852-61-8875",
        "〒690-0011 島根県松江市東津田町1741-3（いきいきプラザ島根３階）",
    ),
    "pref_shimane-4": ("0854-42-9667", "〒699-1396 島根県雲南市木次町里方531-1"),
    "pref_shimane-5": ("0853-21-8788", "出雲市塩冶町223-1（出雲保健所）"),
    "pref_shimane-6": ("0855-29-5558", "〒697-0041 島根県浜田市片庭町254"),
    "pref_shimane-7": ("0856-31-9552", "〒698-0007 島根県益田市昭和町13-1"),
}


def _fx(name: str) -> str:
    return (FIX / f"w006_{name}.html").read_text(encoding="utf-8")


def _collect(slug: str, html: str, extra: dict[str, str] | None = None) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({URL[slug]: html, **(extra or {})}))


@pytest.mark.parametrize("slug", list(URL))
def test_new_sources_are_adoption_recipes_with_photos_held(slug: str) -> None:
    s = SOURCES[slug]
    # 出雲（-5）は 2026-12-08 の返事で photo: ok（test_registry_w006_shimane_reply_1208.py）。雲南（-4）・浜田（-6）・益田（-7）は
    # 2026-12-10 の返事で ok（test_registry_w006_shimane_reply_1210.py）。松江（-3）は返事待ちで pending
    assert (s.mode, s.enabled, s.kind, s.species, s.photo) == (
        "recipe",
        True,
        "adoption",
        "mixed",
        "pending" if slug == "pref_shimane-3" else "ok",
    )
    assert s.url == URL[slug]
    assert (s.phone, s.address) == CONTACT[slug]
    assert s.verified_phone_url == URL[slug] and s.verified_address_url == URL[slug]
    assert (ROOT / s.recipe).exists()


def test_pages_do_not_overlap_the_existing_shimane_sources() -> None:
    # 2026-11-29 の時点の島根県の掲載元は松江保健所の収容動物 2 ページだけだった（保健所の迷子・収容のページは
    # 2026-12-06 に pref_shimane-8 から足した。test_registry_w006_shimane_*_1206.py）
    old = {SOURCES[s].url for s in ("pref_shimane", "pref_shimane-2")}
    assert old == {
        BASE + "matsue_hoken/doubutu/",
        BASE + "matsue_hoken/doubutu/hogozyouhou_kakobunn/syuyouari.html",
    }
    assert not (set(URL.values()) & old)


def test_the_two_prefectural_offices_without_a_page_today_are_not_added() -> None:
    # 県央（kenou_hoken/top2.html）・隠岐（oki_hoken/jouto.html）は、譲渡動物がいない日はページが無い（2026-11-29 は 404）。足していない
    # （県央保健所の住民のページ〔住民が保護している動物など〕も消えるページで、2026-12-07 に方針 61・68 でトップのリンクに任せた。
    # test_registry_w006_shimane_policy61_1206.py）
    urls = {s.url for s in SOURCES.values()}
    assert BASE + "kenou_hoken/top2.html" not in urls and BASE + "oki_hoken/jouto.html" not in urls


# --- 松江（pref_shimane-3） -----------------------------------------------------------------------------------------------
def test_matsue_reads_the_open_puppy_and_drops_the_two_already_adopted() -> None:
    c = _collect("pref_shimane-3", _fx("pref_shimane-3_20261129"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.rows, len(res.animals), len(res.dropped)) == (3, 1, 2)
    a = res.animals[0]
    assert (
        a["management_no"],
        a["name"],
        a["species"],
        a["age"],
        a["breed"],
        a["sex"],
        a["color"],
    ) == ("26D114", "つぶ", "dog", "5か月ぐらい", "雑種", "オス", "クリーム")
    assert a["note"].startswith("松江市内で令和8年5月に保護された子犬。")
    assert a["source_url"] == URL["pref_shimane-3"]
    assert a["image_url"].startswith("https://www.pref.shimane.lg.jp/")
    assert all("譲渡済" in d.text for d in res.dropped)


def test_matsue_reads_the_older_eight_column_table_by_its_headings() -> None:
    # 2024-05 の表は「保健所名」（名前）の列が無い 8 列。列の位置でなく見出しで読むので、同じ項目が取れる
    c = _collect("pref_shimane-3", _fx("pref_shimane-3_wb20240519"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert [a["management_no"] for a in res.animals] == ["23D153", "23D140", "22D215"]
    assert (
        len(res.dropped) == 1 and "譲渡済" in res.dropped[0].text
    )  # 23D167「令和6年4月３０日譲渡済」
    a = res.animals[0]
    assert (a["name"], a["species"], a["breed"], a["sex"], a["color"]) == (
        None,
        "dog",
        "雑種",
        "メス",
        "茶",
    )
    assert a["note"].startswith("6種混合ワクチン2回接種済")


# --- 雲南（pref_shimane-4） -----------------------------------------------------------------------------------------------
def test_unnan_zero_day_is_the_table_frame_without_animal_rows() -> None:
    c = _collect("pref_shimane-4", _fx("pref_shimane-4_zero_20261129"))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_unnan_reads_a_dog_row_when_there_is_one() -> None:
    c = _collect("pref_shimane-4", _fx("pref_shimane-4_wb20250207"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) == 1
    a = res.animals[0]
    assert (a["management_no"], a["species"], a["breed"], a["sex"], a["age"], a["size"]) == (
        "雲犬24-005",
        "dog",
        "雑種",
        "オス",
        "8歳位",
        "中",
    )
    assert "人懐っこく元気" in a["note"]


def test_unnan_zero_is_not_decided_by_the_sentence_or_by_a_missing_table() -> None:
    # 子のいる日の表を空にした日は 0 頭、表そのものが無い日（作りが変わった日）は 0 頭と言わない
    html = _fx("pref_shimane-4_zero_20261129")
    assert (
        _collect("pref_shimane-4", html.replace("譲渡動物一覧", "譲渡動物リスト")).status != "empty"
    )
    assert "現在保護している動物はおりません" in html


# --- 出雲（pref_shimane-5） -----------------------------------------------------------------------------------------------
def test_izumo_follows_the_list_link_and_reads_the_detail_page() -> None:
    d = BASE + "izumo_hoken/zyoutodobutu80.html"
    c = _collect(
        "pref_shimane-5",
        _fx("pref_shimane-5_list_20261129"),
        {d: _fx("pref_shimane-5_zyoutodobutu80_20261129")},
    )
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) == 1
    a = res.animals[0]
    assert (
        a["management_no"],
        a["species"],
        a["breed"],
        a["sex"],
        a["age"],
        a["size"],
        a["color"],
    ) == ("v26c023", "cat", "雑種", "オス", "推定1歳", "中", "茶トラ")
    assert (
        a["note"].startswith("大人しい性格です。")
        and "不妊・去勢処理 未" in a["note"]
        and "猫エイズ・猫白血病検査陰性" in a["note"]
    )
    assert a["source_url"] == d
    assert (
        a["image_url"].startswith("https://www.pref.shimane.lg.jp/") and ".data/" in a["image_url"]
    )


def test_izumo_does_not_follow_the_household_handover_link() -> None:
    # 一覧の下の「家庭で飼育中の動物の譲渡情報」（飼い主の手放し）は辿らない。FakeFetcher に無いページを辿れば失敗する
    d = BASE + "izumo_hoken/zyoutodobutu80.html"
    html = _fx("pref_shimane-5_list_20261129")
    assert "kateidesiikutyuunodoubutunozyoutozyouhou" in html
    c = _collect("pref_shimane-5", html, {d: _fx("pref_shimane-5_zyoutodobutu80_20261129")})
    assert c.status == "ok" and not any("kateide" in t for t in c.trace)


# --- 浜田（pref_shimane-6） -----------------------------------------------------------------------------------------------
def test_hamada_reads_one_table_as_one_animal() -> None:
    c = _collect("pref_shimane-6", _fx("pref_shimane-6_20261129"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) == 1
    a = res.animals[0]
    assert (a["management_no"], a["breed"], a["sex"], a["age"], a["size"], a["species"]) == (
        "v26c021",
        "雑種(茶トラ)",
        "オス",
        "推定生後6か月",
        "小",
        None,
    )
    assert a["name"].startswith("ちゃっぴ")
    assert "甘えん坊です" in a["note"] and "FIV陽性" in a["note"]
    assert a["image_url"].startswith("https://www.pref.shimane.lg.jp/")


def test_hamada_reads_two_tables_as_two_dogs() -> None:
    c = _collect("pref_shimane-6", _fx("pref_shimane-6_wb20250324"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    got = {a["management_no"]: (a["name"], a["breed"], a["species"], a["sex"]) for a in res.animals}
    assert got == {
        "2024-18": ("しーくん", "四国犬", "dog", "オス"),
        "2024-30": ("アサちゃん", "雑種犬", "dog", "メス"),
    }


# --- 益田（pref_shimane-7） -----------------------------------------------------------------------------------------------
def test_masuda_zero_day_is_confirmed_by_its_sentence() -> None:
    c = _collect("pref_shimane-7", _fx("pref_shimane-7_zero_20261129"))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_masuda_reads_the_adoption_dog_of_2024_09_and_the_sentence_does_not_hold_that_day() -> None:
    html = _fx("pref_shimane-7_wb20240916")
    c = _collect("pref_shimane-7", html)
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) == 1
    a = res.animals[0]
    assert (a["management_no"], a["species"], a["breed"], a["age"], a["sex"], a["color"]) == (
        "譲犬2024-001",
        "dog",
        "雑種",
        "推定10歳",
        "オス",
        "茶黒",
    )
    assert "譲渡動物情報はありません" not in html
    doc = Doc(url=URL["pref_shimane-7"], html=html, soup=BeautifulSoup(html, "lxml"))
    assert empty_hits(Recipe.load(ROOT / SOURCES["pref_shimane-7"].recipe), [doc]) == []


def test_masuda_shelter_tables_on_the_same_page_are_not_read_as_adoption() -> None:
    # 収容動物・負傷動物の節の表（caption が益公示…）は譲渡ではない。譲渡 0 頭の日に、収容の表があっても 0 頭のまま
    html = _fx("pref_shimane-7_zero_20261129")
    shelter = (
        "<table><caption>益公示2026-009</caption><tr><th>収容日</th><th>画像</th><th>保護場所</th><th>動物種 品種</th></tr>"
        "<tr><td>11月28日</td><td></td><td>益田市</td><td>猫 雑種</td></tr></table>"
    )
    c = _collect("pref_shimane-7", html.replace("</main>", shelter + "</main>", 1))
    assert c.status == "empty", c.error


def test_unnan_row_written_with_th_only_is_not_read_as_zero() -> None:
    # 出雲の一覧表は動物の行が th だけで書かれている。雲南が同じ書き方に変わった日、動物の行が td でなくても 0 頭と確定しない
    html = _fx("pref_shimane-4_zero_20261129")
    row = "<tr><th>雲犬26-001</th><th>雑種</th><th></th><th>オス</th><th>3歳</th><th>中</th><th>元気</th></tr>"
    assert "</tbody>" in html
    c = _collect("pref_shimane-4", html.replace("</tbody>", row + "</tbody>", 1))
    assert c.status != "empty"


def test_unnan_zero_day_and_dog_day_still_hold() -> None:
    assert _collect("pref_shimane-4", _fx("pref_shimane-4_zero_20261129")).status == "empty"
    assert _collect("pref_shimane-4", _fx("pref_shimane-4_wb20250207")).status == "ok"
