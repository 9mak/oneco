"""W006 T659 岐阜県 動物愛護センター 犬の飼い主さん募集 pref_gifu_jouto-2（page/11546）（2026-11-30・ネットワークなし）。

1 頭 = 大きい写真（幅 690px）を含む p。名前は画像の alt にしか無く（今日の 2 頭目は「トト3」）、読まない（奈良市と同じ）。
ページに書いてあるのは見出しの頭数・写真だけで、性別・年齢・毛色も無い。写真は 2026-11-26 の返事で photo: no。
fixture の ..._wb<日付>.html は Wayback Machine の保存ページの本文（div.detail_free）だけを抜いたもの（12 版）。
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {s["slug"]: s for s in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
DOG = "pref_gifu_jouto-2"

# Wayback の版 → その日の頭数（見出し「飼い主さん募集中の犬は N頭います」。0 は「いません」の日）
DAYS = {"20230510": 1, "20240224": 0, "20240618": 0, "20241207": 2, "20250326": 2, "20250712": 0, "20251113": 1,
        "20251127": 1, "20260226": 1, "20260402": 2, "20260416": 1, "20260813": 1}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _today() -> str:
    return _fx("w006_gifu_jouto_dog_11546_20261130.html")


def _wb(day: str) -> str:
    return _fx(f"w006_gifu_jouto_dog_11546_wb{day}.html")


def _run(html: str) -> Collected:
    s = SOURCES[DOG]
    return collect_one(replace(s, enabled=True), FakeFetcher({s.url: html}))


def _hits(html: str):
    recipe = Recipe.load(ROOT / "recipes" / f"{DOG}.yaml")
    return empty_hits(recipe, [Doc(url=SOURCES[DOG].url, html=html, soup=BeautifulSoup(html, "lxml"))])


def test_registry_dog_without_photo_with_facility_contact():
    s = SOURCES[DOG]
    assert (s.url, s.kind, s.species, s.mode, s.contact_scope, s.enabled, s.photo) == (
        "https://www.pref.gifu.lg.jp/page/11546.html", "adoption", "dog", "recipe", "facility", True, "no")
    assert s.prefecture == "岐阜県" and s.phone == "0575-34-0050" and "美濃市片知593" in s.address and s.verified_at


def test_registry_dog_note_has_the_basis_of_photo_no():
    note = RAW[DOG]["note"]
    assert "2026-11-26" in note and "転載" in note and "方針 10" in note
    assert not re.search(r"@", note)


def test_dog_today_two_dogs_are_read_from_the_big_photos():
    c = _run(_today())
    assert c.status == "ok", c.error
    assert [a["species"] for a in c.result.animals] == ["dog", "dog"]
    assert all(not a.get("name") for a in c.result.animals)   # 名前は画像の alt にしか無いので読まない（奈良市 city_nara-2 と同じ。2026-11-30）
    assert [a["image_url"].rsplit("/", 1)[1] for a in c.result.animals] == ["160209.jpg", "161773.jpg"]
    assert all(a["source_url"] == SOURCES[DOG].url for a in c.result.animals)
    assert _hits(_today()) == []


@pytest.mark.parametrize("day,n", [(d, n) for d, n in DAYS.items() if n])
def test_dog_wayback_days_with_dogs_read_as_many_as_the_page_says(day: str, n: int):
    c = _run(_wb(day))
    assert c.status == "ok", (day, c.error)
    assert len(c.result.animals) == n, day
    assert _hits(_wb(day)) == [], day         # 子のいる日に 0 頭の根拠が成立しない


@pytest.mark.parametrize("day", [d for d, n in DAYS.items() if not n])
def test_dog_zero_days_are_zero_by_the_zero_sentence(day: str):
    c = _run(_wb(day))
    assert c.status == "empty" and c.result.animals == [], day
    assert [h.kind for h in _hits(_wb(day))] == ["empty_text"], day


def test_dog_zero_sentence_alone_is_not_zero_when_a_dog_is_listed():
    c = _run(_today().replace("</h2>", "</h2><p>現在、飼い主さん募集中の犬はいません</p>", 1))
    assert c.status == "ok" and len(c.result.animals) == 2


def test_dog_page_that_changed_its_layout_is_not_called_zero():
    c = _run(_today().replace("690px", "400px"))        # 大きい写真の書き方が変わった日
    assert c.status in ("failed", "ambiguous_empty"), c.status


def test_dog_new_zero_wording_is_failed_not_zero():
    """見出しの言い方が観測した 0 頭の文と違う日は 0 頭と言わない（POLICY.md 方針 52。読めなくなったら足す）。"""
    c = _run(_wb("20250712").replace("募集中の犬は いません", "募集の犬は おりません"))
    assert c.status in ("failed", "ambiguous_empty"), c.status
