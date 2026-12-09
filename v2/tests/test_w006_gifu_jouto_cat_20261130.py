"""W006 T659 岐阜県 動物愛護センター 猫の飼い主さん募集 pref_gifu_jouto-3（page/88788）（2026-11-30・ネットワークなし）。

今日は 0 頭（「現在、飼い主さん募集中の猫はいません」）。猫のいる日は 1 頭 = 大きい写真（幅 690px）を含む p で、名前は大きい写真の alt。
写真は 2026-11-26 の返事で photo: no。fixture の ..._wb<日付>.html は Wayback Machine の保存ページの本文（div.detail_free）だけを抜いたもの（12 版）。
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
CAT = "pref_gifu_jouto-3"

DAYS = {"20240302": 0, "20240507": 2, "20240808": 0, "20240930": 3, "20250118": 0, "20250518": 0, "20251106": 4,
        "20251203": 5, "20251208": 8, "20251210": 8, "20260402": 4, "20260417": 4}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _today() -> str:
    return _fx("w006_gifu_jouto_cat_88788_20261130.html")


def _wb(day: str) -> str:
    return _fx(f"w006_gifu_jouto_cat_88788_wb{day}.html")


def _run(html: str) -> Collected:
    s = SOURCES[CAT]
    return collect_one(replace(s, enabled=True), FakeFetcher({s.url: html}))


def _hits(html: str):
    recipe = Recipe.load(ROOT / "recipes" / f"{CAT}.yaml")
    return empty_hits(recipe, [Doc(url=SOURCES[CAT].url, html=html, soup=BeautifulSoup(html, "lxml"))])


def test_registry_cat_without_photo_with_facility_contact():
    s = SOURCES[CAT]
    assert (s.url, s.kind, s.species, s.mode, s.contact_scope, s.enabled, s.photo) == (
        "https://www.pref.gifu.lg.jp/page/88788.html", "adoption", "cat", "recipe", "facility", True, "no")
    assert s.prefecture == "岐阜県" and s.phone == "0575-34-0050" and "美濃市片知593" in s.address and s.verified_at


def test_registry_cat_note_has_the_basis_of_photo_no():
    note = RAW[CAT]["note"]
    assert "2026-11-26" in note and "転載" in note and "方針 10" in note
    assert not re.search(r"@", note)


def test_cat_today_is_zero_by_the_zero_sentence():
    c = _run(_today())
    assert c.status == "empty" and c.result.animals == []
    assert [h.kind for h in _hits(_today())] == ["empty_text"]


@pytest.mark.parametrize("day,n", [(d, n) for d, n in DAYS.items() if n])
def test_cat_wayback_days_with_cats_read_as_many_as_the_page_says(day: str, n: int):
    c = _run(_wb(day))
    assert c.status == "ok", (day, c.error)
    assert len(c.result.animals) == n, day
    assert all(a["species"] == "cat" for a in c.result.animals)
    assert _hits(_wb(day)) == [], day         # 猫のいる日に 0 頭の根拠が成立しない


@pytest.mark.parametrize("day", [d for d, n in DAYS.items() if not n])
def test_cat_zero_days_are_zero(day: str):
    c = _run(_wb(day))
    assert c.status == "empty" and c.result.animals == [], day


def test_cat_closed_banner_is_not_an_animal():
    """2025-12-10 の版は大きさ 600px の「受付終了」の画像が先頭にある。猫 8 頭のうちに数えない。"""
    animals = _run(_wb("20251210")).result.animals
    assert len(animals) == 8 and all("153856" not in a["image_url"] for a in animals)   # 受付終了の画像は /uploaded/image/153856.jpg


def test_cat_names_are_not_read_from_the_photo_alt():
    """名前は画像の alt にしか無く、alt は名前とは限らないので読まない（奈良市 city_nara-2 と同じ。2026-11-30）。"""
    for day in ("20251208", "20260417"):
        animals = _run(_wb(day)).result.animals
        assert animals and all(not a.get("name") for a in animals), day


def test_cat_page_that_changed_its_layout_is_not_called_zero():
    c = _run(_wb("20251208").replace("690px", "400px"))
    assert c.status in ("failed", "ambiguous_empty"), c.status
