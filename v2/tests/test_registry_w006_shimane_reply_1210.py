"""島根県 雲南・浜田・益田保健所の譲渡動物情報の写真（2026-12-10 の返事。W006 T630・T655）。

12/4 に県の獣医衛生管理室へ 5 保健所の譲渡動物情報のページの写真をお伺いし、12/8 に出雲保健所の分が可（pref_shimane-5。
test_registry_w006_shimane_reply_1208.py）。12/10 に、雲南・浜田・益田の各保健所も出雲保健所と同じ扱いで良いと連絡が来た。
決定: POLICY.md 方針 1 で pref_shimane-4・-6・-7 を photo: ok にする。お伺いの対象は譲渡動物情報のページだけなので、
同じ保健所の迷子・収容のページ（-8〜-12・-16・-19）は変えない。松江保健所の譲渡（-3）は松江保健所の返事待ちで pending のまま。
県央・隠岐（-21〜-24）は保健所のトップへのリンクのみのまま（方針 61）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
SHIMANE = sorted(s for s in SOURCES if s.startswith("pref_shimane"))
LABEL = "島根県公式ホームページへ"
CHANGED = ("pref_shimane-4", "pref_shimane-6", "pref_shimane-7")

# 12/10 の後の島根県の全 23 行の photo
PHOTO_AFTER = {
    **dict.fromkeys(("pref_shimane", "pref_shimane-2", "pref_shimane-4", "pref_shimane-5", "pref_shimane-6", "pref_shimane-7"), "ok"),
    **{f"pref_shimane-{n}": "pending" for n in (3, 8, 9, 10, 11, 12, 16, 19)},
    **{f"pref_shimane-{n}": "no" for n in (13, 17, 18, 20, 21, 22, 23, 24, 25)},
}

# 子のいる日の fixture（雲南・益田は Wayback の版、浜田は 2026-11-29 の実ページ）と、写真の置き場所
FIXTURE_WITH_ANIMAL = {
    "pref_shimane-4": ("pref_shimane-4_wb20250207", "/unnan_hoken/hogo/jyouto-info.data/"),
    "pref_shimane-6": ("pref_shimane-6_20261129", "/hamada_hoken/joutojouhou.data/"),
    "pref_shimane-7": ("pref_shimane-7_wb20240916", "/masuda_hoken/doubutuaigo/hogosyudoubutu.data/"),
}


def _fx(name: str) -> str:
    return (FIX / f"w006_{name}.html").read_text(encoding="utf-8")


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_shimane_1210", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("slug", CHANGED)
def test_adoption_photo_is_ok_and_note_records_the_reply(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.kind, s.photo, s.license) == ("recipe", True, "adoption", "ok", None)
    note = str(RAW[slug]["note"])
    for word in ("2026-12-10", "出雲保健所と同じ扱い", "写真", "方針 1"):
        assert word in note
    added = note[note.index("2026-12-10"):]
    assert "photo: ok" in added
    # 返事を待っていたころの「photo: pending」は残さない
    assert "photo: pending" not in note
    assert "@" not in added and "様" not in added and "さん" not in added


def test_the_whole_shimane_photo_map() -> None:
    assert len(SHIMANE) == 23
    # 2026-12-14・15 の返事で ok にした行（test_registry_w006_replies_1215.py）を除けば、12/10 の後のまま
    later = {f"pref_shimane-{n}" for n in (3, 8, 9, 10, 11, 12, 16, 19)}
    assert {s: SOURCES[s].photo for s in SHIMANE if s not in later} == {s: p for s, p in PHOTO_AFTER.items() if s not in later}


def test_link_labels_stay_the_prefecture_label() -> None:
    assert {s: SOURCES[s].link_label for s in CHANGED} == dict.fromkeys(CHANGED, LABEL)


@pytest.mark.parametrize("slug", CHANGED)
def test_fixture_photo_survives_the_site_build(slug: str, tmp_path: Path) -> None:
    fixture, folder = FIXTURE_WITH_ANIMAL[slug]
    s = SOURCES[slug]
    c = collect_one(s, FakeFetcher({s.url: _fx(fixture)}))
    assert c.status == "ok", c.error
    assert c.result is not None and len(c.result.animals) >= 1
    animal = {**c.result.animals[0], "id": "shimane1210", "source": slug}
    image = str(animal["image_url"])
    assert image.startswith("https://www.pref.shimane.lg.jp/infra/nature/animal" + folder)
    row = {"slug": s.slug, "name": s.name, "municipality": s.municipality, "prefecture": s.prefecture, "url": s.url,
           "kind": s.kind, "species": s.species, "status": "ok", "count": 1}
    data = {"date": "2026-12-11", "animals": [animal], "sources": [row]}
    build = _load_build()
    merged = build.merge_registry_photo(data, REGISTRY)
    # 台帳の photo: ok が収集データに入り、子の写真（image_url）が落とされない
    assert merged["sources"][0]["photo"] == "ok"
    assert build.strip_photos(merged)["animals"][0]["image_url"] == image
    # 情報源の一覧の行: 「写真は自治体の確認が取れるまで出していません」が付かない
    cfg = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
    build.build_site(merged, cfg, tmp_path)
    html = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert "写真は自治体の確認が取れるまで出していません" not in html
    assert re.findall(r'<span class="src-link"><a [^>]*>([^<]*)</a></span>', html) == [LABEL]

# 12/10 の返事の外にあった -3・-8・-16・-19 の「写真は出さないまま」の試験は、2026-12-14・15 の返事で ok になったので外した
# （松江の譲渡は 12/15 の松江保健所の返事、迷子・収容は 12/14 の島根県の返事。test_registry_w006_replies_1215.py）
