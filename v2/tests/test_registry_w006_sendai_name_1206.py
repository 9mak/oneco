"""2026-12-06 の決定（POLICY.md 方針 64・W1 の案 A）: 仙台市の掲載元の名前。

12/1 に仙台市から「掲載元の『仙台市アニパル』を『仙台市動物管理センター(アニパル仙台)』に直してほしい」と連絡があった。
掲載元の名前（municipality。一覧のカードと子のページの「掲載元」）は市の指定の「仙台市動物管理センター（アニパル仙台）」
（かっこは全角）にし、情報源の一覧の行の名前（name）は山形市と同じ「仙台市動物管理センター（譲渡犬）」の形にする。
写真の出典の表記（license・attribution）は変えない。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml
from bs4 import BeautifulSoup
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
MUNI = "仙台市動物管理センター（アニパル仙台）"
NAMES = {
    "city_sendai-1": "仙台市動物管理センター（譲渡犬）",
    "city_sendai-2": "仙台市動物管理センター（譲渡猫）",
    "city_sendai-3": "仙台市動物管理センター（譲渡子猫）",
    "city_sendai-4": "仙台市動物管理センター（わんにゃん命のリレーノート）",
}


def test_sendai_names_follow_the_city_request():
    for slug, name in NAMES.items():
        s = SOURCES[slug]
        assert (s.name, s.municipality) == (name, MUNI), slug
    assert "(" not in MUNI and ")" not in MUNI  # かっこは全角
    raw = REGISTRY.read_text(encoding="utf-8")
    assert "仙台市アニパル" not in raw


def test_sendai_takes_the_same_form_as_yamagata():
    yamagata = [s for s in SOURCES.values() if s.slug.startswith("city_yamagata-")]
    assert yamagata and all(
        s.municipality == "山形市動物愛護センター（わんにゃんポート）" for s in yamagata
    )
    assert all(s.name.startswith("山形市動物愛護センター（") for s in yamagata)
    for slug in NAMES:
        s = SOURCES[slug]
        assert (
            s.name.startswith(s.municipality.split("（")[0] + "（") and s.municipality not in s.name
        )


def test_sendai_photo_credit_is_not_changed():
    for slug in ("city_sendai-1", "city_sendai-2", "city_sendai-3"):
        s = SOURCES[slug]
        assert (s.photo, s.license, s.attribution) == ("ok", "cc-by-4.0", "仙台市"), slug
    s4 = SOURCES["city_sendai-4"]
    assert (s4.mode, s4.photo, s4.license, s4.attribution) == ("link_only", "no", None, None)


def test_sendai_notes_record_the_rename():
    raw = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
    for slug in NAMES:
        note = raw[slug].get("note") or ""
        assert "方針 64" in note and "2026-12-06" in note, slug


def test_sources_page_shows_the_page_name_and_the_publisher_name(tmp_path: Path):
    spec = importlib.util.spec_from_file_location(
        "oneco_site_build_sendai_1206", ROOT / "site" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = []
    for slug in NAMES:
        s = SOURCES[slug]
        rows.append(
            {
                "slug": slug,
                "name": s.name,
                "municipality": s.municipality,
                "prefecture": s.prefecture,
                "url": s.url,
                "kind": s.kind,
                "species": s.species,
                "photo": s.photo,
                "license": s.license,
                "attribution": s.attribution,
                "status": "link_only" if s.mode == "link_only" else "ok",
                "count": 3,
            }
        )
    out = tmp_path / "dist"
    mod.build_site(
        {"date": "2026-12-06", "animals": [], "sources": rows},
        {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []},
        out,
    )
    soup = BeautifulSoup((out / "sources" / "index.html").read_text(encoding="utf-8"), "lxml")
    got = {
        li.select_one(".src-name").get_text(): li.select_one(".src-meta").get_text()
        for li in soup.select("li.src")
    }
    assert got == {
        "仙台市動物管理センター（譲渡犬）": f"{MUNI} ・ 里親募集 ・ 犬",
        "仙台市動物管理センター（譲渡猫）": f"{MUNI} ・ 里親募集 ・ 猫",
        "仙台市動物管理センター（譲渡子猫）": f"{MUNI} ・ 里親募集 ・ 猫",
        "仙台市動物管理センター（わんにゃん命のリレーノート）": f"{MUNI} ・ 里親募集 ・ 犬・猫",
    }
    text = soup.get_text(" ", strip=True)
    assert "写真の出典: 仙台市" in text and "アニパル（" not in text
