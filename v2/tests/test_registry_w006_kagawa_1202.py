"""W006 T630・T655（香川県の写真の許諾の返事 2026-12-02）を台帳に入れる。

可（写真を出す）: 県の 7 掲載元（11/24 のお伺いに挙げた pref.kagawa.lg.jp のページ）。条件は、写真は県のサーバー上の画像を
  そのまま参照（保存・加工しない）・出典として県のページへのリンク・電話と所在地は県のページの記載だけ。
変えない: 高松市（別の自治体）の 2 ページ。
"""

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

OK = [
    "pref_kagawa_pdf-1",
    "pref_kagawa_pdf-2",
    "pref_kagawa_pdf-3",
    "pref_kagawa_pdf-4",
    "sanuki_kagawa",
    "pref_kagawa_html-2",
    "pref_kagawa_html-3",
]
TAKAMATSU = ["city_takamatsu_kagawa-1", "city_takamatsu_kagawa-2"]


@pytest.mark.parametrize("slug", OK)
def test_kagawa_pages_show_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "ok")
    assert s.url.startswith("https://www.pref.kagawa.lg.jp/")
    note = NOTES[slug]
    assert DATE in note and "香川県" in note and "T630" in note and "T655" in note
    assert "保存" in note and "出典" in note


@pytest.mark.parametrize("slug", OK)
def test_note_has_no_personal_names_or_mail_text(slug: str) -> None:
    added = NOTES[slug][NOTES[slug].index(DATE) :]
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize("slug", TAKAMATSU)
def test_takamatsu_stays_pending(slug: str) -> None:
    assert SOURCES[slug].photo == "pending"
    assert DATE not in NOTES[slug]


def test_html_notes_keep_their_earlier_text() -> None:
    assert "2026-11-17" in NOTES["pref_kagawa_html-2"]
    assert "2026-11-17" in NOTES["pref_kagawa_html-3"]
