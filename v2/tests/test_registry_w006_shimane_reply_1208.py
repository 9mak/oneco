"""島根県 出雲保健所の譲渡動物情報の写真と、島根県のページへのリンクの語（2026-12-08 の返事と運営者の決定。W006 T630・T655）。

決定 1: 出雲保健所の返事（譲渡動物情報のページの転記は問題ない。県の「著作権・リンク等について」に留意）を、写真も含めて可と読み、
pref_shimane-5 だけ photo: ok にする。ほかの出雲の行（-9〜-13）はお伺いの対象外、雲南・浜田・益田・松江の譲渡のページは返事待ちなので変えない。
決定 2: 県の「著作権・リンク等について」の「リンクを設定する個所には、島根県のホームページへのリンクである旨を明記」に合わせ、
台帳の pref_shimane で始まる全行の link_label を「島根県公式ホームページへ」にする（宮城県の前例）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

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
LIST_URL = "https://www.pref.shimane.lg.jp/infra/nature/animal/izumo_hoken/zyoutodoubutuzyouhouitirann.html"
DETAIL_URL = "https://www.pref.shimane.lg.jp/infra/nature/animal/izumo_hoken/zyoutodobutu80.html"

# 12/8 に変えるのは pref_shimane-5 だけ。ほかの photo は 12/8 より前のまま
PHOTO_BEFORE = {
    "pref_shimane": "ok",
    "pref_shimane-2": "ok",
    **{f"pref_shimane-{n}": "pending" for n in (3, 4, 6, 7, 8, 9, 10, 11, 12, 16, 19)},
    **{f"pref_shimane-{n}": "no" for n in (13, 17, 18, 20, 21, 22, 23, 24, 25)},
}


def _fx(name: str) -> str:
    return (FIX / f"w006_{name}.html").read_text(encoding="utf-8")


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_shimane_1208", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_izumo_adoption_photo_is_ok_and_note_records_the_reply() -> None:
    s = SOURCES["pref_shimane-5"]
    assert (s.mode, s.enabled, s.photo, s.license) == ("recipe", True, "ok", None)
    note = str(RAW["pref_shimane-5"]["note"])
    for word in ("2026-12-08", "写真", "著作権・リンク等について", "方針 1"):
        assert word in note
    assert "photo: ok" in note.split("2026-12-08", 1)[1]
    added = note[note.index("2026-12-08"):]
    assert "@" not in added and "様" not in added and "さん" not in added


def test_the_other_shimane_photos_are_unchanged() -> None:
    # 雲南（-4）・浜田（-6）・益田（-7）は 2026-12-10 の返事で ok にした（test_registry_w006_shimane_reply_1210.py）。
    # 松江の譲渡（-3）と各保健所の迷子・収容（-8〜-12・-16・-19）は 2026-12-14・15 の返事で ok（test_registry_w006_replies_1215.py）
    later = {"pref_shimane-4", "pref_shimane-6", "pref_shimane-7", *{f"pref_shimane-{n}" for n in (3, 8, 9, 10, 11, 12, 16, 19)}}
    want = {s: p for s, p in PHOTO_BEFORE.items() if s not in later}
    assert {s: SOURCES[s].photo for s in SHIMANE if s != "pref_shimane-5" and s not in later} == want


def test_all_shimane_rows_use_the_prefecture_link_label() -> None:
    assert len(SHIMANE) == 23
    assert {s: SOURCES[s].link_label for s in SHIMANE} == dict.fromkeys(SHIMANE, LABEL)


def test_izumo_fixture_gives_a_photo_and_it_survives_the_site_build(tmp_path: Path) -> None:
    c = collect_one(
        SOURCES["pref_shimane-5"],
        FakeFetcher({LIST_URL: _fx("pref_shimane-5_list_20261129"), DETAIL_URL: _fx("pref_shimane-5_zyoutodobutu80_20261129")}),
    )
    assert c.status == "ok", c.error
    assert c.result is not None and len(c.result.animals) == 1
    animal = {**c.result.animals[0], "id": "izumo1", "source": "pref_shimane-5"}
    image = str(animal["image_url"])
    assert image.startswith("https://www.pref.shimane.lg.jp/") and ".data/" in image
    s = SOURCES["pref_shimane-5"]
    row = {"slug": s.slug, "name": s.name, "municipality": s.municipality, "prefecture": s.prefecture, "url": s.url,
           "kind": s.kind, "species": s.species, "status": "ok", "count": 1}
    data = {"date": "2026-12-08", "animals": [animal], "sources": [row]}
    build = _load_build()
    merged = build.merge_registry_photo(data, REGISTRY)
    # 台帳の photo: ok が収集データに入り、子の写真（image_url）が落とされない
    assert merged["sources"][0]["photo"] == "ok"
    assert build.strip_photos(merged)["animals"][0]["image_url"] == image
    # 情報源の一覧の行: 「写真は確認が取れるまで出していません」が付かず、リンクの語は島根県公式ホームページへ
    cfg = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
    build.build_site(merged, cfg, tmp_path)
    html = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert "写真は自治体の確認が取れるまで出していません" not in html
    assert re.findall(r'<span class="src-link"><a [^>]*>([^<]*)</a></span>', html) == [LABEL]

# 12/8 の返事の外にあった -3・-9 の「写真は出さないまま」の試験は、2026-12-14・15 の返事で両方 ok になったので外した
# （島根県の全部の行の photo は test_registry_w006_replies_1215.py が確かめる）
