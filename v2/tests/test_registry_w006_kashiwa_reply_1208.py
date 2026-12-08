"""柏市の写真の表示のお伺いへの返事（2026-12-08。W006 T630・T655）を台帳に入れる。

柏市 保健所動物愛護ふれあいセンターの返事（市のホームページの管理部局と協議した結果。今の oneco の表記・リンクの貼り方・
リンク先・活動内容に大きな変更が無いことが前提）:
- 市の収容動物の写真を oneco に直接埋め込んで表示することは妨げない
- 市のページへリンクし、民間事業者の広告がある場合は、今のように商品を直接表示しない（今は事業者名の表記だけ）。
  広告や商品は、動物の飼育や愛護に関係するものであること
- 動物愛護ふれあいセンターの所在地と電話番号を載せることは妨げない
→ city_kashiwa-1（保護動物）・city_kashiwa-2（譲渡対象動物）を photo: ok にする（POLICY.md 方針 1）。広告の条件は、今の広告
  （文字のリンクで、商品の画像は出していない。ドッグフードとペット用品）で満たしている。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import build as extract_build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
KASHIWA = ["city_kashiwa-1", "city_kashiwa-2"]
DATE = "2026-12-08"
IMAGE_BASE = "https://www.city.kashiwa.lg.jp/images/3349/"


def _note(slug: str) -> str:
    return str(RAW[slug].get("note") or "")


def _added(slug: str) -> str:
    """note のうち、今回の返事の日付から後ろ（今回足した文）。"""
    n = _note(slug)
    return n[n.index(DATE) :]


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_kashiwa_1208", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("slug", KASHIWA)
def test_kashiwa_photos_are_ok_and_the_rest_is_unchanged(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.license) == ("recipe", True, "ok", None)
    assert (s.municipality, s.prefecture, s.phone) == ("柏市", "千葉県", "04-7190-2828")
    assert s.link_site == "柏市公式ホームページ"


@pytest.mark.parametrize("slug", KASHIWA)
def test_the_answer_is_written_once(slug: str) -> None:
    assert _note(slug).count(DATE) == 1


@pytest.mark.parametrize("slug", KASHIWA)
def test_note_records_the_answer_and_its_conditions(slug: str) -> None:
    added = _added(slug)
    # 誰の返事か・どのタスクか
    assert "柏市" in added and "T655" in added
    # 写真は直接埋め込んでよい → photo: ok（方針 1）
    assert "写真" in added and "埋め込" in added and "photo: ok" in added and "方針 1" in added
    # 広告の条件（商品を直接表示しない・動物の飼育や愛護に関係するもの）と、今の広告で満たしていること
    assert "広告" in added and "商品" in added and "動物の飼育や愛護" in added and "満たして" in added
    # 所在地・電話の記載も可。前提（今の表記・リンク・活動内容に大きな変更が無いこと）
    assert "所在地" in added and "電話" in added and "前提" in added


@pytest.mark.parametrize("slug", KASHIWA)
def test_added_note_has_no_personal_names_or_mail_text(slug: str) -> None:
    added = _added(slug)
    assert "@" not in added and "様" not in added and "さん" not in added


def test_no_other_source_records_this_answer() -> None:
    for slug in RAW:
        if slug in KASHIWA:
            continue
        assert "柏市" not in _note(slug) or DATE not in _note(slug), slug


def test_kashiwa_adoption_photos_survive_the_site_build(tmp_path: Path) -> None:
    """収集の結果の写真（市のサーバー上の画像）が、台帳の photo: ok で落とされず、動物のページに出る。"""
    src = SOURCES["city_kashiwa-2"]
    html = (FIX / "t517_kashiwa-2.html").read_text(encoding="utf-8")
    res = extract_build(src, Recipe.load(ROOT / "recipes" / "city_kashiwa-2.yaml"),
                        [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])
    assert [a["name"] for a in res.animals] == ["ぽぽ", "マヨ", "トロワ"]
    animals = [{**a, "id": f"kashiwa{i}", "source": src.slug, "prefecture": src.prefecture,
                "municipality": src.municipality, "kind": src.kind, "source_url": src.url}
               for i, a in enumerate(res.animals)]
    assert all(str(a["image_url"]).startswith(IMAGE_BASE) for a in animals)
    row = {"slug": src.slug, "name": src.name, "municipality": src.municipality, "prefecture": src.prefecture,
           "url": src.url, "kind": src.kind, "species": src.species, "status": "ok", "count": len(animals)}
    data = {"date": DATE, "animals": animals, "sources": [row]}
    build = _load_build()
    merged = build.merge_registry_photo(data, REGISTRY)
    # 台帳の photo: ok が収集データに入り、写真（image_url）が落とされない
    assert merged["sources"][0]["photo"] == "ok"
    assert [a["image_url"] for a in build.strip_photos(merged)["animals"]] == [a["image_url"] for a in animals]
    cfg = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
    build.build_site(merged, cfg, tmp_path)
    # 情報源の一覧: 「写真は自治体の確認が取れるまで出していません」が付かず、リンクの語は「柏市公式ホームページへ」
    sources_html = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert "写真は自治体の確認が取れるまで出していません" not in sources_html
    assert re.findall(r'<span class="src-link"><a [^>]*>([^<]*)</a></span>', sources_html) == ["柏市公式ホームページへ"]
    # 動物のページ: 市のサーバー上の画像をそのまま表示し、「写真は自治体のページでご確認ください」の枠にしない
    page = (tmp_path / "animals" / "kashiwa0" / "index.html").read_text(encoding="utf-8")
    assert f'<img src="{IMAGE_BASE}s-popo.jpg"' in page
    assert "で写真を見る ↗" not in page
