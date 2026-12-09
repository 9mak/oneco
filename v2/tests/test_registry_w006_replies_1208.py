"""W006 T630・T655（2026-12-07・08 に届いた返事 4 通）を台帳に入れる。

- 静岡県 健康福祉部 生活衛生局 衛生課（12/7）: 動物愛護センターの譲渡候補動物の写真は表示しないでほしい。写真以外は、
  こちらが示した方法（文字と元ページへのリンク）で表示してよい → pref_shizuoka-2 を photo no（mode は recipe のまま。方針 10）。
- 船橋市動物愛護指導センター（12/7）: 種類・性別・収容した日・場所などの事項も載せないでほしい。掲載はリンクのみ
  → city_funabashi-1〜-4 はすでに link_only・photo no（12/1 から）。mode は変えず、事実の情報も不可と確定したことを note に足す。
- 藤沢市保健所 生活衛生課（12/7）: 市のホームページの著作物は無断で転載・複製・改変できないので、写真の表示は遠慮してほしい。
  リンクは一般に可で、設置したら事後に広報の課へ URL を知らせてほしい。文字も含むかがはっきりしないので方針 11
  → city_fujisawa-1 を link_only・photo no（聞き直して、返事が来るまでリンクのみ。レシピは残す）。
- 吹田市 健康医療部 衛生管理課（12/8）: 市のページは飼い主への返還を目的とした迷子動物の情報だけで、譲渡希望者の募集はしていない。
  迷子動物の写真も載せていない → city_suita-1（kind stray）は今のままで合っている。note に返事を足す。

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

SHIZUOKA = ["pref_shizuoka-2"]
FUNABASHI = [f"city_funabashi-{i}" for i in range(1, 5)]
FUJISAWA = ["city_fujisawa-1"]
SUITA = ["city_suita-1"]
DATES = {"pref_shizuoka-2": "2026-12-07", "city_fujisawa-1": "2026-12-07", "city_suita-1": "2026-12-08"}
DATES.update(dict.fromkeys(FUNABASHI, "2026-12-07"))
ANSWERED = [*SHIZUOKA, *FUNABASHI, *FUJISAWA, *SUITA]


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATES[slug]) :]


@pytest.mark.parametrize("slug", ANSWERED)
def test_each_answer_is_written_once(slug: str) -> None:
    assert NOTES[slug].count(DATES[slug]) == 1


def test_shizuoka_drops_only_the_photo() -> None:
    s = SOURCES["pref_shizuoka-2"]
    assert (s.kind, s.mode, s.enabled, s.photo) == ("adoption", "recipe", True, "no")
    added = _added("pref_shizuoka-2")
    assert "方針 10" in added and "写真" in added and "リンク" in added


@pytest.mark.parametrize("slug", FUNABASHI)
def test_funabashi_stays_link_only_and_note_says_facts_are_declined_too(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()
    added = _added(slug)
    assert "種類" in added and "性別" in added and "リンクのみ" in added
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_funabashi_earlier_notes_are_kept() -> None:
    for slug in FUNABASHI:
        n = NOTES[slug]
        assert n.index("2026-11-30") < n.index("2026-12-07"), slug


def test_funabashi_asked_again_is_settled() -> None:
    """12/1 までは「文字も含むかはっきりしない」ので聞き直す扱いだった。12/7 の返事で文字も不可と確定した。"""
    for slug in FUNABASHI:
        assert "確定" in _added(slug), slug


def test_fujisawa_is_link_only_until_the_city_answers_about_text() -> None:
    s = SOURCES["city_fujisawa-1"]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()
    added = _added("city_fujisawa-1")
    assert "方針 10" in added and "方針 11" in added
    assert "聞き直" in added and "戻す" in added and "広報" in added
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_suita_stays_as_is() -> None:
    s = SOURCES["city_suita-1"]
    assert (s.kind, s.mode, s.enabled) == ("stray", "recipe", True)
    assert s.photo != "ok"
    added = _added("city_suita-1")
    assert "返還" in added and "譲渡" in added and "更新" in added and "削除" in added


@pytest.mark.parametrize(
    ("slugs", "who", "task"),
    [(SHIZUOKA, "静岡県", "T630"), (FUNABASHI, "船橋市動物愛護指導センター", "T630"),
     (FUJISAWA, "藤沢市保健所", "T630"), (SUITA, "吹田市", "T655")],
)
def test_notes_say_who_answered_and_which_task(slugs: list[str], who: str, task: str) -> None:
    for slug in slugs:
        added = _added(slug)
        assert who in added and task in added, slug


@pytest.mark.parametrize("slug", ANSWERED)
def test_added_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize("slug", [*SHIZUOKA, *FUJISAWA, *SUITA])
def test_earlier_notes_are_kept(slug: str) -> None:
    n = NOTES[slug]
    assert n.index(DATES[slug]) > 100


def test_other_shizuoka_fujisawa_suita_pages_are_not_touched() -> None:
    for slug, note in NOTES.items():
        if slug in ANSWERED:
            continue
        if slug.startswith(("pref_shizuoka", "city_fujisawa", "city_suita", "city_funabashi")):
            assert "2026-12-07" not in note and "2026-12-08" not in note, slug
