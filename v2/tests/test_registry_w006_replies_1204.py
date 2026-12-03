"""W006 T630・T655（2026-12-03 に届いた返事 3 通）を台帳に入れる。

- 大阪市 動物管理センター（10/31 のお伺いと 12/2 の追伸。迷子犬・迷子猫・譲渡犬・譲渡猫の 4 ページを挙げた）: 写真の掲載は断る
  （譲渡の相談の前にホームページの注意事項も読んでほしく、oneco だけを見た相談が写真で増えるのが心配なため）
  → city_osaka-1〜-4 を photo no。
- 高槻市保健所 保健衛生課（11/27 のお伺い。迷子犬猫のページを挙げた）: 写真は「表示しないでほしい」。あわせて、収容動物の
  情報は変わるので、最新を確かめ、違えば直す・消すよう依頼 → city_takatsuki を photo no。
- 高崎市動物愛護センター（11/25 のお伺い。8 ページを挙げ、1 すべての写真・2 市が撮影・保護した子の写真だけ・3 表示しないでほしい・
  4 条件、で聞いた）: 「2 番」のうち、市が撮影した譲渡対象の動物の写真だけを載せてほしい
  → 譲渡予定の犬・猫のページ（city_takasaki-7・-8）を photo ok。市が保護している子・住民が保護している子・
  飼い主が探している子の 6 ページ（-1〜-6）を photo no。

写真を外すものは POLICY.md 方針 10（言われた範囲だけ外す。写真だけ外し、文字とリンクは残す。mode は recipe のまま）。
写真を出すものは方針 1（自治体が可と言ったもの）。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

import re
from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-03"

OSAKA = ["city_osaka-1", "city_osaka-2", "city_osaka-3", "city_osaka-4"]
TAKATSUKI = ["city_takatsuki"]
TAKASAKI_OK = ["city_takasaki-7", "city_takasaki-8"]
TAKASAKI_NO = [f"city_takasaki-{i}" for i in range(1, 7)]
TAKASAKI = [*TAKASAKI_NO, *TAKASAKI_OK]
DECLINED = [*OSAKA, *TAKATSUKI, *TAKASAKI_NO]
ANSWERED = [*DECLINED, *TAKASAKI_OK]


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


@pytest.mark.parametrize("slug", ANSWERED)
def test_each_answer_is_written_once(slug: str) -> None:
    assert NOTES[slug].count(DATE) == 1


@pytest.mark.parametrize("slug", DECLINED)
def test_declined_pages_drop_only_the_photo(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "no")
    assert "方針 10" in _added(slug)


@pytest.mark.parametrize("slug", TAKASAKI_OK)
def test_takasaki_adoption_pages_show_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.kind, s.mode, s.enabled, s.photo) == ("adoption", "recipe", True, "ok")
    added = _added(slug)
    assert "譲渡" in added and "写真を出す" in added and re.search(r"方針 1(?![0-9])", added)


def test_takasaki_shows_photos_only_on_the_adoption_pages() -> None:
    """返事の範囲は「市が撮影した譲渡対象の動物の写真だけ」。保護中・住民が保護・飼い主が探している子のページは出さない。"""
    takasaki = {slug: s for slug, s in SOURCES.items() if slug.startswith("city_takasaki")}
    assert sorted(takasaki) == sorted(TAKASAKI)
    for slug, s in takasaki.items():
        assert s.photo == ("ok" if s.kind == "adoption" else "no"), slug


@pytest.mark.parametrize(
    ("slugs", "who", "task"),
    [(OSAKA, "大阪市 動物管理センター", "T630"), (TAKATSUKI, "高槻市保健所 保健衛生課", "T655"),
     (TAKASAKI, "高崎市動物愛護センター", "T655")],
)
def test_notes_say_who_answered_and_which_task(slugs: list[str], who: str, task: str) -> None:
    for slug in slugs:
        added = _added(slug)
        assert who in added and task in added, slug


@pytest.mark.parametrize("slug", ANSWERED)
def test_added_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize("slug", TAKASAKI)
def test_takasaki_earlier_notes_are_kept(slug: str) -> None:
    n = NOTES[slug]
    assert n.startswith("環境省リンク集から追加（2026-10-05 T519）。") and n.index("T519") < n.index(DATE)


def test_osaka_note_keeps_the_reason_the_city_gave() -> None:
    added = _added("city_osaka-1")
    assert "注意事項" in added and "相談" in added


def test_takatsuki_note_keeps_the_request_to_follow_the_latest_page() -> None:
    added = _added("city_takatsuki")
    assert "最新" in added and ("直す" in added or "消す" in added)


def test_takasaki_note_says_which_choice_the_city_picked() -> None:
    for slug in TAKASAKI:
        added = _added(slug)
        assert "2 番" in added and "市が撮影した" in added, slug


def test_osaka_prefecture_pages_are_not_touched() -> None:
    """大阪府（pref_osaka*）は別の自治体。今回の返事は大阪市だけ。"""
    for slug, note in NOTES.items():
        if slug.startswith("pref_osaka"):
            assert DATE not in note, slug
