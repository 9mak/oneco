"""動物のページのリンクの文は、台帳の link_site（リンク先のサイトの名前）があれば、その名前にする（県のリンクの規約・2026-12-08 の決定）。

島根県の「著作権・リンク等について」: リンクを設定する個所には、島根県のホームページへのリンクである旨を明記する。
県の名前はコードに書かず、台帳の link_site だけで決める。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

from collector.registry import Source, load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SITE = "島根県公式ホームページ"
CFG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}


def _build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_link_site", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _source(slug: str, pref: str, photo: str, link_site: str | None) -> dict[str, Any]:
    row: dict[str, Any] = {"slug": slug, "name": slug, "municipality": pref, "prefecture": pref, "url": f"https://{slug}.example/",
                           "kind": "adoption", "species": "mixed", "mode": "recipe", "photo": photo, "status": "ok", "count": 1}
    if link_site:
        row["link_site"] = link_site
    return row


def _animal(aid: str, source: str, pref: str, kind: str, image: str | None) -> dict[str, Any]:
    return {"id": aid, "source": source, "municipality": pref, "prefecture": pref, "kind": kind, "species": "dog",
            "image_url": image, "source_url": f"https://{source}.example/{aid}", "phone": "0852-00-0000"}


def _pages(tmp_path: Path, link_site: str | None = SITE) -> dict[str, str]:
    sources = [_source("a_site", "島根県", "ok", link_site), _source("a_site_hidden", "島根県", "pending", link_site),
               _source("b_plain", "徳島県", "ok", None), _source("b_plain_hidden", "徳島県", "pending", None)]
    animals = [
        _animal("aaaa00000001", "a_site", "島根県", "adoption", "https://img.example/1.jpg"),
        _animal("aaaa00000002", "a_site", "島根県", "lost", "https://img.example/2.jpg"),
        _animal("aaaa00000003", "a_site_hidden", "島根県", "adoption", "https://img.example/3.jpg"),
        _animal("aaaa00000004", "a_site_hidden", "島根県", "stray", "https://img.example/4.jpg"),
        _animal("bbbb00000001", "b_plain", "徳島県", "adoption", "https://img.example/5.jpg"),
        _animal("bbbb00000002", "b_plain", "徳島県", "stray", "https://img.example/6.jpg"),
        _animal("bbbb00000003", "b_plain_hidden", "徳島県", "adoption", "https://img.example/7.jpg"),
        _animal("bbbb00000004", "b_plain_hidden", "徳島県", "stray", "https://img.example/8.jpg"),
    ]
    _build().build_site({"date": "2026-12-08", "animals": animals, "sources": sources}, CFG, tmp_path)
    return {p.parent.name: p.read_text(encoding="utf-8") for p in tmp_path.rglob("index.html") if p.parent.name.startswith(("aaaa", "bbbb"))}


def _texts(html: str) -> list[str]:
    """リンクの文（a タグの中身）と、里親募集の一文の全体。"""
    links = re.findall(r"<a [^>]*>([^<]*)</a>", html)
    note = re.findall(r'<p class="action-note">(.*?)</p>', html, re.S)
    return links + [re.sub(r"<[^>]+>", "", n) for n in note]


def test_shimane_adoption_without_photo_uses_the_site_name_in_all_places(tmp_path: Path) -> None:
    t = _texts(_pages(tmp_path)["aaaa00000003"])
    assert f"{SITE}で写真を見る ↗" in t
    assert f"譲渡の条件や注意事項は、{SITE} ↗もご確認ください。" in t
    assert f"{SITE} ↗" in t
    assert not [x for x in t if "自治体のページ" in x or "自治体の公式ページ" in x]


def test_shimane_stray_without_photo_uses_the_site_name_in_both_places(tmp_path: Path) -> None:
    t = _texts(_pages(tmp_path)["aaaa00000004"])
    assert f"{SITE}で写真を見る ↗" in t
    assert f"{SITE}を見る ↗" in t
    assert not [x for x in t if "自治体のページ" in x or "自治体の公式ページ" in x]


def test_shimane_with_photo_shows_the_contact_sentences(tmp_path: Path) -> None:
    pages = _pages(tmp_path)
    adopt, lost = _texts(pages["aaaa00000001"]), _texts(pages["aaaa00000002"])
    assert f"譲渡の条件や注意事項は、{SITE} ↗もご確認ください。" in adopt
    assert f"{SITE}を見る ↗" in lost
    assert not [x for x in adopt + lost if "自治体のページ" in x or "自治体の公式ページ" in x]


def test_other_prefecture_keeps_the_current_sentences(tmp_path: Path) -> None:
    pages = _pages(tmp_path)
    adopt, stray, hidden_adopt, hidden_stray = (_texts(pages[k]) for k in ("bbbb00000001", "bbbb00000002", "bbbb00000003", "bbbb00000004"))
    assert "譲渡の条件や注意事項は、自治体のページ ↗もご確認ください。" in adopt
    assert "自治体の公式ページを見る ↗" in stray
    assert "自治体のページで写真を見る ↗" in hidden_adopt and "自治体のページで写真を見る ↗" in hidden_stray
    assert "譲渡の条件や注意事項は、自治体のページ ↗もご確認ください。" in hidden_adopt
    assert "自治体の公式ページを見る ↗" in hidden_stray
    assert not [x for x in adopt + stray + hidden_adopt + hidden_stray if "公式ホームページ" in x]


def test_without_link_site_even_shimane_rows_keep_the_current_sentences(tmp_path: Path) -> None:
    t = _texts(_pages(tmp_path, link_site=None)["aaaa00000003"])
    assert "自治体のページで写真を見る ↗" in t
    assert not [x for x in t if "公式ホームページ" in x]


def test_merge_registry_uses_the_current_link_site_only(tmp_path: Path) -> None:
    reg = tmp_path / "sources.yaml"
    reg.write_text(
        "sources:\n"
        f"- slug: a\n  name: A\n  municipality: A\n  prefecture: X\n  url: https://a.example/\n  kind: sheltered\n  photo: ok\n  link_site: {SITE}\n"
        "- slug: b\n  name: B\n  municipality: B\n  prefecture: X\n  url: https://b.example/\n  kind: sheltered\n  photo: ok\n",
        encoding="utf-8")
    data = {"date": "2026-12-08", "animals": [], "sources": [{"slug": "a"}, {"slug": "b", "link_site": "古い名前"}]}
    merged = _build().merge_registry_photo(data, reg)["sources"]
    assert merged[0]["link_site"] == SITE
    assert merged[1]["link_site"] is None


def test_shimane_rows_have_link_site_in_the_registry() -> None:
    sources = load_sources(REGISTRY)
    shimane = [s for s in sources if s.slug.startswith("pref_shimane")]
    assert len(shimane) == 23
    assert {s.link_site for s in shimane} == {SITE}
    assert Source.__dataclass_fields__["link_site"].default is None


def test_rows_with_link_label_and_not_link_only_also_have_link_site() -> None:
    # 県の求めで link_label を足したとき、動物のページの明記（link_site）を忘れない
    missing = [s.slug for s in load_sources(REGISTRY) if s.link_label and s.mode != "link_only" and not s.link_site]
    assert missing == []


def test_miyagi_link_only_rows_have_link_site_too() -> None:
    # 全部の掲載元が名前を持つ（2026-12-08）。宮城県の行は全部リンクのみだが、link_site も持つ
    miyagi = [s for s in load_sources(REGISTRY) if s.slug.startswith("pref_miyagi")]
    assert miyagi and all(s.mode == "link_only" and s.link_site for s in miyagi)
