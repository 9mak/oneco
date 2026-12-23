"""W006 T630・T655（2026-12-01 に届いた返事）を台帳に入れる（PR A: 西宮市・宮城県・仙台市）。

リンクのみ（写真も文字も載せない。レシピは許諾が変わったときのために残す）:
  西宮市 2 ページ（各収容動物の情報は載せず、ホームページへのリンクだけ）。
  宮城県の 9 ページ（保健所・センターのページへのリンクは可。写真は直接参照も転載も不可。文章やデータの転載も控える）。
  みやぎわんにゃん家族むすび（動物の個別ページへの直接リンクは控え、トップページへのリンクだけ。2026-12-02 に 2 行を 1 行に
  まとめたが、2026-12-23 に 2 行に戻した。test_registry_w006_miyagi_musubi_rows_1223.py）。
宮城県の 9 ページのリンクの語は「宮城県公式ホームページへ」（台帳の link_label。【決定 W2】）。
仙台市 3 ページ: 写真 ok・CC BY 4.0・出典「仙台市」（#183 と同じ）。名前と municipality はこの PR では変えなかった（【決定 W1】保留）。
【決定 W1】は 2026-12-06 に案 A に決まった（POLICY.md 方針 64。名前の試験は test_registry_w006_sendai_name_1206.py）。
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from collector.registry import Source, load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-01"
LABEL = "宮城県公式ホームページへ"
TOP = "https://wannyan-musubi.pref.miyagi.jp/"

NISHINOMIYA = ["nishi_nishinomiya-1", "nishi_nishinomiya-2"]
MIYAGI = [f"pref_miyagi-{i}" for i in range(1, 10)]
SENDAI = ["city_sendai-1", "city_sendai-2", "city_sendai-3"]
MUSUBI = ["wannyan_musubi_miyagi-1", "wannyan_musubi_miyagi-2"]


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_w2", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("slug", NISHINOMIYA)
def test_nishinomiya_is_link_only_and_keeps_the_recipe(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.recipe_path.exists()
    assert DATE in NOTES[slug] and "方針 11" in NOTES[slug]
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", MIYAGI)
def test_miyagi_is_link_only_with_photo_no(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert DATE in NOTES[slug]
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", MIYAGI[:-1])
def test_miyagi_keeps_the_recipe_files(slug: str) -> None:
    assert SOURCES[slug].recipe_path.exists()


@pytest.mark.parametrize("slug", MIYAGI)
def test_miyagi_rows_say_the_prefecture_site(slug: str) -> None:
    assert SOURCES[slug].link_label == LABEL


# 2026-12-02 に 2 行を 1 行にまとめたが、2026-12-23 に 1 行 = 1 ページの 2 行に戻した
# （行の数・名前・species・戻すときの url は test_registry_w006_miyagi_musubi_rows_1223.py）
@pytest.mark.parametrize("slug", MUSUBI)
def test_wannyan_musubi_rows_only_link_to_the_top_page(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.url) == ("link_only", True, "no", TOP)
    assert s.link_label is None   # 県公式ホームページ（www.pref.miyagi.jp）ではないので link_label は付けない（語は link_site）
    assert s.recipe_path.exists()
    assert DATE in NOTES[s.slug]
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_wannyan_musubi_discover_list_names_both_rows() -> None:
    known = yaml.safe_load((ROOT / "registry" / "discover_known.yaml").read_text(encoding="utf-8"))
    row = known["domains"]["wannyan-musubi.pref.miyagi.jp"]
    assert row["slugs"] == MUSUBI


@pytest.mark.parametrize("slug", SENDAI)
def test_sendai_photo_ok_with_cc_by(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.license, s.attribution) == ("recipe", True, "ok", "cc-by-4.0", "仙台市")
    note = NOTES[slug]
    assert "2026-11-25" in note and "CC BY" in note and DATE in note and "pending" not in note
    assert s.link_label is None


def test_sendai_names_and_municipality_follow_the_decision_of_1206() -> None:
    # 【決定 W1】は 12/6 に案 A（市の指定の掲載元の名前・行の名前は山形市と同じ形。POLICY.md 方針 64）
    for slug in (*SENDAI, "city_sendai-4"):
        assert SOURCES[slug].municipality == "仙台市動物管理センター（アニパル仙台）"
        assert SOURCES[slug].name.startswith("仙台市動物管理センター（")
    assert (SOURCES["city_sendai-4"].mode, SOURCES["city_sendai-4"].photo) == ("link_only", "no")


@pytest.mark.parametrize("slug", [*NISHINOMIYA, *MIYAGI, *MUSUBI, *SENDAI])
def test_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = NOTES[slug][NOTES[slug].index(DATE):]
    assert "@" not in added and "様" not in added and "さん" not in added


# 後から link_label を付けた掲載元。島根県の全行（pref_shimane で始まる slug）。2026-12-06 に保健所のトップへのリンクのみ（-17・-18・-21〜-25。
# POLICY.md 方針 61・68）に「◯◯保健所のページへ」を付け、2026-12-08 に県の「著作権・リンク等について」に合わせて全行
# 「島根県公式ホームページへ」にした（test_registry_w006_shimane_reply_1208.py）
LATER_LABELS = {slug for slug in SOURCES if slug.startswith("pref_shimane")}


def test_link_label_defaults_to_none_and_only_miyagi_and_shimane_have_it() -> None:
    assert Source.__dataclass_fields__["link_label"].default is None
    assert {slug for slug, s in SOURCES.items() if s.link_label} == set(MIYAGI) | LATER_LABELS


def _sources_page(tmp_path: Path, labels: dict[str, str | None]) -> str:
    raw = json.loads((FIX / "animals_tokushima.json").read_text(encoding="utf-8"))
    rows = []
    for row in raw["sources"]:
        extra = {"link_label": labels.get(row["slug"])} if row["slug"] in labels else {}
        rows.append({**row, "photo": "ok", **extra})
    data = {"date": "2026-12-02", "animals": raw["animals"], "sources": rows}
    cfg = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
    _load_build().build_site(data, cfg, tmp_path)
    return (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")


def test_sources_page_uses_the_link_label_only_for_rows_that_have_one(tmp_path: Path) -> None:
    raw = json.loads((FIX / "animals_tokushima.json").read_text(encoding="utf-8"))
    first = raw["sources"][0]["slug"]
    html = _sources_page(tmp_path, {first: LABEL})
    links = re.findall(r'<span class="src-link"><a [^>]*>([^<]*)</a></span>', html)
    assert links.count(LABEL) == 1
    assert links.count("自治体のページ") == len(links) - 1


def test_merge_registry_brings_link_label_into_old_collected_data(tmp_path: Path) -> None:
    # 収集時の台帳に link_label が無かった日のデータでも、今の台帳の語で出る。台帳に無い掲載元の語は外す
    raw = json.loads((FIX / "animals_tokushima.json").read_text(encoding="utf-8"))
    slug = raw["sources"][0]["slug"]
    reg = tmp_path / "sources.yaml"
    reg.write_text(
        "sources:\n"
        f"- slug: {slug}\n  name: A\n  municipality: A\n  prefecture: X\n  url: https://a.example/\n  kind: sheltered\n"
        f"  photo: ok\n  link_label: {LABEL}\n"
        "- slug: other\n  name: B\n  municipality: B\n  prefecture: X\n  url: https://b.example/\n  kind: sheltered\n  photo: ok\n",
        encoding="utf-8")
    data = {"date": "2026-12-02", "animals": [], "sources": [{"slug": slug}, {"slug": "other", "link_label": "古い語"}]}
    merged = _load_build().merge_registry_photo(data, reg)["sources"]
    assert merged[0]["link_label"] == LABEL
    assert merged[1]["link_label"] is None


def test_sources_page_without_link_label_is_unchanged(tmp_path: Path) -> None:
    html = _sources_page(tmp_path, {})
    links = re.findall(r'<span class="src-link"><a [^>]*>([^<]*)</a></span>', html)
    assert links and set(links) == {"自治体のページ"}
