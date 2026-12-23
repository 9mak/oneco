"""みやぎわんにゃん家族むすびを、1 行 = 1 ページの形（譲渡猫 -1・譲渡犬 -2 の 2 行）に戻す（2026-12-23）。

2026-12-01 の宮城県の返事（このサイトは動物の個別ページへの直接リンクは控え、トップページへリンクしてほしい）で、
2026-12-02 に 2 行を 1 行にまとめ、-2 を台帳から外していた。台帳の標準は 1 行 = 1 ページなので、東京都（2026-12-11）・
兵庫県（2026-12-21）と同じく、行は残して url だけトップページにする形に戻す。
  - 2 行とも link_only・photo no（POLICY.md 方針 11）。レシピは残し、recipe に戻すときの一覧の url は note に残す。
  - 名前と species は、まとめる前の行（譲渡猫・譲渡犬）に戻す。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

from __future__ import annotations

import dataclasses
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from collector.discover import load_known
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-23"
TOP = "https://wannyan-musubi.pref.miyagi.jp/"
# 行ごとの名前・species と、recipe に戻すときの一覧の url（県の収容犬猫のみ表示）
ROWS = {
    "wannyan_musubi_miyagi-1": ("みやぎわんにゃん家族むすび（県の譲渡猫）", "cat", f"{TOP}animal?category=0&has_management_no=1"),
    "wannyan_musubi_miyagi-2": ("みやぎわんにゃん家族むすび（県の譲渡犬）", "dog", f"{TOP}animal?category=1&has_management_no=1"),
}
MUSUBI = list(ROWS)


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("site_build_musubi_1223", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _added(slug: str) -> str:
    """note のうち、今回の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


def test_musubi_is_back_to_two_rows_in_order() -> None:
    assert [slug for slug in SOURCES if slug.startswith("wannyan_musubi_miyagi")] == MUSUBI


@pytest.mark.parametrize("slug", MUSUBI)
def test_each_row_only_links_to_the_top_page(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.url, s.mode, s.photo, s.enabled) == (TOP, "link_only", "no", True)
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", MUSUBI)
def test_each_row_has_the_name_species_and_recipe_from_before_the_merge(slug: str) -> None:
    s = SOURCES[slug]
    name, species, _ = ROWS[slug]
    assert (s.name, s.species, s.kind, s.prefecture) == (name, species, "adoption", "宮城県")
    assert s.municipality == "宮城県（保健所・動物愛護センター）"
    assert s.link_site == "みやぎわんにゃん家族むすび" and s.link_label is None
    assert s.recipe == f"recipes/{slug}.yaml" and s.recipe_path.exists()  # 許諾が変わったら recipe に戻す


@pytest.mark.parametrize("slug", MUSUBI)
def test_note_records_the_change_and_how_to_go_back(slug: str) -> None:
    assert NOTES[slug].count(DATE) == 1
    added = _added(slug)
    assert ROWS[slug][2] in added  # recipe に戻すときの url
    assert "方針 11" in added and "戻" in added
    assert "@" not in added and "様" not in added and "さん" not in added


def test_cat_row_note_no_longer_says_the_dog_row_was_removed() -> None:
    assert "-2 は台帳から外した" not in NOTES["wannyan_musubi_miyagi-1"]


def test_discover_known_names_both_rows() -> None:
    row = load_known()["wannyan-musubi.pref.miyagi.jp"]
    assert row.status == "covered"
    assert sorted(row.slugs) == MUSUBI


def test_site_links_both_rows_to_the_top_page_and_never_to_the_lists(tmp_path: Path) -> None:
    """情報源の一覧に 2 行とも出て、どちらもトップページへのリンク。一覧のページの URL はどのファイルにも出ない。"""
    rows = [{k: v for k, v in dataclasses.asdict(SOURCES[slug]).items() if k != "legacy"} | {"status": "link_only", "count": 0}
            for slug in MUSUBI]
    data = {"date": "2026-12-23", "generated_at": "2026-12-23T00:20:00+09:00", "count": 0, "animals": [], "sources": rows}
    _load_build().build_site(data, {"google_form_url": "", "site_url": ""}, tmp_path)
    page = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert page.count(f'href="{TOP}"') >= len(MUSUBI)
    assert [slug for slug in MUSUBI if SOURCES[slug].name not in page] == []
    leaked = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
              if p.suffix in (".html", ".json", ".xml") and "animal?category" in p.read_text(encoding="utf-8")]
    assert leaked == []
