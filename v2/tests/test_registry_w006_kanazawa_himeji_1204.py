"""W006 T630・T655（2026-12-04 に届いた返事 2 通）を台帳に入れる。

- 金沢市動物愛護管理センター（10/31 のお伺いと 12/2 の追伸。収容された犬・猫、一般の方に保護されている動物、迷子の犬・猫等の情報、
  譲渡犬、譲渡猫の 6 ページを挙げた）: 市の里親募集・迷子の情報を oneco に載せることは辞退するので、削除してほしい。
  センターのページへのリンクは差し支えない → city_kanazawa-1〜-6 を link_only・photo no。
- 姫路市動物管理センター（11/27 のお伺いと 12/1 の補足。迷子のペット情報掲示板を挙げた）: 写真は「表示しないでほしい」。
  写真の提供者は市のホームページへの掲載を前提にしているので、写真は出さず、リンクの掲載にとどめてほしい
  → city_himeji-1 を link_only・photo no（2026-12-04 に決めた）。

どちらも POLICY.md 方針 10（言われた範囲だけ外す。文章も不可ならリンクのみ）。レシピは許諾が変わったときのために残す。
公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-04"

KANAZAWA = [f"city_kanazawa-{i}" for i in range(1, 7)]
HIMEJI = ["city_himeji-1"]
ANSWERED = [*KANAZAWA, *HIMEJI]


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


@pytest.mark.parametrize("slug", ANSWERED)
def test_each_answer_is_written_once(slug: str) -> None:
    assert NOTES[slug].count(DATE) == 1


@pytest.mark.parametrize("slug", ANSWERED)
def test_answered_pages_are_link_only_and_keep_the_recipe(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()
    assert "方針 10" in _added(slug)
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_every_kanazawa_page_is_link_only() -> None:
    """辞退は市の里親募集・迷子の情報の全部。台帳の金沢市の掲載元は 6 つで、どれも子の情報を載せない。"""
    kanazawa = {slug: s for slug, s in SOURCES.items() if slug.startswith("city_kanazawa")}
    assert sorted(kanazawa) == sorted(KANAZAWA)
    for slug, s in kanazawa.items():
        assert (s.mode, s.photo) == ("link_only", "no"), slug


def test_every_himeji_page_is_link_only() -> None:
    himeji = {slug: s for slug, s in SOURCES.items() if slug.startswith("city_himeji")}
    assert sorted(himeji) == sorted(HIMEJI)


@pytest.mark.parametrize(
    ("slugs", "who", "task"),
    [(KANAZAWA, "金沢市動物愛護管理センター", "T630"), (HIMEJI, "姫路市動物管理センター", "T655")],
)
def test_notes_say_who_answered_and_which_task(slugs: list[str], who: str, task: str) -> None:
    for slug in slugs:
        added = _added(slug)
        assert who in added and task in added, slug


@pytest.mark.parametrize("slug", KANAZAWA)
def test_kanazawa_note_says_the_city_declined_and_links_are_fine(slug: str) -> None:
    added = _added(slug)
    assert "辞退" in added and "リンク" in added


def test_himeji_note_keeps_the_reason_the_city_gave() -> None:
    added = _added("city_himeji-1")
    assert "提供" in added and "リンク" in added


@pytest.mark.parametrize("slug", ANSWERED)
def test_added_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize("slug", ANSWERED)
def test_earlier_notes_are_kept(slug: str) -> None:
    n = NOTES[slug]
    assert n.startswith("環境省リンク集から追加（2026-10-05 T519）。") and n.index("T519") < n.index(DATE)


def test_ishikawa_prefecture_is_not_touched() -> None:
    """石川県（pref_ishikawa）は別の自治体。今回の返事は金沢市だけで、石川県には触れていない。

    石川県（いしかわ動物愛護センター）の返事は 2026-12-14 に来て、リンクのみになった（test_registry_w006_replies_1215.py）。
    """
    assert DATE not in NOTES["pref_ishikawa"]
