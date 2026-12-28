"""W006 T655: 2026-12-28 の午後に届いた奈良県といわき市の返事を、台帳とサイトに入れる。

返事の要旨:
- 奈良県（中和保健所動物愛護センター）: 「譲渡候補犬」「譲渡候補猫」は、写真も広告も出さないでほしい。譲渡された子の情報は
  すぐに消してほしい。「収容犬情報」は掲載なし（載せないでほしいという意味に取った）。
  → POLICY.md 方針 10（言われた範囲だけ外す）で、-2・-3 は photo no と no_ads（文字とリンクは残す）、-1 はリンクのみ。
    譲渡が決まった子は、決まった子の段を読まない今のレシピで、次の夜の収集で消える。
- いわき市: 3 ページとも写真は載せず、文字の情報とリンクだけ。今の載せ方のままでよい。
  → photo no。広告が出ることは伝えたうえでの返事なので、広告は今のまま。

サイトの側（site/build.py）:
- no_ads の掲載元の子のページには、広告の枠も「PR」の一文も計測用の画像も出さない。
- 台帳でリンクのみにした掲載元の子は、前の日のデータ（held の日・rollback）から組んでも出さない。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。動物は作り物。ネットワークなし。
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
CONFIG = ROOT / "site" / "config.json"   # 本番の広告の設定
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
DATE = "2026-12-28"

NARA_LINK, NARA_DOG, NARA_CAT = "pref_nara-1", "pref_nara-2", "pref_nara-3"
IWAKI = {"city_iwaki-1": ("stray", "mixed"), "city_iwaki-2": ("adoption", "dog"), "city_iwaki-3": ("adoption", "cat")}
AD_MARKS = ("迎える準備", "pr-note", "a8.net")


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("リンクのみのページを取得しようとした")


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("site_build_nara_iwaki_1228", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --- 台帳 ---------------------------------------------------------------------------------------------------------------


def test_nara_shelter_dogs_page_is_link_only() -> None:
    s = SOURCES[NARA_LINK]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert s.url == "https://www.pref.nara.lg.jp/n070/8439.html"
    assert s.recipe_path.exists()   # 載せてよいと言われたときのために残す
    assert collect_one(s, _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", [NARA_DOG, NARA_CAT])
def test_nara_adoption_pages_keep_the_text_without_photos_and_ads(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.kind, s.photo, s.no_ads) == ("recipe", True, "adoption", "no", True)
    assert s.phone == "0745-83-2631" and s.link_site == "奈良県公式ホームページ"


@pytest.mark.parametrize("slug", IWAKI)
def test_iwaki_keeps_the_text_and_ads_without_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.no_ads) == ("recipe", True, "no", False)
    assert (s.kind, s.species) == IWAKI[slug]


@pytest.mark.parametrize(("slug", "words"), [
    (NARA_LINK, ("奈良県", "載せないでほしい", "リンクのみ", "方針 10")),
    (NARA_DOG, ("奈良県", "写真", "広告", "photo no", "no_ads", "方針 10")),
    (NARA_CAT, ("奈良県", "写真", "広告", "photo no", "no_ads", "方針 10")),
    *((slug, ("いわき市", "写真", "photo no", "方針 10")) for slug in IWAKI),
])
def test_notes_have_the_reply_and_the_reason(slug: str, words: tuple[str, ...]) -> None:
    note = str(RAW[slug]["note"])
    assert note.count(DATE) == 1
    added = note[note.index(DATE):]
    for word in words:
        assert word in added, word
    assert "@" not in added and "様" not in added and "さん" not in added


def test_no_ads_is_written_as_a_yaml_boolean() -> None:
    """引用符つきの "false" は真として読まれ、広告が黙って消える。真偽値だけにする。"""
    assert {slug: d["no_ads"] for slug, d in RAW.items() if "no_ads" in d} == {NARA_DOG: True, NARA_CAT: True}


# --- サイト -------------------------------------------------------------------------------------------------------------

ANIMALS = {   # 作り物。id: (掲載元, 区分, 種別)
    "naradog0001": (NARA_DOG, "adoption", "dog"),
    "naracat0001": (NARA_CAT, "adoption", "cat"),
    "iwakidog001": ("city_iwaki-2", "adoption", "dog"),
    "iwakicat001": ("city_iwaki-3", "adoption", "cat"),
}
STALE_ID, STALE_ARTICLE = "narastray01", "https://www.pref.nara.lg.jp/n070/99999.html"   # 架空の、返事の前の日の収容犬


def _row(slug: str, **over: Any) -> dict[str, Any]:
    """返事の前の日の latest.json にある行の形（no_ads の鍵は無い。奈良県 -1 は読み取っていた）。"""
    row = {k: v for k, v in dataclasses.asdict(SOURCES[slug]).items() if k not in ("legacy", "no_ads")}
    return row | {"mode": "recipe", "photo": "pending", "status": "ok", "count": 1} | over


def _animal(aid: str, slug: str, kind: str, species: str, **over: Any) -> dict[str, Any]:
    s = SOURCES[slug]
    return {"id": aid, "source": slug, "municipality": s.municipality, "prefecture": s.prefecture, "kind": kind, "species": species,
            "image_url": f"https://example.jp/{aid}.jpg", "source_url": s.url, "phone": s.phone, "note": "作り物の子"} | over


def _data(**row_over: Any) -> dict[str, Any]:
    slugs = [NARA_LINK, *dict.fromkeys(slug for slug, _, _ in ANIMALS.values())]
    animals = [_animal(aid, *v) for aid, v in ANIMALS.items()]
    animals.append(_animal(STALE_ID, NARA_LINK, "stray", "dog", source_url=STALE_ARTICLE))
    return {"date": "2026-12-27", "generated_at": "2026-12-27T00:20:00+09:00", "count": len(animals), "animals": animals,
            "sources": [_row(slug, **row_over) for slug in slugs]}


def _build(tmp_path: Path, data: dict[str, Any], registry: Path | None) -> Path:
    src, out = tmp_path / "latest.json", tmp_path / "dist"
    src.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _load_build().build(src, out, CONFIG, registry=registry)
    return out


def _page(out: Path, aid: str) -> str:
    return (out / "animals" / aid / "index.html").read_text(encoding="utf-8")


def test_nara_pages_have_no_ads_and_iwaki_pages_still_do(tmp_path: Path) -> None:
    out = _build(tmp_path, _data(), REGISTRY)
    for aid in ("naradog0001", "naracat0001"):
        page = _page(out, aid)
        assert [m for m in AD_MARKS if m in page] == [], aid
        assert "作り物の子" in page   # 文字の情報は残る
    for aid in ("iwakidog001", "iwakicat001"):
        assert [m for m in AD_MARKS if m not in _page(out, aid)] == [], aid
    for aid in ANIMALS:   # 写真はどちらも出さない
        assert f"example.jp/{aid}.jpg" not in _page(out, aid)


def test_no_ads_works_from_the_collected_rows_without_the_registry(tmp_path: Path) -> None:
    data = _data()
    for row in data["sources"]:
        row["no_ads"] = row["slug"] in (NARA_DOG, NARA_CAT)
    out = _build(tmp_path, data, None)
    assert [m for m in AD_MARKS if m in _page(out, "naradog0001")] == []
    assert [m for m in AD_MARKS if m not in _page(out, "iwakidog001")] == []


def test_ads_come_back_when_no_ads_is_removed_from_the_registry(tmp_path: Path) -> None:
    """収集したデータに残った no_ads は、台帳の今の値に直す（photo・link_site と同じ）。"""
    reg = tmp_path / "sources.yaml"
    rows = [{k: v for k, v in RAW[slug].items() if k != "no_ads"} for slug in (NARA_LINK, NARA_DOG, NARA_CAT, "city_iwaki-2", "city_iwaki-3")]
    reg.write_text(yaml.safe_dump({"sources": rows}, allow_unicode=True), encoding="utf-8")
    out = _build(tmp_path, _data(no_ads=True), reg)
    assert [m for m in AD_MARKS if m not in _page(out, "naradog0001")] == []


def test_a_dog_left_in_old_data_is_not_shown_once_the_page_is_link_only(tmp_path: Path) -> None:
    out = _build(tmp_path, _data(), REGISTRY)
    assert not (out / "animals" / STALE_ID).exists()
    leaked = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.suffix in (".html", ".json", ".xml", ".txt")
              and any(x in p.read_text(encoding="utf-8") for x in (STALE_ID, STALE_ARTICLE))]
    assert leaked == []
    row = next(s for s in _load_build().registered_only(_data(), REGISTRY)["sources"] if s["slug"] == NARA_LINK)   # ページを組む前のデータ
    assert (row["mode"], row["status"], row["count"]) == ("link_only", "link_only", 0)
    # 情報源の一覧には、ページへのリンクだけが残る
    sources = (out / "sources" / "index.html").read_text(encoding="utf-8")
    item = next(li for li in sources.split("<li") if SOURCES[NARA_LINK].name in li)
    assert "リンクだけ載せています" in item and SOURCES[NARA_LINK].url in item
    assert str(SOURCES[NARA_LINK].phone) not in item and str(SOURCES[NARA_LINK].address) not in item
