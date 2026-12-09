"""群馬県 pref_gunma-2 の公開名と municipality を実ページの表記に直す（2026-12-04）。

台帳の「群馬県動物愛護センター東部支所」は、実ページの題名「東部出張所管内で収容した犬の一覧」・本文
「群馬県動物愛護センター（東部出張所）」と違う。12/3 の群馬県への返信は「東部出張所」で送った。
公開名（情報源の一覧・子のページの掲載元）と municipality を「東部出張所」に直す。子の ID は slug から作るので、
子のページの URL は変わらない。同じ県の本所の 2 ページ（-1・-3）は変えない。
"""

from pathlib import Path

import yaml
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
RENAMED_ON = "2026-12-04"
GUNMA_EAST = "pref_gunma-2"


def test_gunma_east_has_the_name_the_page_uses() -> None:
    s = SOURCES[GUNMA_EAST]
    assert s.name == "群馬県動物愛護センター東部出張所（保護犬）"
    assert s.municipality == "群馬県動物愛護センター東部出張所"
    assert (s.prefecture, s.phone, s.url, s.photo) == (
        "群馬県", "0276-55-0731", "https://www.pref.gunma.jp/page/179441.html", "no")
    n = NOTES[GUNMA_EAST]
    assert n.index("2026-12-02") < n.index(RENAMED_ON) and "東部出張所管内で収容した犬の一覧" in n[n.index(RENAMED_ON) :]


def test_gunma_east_added_note_has_no_personal_names_or_mail_text() -> None:
    n = NOTES[GUNMA_EAST]
    added = n[n.index(RENAMED_ON) :]
    assert "@" not in added and "様" not in added and "さん" not in added


def test_gunma_main_office_pages_keep_their_names() -> None:
    assert SOURCES["pref_gunma-1"].name == "群馬県動物愛護センター（保護犬）"
    assert SOURCES["pref_gunma-3"].name == "群馬県動物愛護センター（保護猫）"
    for slug in ("pref_gunma-1", "pref_gunma-3"):
        assert SOURCES[slug].municipality == "群馬県動物愛護センター"
        assert RENAMED_ON not in NOTES[slug]
