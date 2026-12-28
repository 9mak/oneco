"""2026-12-06 の決定（POLICY.md 方針 57）: 長崎犬猫ネットの募集中一覧（保健所収容）に混ざる公示中の子を保護中に分ける。

animal_net_nagasaki-1（kind: adoption）の個体ページのうち、備考に「飼主さまからのご連絡をお待ちしております」など
飼い主の名乗り出を待つ文がある子（12/6 は 27 頭中 4 頭: No.20278・20246・20220・20069）を、同じページを読む
新しい掲載元 animal_net_nagasaki-5（kind: sheltered）に出し、-1 からは外す。見出しの印はどの子も「【収容】」で同じ。
全部の子が外れた日は、個体ページにいつもある見出しの枠（ul.detail-header）を根拠に 0 頭と確定する。

fixture は 2026-12-06 に取った実ページ（script・style を落とした。一覧 3 本は div.list-area だけ）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml
from collector.fetch import FakeFetcher
from collector.recipe_schema import validate_recipe_dict
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
NAG = "https://animal-net.pref.nagasaki.jp"
OLD, NEW = "animal_net_nagasaki-1", "animal_net_nagasaki-5"
NOTICE = {"20278", "20246", "20220", "20069"}
WORDINGS = [
    "飼主さまからのご連絡",
    "飼い主様からのご連絡",
    "飼主様からのご連絡",
    "飼い主さまからのご連絡",
]
NOTE_START = "<p><span>備考</span></p>\n        <p>"


def _pages() -> dict[str, str]:
    pages = {
        f"{NAG}/syuuyou/?animal-type={k}": (
            FIX / f"w006_animal_net_nagasaki-1_list_{k}_20261206.html"
        ).read_text(encoding="utf-8")
        for k in ("dog", "cat", "others")
    }
    for p in sorted(FIX.glob("w006_animal_net_nagasaki-1_no*_20261206.html")):
        no = re.search(r"_no(\d+)_", p.name).group(1)  # type: ignore[union-attr]
        pages[f"{NAG}/animal/no-{no}/"] = p.read_text(encoding="utf-8")
    return pages


def _details(pages: dict[str, str]) -> dict[str, str]:
    return {u: h for u, h in pages.items() if "/animal/no-" in u}


def _run(slug: str, pages: dict[str, str]) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher(pages))


def _nos(c: Collected) -> set[str]:
    assert c.status == "ok", c.error
    assert c.result is not None
    return {a["management_no"] for a in c.result.animals}


def test_today_has_27_children_and_4_of_them_wait_for_the_owner():
    details = _details(_pages())
    assert len(details) == 27
    waiting = {
        re.search(r"no-(\d+)", u).group(1)
        for u, h in details.items()
        if any(w in h for w in WORDINGS)
    }  # type: ignore[union-attr]
    assert waiting == NOTICE
    for h in details.values():
        assert (
            '<ul class="detail-header' in h and "【収容】" in h
        )  # 見出しの印はどの子も同じ（見分けは備考の文だけ）


def test_registry_row_for_the_notice_children():
    new, old = SOURCES[NEW], SOURCES[OLD]
    assert new.name == "ながさき犬猫ネット（保健所収容・飼い主からの連絡待ち）"
    assert (new.kind, new.mode, new.enabled, new.recipe) == (
        "sheltered",
        "recipe",
        True,
        f"recipes/{NEW}.yaml",
    )
    assert old.kind == "adoption"
    for k in (
        "municipality",
        "prefecture",
        "phone",
        "address",
        "contact_scope",
        "url",
        "species",
        "photo",
        "verified_at",
        "verified_phone_url",
        "verified_address_url",
    ):
        assert getattr(new, k) == getattr(old, k), k
    assert "方針 57" in RAW[NEW]["note"] and "2026-12-06" in RAW[NEW]["note"]
    assert "方針 57" in RAW[OLD]["note"] and NEW in RAW[OLD]["note"]


def test_both_recipes_read_the_same_pages_and_pass_the_schema():
    old = yaml.safe_load((ROOT / "recipes" / f"{OLD}.yaml").read_text(encoding="utf-8"))
    new = yaml.safe_load((ROOT / "recipes" / f"{NEW}.yaml").read_text(encoding="utf-8"))
    for k in ("urls", "species", "steps", "rows", "image", "fields", "empty_text_entries"):
        assert new[k] == old[k], k
    assert new["row_filter"]["field_has_any"] == {"note": WORDINGS}
    assert old["row_filter"]["field_lacks"] == {"note": WORDINGS}
    assert new["row_filter"]["text_lacks"] == old["row_filter"]["text_lacks"]
    assert new["empty_container"] == old["empty_container"] == "ul.detail-header"
    assert (
        validate_recipe_dict(new, SOURCES[NEW].url) == []
        and validate_recipe_dict(old, SOURCES[OLD].url) == []
    )


def test_notice_children_are_sheltered_and_the_rest_stay_adoption():
    pages = _pages()
    c5, c1 = _run(NEW, pages), _run(OLD, pages)
    assert _nos(c5) == NOTICE
    assert len(c1.result.animals) == 23 and not (_nos(c1) & NOTICE)  # type: ignore[union-attr]
    assert len(_nos(c1) | _nos(c5)) == 27
    assert {a["kind"] for a in c5.result.animals} == {"sheltered"}  # type: ignore[union-attr]
    assert {a["kind"] for a in c1.result.animals} == {"adoption"}  # type: ignore[union-attr]
    assert not ({a["id"] for a in c5.result.animals} & {a["id"] for a in c1.result.animals})  # type: ignore[union-attr]


def test_notice_child_values_after_collection():
    by = {a["management_no"]: a for a in _run(NEW, _pages()).result.animals}  # type: ignore[union-attr]
    a = by["20278"]
    got = (
        a["source"],
        a["kind"],
        a["species"],
        a["breed"],
        a["sex"],
        a["color"],
        a["size"],
        a["shelter_date"],
        a["location"],
        a["note"],
        a["source_url"],
    )
    assert got == (
        NEW,
        "sheltered",
        "dog",
        "ミックス(雑種)",
        "メス",
        "白黒",
        "中",
        "2026-12-04",
        "雲仙市国見町百花台",
        "飼主さまからのご連絡をお待ちしております。",
        f"{NAG}/animal/no-20278/",
    )
    assert (a["municipality"], a["contact_scope"], a["phone"]) == (
        "ながさき犬猫ネット",
        "operator",
        "095-895-2364",
    )
    assert a["image_url"].startswith(f"{NAG}/wp/wp-content/uploads/")
    assert by["20069"]["note"].endswith(
        "飼い主様からのご連絡をお待ちしております。"
    )  # 「飼い主様」の書き方も拾う
    assert {by[n]["species"] for n in NOTICE} == {"dog"}


def test_notice_child_is_shown_as_sheltered_on_the_site():
    spec = importlib.util.spec_from_file_location(
        "oneco_site_build_nagasaki_1206", ROOT / "site" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    by = {a["management_no"]: a for a in _run(NEW, _pages()).result.animals}  # type: ignore[union-attr]
    assert mod.kind_label(by["20278"]) == "保護中"


def test_every_wording_of_waiting_for_the_owner_moves_the_child():
    pages = _pages()
    url = f"{NAG}/animal/no-20278/"
    assert "飼主さまからのご連絡" in pages[url]
    for w in WORDINGS:
        p = {**pages, url: pages[url].replace("飼主さまからのご連絡", w)}
        assert "20278" in _nos(_run(NEW, p)), w
        assert "20278" not in _nos(_run(OLD, p)), w


def test_a_day_without_notice_children_is_zero_for_the_new_source():
    pages = _pages()
    for u, h in _details(pages).items():
        for w in WORDINGS:
            h = h.replace(f"{w}をお待ちしております。", "終生の里親を募集します。")
        pages[u] = h
    c5 = _run(NEW, pages)
    assert c5.status == "empty" and c5.result is not None and c5.result.animals == []
    assert c5.result.empty_evidence == "all_excluded+container"
    assert len(_nos(_run(OLD, pages))) == 27


def test_a_day_with_only_notice_children_is_zero_for_the_adoption_source():
    pages = _pages()
    for u, h in _details(pages).items():
        assert NOTE_START in h, u
        pages[u] = h.replace(
            NOTE_START, NOTE_START + "飼い主様からのご連絡をお待ちしております。<br />", 1
        )
    c1 = _run(OLD, pages)
    assert c1.status == "empty" and c1.result is not None and c1.result.animals == []
    assert c1.result.empty_evidence == "all_excluded+container"
    assert len(_nos(_run(NEW, pages))) == 27


def test_a_day_when_the_detail_pages_change_shape_is_not_zero():
    # 見出しの枠が無い日（個体ページの作りが変わった日）は、全行除外でも 0 頭と言い切らない
    pages = _pages()
    for u, h in _details(pages).items():
        for w in WORDINGS:
            h = h.replace(f"{w}をお待ちしております。", "終生の里親を募集します。")
        pages[u] = h.replace('<ul class="detail-header', '<ul class="detail-head-x')
    assert _run(NEW, pages).status == "ambiguous_empty"
