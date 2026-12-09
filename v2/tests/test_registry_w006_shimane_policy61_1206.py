"""子のいない日にページごと消える島根県の保健所のページを、保健所のトップのリンクのみで足す（POLICY.md 方針 61。W006 T662）。

県央保健所の保護動物情報（kenou_hoken/top.html）・譲渡動物情報（top2.html）、隠岐保健所の保護動物情報（oki_hoken/hogo.html）・
譲渡動物情報（jouto.html）、浜田保健所の「飼い主の方が迷子になった動物を探しています」（hamada_hoken/maigodoubutuno.html）は、
子のいない日にページ自体が無くなる（各保健所のトップに「…がいない場合はリンク先のページが表示されません」とある。
2026-11-29・12-06 は 404）。方針 61（12/6）: 保健所のページをリンクのみで足し、毎日の通知に出さない。子のいる日も oneco には子を出さず、
自治体のページで見てもらう。404 を 0 頭と読む仕組みは作らない。消えるページの URL を直接台帳に入れない（子のいない日にリンクが切れる）。
電話・所在地は保健所のトップのページで確かめられたものだけ（方針 17）。情報源の一覧のリンクの語は、行き先が保健所のページだと
分かるよう link_label にした（宮城県「宮城県公式ホームページへ」の前例）。2026-12-08 に県の「著作権・リンク等について」に合わせ、島根県の全行を
「島根県公式ホームページへ」にした（test_registry_w006_shimane_reply_1208.py）。ネットワークなし。

2026-12-07（方針 68「県ごとの個別の要件を増やさない」）: 県央・浜田の住民のページ 4 つも、トップに「…がいない場合はリンク先の
ページが表示されません」とある消えるページなので、子のいる日も例外を作らず方針 61 を当てる。県央の 2 つ（住民が保護している動物
zyuumin_hogo.html・家庭で飼育中の動物の譲渡 zyuminzyouto.html。旧 -14・-15）は、同じトップ・同じ区分のリンク（-21・-22）が
あるので台帳から外す。浜田の 2 つ（住民が保護している迷子 volunteer-jyoutojyouhou1.html・住民が飼育している動物の新しい飼い主
募集 jumin_kainusibosyu.html）は -17・-18 を浜田保健所のトップのリンクのみにする。消えるページは、毎月の別ページの検出
（discover --pages）で候補に出ないよう、discover_known.yaml の pages: に、扱っている掲載元を付けて載せる。
"""

from pathlib import Path

import pytest
import yaml
from collector.discover import load_known_pages, norm
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {
    d["slug"]: d
    for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))[
        "sources"
    ]
}
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/"
KENOU = (
    "島根県 県央保健所",
    "0854-84-9806",
    "〒694-0041 島根県大田市長久町長久ハ7-1",
    "島根県公式ホームページへ",
)
OKI = (
    "島根県 隠岐保健所",
    "08512-2-9715",
    "〒685-0015 島根県隠岐郡隠岐の島町港町塩口24",
    "島根県公式ホームページへ",
)
HAMADA = (
    "島根県 浜田保健所",
    "0855-29-5537",
    "〒697-0041 島根県浜田市片庭町254",
    "島根県公式ホームページへ",
)
# slug: (台帳の url＝保健所のトップ, kind, 消えるページ, 保健所)
NEW = {
    "pref_shimane-21": (BASE + "kenou_hoken/", "sheltered", BASE + "kenou_hoken/top.html", KENOU),
    "pref_shimane-22": (BASE + "kenou_hoken/", "adoption", BASE + "kenou_hoken/top2.html", KENOU),
    "pref_shimane-23": (BASE + "oki_hoken/", "sheltered", BASE + "oki_hoken/hogo.html", OKI),
    "pref_shimane-24": (BASE + "oki_hoken/", "adoption", BASE + "oki_hoken/jouto.html", OKI),
    "pref_shimane-25": (
        BASE + "hamada_hoken/",
        "lost",
        BASE + "hamada_hoken/maigodoubutuno.html",
        HAMADA,
    ),
    # 2026-12-07（方針 68）: 浜田の住民のページ 2 つも、トップのリンクのみ
    "pref_shimane-17": (
        BASE + "hamada_hoken/",
        "sheltered",
        BASE + "hamada_hoken/volunteer-jyoutojyouhou1.html",
        HAMADA,
    ),
    "pref_shimane-18": (
        BASE + "hamada_hoken/",
        "adoption",
        BASE + "hamada_hoken/jumin_kainusibosyu.html",
        HAMADA,
    ),
}
# 2026-12-07（方針 68）: 県央の住民のページ 2 つは、同じトップ・同じ区分のリンク（-21・-22）に任せて台帳に入れない
KENOU_RESIDENTS = {
    BASE + "kenou_hoken/zyuumin_hogo.html": "pref_shimane-21",
    BASE + "kenou_hoken/zyuminzyouto.html": "pref_shimane-22",
}


class _NoFetch:
    def get(self, *a: object, **k: object) -> None:
        raise AssertionError("link_only のページを取得しようとした")


@pytest.mark.parametrize("slug", sorted(NEW))
def test_top_page_is_link_only_without_photo(slug: str) -> None:
    url, kind, _, (municipality, phone, address, label) = NEW[slug]
    s = SOURCES[slug]
    assert (s.mode, s.photo, s.enabled, s.kind, s.species, s.recipe) == (
        "link_only",
        "no",
        True,
        kind,
        "mixed",
        None,
    )
    assert (s.url, s.municipality, s.prefecture) == (url, municipality, "島根県")
    # 電話は保健所のトップの動物の節の番号（県央 衛生指導課・隠岐 環境衛生課）。浜田のトップは案内欄の代表番号だけ
    assert (s.phone, s.address) == (phone, address)
    assert s.verified_phone_url == url and s.verified_address_url == url
    assert s.link_label == label


@pytest.mark.parametrize("slug", sorted(NEW))
def test_note_names_the_vanishing_page_and_the_policy(slug: str) -> None:
    _, _, gone, _ = NEW[slug]
    n = str(RAW[slug].get("note") or "")
    assert "方針 61" in n and "2026-12-06" in n
    assert gone.rsplit("/", 1)[-1] in n


@pytest.mark.parametrize("slug", sorted(NEW))
def test_collect_does_not_fetch(slug: str) -> None:
    c = collect_one(SOURCES[slug], _NoFetch())  # type: ignore[arg-type]
    assert c.status == "link_only" and c.result is None


def test_vanishing_pages_are_not_in_the_registry() -> None:
    urls = {s.url for s in SOURCES.values()}
    for _, _, gone, _ in NEW.values():
        assert gone not in urls


def test_one_source_per_kind_and_health_center() -> None:
    # 同じトップを指す 2 件（保護と譲渡）は kind で分かれる。同じ保健所・同じ kind のリンクのみを重ねて足さない
    keys = [(SOURCES[s].url, SOURCES[s].kind) for s in NEW]
    assert len(keys) == len(set(keys))


def test_kenou_residents_pages_are_left_to_the_top_links() -> None:
    # 旧 -14（住民が保護している動物）・-15（家庭で飼育中の動物の譲渡）は台帳から外し、読み方のレシピも残さない
    assert "pref_shimane-14" not in SOURCES and "pref_shimane-15" not in SOURCES
    for gone in ("pref_shimane-14", "pref_shimane-17"):
        assert not (ROOT / "recipes" / f"{gone}.yaml").exists(), gone
    urls = {s.url for s in SOURCES.values()}
    for page, top in KENOU_RESIDENTS.items():
        assert page not in urls
        assert (SOURCES[top].url, SOURCES[top].mode) == (BASE + "kenou_hoken/", "link_only")


def test_vanishing_pages_are_known_to_the_page_discovery() -> None:
    # 毎月の別ページの検出で候補に出さない（status: covered と、扱っている掲載元）
    known = load_known_pages()
    pages = {gone: slug for slug, (_, _, gone, _) in NEW.items()} | KENOU_RESIDENTS
    for page, slug in pages.items():
        k = known.get(norm(page))
        assert k is not None, page
        assert (k.status, k.slugs) == ("covered", [slug]), page
        assert "方針 61" in k.note, page
