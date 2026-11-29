"""T660: 台帳に掲載元ごとの写真のライセンス（license・attribution）を持たせ、子のページと情報源の一覧に出典と CC BY 4.0 の表示を出す。

仙台市動物管理センターが 11/25 に「写真は CC BY に基づいて掲載を」という条件つきで可と返事した。
CC BY 4.0 の表示 = 出典の名前と元ページへのリンク・ライセンスの名称と URI のリンク・手を加えたかどうか。
license の無い掲載元の表示は変えない。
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

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
BUILD_PY = ROOT / "site" / "build.py"
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
DEED = "https://creativecommons.org/licenses/by/4.0/deed.ja"
SENDAI = ["city_sendai-1", "city_sendai-2", "city_sendai-3"]


def _load_build():
    spec = importlib.util.spec_from_file_location("oneco_site_build_t660", BUILD_PY)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _data(*, license_slug: str | None) -> dict[str, Any]:
    """徳島の fixture。license_slug の掲載元だけ photo ok・CC BY 4.0・出典名つきにする（ほかは photo ok のみ）。"""
    raw = json.loads((FIX / "animals_tokushima.json").read_text(encoding="utf-8"))
    sources = []
    for row in raw["sources"]:
        extra = {"license": "cc-by-4.0", "attribution": "仙台市"} if row["slug"] == license_slug else {}
        sources.append({**row, "photo": "ok", **extra})
    return {"date": "2026-11-30", "animals": raw["animals"], "sources": sources}


def _build(out: Path, data: dict[str, Any]) -> Path:
    _load_build().build_site(data, CONFIG, out)
    return out


def _page(out: Path, aid: str) -> str:
    return (out / "animals" / aid / "index.html").read_text(encoding="utf-8")


def _credit(html: str) -> str:
    m = re.search(r'<p class="photo-credit">.*?</p>', html, re.S)
    assert m, "写真の出典の表示が無い"
    return m.group(0)


def _with_photo(data: dict[str, Any], slug: str) -> dict[str, Any]:
    return next(a for a in data["animals"] if a["source"] == slug and a.get("image_url"))


def _first_slug_with_photo() -> str:
    return next(a["source"] for a in _data(license_slug=None)["animals"] if a.get("image_url"))


def test_source_has_license_and_attribution_fields(tmp_path: Path):
    assert Source.__dataclass_fields__["license"].default is None
    assert Source.__dataclass_fields__["attribution"].default is None
    y = tmp_path / "sources.yaml"
    y.write_text(
        "sources:\n- slug: a\n  name: A\n  municipality: A市\n  prefecture: X県\n  url: https://a.example/\n  kind: sheltered\n"
        "  photo: ok\n  license: cc-by-4.0\n  attribution: A市\n", encoding="utf-8")
    s = load_sources(y)[0]
    assert (s.license, s.attribution) == ("cc-by-4.0", "A市")


def test_detail_page_shows_attribution_license_and_modification_note(tmp_path: Path):
    slug = _first_slug_with_photo()
    data = _data(license_slug=slug)
    a = _with_photo(data, slug)
    html = _page(_build(tmp_path / "d", data), a["id"])
    credit = _credit(html)
    # 出典の名前と元ページのリンク（「自治体の公式ページを見る」と同じ source_url）
    assert f'<a href="{a["source_url"]}" rel="noopener" target="_blank">仙台市</a>' in credit
    assert "写真の出典" in credit
    # ライセンスの名称と URI のリンク
    assert f'<a href="{DEED}"' in credit and ">CC BY 4.0</a>" in credit
    # 写真は切り抜かず全体を出す（object-fit: contain）ので、大きさを変えただけと書く。切り抜きとは書かない
    assert "加工" in credit and "切り抜" not in credit
    # 写真の直後（本文より前）にある
    assert html.index("<img") < html.index('class="photo-credit"') < html.index('class="detail-body"')


def test_modification_note_matches_the_css():
    """表示の文は CSS の事実に合わせる: 写真は contain（全体を出す）で、cover（切り抜き）にしていない。"""
    css = BUILD_PY.read_text(encoding="utf-8")
    assert ".detail-media img{width:100%;height:100%;object-fit:contain}" in css
    assert "object-fit:cover" not in css


def test_no_credit_when_the_animal_has_no_photo(tmp_path: Path):
    slug = _first_slug_with_photo()
    data = _data(license_slug=slug)
    a = _with_photo(data, slug)
    a["image_url"] = None
    assert 'class="photo-credit"' not in _page(_build(tmp_path / "d", data), a["id"])


def test_no_credit_when_photo_is_withheld_even_with_license(tmp_path: Path):
    slug = _first_slug_with_photo()
    data = _data(license_slug=slug)
    a = _with_photo(data, slug)
    for s in data["sources"]:
        if s["slug"] == slug:
            s["photo"] = "pending"
    html = _page(_build(tmp_path / "d", data), a["id"])
    assert "<img" not in html.split("<main")[1].split("</main>")[0]
    assert 'class="photo-credit"' not in html


def test_list_cards_have_no_long_credit(tmp_path: Path):
    out = _build(tmp_path / "d", _data(license_slug=_first_slug_with_photo()))
    pages = list((out / "pref").glob("*/index.html"))
    assert pages
    for p in pages:
        h = p.read_text(encoding="utf-8")
        assert 'class="photo-credit"' not in h and "CC BY" not in h


def test_sources_list_row_shows_cc_by_link(tmp_path: Path):
    out = _build(tmp_path / "d", _data(license_slug=_first_slug_with_photo()))
    srcs = (out / "sources" / "index.html").read_text(encoding="utf-8")
    row = next(r for r in srcs.split("<li ") if 'class="src st-ok"' in r and "CC BY 4.0" in r)
    assert f'写真は <a href="{DEED}" rel="license noopener" target="_blank">CC BY 4.0</a>' in row
    assert "出典: 仙台市" in row
    assert srcs.count("CC BY 4.0") == 1   # license を持つ掲載元の行だけ


def test_sources_without_license_render_exactly_as_before(tmp_path: Path):
    """license の無い掲載元（license: null を持つ収集データも含む）は、表示も HTML も変えない。"""
    plain = _data(license_slug=None)
    nulls = _data(license_slug=None)
    for s in nulls["sources"]:
        s["license"] = None
        s["attribution"] = None
    out_a = _build(tmp_path / "a", plain)
    out_b = _build(tmp_path / "b", nulls)
    files = sorted(p.relative_to(out_a) for p in out_a.rglob("*.html"))
    assert files
    for f in files:
        ha = (out_a / f).read_text(encoding="utf-8")
        assert ha == (out_b / f).read_text(encoding="utf-8"), f
        assert 'class="photo-credit"' not in ha and "CC BY" not in ha


def test_unknown_license_value_shows_nothing(tmp_path: Path):
    slug = _first_slug_with_photo()
    data = _data(license_slug=slug)
    for s in data["sources"]:
        if s["slug"] == slug:
            s["license"] = "unknown-9.9"
    a = _with_photo(data, slug)
    out = _build(tmp_path / "d", data)
    assert 'class="photo-credit"' not in _page(out, a["id"])
    assert "CC BY" not in (out / "sources" / "index.html").read_text(encoding="utf-8")


def test_build_merges_license_from_registry(tmp_path: Path):
    """収集済みの data に license が無くても、台帳から license・attribution を slug ごとに合流させる。"""
    build = _load_build()
    slug = _first_slug_with_photo()
    data = _data(license_slug=None)
    data["sources"].append({"slug": "zzz_other", "name": "他", "photo": "ok"})   # fixture は掲載元が 1 つだけなので、license の無い掲載元を足す
    reg = tmp_path / "sources.yaml"
    reg.write_text(yaml.safe_dump({"sources": [
        {"slug": slug, "photo": "ok", "license": "cc-by-4.0", "attribution": "仙台市"},
        {"slug": "zzz_other", "photo": "ok"}]}), encoding="utf-8")
    merged = build.merge_registry_photo(data, reg)
    s = next(x for x in merged["sources"] if x["slug"] == slug)
    assert (s["license"], s["attribution"]) == ("cc-by-4.0", "仙台市")
    other = next(x for x in merged["sources"] if x["slug"] != slug)
    assert not other.get("license")


def test_build_with_registry_shows_license_even_when_nothing_is_pending(tmp_path: Path):
    """止める掲載元が 1 つも無くても、台帳の license を合流させて表示する（data をそのまま使わない）。"""
    build = _load_build()
    slug = _first_slug_with_photo()
    data = _data(license_slug=None)
    (tmp_path / "latest.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    reg = tmp_path / "sources.yaml"
    reg.write_text(yaml.safe_dump({"sources": [
        {"slug": slug, "photo": "ok", "license": "cc-by-4.0", "attribution": "仙台市"}]}), encoding="utf-8")
    out = tmp_path / "dist"
    build.build(tmp_path / "latest.json", out, CONFIG, registry=reg)
    a = _with_photo(data, slug)
    assert 'class="photo-credit"' in _page(out, a["id"])


def test_real_registry_license_values_are_known():
    raw = yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    known = set(_load_build().LICENSES)
    for s in raw:
        if "license" in s:
            assert s["license"] in known, s["slug"]
            assert str(s.get("attribution") or "").strip(), f'{s["slug"]}: license には出典の名前 attribution が要る'
            assert s.get("photo") == "ok", f'{s["slug"]}: license は写真を出す掲載元だけに書く'
        else:
            assert "attribution" not in s, s["slug"]


@pytest.mark.parametrize("slug", SENDAI)
def test_real_registry_sendai_photo_ok_with_cc_by(slug: str):
    s = {x.slug: x for x in load_sources()}[slug]
    assert (s.photo, s.license, s.attribution, s.enabled) == ("ok", "cc-by-4.0", "仙台市", True)
    raw = {d["slug"]: d for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
    note = raw[slug]["note"]
    assert "2026-11-25" in note and "CC BY" in note and "返事" in note and "2026-11-30" in note
    assert "pending" not in note
