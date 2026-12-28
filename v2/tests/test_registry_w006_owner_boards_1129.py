"""W006 飼い主の手放しの掲示板（越谷市以外の 23 ページ）をリンクのみの掲載元として台帳に足す（POLICY.md 方針 6・41・26）。

2026-11-17 は「市民間の譲渡で載せない」と決めて discover_known.yaml の pages: に excluded で置いていた。方針 41 が置き換えたので、
越谷市（city_koshigaya-5。#155）と同じく、リンクのみ（mode: link_only・photo: "no"）で台帳に足し、discover_known は covered にする。
2026-11-29 に 23 ページを開き直し、どれも「掲載されている動物は飼い主の自宅にいる（自治体は収容していない）」掲示板だと確かめた。

あわせて、リンクのみの掲載元が公開サイトでどう出るか（情報源の一覧の文言・子が載らない・電話と所在地が出ない）を、
収集（run）から site/build.py まで通して確かめる。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from collector.discover import norm
from collector.registry import load_sources
from collector.run import run

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {d["slug"]: d for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
KNOWN = yaml.safe_load((ROOT / "registry" / "discover_known.yaml").read_text(encoding="utf-8"))["pages"]

PHRASE = "飼い主が自分のペットを手放すための掲示板なのでリンクのみ（POLICY.md 方針 41）"
YAMAGUCHI = "https://www.pref.yamaguchi.lg.jp/site/doubutuaigo/"
SAITAMA = "https://www.pref.saitama.lg.jp/b0716/doubutu-kaikata-kainushisagashikeijiban-"
HOKKAIDO = "https://www.{}.pref.hokkaido.lg.jp/hk/kks/"

# slug: (url, kind の species, 電話, 所在地)。電話と所在地は、そのページに書いてあるものだけ（方針 17）
NEW: dict[str, tuple[str, str, str | None, str | None]] = {
    "city_miyazaki-8": ("https://www.city.miyazaki.miyazaki.jp/life/pet/protection/51367.html", "cat", "0985-85-6011", None),
    "city_miyazaki-9": ("https://www.city.miyazaki.miyazaki.jp/life/pet/protection/84989.html", "dog", "0985-85-6011", None),
    "pref_yamaguchi-2": (YAMAGUCHI + "206095.html", "cat", "083-973-8315", "〒754-0891 山口市陶10943-12（山口県動物愛護センター）"),
    "pref_yamaguchi-3": (YAMAGUCHI + "212824.html", "dog", "083-973-8315", "〒754-0891 山口市陶10943-12（山口県動物愛護センター）"),
    "pref_yamaguchi-4": (YAMAGUCHI + "134549.html", "cat", "083-973-8315", "〒754-0891 山口市陶10943-12（山口県動物愛護センター）"),
    "pref_yamaguchi-5": (YAMAGUCHI + "10031.html", "dog", "083-973-8315", "〒754-0891 山口市陶10943-12（山口県動物愛護センター）"),
    "pref_saitama_center_honsho-3": (SAITAMA + "h.html", "mixed", "048-536-2465", "埼玉県熊谷市板井123"),
    "pref_saitama_center_minami-3": (SAITAMA + "m.html", "mixed", "048-855-0484", "さいたま市桜区在家473"),
    "hokkaido_sorachi-5": (HOKKAIDO.format("sorachi") + "inunekonoteitirann.html", "mixed", "0126-20-0045", "北海道岩見沢市8条西5丁目"),
    "hokkaido_ishikari-5": (HOKKAIDO.format("ishikari") + "kansei/kainusisagasinote-rist.html", "mixed", "011-231-4111", "北海道札幌市中央区北3条西7丁目道庁別館"),
    "hokkaido_shiribeshi-4": (HOKKAIDO.format("shiribeshi") + "kainusisagasinote.html", "mixed", "0136-23-1354", "北海道虻田郡倶知安町北1条東2丁目後志合同庁舎"),
    "hokkaido_tokachi-3": (HOKKAIDO.format("tokachi") + "noteeturan.html", "mixed", "0155-26-9028", "北海道帯広市東3条南3丁目1番地"),
    "hokkaido_kushiro-3": (HOKKAIDO.format("kushiro") + "174686.html", "mixed", "0154-43-9155", "北海道釧路市浦見2丁目2番54号"),
    "hokkaido_oshima-4": (HOKKAIDO.format("oshima") + "inuneko2/inunekojouhou.html", "mixed", "0138-47-9439", "北海道函館市美原4丁目6番16号渡島合同庁舎内"),
    "hokkaido_hiyama-3": (
        "https://www.hiyama.pref.hokkaido.lg.jp/hk/kks/a0003/b0006/kainusisagasi/139915.html", "mixed", "0139-52-6500", "北海道檜山郡江差町字陣屋町336-3"),
    "hokkaido_rumoi-3": (HOKKAIDO.format("rumoi") + "atarashiikainushi/inunekoyuzuri.html", "mixed", "0164-42-8404", "北海道留萌市住之江町2丁目1-2"),
    "spec_toyohashi_aikuru-3": (
        "https://toyohashi-aikuru.jp/animal_category/forum-to-find-new-home-for-your-pets?animal_type=dog", "dog", None, None),
    "spec_toyohashi_aikuru-4": (
        "https://toyohashi-aikuru.jp/animal_category/forum-to-find-new-home-for-your-pets?animal_type=cat", "cat", None, None),
    "city_yamagata-4": (
        "https://www.city.yamagata-yamagata.lg.jp/kurashi/pet/1006550/1005144.html", "mixed", "023-681-1210", None),
    "city_sendai-4": (
        "https://www.city.sendai.jp/kurashi/shizen/petto/hogodobutsu/note/", "mixed", "022-258-1626", "仙台市宮城野区扇町6-3-3"),
    "city_otaru-2": ("https://www.city.otaru.lg.jp/docs/2020101100124", "mixed", "0134-22-3118", None),
    "city_sapporo-5": ("https://www.city.sapporo.jp/s049/34246.html", "mixed", "011-736-6134", "〒060-0022 札幌市中央区北22条西15丁目3-6"),
}

# discover_known.yaml の pages: のキー（正規化した URL）→ 台帳の slug。埼玉県の入口は 本所・南支所 の 2 ページへの案内
KEYS: dict[str, list[str]] = {
    "city.miyazaki.miyazaki.jp/life/pet/protection/51367.html": ["city_miyazaki-8"],
    "city.miyazaki.miyazaki.jp/life/pet/protection/84989.html": ["city_miyazaki-9"],
    "pref.yamaguchi.lg.jp/site/doubutuaigo/206095.html": ["pref_yamaguchi-2"],
    "pref.yamaguchi.lg.jp/site/doubutuaigo/212824.html": ["pref_yamaguchi-3"],
    "pref.yamaguchi.lg.jp/site/doubutuaigo/134549.html": ["pref_yamaguchi-4"],
    "pref.yamaguchi.lg.jp/site/doubutuaigo/10031.html": ["pref_yamaguchi-5"],
    "pref.saitama.lg.jp/b0716/doubutu-kaikata-kainushisagashikeijiban-h.html": ["pref_saitama_center_honsho-3"],
    "pref.saitama.lg.jp/b0716/doubutu-kaikata-kainushisagashikeijiban-m.html": ["pref_saitama_center_minami-3"],
    "pref.saitama.lg.jp/b0716/doubutu-kaikata-kainushisagashikeijiban-1.html": [
        "pref_saitama_center_honsho-3", "pref_saitama_center_minami-3"],
    "sorachi.pref.hokkaido.lg.jp/hk/kks/inunekonoteitirann.html": ["hokkaido_sorachi-5"],
    "ishikari.pref.hokkaido.lg.jp/hk/kks/kansei/kainusisagasinote-rist.html": ["hokkaido_ishikari-5"],
    "shiribeshi.pref.hokkaido.lg.jp/hk/kks/kainusisagasinote.html": ["hokkaido_shiribeshi-4"],
    "tokachi.pref.hokkaido.lg.jp/hk/kks/noteeturan.html": ["hokkaido_tokachi-3"],
    "kushiro.pref.hokkaido.lg.jp/hk/kks/174686.html": ["hokkaido_kushiro-3"],
    "oshima.pref.hokkaido.lg.jp/hk/kks/inuneko2/inunekojouhou.html": ["hokkaido_oshima-4"],
    "hiyama.pref.hokkaido.lg.jp/hk/kks/a0003/b0006/kainusisagasi/139915.html": ["hokkaido_hiyama-3"],
    "rumoi.pref.hokkaido.lg.jp/hk/kks/atarashiikainushi/inunekoyuzuri.html": ["hokkaido_rumoi-3"],
    "toyohashi-aikuru.jp/animal_category/forum-to-find-new-home-for-your-pets?animal_type=dog": ["spec_toyohashi_aikuru-3"],
    "toyohashi-aikuru.jp/animal_category/forum-to-find-new-home-for-your-pets?animal_type=cat": ["spec_toyohashi_aikuru-4"],
    "city.yamagata-yamagata.lg.jp/kurashi/pet/1006550/1005144.html": ["city_yamagata-4"],
    "city.sendai.jp/kurashi/shizen/petto/hogodobutsu/note": ["city_sendai-4"],
    "city.otaru.lg.jp/docs/2020101100124": ["city_otaru-2"],
    "city.sapporo.jp/inuneko/note/note.html": ["city_sapporo-5"],
}


REDIRECTED_OR_ENTRANCE = {
    "city.sapporo.jp/inuneko/note/note.html",
    "pref.saitama.lg.jp/b0716/doubutu-kaikata-kainushisagashikeijiban-1.html",
}


class _NoFetch:
    def get(self, *a: object, **k: object) -> None:
        raise AssertionError("link_only のページを取得しようとした")


def test_twenty_three_pages_and_twenty_two_sources() -> None:
    assert len(KEYS) == 23 and len(NEW) == 22
    assert {s for v in KEYS.values() for s in v} == set(NEW)


@pytest.mark.parametrize("slug", sorted(NEW))
def test_new_source_is_link_only_without_photo(slug: str) -> None:
    url, species, phone, address = NEW[slug]
    s = SOURCES[slug]
    assert (s.mode, s.photo, s.enabled, s.kind, s.species) == ("link_only", "no", True, "adoption", species)
    assert s.url == url and s.phone == phone and s.address == address
    assert s.recipe is None   # 読まないのでレシピは無い


@pytest.mark.parametrize("slug", sorted(NEW))
def test_note_has_reason_and_the_date_the_page_was_checked(slug: str) -> None:
    n = str(RAW[slug].get("note") or "")
    assert PHRASE in n and "2026-11-29" in n


@pytest.mark.parametrize("slug", sorted(NEW))
def test_contact_provenance_only_for_values_that_exist(slug: str) -> None:
    _, _, phone, address = NEW[slug]
    d = RAW[slug]
    assert bool(d.get("verified_phone_url")) == (phone is not None)
    assert bool(d.get("verified_address_url")) == (address is not None)
    assert bool(d.get("verified_at")) == (phone is not None or address is not None)


def test_slugs_continue_the_existing_numbering_without_gaps() -> None:
    for slug in NEW:
        family, _, n = slug.rpartition("-")
        before = [f"{family}-{int(n) - 1}"] + ([family] if int(n) == 2 else [])   # -2 の前は -1 か、番号の無い最初の 1 件
        if slug == "pref_yamaguchi-2":   # 番号の無い最初の 1 件は、2026-12-28 に健康福祉センターごとの 8 件に分けた（T683）
            before = ["pref_yamaguchi_shunan"]
        assert any(b in SOURCES for b in before), slug


@pytest.mark.parametrize("slug", sorted(NEW))
def test_collect_does_not_fetch(slug: str) -> None:
    from collector.run import collect_one

    c = collect_one(SOURCES[slug], _NoFetch())  # type: ignore[arg-type]
    assert c.status == "link_only" and c.result is None


@pytest.mark.parametrize("key", sorted(KEYS))
def test_discover_known_follows_the_registry(key: str) -> None:
    v = KNOWN[key]
    assert v["status"] == "covered" and v["slugs"] == KEYS[key]
    assert "リンクのみ" in v["note"] and "方針 41" in v["note"] and "載せない" not in v["note"]
    if key not in REDIRECTED_OR_ENTRANCE:   # 札幌市は 301 で移った先を、埼玉県の入口は 2 ページへの案内なので、キーと URL が一致しない
        assert [norm(SOURCES[s].url) for s in v["slugs"]] == [key]


def test_no_owner_board_is_left_excluded() -> None:
    left = [k for k, v in KNOWN.items() if v["status"] == "excluded"
            and any(w in v["note"] for w in ("市民間の譲渡", "市民から市民", "飼い主からの", "飼い主募集", "飼い主さがしノート"))]
    assert left == []


def test_other_excluded_rows_are_untouched() -> None:
    # 動物の一覧が無い案内のハブ・手続きの案内・登録フォームは、飼い主の手放しの掲示板ではないので excluded のまま
    assert KNOWN["pref.tottori.lg.jp/220718.htm"]["status"] == "excluded"
    assert KNOWN["city.sagamihara.kanagawa.jp/kosodate/kenko/1026628/pet/1019993.html"]["status"] == "excluded"
    assert KNOWN["city.koshigaya.saitama.jp/kurashi_shisei/fukushi/hokenjo/pet/jouto/keijiban.html"]["slugs"] == ["city_koshigaya-5"]


# 後から同じ理由（飼い主の手放し）でリンクのみにした掲載元。2026-12-06 島根県の保健所のページ（test_registry_w006_shimane_*_1206.py）
# 2026-12-07: 県央の -15 は方針 61・68 で台帳から外した（県央保健所のトップのリンク -22 に任せる）
LATER = {"pref_shimane-13", "pref_shimane-18", "pref_shimane-20"}


def test_only_targets_carry_this_phrase() -> None:
    carriers = sorted(k for k, d in RAW.items() if PHRASE in str(d.get("note") or ""))
    assert carriers == sorted(set(NEW) | LATER)


def test_existing_neighbours_are_not_changed() -> None:
    # 同じ掲載元の他のページ（保護された子・市が収容した子を読んでいるもの）は今のまま
    for slug in ("city_sendai-1", "city_otaru-1", "city_yamagata-1", "city_sapporo-3", "pref_saitama_center_honsho-2",
                 "spec_toyohashi_aikuru-1", "pref_yamaguchi_shunan"):
        assert SOURCES[slug].mode == "recipe", slug
    for slug in ("city_koshigaya-5", "city_miyazaki-2", "hokkaido_sorachi-1"):
        assert SOURCES[slug].mode == "link_only", slug


# --- 公開サイトでどう出るか（収集 → site/build.py） ---------------------------------------------------------------

CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_owner_boards", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    tmp = tmp_path_factory.mktemp("owner_boards")
    out = run([SOURCES[s] for s in NEW], "2026-11-29", out_dir=tmp / "data", fetcher=_NoFetch(), enabled=False)  # type: ignore[arg-type]
    dist = tmp / "dist"
    _load_build().build_site(out, CONFIG, dist)
    return dist, out


def test_collection_reads_no_animals_from_them(built: tuple[Path, dict[str, Any]]) -> None:
    _, out = built
    assert out["animals"] == [] and out["held"] is False
    assert {s["slug"]: s["status"] for s in out["sources"]} == dict.fromkeys(NEW, "link_only")
    assert all(s["count"] == 0 for s in out["sources"])


def test_sources_page_lists_each_one_as_link_only_with_its_link(built: tuple[Path, dict[str, Any]]) -> None:
    dist, _ = built
    html = (dist / "sources" / "index.html").read_text(encoding="utf-8")
    assert html.count("このページは一覧を読み取らず、リンクだけ載せています") == len(NEW)
    assert html.count('class="src st-link_only"') == len(NEW)
    for slug, (url, *_rest) in NEW.items():
        assert SOURCES[slug].name in html, slug
        assert f'href="{url.replace("&", "&amp;")}"' in html, slug
    # 「◯ 頭」と出る行（読めている掲載元の言い方）は無い
    assert "頭</b>" not in html
    assert "最新の情報はリンク先でご確認ください" in html


def test_sources_page_shows_no_phone_or_address(built: tuple[Path, dict[str, Any]]) -> None:
    dist, _ = built
    html = (dist / "sources" / "index.html").read_text(encoding="utf-8")
    for slug, (_u, _s, phone, address) in NEW.items():
        if phone:
            assert phone not in html, slug
        if address:
            assert address not in html, slug


def test_public_data_json_has_no_contacts_and_no_animals(built: tuple[Path, dict[str, Any]]) -> None:
    dist, _ = built
    d = json.loads((dist / "data.json").read_text(encoding="utf-8"))
    assert d["animals"] == []
    by = {s["slug"]: s for s in d["sources"]}
    assert set(by) == set(NEW)
    for slug, s in by.items():
        for k in ("phone", "address", "verified_phone_url", "verified_address_url"):
            assert s[k] is None, (slug, k)
        assert s["url"] == NEW[slug][0] and s["status"] == "link_only"


def test_no_animal_pages_or_cards_come_from_them(built: tuple[Path, dict[str, Any]]) -> None:
    dist, _ = built
    assert not list((dist / "animals").glob("*/index.html")) if (dist / "animals").exists() else True
    top = (dist / "index.html").read_text(encoding="utf-8")
    assert 'class="card' not in top


# --- reviewer の minor（2026-11-29） ------------------------------------------------------------------------------

MIXED_WITH_FINDERS = ["pref_yamaguchi-4", "hokkaido_hiyama-3"]   # 実ページに保護した人の掲載が混ざる
FINDER_PHRASE = "保護した人の掲載も含むが、飼い主（保護した人）のもとにいる子で、自治体は収容していない"


@pytest.mark.parametrize("slug", MIXED_WITH_FINDERS)
def test_note_says_finders_listings_are_included(slug: str) -> None:
    assert FINDER_PHRASE in str(RAW[slug]["note"])


def test_note_does_not_claim_it_for_pages_without_finders() -> None:
    for slug in ("pref_yamaguchi-2", "pref_yamaguchi-3", "pref_yamaguchi-5"):
        assert FINDER_PHRASE not in str(RAW[slug]["note"]), slug


@pytest.mark.parametrize("slug", [s for s in NEW if s.startswith("hokkaido_")])
def test_hokkaido_note_states_the_scope_of_the_reply(slug: str) -> None:
    n = str(RAW[slug]["note"])
    assert "「リンクは問題ない」の範囲。この掲示板のページは名指しで聞いたものではない" in n
    assert "2026-11-20" in n and "T630" in n and "転載" in n
