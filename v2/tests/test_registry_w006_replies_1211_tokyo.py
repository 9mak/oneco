"""W006 T630・T655（東京都動物愛護相談センターの返事 2026-12-11）を台帳に入れる。

返事の要旨: 東京都動物愛護相談センターのホームページと「ワンニャンとうきょう」の資料は、個人的かつ非営利的な目的で
利用する場合に限り、複製・使用・ダウンロードできる。oneco への写真の掲載は、不特定多数が見られるので個人的な利用に
当たらず、写真の転載は遠慮してほしい。リンクはトップページなら原則自由で、リンクするなら、収容されている動物は
動物愛護相談センターのページ（保健医療局）、譲渡対象の動物は「ワンニャンとうきょう」のトップをリンク先にしてほしい。

→ 東京都の 4 掲載元（収容動物情報の犬・猫等、譲渡動物情報の犬・猫その他）:
  - 写真は外す（photo no。POLICY.md 方針 10）。
  - 文字は返事が触れていないが、理由（不特定多数が見られるので個人的な利用ではない）は文字にも当たりうるので、
    聞き直し、返事が来るまでは文字も外してリンクのみ（link_only。方針 11）。文字が可と言われたら recipe に戻す（レシピは残す）。
  - リンク先（台帳の url）は指定のトップページにする。レシピが読む一覧のページ（shuyojoho.metro.tokyo.lg.jp）は、
    recipe に戻すときの url として note に残す。
  - link_site は「東京都公式ホームページ」のまま（2026-12-08 の決定。都のドメインの中のサイトは総合サイトの決まり）。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

from __future__ import annotations

from pathlib import Path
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
DATE = "2026-12-11"

SHELTER_TOP = "https://www.hokeniryo.metro.tokyo.lg.jp/shisetsu/jigyosyo/douso"
ADOPTION_TOP = "https://wannyan.metro.tokyo.lg.jp/"
TOP = {
    "shuyojoho_tokyo-1": SHELTER_TOP,
    "shuyojoho_tokyo-2": SHELTER_TOP,
    "tokyo_jouto-1": ADOPTION_TOP,
    "tokyo_jouto-2": ADOPTION_TOP,
}
# レシピが読む一覧のページ（文字が可と言われて recipe に戻すときの url）
LIST_PAGE = {
    "shuyojoho_tokyo-1": "https://shuyojoho.metro.tokyo.lg.jp/",
    "shuyojoho_tokyo-2": "https://shuyojoho.metro.tokyo.lg.jp/cat",
    "tokyo_jouto-1": "https://shuyojoho.metro.tokyo.lg.jp/generals",
    "tokyo_jouto-2": "https://shuyojoho.metro.tokyo.lg.jp/generals/cat",
}
TOKYO = list(TOP)


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = NOTES[slug]
    return n[n.index(DATE) :]


@pytest.mark.parametrize("slug", TOKYO)
def test_tokyo_is_link_only_without_photos_until_asked_about_text(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()  # 文字が可と言われたら recipe に戻す
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", TOKYO)
def test_links_go_to_the_top_pages_the_center_named(slug: str) -> None:
    assert SOURCES[slug].url == TOP[slug]


@pytest.mark.parametrize("slug", TOKYO)
def test_link_text_stays_tokyo_official(slug: str) -> None:
    assert SOURCES[slug].link_site == "東京都公式ホームページ"


@pytest.mark.parametrize("slug", TOKYO)
def test_note_records_the_answer_the_policies_and_how_to_go_back(slug: str) -> None:
    assert NOTES[slug].count(DATE) == 1
    added = _added(slug)
    assert "東京都動物愛護相談センター" in added and "T630" in added
    assert "方針 10" in added and "方針 11" in added
    assert "聞き直" in added and "戻す" in added
    assert LIST_PAGE[slug] in added  # recipe に戻すときの url


@pytest.mark.parametrize("slug", TOKYO)
def test_added_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


def test_only_the_four_tokyo_pages_carry_this_answer() -> None:
    assert sorted(slug for slug, note in NOTES.items() if DATE in note) == sorted(TOKYO)


def test_discover_known_covers_the_new_link_hosts() -> None:
    known = load_known()
    wannyan = known["wannyan.metro.tokyo.lg.jp"]
    assert wannyan.status == "covered"
    assert {"tokyo_jouto-1", "tokyo_jouto-2"} <= set(wannyan.slugs)
    assert {"shuyojoho_tokyo-1", "shuyojoho_tokyo-2"} <= set(known["hokeniryo.metro.tokyo.lg.jp"].slugs)
