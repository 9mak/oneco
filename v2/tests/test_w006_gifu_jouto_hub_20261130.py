"""W006 T659 岐阜県 譲渡犬猫情報（保健所・センター）pref_gifu_jouto-1（page/11705）: link_only で台帳に足す（2026-11-30・ネットワークなし）。

page/11705 は「保健所、センターの譲渡可能犬猫」のまとめ。11 の保健所・センターの子ページ（page/11737 ほか）へのリンク表と、
動物愛護センター（page/11544）・岐阜市保健所（city_gifu-2・-3）・ボランティアの譲渡会への案内でできている。
Wayback の保存ページ（11705 は 2023-12〜2026-07 の 5 版、子ページは 2023〜2025 の 1〜4 版ずつ。郡上 page/453010 は保存なし）と今日の実ページのどれも、
11 か所とも子の行が空の雛形（番号の欄に「1」だけ、または「現在譲渡可能な犬はいません」）で、動物の載った行の書き方を 1 度も見られなかった。11705 の表の
「譲渡可能犬猫の有無」も全版が「なし」で、「あり」の日の書き方も不明。見ていない書き方を読むと、性別・年齢の欄を取り違えた値を載せるおそれがあるので、
読まずにリンクだけを載せる（レシピは書かない）。動物愛護センターの犬・猫は別の slug（-2・-3）で読む。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {s["slug"]: s for s in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
HUB = "pref_gifu_jouto-1"


class _NoFetch:
    def get(self, *a, **k):
        raise AssertionError("link_only のページを取得しようとした")


def test_hub_is_link_only_adoption_without_photo():
    s = SOURCES[HUB]
    assert (s.url, s.kind, s.species, s.mode, s.contact_scope, s.enabled, s.photo) == (
        "https://www.pref.gifu.lg.jp/page/11705.html", "adoption", "mixed", "link_only", "operator", True, "no")
    assert s.prefecture == "岐阜県" and s.verified_at


def test_hub_contact_is_the_division_written_on_the_page():
    s = SOURCES[HUB]
    assert s.phone == "058-272-1986"
    assert s.address.startswith("〒500-8570 岐阜県岐阜市薮田南2丁目1番1号") and "生活衛生課" in s.address


def test_hub_note_has_the_basis_of_photo_no_and_no_private_contact():
    note = RAW[HUB]["note"]
    assert "2026-11-26" in note and "転載" in note and "方針 10" in note
    assert not re.search(r"@|\d{2,4}-\d{2,4}-\d{3,4}", note)


def test_hub_is_not_fetched():
    assert collect_one(SOURCES[HUB], _NoFetch()).status == "link_only"
