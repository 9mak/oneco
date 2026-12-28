"""W006 T655: 2026-12-28 に届いた京都府の返事を台帳に入れる。

- 京都府: 保健所の迷子の 5 ページ（山城北の犬・猫、山城南、南丹の犬・猫）の写真は「表示しないでほしい」。
  → POLICY.md 方針 10（言われた範囲だけ外す。写真が不可なら写真だけ外し、文字とリンクは残す）で photo no。
  今まで photo の値が無く（返事待ち）、写真は出していなかったので、公開ページの見え方は変わらない。
  返事待ちの扱いを終えて、もう一度お伺いしたり、待っていれば出せると読み違えたりしないようにする。

同じ日の山口県の返事は test_registry_w006_yamaguchi_centers_1228.py。
公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。ネットワークなし。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
NOTES = {d["slug"]: str(d.get("note") or "") for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}

# slug: (種別, 電話)。文字の情報は今のまま（2026-12-28 の時点の値）
KYOTO = {
    "pref_kyoto-1": ("dog", "0774-21-2191"),
    "pref_kyoto-2": ("cat", "0774-21-2912"),
    "pref_kyoto-3": ("mixed", "0774-72-4302"),
    "pref_kyoto-4": ("dog", "0771-62-4751"),
    "pref_kyoto-5": ("cat", "0771-62-4751"),
}


def test_all_the_kyoto_prefecture_pages_are_covered() -> None:
    assert {s for s in SOURCES if s.startswith("pref_kyoto")} == set(KYOTO)


@pytest.mark.parametrize("slug", KYOTO)
def test_kyoto_photos_are_not_shown_and_text_stays(slug: str) -> None:
    s = SOURCES[slug]
    assert s.photo == "no"
    # 文字とリンクは残す（方針 10）。読み取りも連絡先も今のまま
    species, phone = KYOTO[slug]
    assert (s.mode, s.enabled, s.kind, s.species, s.phone) == ("recipe", True, "stray", species, phone)
    assert s.url.startswith("https://www.pref.kyoto.jp/") and s.link_site == "京都府公式ホームページ"


@pytest.mark.parametrize("slug", KYOTO)
def test_kyoto_note_has_the_reply_and_the_reason(slug: str) -> None:
    note = NOTES[slug]
    for word in ("2026-12-28", "京都府", "写真", "表示しないでほしい", "photo no", "方針 10"):
        assert word in note, word
    assert "@" not in note and "様" not in note and "さん" not in note
