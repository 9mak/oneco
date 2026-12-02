"""W006 T630・T655（2026-12-02 の夕方に届いた返事 3 通）を台帳に入れる。

- 枚方市保健所 保健衛生課（11/26 のお伺い。city_hirakata の収容動物のページを挙げた）: 写真は「表示しないでほしい」。
  あわせて、収容動物のページは迷子の犬猫だけなので、譲渡動物のページ（0000021704.html）も情報源に足してほしいとの依頼
  → city_hirakata を photo no。譲渡動物のページを city_hirakata-2 として足す。譲渡動物のページの写真は市に聞いていないので
  photo pending（返信で聞く。2026-12-03 おまえさん「市に聞く」。それまで写真は出さない。POLICY.md 方針 1）。
- 群馬県動物愛護センター（11/21 の追伸。-1〜-3 の 3 ページを挙げた）: リンクは差し支えない、動物写真の掲載は断る
  → pref_gunma-1〜-3 を photo no。
- 和歌山市動物愛護管理センター（11/21 の追伸。譲渡候補と迷子保護動物の 2 ページを挙げた）: 画像の転載は「表示しないでほしい」
  （更新の時期によっては譲渡済みの子が載ったままになるため）、センターのページへのリンクは問題ない → city_wakayama・-2 を photo no。

どれも POLICY.md 方針 10（言われた範囲だけ外す。写真だけ外し、文字とリンクは残す。mode は recipe のまま）。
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
DATE = "2026-12-02"

HIRAKATA = ["city_hirakata", "city_hirakata-2"]
GUNMA = ["pref_gunma-1", "pref_gunma-2", "pref_gunma-3"]
WAKAYAMA = ["city_wakayama", "city_wakayama-2"]
DECLINED = ["city_hirakata", *GUNMA, *WAKAYAMA]
JOUTO = "city_hirakata-2"
JOUTO_URL = "https://www.city.hirakata.osaka.jp/0000021704.html"


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


@pytest.mark.parametrize("slug", DECLINED)
def test_declined_pages_drop_only_the_photo(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "no")
    assert DATE in NOTES[slug] and "方針 10" in _added(slug)


@pytest.mark.parametrize(
    ("slugs", "who", "task"),
    [(HIRAKATA, "枚方市", "T655"), (GUNMA, "群馬県動物愛護センター", "T630"), (WAKAYAMA, "和歌山市動物愛護管理センター", "T630")],
)
def test_notes_say_who_answered_and_which_task(slugs: list[str], who: str, task: str) -> None:
    for slug in slugs:
        added = _added(slug)
        assert who in added and task in added, slug


@pytest.mark.parametrize("slug", DECLINED)
def test_added_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize(
    ("slug", "earlier"),
    [("city_hirakata", "2026-11-07 確認"), ("pref_gunma-1", "2026-11-20 T656"), ("city_wakayama", "2026-09-29 反証"),
     ("city_wakayama-2", "2026-11-07 W006 監査 C")],
)
def test_earlier_notes_are_kept(slug: str, earlier: str) -> None:
    assert NOTES[slug].index(earlier) < NOTES[slug].index(DATE)


def test_wakayama_note_keeps_the_reason_the_city_gave() -> None:
    added = _added("city_wakayama")
    assert "譲渡済み" in added and "リンク" in added


def test_gunma_note_says_links_are_fine() -> None:
    assert "リンク" in _added("pref_gunma-1")


def test_hirakata_note_says_the_city_asked_for_the_adoption_page() -> None:
    added = _added("city_hirakata")
    assert JOUTO in added and "譲渡動物" in added


def test_hirakata_adoption_page_is_in_the_registry_without_photos_until_the_city_answers() -> None:
    s = SOURCES[JOUTO]
    assert (s.url, s.kind, s.species, s.mode, s.enabled, s.photo) == (
        JOUTO_URL, "adoption", "mixed", "recipe", True, "pending")
    assert (s.prefecture, s.municipality) == ("大阪府", "枚方市")
    assert s.name == "枚方市（譲渡動物）"
    assert (ROOT / "recipes" / f"{JOUTO}.yaml").exists()


def test_hirakata_adoption_page_contact_is_what_the_page_says() -> None:
    """電話は譲渡ページの「お問い合わせ」（保健所 保健衛生課）、所在地は同じページ本文の保健所の移転先（POLICY.md 方針 17）。"""
    s = SOURCES[JOUTO]
    raw = next(d for d in RAW if d["slug"] == JOUTO)
    assert s.phone == "072-807-7624"
    assert "枚方市禁野本町2丁目13-13" in (s.address or "")
    assert raw["verified_at"] == "2026-12-03"
    assert raw["verified_phone_url"] == JOUTO_URL and raw["verified_address_url"] == JOUTO_URL


def test_hirakata_adoption_note_has_the_basis() -> None:
    n = NOTES[JOUTO]
    assert DATE in n and "T655" in n and re.search(r"方針 1(?![0-9])", n) and "方針 13" in n
    assert "聞く" in n and "photo no" not in n
    assert "@" not in n and "様" not in n and "さん" not in n


def test_wakayama_prefecture_pages_are_not_touched() -> None:
    """和歌山県（pref_wakayama*）は別の自治体。今回の返事は和歌山市だけ。"""
    for slug, note in NOTES.items():
        if slug.startswith("pref_wakayama"):
            assert DATE not in note, slug
