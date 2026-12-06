"""島根県 県央保健所のページを新しい掲載元（pref_shimane-14・-15）として足す（POLICY.md 方針 7・13・26・41。W006 T662）。

県央保健所のトップ（kenou_hoken/）のリンク 4 本のうち:
- 保護動物情報（top.html）と譲渡動物情報（top2.html）は、子のいない日にページ自体が無くなる作りで、2026-12-06 はどちらも HTTP 404。
  この 2 ページの URL は台帳に入れず、保健所のトップ（kenou_hoken/）をリンクのみで足す（pref_shimane-21・-22。方針 61。
  test_registry_w006_shimane_policy61_1206.py）
- -14 住民の方が保護している動物情報（zyuumin_hogo.html）: 住民が保護している迷子（sheltered。方針 7）
- -15 家庭で飼育中の動物の譲渡情報（zyuminzyouto.html）: 飼い主の手放しなのでリンクのみ（方針 41）
ネットワークなし。fixture は 2026-12-06 の実ページの本文。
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
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/kenou_hoken/"
SHELTER = BASE + "zyuumin_hogo.html"
HANDOVER = BASE + "zyuminzyouto.html"
ADDRESS = "〒694-0041 島根県大田市長久町長久ハ7-1"


def _collect(html: str) -> Collected:
    return collect_one(SOURCES["pref_shimane-14"], FakeFetcher({SHELTER: html}))


def _fx() -> str:
    return (FIX / "w006_pref_shimane-14_20261206.html").read_text(encoding="utf-8")


def test_residents_sheltered_page_is_a_sheltered_recipe_with_photos_held() -> None:
    s = SOURCES["pref_shimane-14"]
    assert (s.kind, s.mode, s.photo, s.enabled, s.species) == (
        "sheltered",
        "recipe",
        "pending",
        True,
        "mixed",
    )
    assert (s.url, s.municipality, s.prefecture) == (SHELTER, "島根県 県央保健所", "島根県")
    # 電話はこのページの「島根県県央保健所衛生指導課（TEL：0854-84-9806）」、所在地はページ下の案内欄
    assert (s.phone, s.address) == ("0854-84-9806", ADDRESS)
    assert s.verified_phone_url == SHELTER and s.verified_address_url == SHELTER
    assert (ROOT / s.recipe).exists()


def test_household_handover_page_is_link_only() -> None:
    s = SOURCES["pref_shimane-15"]
    assert (s.kind, s.mode, s.photo, s.enabled, s.species, s.recipe) == (
        "adoption",
        "link_only",
        "no",
        True,
        "mixed",
        None,
    )
    assert (s.url, s.municipality) == (HANDOVER, "島根県 県央保健所")
    # 電話はこのページの「衛生指導課（TEL：0854-84-9812）」
    assert (s.phone, s.address) == ("0854-84-9812", ADDRESS)
    assert s.verified_phone_url == HANDOVER and s.verified_address_url == HANDOVER
    n = str(RAW["pref_shimane-15"].get("note") or "")
    assert "飼い主が自分のペットを手放すための掲示板なのでリンクのみ（POLICY.md 方針 41）" in n
    assert "2026-12-06" in n
    c = collect_one(s, FakeFetcher({}))
    assert c.status == "link_only" and c.result is None


def test_reads_the_cat_sheltered_by_a_resident_from_the_row_written_with_th() -> None:
    # 一覧の表は見出しも値も th。値の行の写真のリンク先（juumin-animal.html。性別が「メス」）は読まず、一覧の行（「オス」）を出す
    c = _collect(_fx())
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = c.result.animals
    assert (
        a["shelter_date"],
        a["location"],
        a["species"],
        a["breed"],
        a["sex"],
        a["color"],
        a["age"],
        a["note"],
        a["kind"],
    ) == (
        "令和7年1月18日",
        "大田市長久町土江",
        "cat",
        "雑種",
        "オス",
        "キジ白",
        "2~3歳",
        "首輪なし",
        "sheltered",
    )
    assert a["image_url"] == BASE + "zyuumin_hogo.data/hogoneko.jpg"
    assert a["source_url"] == SHELTER


def test_zero_day_is_not_decided_without_evidence() -> None:
    # 0 頭の日の書き方は未確認（Wayback に版が無い）。表の値の行が無くなった日も 0 頭と言い切らない（読めなかった扱い）
    html = _fx()
    start = html.index("<tr>", html.index("</tr>"))
    end = html.index("</tbody>")
    assert _collect(html[:start] + html[end:]).status == "failed"


def test_pages_that_disappear_on_days_without_animals_are_not_added() -> None:
    urls = {s.url for s in SOURCES.values()}
    for gone in (BASE + "top.html", BASE + "top2.html"):
        assert gone not in urls
