"""島根県 浜田保健所の迷子・収容のページを新しい掲載元（pref_shimane-16〜-18）として足す（POLICY.md 方針 7・13・26・41。W006 T662）。

浜田保健所のトップ（hamada_hoken/）のリンクのうち、台帳に無かったもの:
- -16 収容動物情報（公示。koji/）: 松江保健所（pref_shimane）と同じ作りの一覧（ul.page_list）から、公示のページ（1 頭 = 表 1 つ）を辿る（sheltered）
- -17 住民の方が保護している迷子動物の情報（volunteer-jyoutojyouhou1.html）・-18 住民の方が（家庭で）飼育している動物の新しい
  飼い主を募集（jumin_kainusibosyu.html。飼い主の手放し。方針 41）は、トップに「…がいない場合はリンク先のページが表示されません」
  とある消えるページなので、2026-12-07 に方針 61・68 で浜田保健所のトップのリンクのみにした（test_registry_w006_shimane_policy61_1206.py）
「飼い主の方が迷子になった動物を探しています」（maigodoubutuno.html）は、2026-12-06 は HTTP 404（2026-03 までは子のいる版がある。
トップに「対象動物がいない場合はリンク先のページが表示されません」）。URL は台帳に入れず、保健所のトップ（hamada_hoken/）を
リンクのみで足す（pref_shimane-25。方針 61。test_registry_w006_shimane_policy61_1206.py）。
ネットワークなし。fixture は 2026-12-06 の実ページの本文と Wayback の版。
"""

from pathlib import Path

import yaml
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
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/hamada_hoken/"
KOJI = BASE + "koji/"
ADDRESS = "〒697-0041 島根県浜田市片庭町254"


def _fx(name: str) -> str:
    return (FIX / f"w006_pref_shimane-{name}.html").read_text(encoding="utf-8")


def _koji(pages: dict[str, str]) -> Collected:
    return collect_one(SOURCES["pref_shimane-16"], FakeFetcher(pages))


def test_registered_with_kind_mode_photo_and_contacts() -> None:
    want = {
        # 公示のページには衛生指導課の番号が無く、ページ下の案内欄の「浜田保健所 電話：0855-29-5537（代表）」だけ
        # 写真は 2026-12-14 の島根県の返事で ok（test_registry_w006_replies_1215.py）
        "pref_shimane-16": (KOJI, "sheltered", "recipe", "ok", "0855-29-5537"),
    }
    for slug, (url, kind, mode, photo, phone) in want.items():
        s = SOURCES[slug]
        assert (s.url, s.kind, s.mode, s.photo, s.enabled, s.species) == (
            url,
            kind,
            mode,
            photo,
            True,
            "mixed",
        ), slug
        assert (s.municipality, s.prefecture, s.phone, s.address) == (
            "島根県 浜田保健所",
            "島根県",
            phone,
            ADDRESS,
        ), slug
        assert s.verified_phone_url == url and s.verified_address_url == url, slug
        if mode == "recipe":
            assert (ROOT / s.recipe).exists(), slug
        else:
            assert s.recipe is None, slug


def test_handover_page_is_link_only_and_says_why() -> None:
    n = str(RAW["pref_shimane-18"].get("note") or "")
    assert "飼い主が自分のペットを手放すための掲示板なのでリンクのみ（POLICY.md 方針 41）" in n
    assert "2026-12-06" in n
    c = collect_one(SOURCES["pref_shimane-18"], FakeFetcher({}))
    assert c.status == "link_only" and c.result is None


# --- -16 収容動物情報（公示） --------------------------------------------------------------------------------------------
def test_notice_of_today_is_one_injured_cat_without_photo() -> None:
    c = _koji(
        {
            KOJI: _fx("16_list_20261206"),
            KOJI + "syuyou2.html": _fx("16_syuyou2_20261206"),
        }
    )
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = c.result.animals
    # 公示のページに犬猫の別は無い（詳細 PDF にだけある）。一覧のリンクの文字「収容した猫の公示情報を掲載しました」で猫にする
    # （2026-12-06 #194 reviewer m1）。写真の欄は「負傷動物のため写真の掲載はありません」
    assert (
        a["management_no"],
        a["shelter_date"],
        a["location"],
        a["species"],
        a["note"],
        a["image_url"],
        a["kind"],
        a["source_url"],
    ) == (
        "26-022",
        "令和8年12月1日",
        "浜田市竹迫町",
        "cat",
        "負傷動物のため写真の掲載はありません 公示期間：令和8年12月2日~12月9日",
        None,
        "sheltered",
        KOJI + "syuyou2.html",
    )


def test_notice_of_2025_10_reads_the_dog_with_photos() -> None:
    c = _koji(
        {
            KOJI: _fx("16_list_wb20251023"),
            KOJI + "syuyou.html": _fx("16_syuyou_wb20251022"),
        }
    )
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = c.result.animals
    # 一覧のリンクの文字「迷子犬の収容動物情報を更新しました」で犬にする
    assert (a["management_no"], a["shelter_date"], a["location"], a["note"], a["species"]) == (
        "2025-16",
        "令和7年10月20日",
        "浜田市旭町丸原",
        "公示期間：令和7年10月22日~10月29日",
        "dog",
    )
    assert a["image_url"] == KOJI + "syuyou.data/kouji1.jpg"


def test_notice_species_stays_unknown_when_the_link_text_does_not_say_it() -> None:
    # リンクの文字に犬・猫が無い日は、今までどおり種別なし
    lst = _fx("16_list_20261206").replace("収容した猫の公示情報", "収容動物の公示情報")
    c = _koji({KOJI: lst, KOJI + "syuyou2.html": _fx("16_syuyou2_20261206")})
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = c.result.animals
    assert a["species"] is None and a["management_no"] == "26-022"


def test_zero_day_is_the_empty_list() -> None:
    # 公示する子のいない日（Wayback 2025-04-26・2026-06-09）は一覧の ul.page_list が空
    c = _koji({KOJI: _fx("16_list_wb20250426")})
    assert c.status == "empty", c.error


def test_notice_without_the_animal_table_is_not_zero() -> None:
    # 一覧にリンクがあるのに、辿った先に収容動物の表が無い日（作りが変わった日）は 0 頭と言わない
    html = _fx("16_syuyou2_20261206").replace("<caption>収容動物</caption>", "")
    c = _koji({KOJI: _fx("16_list_20261206"), KOJI + "syuyou2.html": html})
    assert c.status != "empty"


def test_lost_page_that_is_gone_today_is_not_added() -> None:
    urls = {s.url for s in SOURCES.values()}
    assert BASE + "maigodoubutuno.html" not in urls
