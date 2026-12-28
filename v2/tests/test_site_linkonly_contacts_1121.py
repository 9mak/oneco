"""W006 T630: リンクのみの掲載元の電話・所在地を、公開するファイルに載せない（2026-11-21）。

リンクのみ（台帳 mode: link_only、または収集の status: link_only）は、自治体から文章や画像の転載を断られた
（久留米市・福岡市・北海道）か、個人の掲載などで、サイトのページには名前とリンクしか出していない。
一方で公開の data.json には、台帳から写した電話・所在地がそのまま入っていた（2026-11-21 に外した。2026-12-28 からは日付だけ。T681）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
LINK_ONLY_CONTACTS = ("099-111-1111", "北海道テスト町2-2", "099-222-2222", "北海道テスト町3-3")


def _load_build():
    spec = importlib.util.spec_from_file_location("oneco_site_build_linkonly", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _animal(aid: str) -> dict[str, Any]:
    return {"id": aid, "source": "s1", "municipality": "テスト市", "prefecture": "徳島県", "kind": "adoption", "species": "dog",
            "source_url": "https://example.lg.jp/a", "phone": "088-000-0000", "address": "徳島県テスト市1-1", "image_url": None,
            "name": None, "sex": None, "age": None, "breed": None, "color": None, "size": None, "management_no": aid,
            "shelter_date": None, "note": None, "location": None}


def _source(slug: str, mode: str, status: str, phone: str, address: str) -> dict[str, Any]:
    return {"slug": slug, "name": f"テスト（{slug}）", "municipality": "テスト市", "prefecture": "徳島県",
            "url": f"https://example.lg.jp/{slug}", "mode": mode, "status": status, "count": 1 if status == "ok" else 0,
            "phone": phone, "address": address,
            "verified_phone_url": f"https://example.lg.jp/{slug}", "verified_address_url": f"https://example.lg.jp/{slug}",
            "photo": "ok"}  # 収集は台帳の photo を必ず書く（書いていなければ pending。2026-11-22 方針 1・2）


def _data() -> dict[str, Any]:
    return {"date": "2026-11-21", "animals": [_animal("dog000000001")],
            "sources": [_source("s1", "recipe", "ok", "088-000-0000", "徳島県テスト市1-1"),
                        _source("lo1", "link_only", "link_only", "099-111-1111", "北海道テスト町2-2"),
                        _source("lo2", "recipe", "link_only", "099-222-2222", "北海道テスト町3-3")]}


def _check(out: Path) -> None:
    files = {p: p.read_text(encoding="utf-8") for p in out.rglob("*") if p.suffix in (".html", ".json", ".xml", ".txt")}
    for v in LINK_ONLY_CONTACTS:
        assert [p for p, text in files.items() if v in text] == [], v
    sources = files[out / "sources" / "index.html"]
    for slug in ("lo1", "lo2"):   # 名前とリンクは残す
        assert f"テスト（{slug}）" in sources and f"https://example.lg.jp/{slug}" in sources, slug
    # 読めている掲載元の子のページには、電話と所在地が出る
    page = files[out / "animals" / "dog000000001" / "index.html"]
    assert "088-000-0000" in page and "徳島県テスト市1-1" in page


def test_link_only_sources_have_no_contacts_in_public_files(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    _load_build().build_site(_data(), CONFIG, out)
    _check(out)


def test_same_when_built_from_the_data_file(tmp_path: Path) -> None:
    f = tmp_path / "latest.json"
    raw = json.dumps(_data(), ensure_ascii=False)
    f.write_text(raw, encoding="utf-8")
    out = tmp_path / "dist"
    _load_build().build(f, out, CONFIG)
    _check(out)
    assert f.read_text(encoding="utf-8") == raw   # 元のファイルは変えない
