"""和歌山県 新宮保健所（pref_wakayama_shingu）の収容一覧の URL が替わったのに合わせる（2026-12-25。ネットワークなし）。

新宮保健所は収容一覧を、子のいる日は「収容犬・猫の情報（情報あり）」（d00157479.html）に、子のいない日は
「収容犬・猫の情報（情報なし）」（d00000000.html）に出し、案内ページ「犬・猫に関すること」（d00203413.html）の
「現在、新宮保健所に収容されている犬・猫の情報は こちら」のリンクを付け替える（Wayback の案内ページは
2022-12・2025-01・2025-06 が d00000000.html）。12/23 に犬が収容されて d00000000.html が HTTP 404 になり、
12/24 の収集が失敗した。
  - 台帳の url は案内ページにし、レシピはそこから一覧を辿る。辿る先は既知の 2 つだけにし、ほかの URL に替わった日は failed
  - 0 頭は、辿った一覧のページ自身の文だけで決める（empty_text_each。案内ページの文では 0 頭にしない）
  - 一覧の見出しは th で、語が <p> で 2 つに割れる（「収容 場所」「性 別」）。見出しの行を子にせず、割れた語でも項目を読む
  - 写真は、県の了承が子のいる日の一覧（d00157479.html）にも及ぶとみなして出す（photo: ok。入口を替えたときにいったん
    pending にし、同じ日に戻した。test_registry_w006_wakayama_pref_reply_1222.py）
大分県 西部保健所（pref_oita-1）の 404 は、移転先が見つからないので台帳を変えない（この試験の対象外）。

fixture は 2026-12-25 に保存した案内ページと「情報あり」、Wayback の子のいない日の案内ページ（2025-01-26）と
「情報なし」（2025-02-17）から script・style を落としたもの。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from collector import run as run_mod
from collector.extract import build
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ops"))

import verify_registry as vr

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
SLUG = "pref_wakayama_shingu"
BASE = "https://www.pref.wakayama.lg.jp/prefg/130700/kenkou"
OVERVIEW = f"{BASE}/kenkou/d00203413.html"   # 案内ページ「犬・猫に関すること」（台帳の url）
ARI = f"{BASE}/hukushi/eisei/d00157479.html"   # 子のいる日の一覧（情報あり）
NASHI = f"{BASE}/hukushi/eisei/d00000000.html"   # 子のいない日の一覧（情報なし）
UNKNOWN = f"{BASE}/hukushi/eisei/d00999999.html"   # 知らない一覧（試験で作った URL）
LINK = '<a href="/prefg/130700/kenkou/hukushi/eisei/d00157479.html">こちら</a>'
CFG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


OV_1225 = _fx("w006_pref_wakayama_shingu_overview_20261225.html")   # リンクは d00157479.html
ARI_1225 = _fx("w006_pref_wakayama_shingu_ari_20261225.html")   # 犬 1 頭
OV_ZERO = _fx("w006_pref_wakayama_shingu_overview_wb20250126.html")   # リンクは d00000000.html
NASHI_ZERO = _fx("w006_pref_wakayama_shingu_nashi_wb20250217.html")   # 「現在、収容情報はありません。」


def _swap(html: str, old: str, new: str) -> str:
    """実ページの一部を置き換えた合成ページ。置き換えが実際に効いたことを確かめる（効かないと試験が素通りする）。"""
    assert old in html, old
    out = html.replace(old, new)
    assert out != html
    return out


def _collect(pages: dict[str, str], status: dict[str, int] | None = None) -> Collected:
    """台帳の行のまま、本番の収集（collect_one）と同じ流れで読む。"""
    return collect_one(SOURCES[SLUG], FakeFetcher(pages, status=status))


def _site_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_shingu_1225", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_registry_entry_is_the_overview_page() -> None:
    s = SOURCES[SLUG]
    assert (s.url, s.verified_phone_url, s.verified_address_url) == (OVERVIEW, OVERVIEW, OVERVIEW)
    assert s.verified_at == "2026-12-25"
    assert s.mode == "recipe" and s.enabled


def test_phone_and_address_are_on_the_overview_page() -> None:
    """台帳の電話・所在地が、verified_*_url の案内ページにある（ops/verify_registry.py と同じ判定を、保存したページで）。"""
    s = SOURCES[SLUG]

    def fetch(url: str) -> vr.Fetched:
        if url == OVERVIEW:
            return vr.Fetched(url=url, html=OV_1225, error=None)
        return vr.Fetched(url=url, html=None, error="HTTP 404")

    g = vr.verify_group(fetch, str(s.verified_phone_url), s.phone, s.address)
    assert g.phone_found and g.address_found and g.address_match == "full", g.reason


def test_day_with_a_dog_reads_the_dog_from_the_ari_page() -> None:
    c = _collect({OVERVIEW: OV_1225, ARI: ARI_1225})
    assert c.status == "ok", c.error
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {ARI}"]
    assert c.result is not None and len(c.result.animals) == 1
    a = c.result.animals[0]
    keys = ("species", "sex", "location", "shelter_date", "breed", "age", "size", "color", "note")
    assert {k: a.get(k) for k in keys} == {
        "species": "dog", "sex": "オス", "location": "新宮市 熊野川町", "shelter_date": "令和8年 12月23日",
        "breed": "雑種", "age": "成", "size": "中", "color": "茶", "note": "赤の 首輪"}
    assert a["image_url"] == f"{BASE}/hukushi/eisei/d00157479_d/img/003_s.jpg"
    assert a["source_url"] == ARI   # 子の出典は、子が載っている一覧のページ


def test_day_without_animals_reads_zero_from_the_nashi_page() -> None:
    c = _collect({OVERVIEW: OV_ZERO, NASHI: NASHI_ZERO})
    assert c.status == "empty", c.error
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {NASHI}"]
    assert c.result is not None and c.result.empty_evidence == "empty_text_each"


def test_header_row_is_not_an_animal() -> None:
    """見出しの行（th だけ）は子にしない。今までの rows: table tr では、1 頭が 2 件になっていた。"""
    s = SOURCES[SLUG]
    res = build(s, Recipe.load(s.recipe_path), [Doc(url=ARI, html=ARI_1225, soup=BeautifulSoup(ARI_1225, "lxml"))])
    assert [a.get("species") for a in res.animals] == ["dog"]


def test_overview_without_the_link_fails() -> None:
    c = _collect({OVERVIEW: _swap(OV_1225, LINK, "こちら")})
    assert c.status == "failed"
    assert "follow" in (c.error or "") and OVERVIEW in (c.error or ""), c.error


def test_link_to_an_unknown_list_fails_without_reading_it() -> None:
    """辿る先は既知の 2 つ（d00157479.html・d00000000.html）だけ。知らない URL に替わった日は、そのページを読まずに failed。"""
    ov = _swap(OV_1225, LINK, LINK.replace("d00157479.html", "d00999999.html"))
    c = _collect({OVERVIEW: ov, UNKNOWN: ARI_1225})
    assert c.status == "failed", c.trace
    assert "follow" in (c.error or ""), c.error


def test_extra_link_in_the_same_paragraph_is_not_followed() -> None:
    """同じ段落にリンクが増えても、既知の一覧だけを辿る（段落の最初のリンクを辿らない）。"""
    extra = '<a href="/prefg/130700/kenkou/hukushi/eisei/d00999999.html">別のページ</a>'
    c = _collect({OVERVIEW: _swap(OV_1225, LINK, f"{extra} {LINK}"), UNKNOWN: NASHI_ZERO, ARI: ARI_1225})
    assert c.status == "ok", c.error
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {ARI}"]


def test_list_page_404_is_failed_not_empty() -> None:
    """入口（案内ページ）は 200 で、辿った一覧が 404 の日は failed にする（0 頭にしない）。"""
    c = _collect({OVERVIEW: OV_1225}, status={ARI: 404})
    assert c.status == "failed"
    info = c.error_info or {}
    assert (info.get("kind"), info.get("status"), info.get("url")) == ("http", 404, ARI)


def test_empty_text_counts_only_on_the_list_page() -> None:
    """0 頭の文は、辿った一覧のページ自身の文だけを見る。案内ページに同じ文があっても、一覧に子の表も 0 頭の文も無い日は
    0 頭にしない（作りが変わった一覧を 0 頭と取り違えない）。"""
    ov = _swap(OV_ZERO, "現在、新宮保健所に収容されている", "現在、収容情報はありません。現在、新宮保健所に収容されている")
    c = _collect({OVERVIEW: ov, NASHI: _swap(NASHI_ZERO, "現在、収容情報はありません。", "")})
    assert c.status == "failed", c.status
    assert c.trace == [f"entry {OVERVIEW}", f"follow → {NASHI}"]


def test_site_build_with_registry_shows_the_photo_and_keeps_the_link(tmp_path: Path) -> None:
    """photo: ok なので、--registry を渡した build で、公開の data.json と動物のページに県のサーバーの写真をそのまま出す。
    子が載っている一覧（情報あり）へのリンクは出典として残す。写真を出さない子に付ける「写真を見る」のボタンは出さない。"""
    s = SOURCES[SLUG]
    assert s.photo == "ok"
    fetcher = FakeFetcher({OVERVIEW: OV_1225, ARI: ARI_1225})
    data = run_mod.run([s], "2026-12-25", out_dir=tmp_path / "data", fetcher=fetcher, enabled=False)
    (dog,) = data["animals"]
    assert dog["image_url"] == f"{BASE}/hukushi/eisei/d00157479_d/img/003_s.jpg"   # 収集は写真の URL を持つ
    out = tmp_path / "site"
    _site_build().build(tmp_path / "data" / "latest.json", out, CFG, registry=REGISTRY)
    dj_text = (out / "data.json").read_text(encoding="utf-8")
    (pub,) = [a for a in json.loads(dj_text)["animals"] if a["source"] == SLUG]
    assert pub["image_url"] == dog["image_url"] and pub["source_url"] == ARI and pub["species"] == "dog"
    page = (out / "animals" / dog["id"] / "index.html").read_text(encoding="utf-8")
    assert f'<img src="{dog["image_url"]}"' in page
    assert f'href="{ARI}"' in page
    assert "で写真を見る ↗" not in page
    assert f'href="{OVERVIEW}"' in (out / "sources" / "index.html").read_text(encoding="utf-8")
