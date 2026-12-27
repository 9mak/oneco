"""W006 T678 熊本市の迷子（city_kumamoto-1・-2）で、市民の方が保護している子を載せない（2026-12-27・ネットワークなし）。

2026-12-25 の熊本市の返事の要旨: 市のページで「市民の方が保護しています」として掲載している動物は、写真・文字の情報・リンクとも
載せないでほしい。→ 記事にその文がある子だけを外す（POLICY.md 方針 10: 言われた範囲だけ外す）。

- 外すのは row_filter.field_lacks（取った項目の語で捨てる）。text_lacks だと行が数えられる前に消え、外れた子しかいない日
  （迷子猫はほとんどがこの形）が「0 頭で empty_text も無い（行 0）」の failed になり、毎晩 AI 修復と通知が走る。
- 外れた子しかいない日は 0 頭（根拠は all_excluded+container。記事にいつもある属性の表）。表の無いページばかりの日は 0 頭と確定しない。
- どちらの文も無い子（書き方が変わった子）は変えない: 写真なし・文字とリンクだけ（image_if_text。test_w006_kumamoto_photo_1202.py）。

fixture は実ページ（script・style を落としたもの）。電話・メールは市の代表のもの。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from collector.ai_repair import check_recipe_change
from collector.extract import make_id
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one, run

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
BASE = "https://www.city.kumamoto.jp/doubutuaigo/"
DOG, CAT = "city_kumamoto-1", "city_kumamoto-2"
CENTER = "センターで保護しています"
CITIZEN = "市民の方が保護しています"
DOGS = ("374061", "374060", "373906")   # 12/2 の迷子犬の記事（3 頭ともセンター）

# 市が例に挙げた猫（12/15 の記事 kiji00374261。写真は無い）。記事が 1 件の日は、一覧が script で記事へ飛ばす
CITED_ID = "770d4fb956c5"
CITED = f"{BASE}kiji00374261/index.html"
CITED_DETAIL = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/detail.aspx?c_id=3&id=74261&class_set_id=23&class_id=3615"
# 写真のある市民の子（11/7 の猫 kiji00373813）
PHOTO_DETAIL = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/detail.aspx?c_id=3&id=73813&class_set_id=23&class_id=3615"
PHOTO_KIJI = f"{BASE}kiji00373813/index.html"
PHOTO_FILE = "3_73813_524239_up_rw5qxw4v.jpg"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _dog_pages(**overrides: str) -> dict[str, str | bytes]:
    pages: dict[str, str | bytes] = {SOURCES[DOG].url: _fx("w006_city_kumamoto-1_list_20261202.html")}
    for n in DOGS:
        pages[f"{BASE}kiji00{n}/index.html"] = overrides.get(n) or _fx(f"w006_city_kumamoto-1_kiji00{n}_20261202.html")
    return pages


def _cited_pages(html: str | None = None) -> tuple[dict[str, str | bytes], dict[str, str]]:
    pages: dict[str, str | bytes] = {
        SOURCES[CAT].url: _fx("w006_city_kumamoto-2_list_redirect_20261216.html"),
        CITED_DETAIL: html or _fx("w006_city_kumamoto-2_kiji00374261_20261216.html"),
    }
    return pages, {CITED_DETAIL: CITED}


def _photo_pages() -> tuple[dict[str, str | bytes], dict[str, str]]:
    pages: dict[str, str | bytes] = {
        SOURCES[CAT].url: _fx("w006_city_kumamoto-2_list_redirect_20261202.html"),
        PHOTO_DETAIL: _fx("w006_city_kumamoto-2_kiji00373813_20261202.html"),
    }
    return pages, {PHOTO_DETAIL: PHOTO_KIJI}


def _citizen(n: str) -> str:
    html = _fx(f"w006_city_kumamoto-1_kiji00{n}_20261202.html")
    assert CENTER in html
    return html.replace(CENTER, CITIZEN)


def _ids(c: Collected) -> set[str]:
    assert c.result is not None
    return {a["source_url"].split("kiji00")[1][:6] for a in c.result.animals}


def _raw(slug: str) -> dict[str, Any]:
    raw = yaml.safe_load((ROOT / "recipes" / f"{slug}.yaml").read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def _site() -> ModuleType:
    spec = importlib.util.spec_from_file_location("oneco_site_build_k1227", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_cat_named_by_the_city_is_not_listed_and_the_day_is_zero():
    pages, redirects = _cited_pages()
    assert make_id(SOURCES[CAT], None, {}, detail=CITED) == CITED_ID   # 市が挙げた oneco のページの子と同じ
    c = collect_one(SOURCES[CAT], FakeFetcher(pages, redirects))
    assert c.status == "empty", c.error   # failed だと、毎晩 AI 修復と通知が走る
    assert c.result is not None
    assert c.result.animals == []
    assert c.result.empty_evidence == "all_excluded+container"
    assert len(c.result.dropped) == 1 and CITIZEN[:7] in c.result.dropped[0].reason


def test_a_citizen_child_with_a_photo_is_not_listed_either():
    pages, redirects = _photo_pages()
    c = collect_one(SOURCES[CAT], FakeFetcher(pages, redirects))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_only_the_center_children_are_listed_on_a_mixed_day():
    before = collect_one(SOURCES[DOG], FakeFetcher(_dog_pages()))
    assert _ids(before) == set(DOGS)
    c = collect_one(SOURCES[DOG], FakeFetcher(_dog_pages(**{"374061": _citizen("374061")})))
    assert c.status == "ok", c.error
    assert _ids(c) == {"374060", "373906"}
    assert c.result is not None and before.result is not None
    keep = {a["id"]: a for a in before.result.animals if "374061" not in a["source_url"]}
    assert {a["id"]: a for a in c.result.animals} == keep   # 残る子は、写真も項目も ID も変わらない


def test_a_dog_list_with_only_citizen_children_is_zero_too():
    c = collect_one(SOURCES[DOG], FakeFetcher(_dog_pages(**{n: _citizen(n) for n in DOGS})))
    assert c.status == "empty", c.error
    assert c.result is not None and len(c.result.dropped) == 3


def test_a_page_without_the_attribute_table_is_not_zero():
    """記事の作りが変わって属性の表が無い日は、市民の子しか読めなくても 0 頭と確定しない（通知に出る。AI 修復は呼ばない）。"""
    html = _fx("w006_city_kumamoto-2_kiji00374261_20261216.html")
    assert html.count("__wys_table") >= 1
    pages, redirects = _cited_pages(html.replace("__wys_table", "__other_table"))
    c = collect_one(SOURCES[CAT], FakeFetcher(pages, redirects))
    assert c.status == "ambiguous_empty", c.error
    assert c.result is not None and c.result.animals == []


def test_gone_article_plus_only_citizen_children_is_zero():
    """一覧に消えた記事が残り（犬の skip_errors）、読めた記事が全部市民の子の日。"""
    gone = f"{BASE}kiji00373906/index.html"
    pages = _dog_pages(**{n: _citizen(n) for n in DOGS})
    del pages[gone]
    c = collect_one(SOURCES[DOG], FakeFetcher(pages, status={gone: 404}))
    assert c.status == "empty", c.error
    assert c.result is not None and len(c.result.dropped) == 2


def test_the_common_menu_does_not_exclude_anyone():
    """共通のメニューに「市民の方へのお知らせ」がどの記事にも出る。外すのは「市民の方が保護」だけ。"""
    for n in DOGS:
        assert "市民の方へ" in _fx(f"w006_city_kumamoto-1_kiji00{n}_20261202.html")
    assert _ids(collect_one(SOURCES[DOG], FakeFetcher(_dog_pages()))) == set(DOGS)


def test_a_child_with_neither_sentence_is_unchanged():
    html = _fx("w006_city_kumamoto-1_kiji00374061_20261202.html").replace(CENTER, "")
    c = collect_one(SOURCES[DOG], FakeFetcher(_dog_pages(**{"374061": html})))
    assert c.status == "ok", c.error
    assert c.result is not None
    (a,) = [x for x in c.result.animals if "374061" in x["source_url"]]
    assert a["image_url"] is None and a["photo_withheld"] is True


@pytest.mark.parametrize("kind", ["no_photo", "photo"])
def test_no_trace_of_the_excluded_child_in_the_public_files(tmp_path: Path, kind: str):
    """収集 → latest.json → サイトの生成まで通し、外した子の ID・記事の URL・写真の URL がどのファイルにも残らない。

    前の日に載っていた子のページも、同じ出力先に組み直すと消える。一覧に残る消えた記事（404）の URL も出さない
    （どの子の記事だったかは分からないため）。
    """
    cat_pages, redirects = _cited_pages() if kind == "no_photo" else _photo_pages()
    cat_id, kiji = (CITED_ID, "kiji00374261") if kind == "no_photo" else ("950526e67869", "kiji00373813")
    latest, site = tmp_path / "data" / "latest.json", tmp_path / "site"
    gone_article = f"{BASE}kiji00373906/index.html"
    m = _site()

    def night(date: str, pages: dict[str, str | bytes], status: dict[str, int]) -> dict[str, tuple[str, int]]:
        fetcher = FakeFetcher(pages, redirects, status=status)
        run([SOURCES[DOG], SOURCES[CAT]], date, out_dir=latest.parent, fetcher=fetcher, enabled=False)
        m.build(latest, site, {"site_name": "oneco", "base_url": "https://oneco.pet", "affiliate": []}, registry=REGISTRY)
        return {s["slug"]: (s["status"], s["count"]) for s in json.loads(latest.read_text(encoding="utf-8"))["sources"]}

    def public() -> dict[Path, str]:
        return {p: p.read_text(encoding="utf-8") for p in site.rglob("*") if p.suffix in (".html", ".json", ".xml", ".txt")}

    # 前の日: 同じ記事がセンターの子だったことにすると、載る（下の「残っていない」が素通りしないことの確かめ）
    before = {**_dog_pages(), **{u: h.replace(CITIZEN, CENTER) if isinstance(h, str) else h for u, h in cat_pages.items()}}
    assert night("2026-12-27", before, {}) == {DOG: ("ok", 3), CAT: ("ok", 1)}
    for word in (cat_id, kiji, "kiji00374061", "ab237e80cf8e"):
        assert any(word in t for t in public().values()), word
    assert (site / "animals" / cat_id / "index.html").exists()

    pages = {**_dog_pages(**{"374061": _citizen("374061")}), **cat_pages}
    del pages[gone_article]
    assert night("2026-12-28", pages, {gone_article: 404}) == {DOG: ("ok", 1), CAT: ("empty", 0)}
    gone = {cat_id, kiji, PHOTO_FILE, "kiji00374061", "ab237e80cf8e", "kiji00373906", "keeper", CITIZEN}
    files = public()
    assert len(files) > 50 and site / "sitemap.xml" in files and site / "data.json" in files   # 47 都道府県のページも見ている
    assert {str(p.relative_to(site)): g for p, t in files.items() for g in gone if g in t} == {}
    assert not (site / "animals" / cat_id).exists() and not (site / "animals" / "ab237e80cf8e").exists()
    assert (site / "animals" / "9f0f48b6c225" / "index.html").exists()   # センターの子は出る


@pytest.mark.parametrize("slug", [DOG, CAT])
def test_recipe_and_registry_say_why(slug: str):
    raw = _raw(slug)
    assert raw["row_filter"] == {"field_lacks": {"keeper": ["市民の方が保護"]}}
    assert raw["image_if_text"] == [CENTER]   # 写真の条件は変えない
    row = next(s for s in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"] if s["slug"] == slug)
    assert row["photo"] == "ok"
    note = str(row["note"])
    assert "2026-12-25" in note and CITIZEN in note and "写真・文字の情報・リンクとも載せない" in note and "方針 10" in note


@pytest.mark.parametrize("slug", [DOG, CAT])
def test_ai_repair_cannot_drop_the_exclusion(slug: str):
    raw = _raw(slug)
    assert check_recipe_change(raw, raw) == []
    assert check_recipe_change(raw, {k: v for k, v in raw.items() if k != "row_filter"})
    assert check_recipe_change(raw, {**raw, "row_filter": {"field_lacks": {"keeper": ["一般の方"]}}})
