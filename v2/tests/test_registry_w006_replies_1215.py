"""W006 T630・T655: 2026-12-14〜12-15 に届いた写真のお伺いの返事 5 件を台帳に入れる。

- 福岡県（12/14）: 福岡県動物愛護センターのサイトの 10 ページは、写真と文字情報の掲載は不可、センターのホームページの
  URL の掲載（リンク）は可。→ POLICY.md 方針 10（文章も不可ならリンクのみ）で zaidan_fukuoka_douai-1〜8・-11・-12 を
  link_only・photo no。リンク先は各ページのまま。レシピは残す。個人間譲渡の 2 ページ（-9・-10）は前からリンクのみ。
- いしかわ動物愛護センター（12/14）: 写真の表示方法のお伺い（写真の直接参照・出典のリンク・電話と所在地の転記）に
  「2（表示しないでほしい）」。「サイト掲載の件」への答えで、文字も含むかがはっきりしない → 方針 10 で写真を外し、
  方針 11 で聞き直し、返事が来るまでは文字も外してリンクのみ（pref_ishikawa を link_only・photo no。レシピは残す）。
- 藤沢市（12/14）: 文章や写真を載せず事実の情報だけを載せる場合でも、市のホームページへのリンクのみで案内してほしい。
  → 12/9 からのリンクのみ・写真なし（city_fujisawa-1）で確定。note に書き足すだけ。
- 島根県 獣医衛生管理室（12/14）: 12/11 にお伺いした各保健所の迷子・収容の 6 ページ（7 掲載元）も、同様の取り扱いなら
  転記して構わない。→ 12/8・12/10 の返事と同じ読み方で写真も可とし、方針 1 で pref_shimane-8〜-12・-16・-19 を photo ok。
- 松江保健所 動物愛護推進課（12/15）: 譲渡動物情報のページの写真は表示して構わない。→ pref_shimane-3 を photo ok。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。ネットワークなし。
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
NOTES = {d["slug"]: str(d.get("note") or "") for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}

FUKUOKA = [f"zaidan_fukuoka_douai-{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 11, 12)]
SHIMANE_1214 = [f"pref_shimane-{n}" for n in (8, 9, 10, 11, 12, 16, 19)]
MATSUE_ADOPTION = "pref_shimane-3"


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _added(slug: str, date: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    note = NOTES[slug]
    assert date in note, f"{slug} の note に {date} が無い"
    return note[note.index(date) :]


def _no_personal_words(text: str) -> None:
    assert "@" not in text and "様" not in text and "さん" not in text


@pytest.mark.parametrize("slug", FUKUOKA)
def test_fukuoka_center_pages_are_link_only_without_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    # リンク先はセンターのサイトの各ページのまま（URL の掲載は可の返事）。レシピは残す
    assert s.url.startswith("https://www.zaidan-fukuoka-douai.or.jp/")
    assert s.recipe_path.exists()
    assert collect_one(s, _NoFetch()).status == "link_only"
    # 返事を待っていたころの「pending」は残さない（返事済みか返事待ちか、読み手が迷わないように）
    assert "pending" not in NOTES[slug]
    added = _added(slug, "2026-12-14")
    for word in ("写真と文字情報", "不可", "リンク", "方針 10", "link_only・photo no"):
        assert word in added
    _no_personal_words(added)


def test_every_fukuoka_center_page_is_link_only_now() -> None:
    rows = sorted(s for s in SOURCES if s.startswith("zaidan_fukuoka_douai"))
    assert len(rows) == 12
    assert {s: (SOURCES[s].mode, SOURCES[s].photo) for s in rows} == dict.fromkeys(rows, ("link_only", "no"))


def test_ishikawa_is_link_only_until_asked_about_text() -> None:
    s = SOURCES["pref_ishikawa"]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()  # 文字が可と言われたら recipe に戻す
    assert collect_one(s, _NoFetch()).status == "link_only"
    added = _added("pref_ishikawa", "2026-12-14")
    for word in ("2（表示しないでほしい）", "方針 10", "方針 11", "聞き直", "recipe に戻す"):
        assert word in added
    _no_personal_words(added)


def test_fujisawa_stays_link_only_and_records_the_answer() -> None:
    s = SOURCES["city_fujisawa-1"]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    added = _added("city_fujisawa-1", "2026-12-14")
    for word in ("事実の情報", "リンクのみ", "確定"):
        assert word in added
    _no_personal_words(added)


@pytest.mark.parametrize("slug", [*SHIMANE_1214, MATSUE_ADOPTION])
def test_shimane_pages_in_the_replies_show_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.license) == ("recipe", True, "ok", None)
    note = NOTES[slug]
    # 返事を待っていたころの「photo: pending」は残さない
    assert "photo: pending" not in note
    added = _added(slug, "2026-12-15" if slug == MATSUE_ADOPTION else "2026-12-14")
    for word in ("返事", "写真", "方針 1", "photo: ok"):
        assert word in added
    _no_personal_words(added)


def test_the_whole_shimane_photo_map_after_the_replies() -> None:
    shimane = sorted(s for s in SOURCES if s.startswith("pref_shimane"))
    assert len(shimane) == 23
    ok = ["pref_shimane", "pref_shimane-2", *(f"pref_shimane-{n}" for n in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 19))]
    no = [f"pref_shimane-{n}" for n in (13, 17, 18, 20, 21, 22, 23, 24, 25)]
    assert {s: SOURCES[s].photo for s in shimane} == {**dict.fromkeys(ok, "ok"), **dict.fromkeys(no, "no")}
