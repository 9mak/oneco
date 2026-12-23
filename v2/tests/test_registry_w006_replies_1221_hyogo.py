"""W006 T655（兵庫県動物愛護センターの返事 2026-12-21）を台帳に入れる。

返事の要旨: リンク先はトップページにしてほしい。トップページ以外へのリンクは遠慮してほしい。センターと 4 つの支所の
収容動物情報へのリンクは外してほしい。

→ センターと支所の 5 行（hyogo_douai・-2〜-5。hogo1〜hogo5.html）は 1 行 = 1 ページの形のまま残し、各行の url を
  トップページにして、リンクだけにする（東京都の 2026-12-11 の返事と同じ形。test_registry_w006_replies_1211_tokyo.py）。
  - 写真は載せない（photo no。POLICY.md 方針 10）。文字の掲載は返事が触れていないので、聞き直して返事が来るまで載せない
    （link_only。方針 11）。
  - レシピは残す。文字が可と言われたら、note に残した各ページ（hogoN.html）を url に戻して recipe にする。サイトに出す
    リンクは、そのときもトップページだけ。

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
from collector.discover import norm
from collector.discover_pages import _recipe_texts, _recipe_urls
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-21"
TOP = "https://hyogo-douai.sakura.ne.jp/"
# 行ごとの、収容動物情報のページ（文字が可と言われて recipe に戻すときの url）と、名前に入る支所名
PAGE = {
    "hyogo_douai": ("hogo1.html", "兵庫県動物愛護センター（"),
    "hyogo_douai-2": ("hogo2.html", "三木支所"),
    "hyogo_douai-3": ("hogo3.html", "龍野支所"),
    "hyogo_douai-4": ("hogo4.html", "但馬支所"),
    "hyogo_douai-5": ("hogo5.html", "淡路支所"),
}
HYOGO = list(PAGE)


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("site_build_hyogo_1221", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


def test_hyogo_keeps_the_five_rows_in_order() -> None:
    assert [slug for slug in SOURCES if slug.startswith("hyogo_douai")] == HYOGO


@pytest.mark.parametrize("slug", HYOGO)
def test_each_row_only_links_to_the_top_page(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.url, s.mode, s.photo, s.enabled) == (TOP, "link_only", "no", True)
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", HYOGO)
def test_each_row_keeps_its_name_link_site_and_recipe(slug: str) -> None:
    s = SOURCES[slug]
    assert PAGE[slug][1] in s.name and s.name.endswith("（収容動物）")
    assert s.link_site == "兵庫県動物愛護センター"
    assert s.recipe == f"recipes/{slug}.yaml" and s.recipe_path.exists()  # 文字が可と言われたら recipe に戻す


def test_site_links_to_the_top_page_and_never_to_the_animal_pages(tmp_path: Path) -> None:
    """情報源の一覧にも、公開する data.json にも、収容動物情報のページの URL が出ない。"""
    rows = [{k: v for k, v in dataclasses.asdict(SOURCES[slug]).items() if k != "legacy"} | {"status": "link_only", "count": 0}
            for slug in HYOGO]
    data = {"date": "2026-12-23", "generated_at": "2026-12-23T00:20:00+09:00", "count": 0, "animals": [], "sources": rows}
    _load_build().build_site(data, {"google_form_url": "", "site_url": ""}, tmp_path)
    page = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert page.count(f'href="{TOP}"') >= len(HYOGO)
    assert [slug for slug in HYOGO if SOURCES[slug].name not in page] == []  # 5 行とも情報源の一覧に残る
    leaked = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
              if p.suffix in (".html", ".json", ".xml") and "sakura.ne.jp/hogo" in p.read_text(encoding="utf-8")]
    assert leaked == []


def test_animal_pages_are_not_offered_again_by_page_discovery() -> None:
    """月に 1 回の掲載漏れの点検（discover --pages）が、外したページを「足りないページ」として出し直さない。"""
    known = _recipe_urls(_recipe_texts(ROOT / "recipes"))
    assert [p for p, _ in PAGE.values() if norm(f"{TOP}{p}") not in known] == []


@pytest.mark.parametrize("slug", HYOGO)
def test_note_records_the_reply_the_policies_and_how_to_go_back(slug: str) -> None:
    assert NOTES[slug].count(DATE) == 1
    added = _added(slug)
    assert "兵庫県動物愛護センター" in added and "返事" in added and "トップページ" in added and "T655" in added
    assert "方針 10" in added and "方針 11" in added
    assert "聞き直" in added and "戻す" in added
    assert PAGE[slug][0] in added  # recipe に戻すときの url
    assert "@" not in added and "様" not in added and "さん" not in added


def test_only_the_five_hyogo_rows_carry_this_answer() -> None:
    assert sorted(slug for slug, note in NOTES.items() if DATE in note) == sorted(HYOGO)
