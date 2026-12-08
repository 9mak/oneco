"""全部の掲載元で、リンクの文にリンク先のサイトの持ち主の名前を入れる（2026-12-08 の決定）。

45 の自治体が規約でリンクの明記を求めているので、求めの有無にかかわらず台帳の enabled の行は全部 link_site を持つ。
名前はコードに書かず、台帳の link_site だけで決める。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
CFG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
SOURCES = load_sources(REGISTRY)


def _build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_link_site_all", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_enabled_row_has_link_site() -> None:
    assert [s.slug for s in SOURCES if s.enabled and not s.link_site] == []


def test_every_row_with_a_url_has_link_site() -> None:
    assert [s.slug for s in SOURCES if s.url and not s.link_site] == []


def test_rows_on_the_same_host_have_the_same_link_site() -> None:
    names: dict[str, set[str]] = {}
    for s in SOURCES:
        if s.url and s.link_site:
            names.setdefault(str(urlparse(s.url).hostname), set()).add(s.link_site)
    assert {h: n for h, n in names.items() if len(n) > 1} == {}


def _data(slugs: dict[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
    """slug → 動物の kind。収集データには link_site を持たせない（台帳から合流する）。"""
    bys = {s.slug: s for s in SOURCES}
    sources, animals, ids = [], [], {}
    for i, (slug, kind) in enumerate(slugs.items()):
        s = bys[slug]
        sources.append({"slug": slug, "name": s.name, "municipality": s.municipality, "prefecture": s.prefecture, "url": s.url,
                        "kind": s.kind, "species": "mixed", "mode": s.mode, "status": "ok", "count": 1})
        aid = f"cccc0000{i:04d}"
        ids[slug] = aid
        animals.append({"id": aid, "source": slug, "municipality": s.municipality, "prefecture": s.prefecture, "kind": kind,
                        "species": "dog", "image_url": "https://img.example/x.jpg", "source_url": f"{s.url}#{aid}", "phone": "000-000-0000"})
    return {"date": "2026-12-08", "animals": animals, "sources": sources}, ids


def _texts(html: str) -> list[str]:
    links = re.findall(r"<a [^>]*>([^<]*)</a>", html)
    note = re.findall(r'<p class="action-note">(.*?)</p>', html, re.S)
    return links + [re.sub(r"<[^>]+>", "", n) for n in note]


# 千葉県・千葉市・高知の単独サイト・島根県。台帳を渡した build で、台帳の link_site が動物のページと情報源の一覧に出る
CASES = {"pref_chiba-7": ("adoption", "pref"), "city_chiba-8": ("adoption", "city"), "kochi_apc-3": ("lost", "kochi"),
         "kochi_apc-7": ("adoption", "kochi"), "city_chiba-1": ("stray", "city"), "pref_shimane-3": ("adoption", "shimane")}


def test_registry_build_puts_the_site_name_into_all_sentences_for_any_prefecture(tmp_path: Path) -> None:
    data, ids = _data({slug: kind for slug, (kind, _) in CASES.items()})
    p = tmp_path / "data.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "site"
    _build().build(p, out, CFG, registry=REGISTRY)
    by = {s.slug: s for s in SOURCES}
    for slug, (kind, _) in CASES.items():
        name = by[slug].link_site
        assert name
        t = _texts((out / "animals" / ids[slug] / "index.html").read_text(encoding="utf-8"))
        assert not [x for x in t if "自治体のページ" in x or "自治体の公式ページ" in x], (slug, t)
        if kind == "adoption":
            assert f"譲渡の条件や注意事項は、{name} ↗もご確認ください。" in t, (slug, t)
        else:
            assert f"{name}を見る ↗" in t, (slug, t)
        if (by[slug].photo or "pending") != "ok":   # 写真を止めている子の枠のボタン
            assert f"{name}で写真を見る ↗" in t, (slug, t)


def test_registry_build_sources_page_uses_link_label_or_the_name_with_he(tmp_path: Path) -> None:
    slugs = {"pref_chiba-7": "adoption", "city_chiba-8": "adoption", "kochi_apc-3": "lost", "pref_shimane-3": "adoption",
             "pref_miyagi": "stray"}
    by = {s.slug: s for s in SOURCES}
    data, _ = _data({k: v for k, v in slugs.items() if k in by})
    p = tmp_path / "data.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "site"
    _build().build(p, out, CFG, registry=REGISTRY)
    html = (out / "sources" / "index.html").read_text(encoding="utf-8")
    for slug in data["sources"]:
        s = by[slug["slug"]]
        want = s.link_label or f"{s.link_site}へ"
        assert f'target="_blank">{want}</a>' in html, (s.slug, want)
    assert "自治体のページ</a>" not in html


def test_every_source_row_in_the_sources_page_says_label_or_name_he(tmp_path: Path) -> None:
    # 台帳の全部の行を情報源の一覧に出し、link_label か「（名前）へ」以外の語が無いこと
    sources = [{"slug": s.slug, "name": s.name, "municipality": s.municipality, "prefecture": s.prefecture, "url": s.url,
                "kind": s.kind, "species": "mixed", "mode": s.mode, "status": "ok", "count": 0} for s in SOURCES if s.enabled and s.url]
    p = tmp_path / "data.json"
    p.write_text(json.dumps({"date": "2026-12-08", "animals": [], "sources": sources}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "site"
    _build().build(p, out, CFG, registry=REGISTRY)
    html = (out / "sources" / "index.html").read_text(encoding="utf-8")
    words = re.findall(r'<a href="[^"]*" rel="noopener" target="_blank">([^<]*)</a>', html)
    allowed = {s.link_label or f"{s.link_site}へ" for s in SOURCES}
    assert words and not [w for w in words if w not in allowed]
    assert "自治体のページ" not in words


def test_build_with_a_registry_always_uses_the_merged_data(tmp_path: Path) -> None:
    # 写真を止めている掲載元も license のある掲載元も無い台帳でも、link_site と link_label が入る
    reg = tmp_path / "sources.yaml"
    reg.write_text(
        "sources:\n- slug: x_ok\n  name: X\n  municipality: X市\n  prefecture: 千葉県\n  url: https://x.example/\n"
        "  kind: adoption\n  photo: ok\n  link_site: X市公式ホームページ\n  link_label: X市公式ホームページへ\n", encoding="utf-8")
    data = {"date": "2026-12-08", "animals": [{"id": "dddd00000001", "source": "x_ok", "municipality": "X市", "prefecture": "千葉県",
            "kind": "adoption", "species": "dog", "image_url": "https://img.example/1.jpg", "source_url": "https://x.example/1", "phone": "000-000-0000"}],
            "sources": [{"slug": "x_ok", "name": "X", "municipality": "X市", "prefecture": "千葉県", "url": "https://x.example/",
                         "kind": "adoption", "species": "mixed", "mode": "recipe", "status": "ok", "count": 1}]}
    p = tmp_path / "data.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "site"
    _build().build(p, out, CFG, registry=reg)
    page = (out / "animals" / "dddd00000001" / "index.html").read_text(encoding="utf-8")
    assert "譲渡の条件や注意事項は、" in page and "X市公式ホームページ ↗" in page
    assert "X市公式ホームページへ</a>" in (out / "sources" / "index.html").read_text(encoding="utf-8")
    # 収集データのファイルは書き換えない
    assert json.loads(p.read_text(encoding="utf-8")) == data
