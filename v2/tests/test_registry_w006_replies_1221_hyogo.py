"""W006 T655（兵庫県動物愛護センターの返事 2026-12-21）を台帳に入れる。

返事の要旨: リンク先はトップページにしてほしい。トップページ以外へのリンクは遠慮してほしい。センターと 4 つの支所の
収容動物情報へのリンクは外してほしい。

→ センターと支所の 5 行（hyogo_douai・-2〜-5。hogo1〜hogo5.html）を 1 行にまとめ、トップページへのリンクだけにする。
  - リンクを外す: 台帳の url はトップページだけにする。-2〜-5 は台帳から外す（enabled: false だと、情報源の一覧に
    「停止中」の行と元のページへのリンクが残るため。みやぎわんにゃん家族むすびと同じ形）。
  - 写真は載せない（photo no）。文字の掲載は返事が触れていないので、聞き直して返事が来るまで載せない
    （link_only。POLICY.md 方針 10・11）。
  - レシピは残す（文字が可と言われたら、各支所のページを読む行に戻す。サイトに出すリンクは、そのときもトップページだけ）。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

from __future__ import annotations

import dataclasses
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from collector.discover import norm
from collector.discover_pages import _recipe_texts, _recipe_urls
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
HYOGO = [s for s in load_sources(REGISTRY) if s.slug.startswith("hyogo_douai")]
TOP = "https://hyogo-douai.sakura.ne.jp/"
ANIMAL_PAGES = [f"{TOP}hogo{n}.html" for n in range(1, 6)]
RECIPES = ["hyogo_douai", "hyogo_douai-2", "hyogo_douai-3", "hyogo_douai-4", "hyogo_douai-5"]


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("site_build_hyogo_1221", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_hyogo_is_one_row_that_only_links_to_the_top_page() -> None:
    assert [s.slug for s in HYOGO] == ["hyogo_douai"]
    s = HYOGO[0]
    assert (s.url, s.mode, s.photo, s.enabled) == (TOP, "link_only", "no", True)
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_site_links_to_the_top_page_and_never_to_the_animal_pages(tmp_path: Path) -> None:
    """情報源の一覧にも、公開する data.json にも、収容動物情報のページの URL が出ない。"""
    rows = [{k: v for k, v in dataclasses.asdict(s).items() if k != "legacy"} | {"status": "link_only", "count": 0} for s in HYOGO]
    data = {"date": "2026-12-22", "generated_at": "2026-12-22T00:20:00+09:00", "count": 0, "animals": [], "sources": rows}
    _load_build().build_site(data, {"google_form_url": "", "site_url": ""}, tmp_path)
    page = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert f'href="{TOP}"' in page
    leaked = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
              if p.suffix in (".html", ".json", ".xml") and "sakura.ne.jp/hogo" in p.read_text(encoding="utf-8")]
    assert leaked == []


def test_recipes_stay_for_the_day_text_is_allowed() -> None:
    assert [r for r in RECIPES if not (ROOT / "recipes" / f"{r}.yaml").exists()] == []


def test_animal_pages_are_not_offered_again_by_page_discovery() -> None:
    """月に 1 回の掲載漏れの点検（discover --pages）が、外したページを「足りないページ」として出し直さない。"""
    known = _recipe_urls(_recipe_texts(ROOT / "recipes"))
    assert [u for u in ANIMAL_PAGES if norm(u) not in known] == []


def test_note_records_the_reply_and_what_to_do_when_text_is_allowed() -> None:
    raw = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
    note = raw["hyogo_douai"]["note"]
    added = note[note.index("2026-12-21"):]
    assert "返事" in added and "トップページ" in added and "聞き直" in added and "hogo1" in added
