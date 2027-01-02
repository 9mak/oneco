"""押すと PDF が開くリンクには「（PDF）」と付ける（T693。2026-12-29 の決定・POLICY.md 方針 63）。

PDF かどうかは URL だけで決める。掲載元の名前はコードに書かない。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
CFG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
SITE = "X市公式ホームページ"


def _texts(tmp_path: Path, url: str, kind: str, photo: str = "ok", source_row: dict[str, Any] | None = None) -> list[str]:
    """動物のページと情報源の一覧の、リンクの文と里親募集の一文。"""
    spec = importlib.util.spec_from_file_location("oneco_site_build_t693", ROOT / "site" / "build.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    row = {"slug": "x", "name": "X市", "municipality": "X市", "prefecture": "千葉県", "url": "https://x.example/", "kind": kind, "species": "mixed",
           "mode": "recipe", "photo": photo, "status": "ok", "count": 1, "link_site": SITE, **(source_row or {})}
    a = {"id": "aaaa00000001", "source": "x", "municipality": "X市", "prefecture": "千葉県", "kind": kind, "species": "cat",
         "image_url": "https://x.example/1.jpg", "source_url": url, "phone": "043-000-0000"}
    mod.build_site({"date": "2027-01-02", "animals": [a], "sources": [row]}, CFG, tmp_path / "dist")
    html = "".join((tmp_path / "dist" / p / "index.html").read_text(encoding="utf-8") for p in ("animals/aaaa00000001", "sources"))
    notes = re.findall(r'<p class="action-note">(.*?)</p>', html, re.S)
    return re.findall(r"<a [^>]*>([^<]*)</a>", html) + [re.sub(r"<[^>]+>", "", n) for n in notes]


PDFS = ["https://x.example/a/8-2-9.pdf", "https://x.example/A.PDF", "https://x.example/a.pdf?v=2", "https://x.example/a.pdf#page=2"]
PAGES = ["https://x.example/", "https://x.example/pdf/1", "https://x.example/a.pdf.html", "https://x.example/page/1.html?pdf=1"]


@pytest.mark.parametrize("url", PDFS)
def test_links_that_open_a_pdf_say_pdf(tmp_path: Path, url: str) -> None:
    adopt = _texts(tmp_path / "1", url, "adoption", photo="pending")
    assert f"譲渡の条件や注意事項は、{SITE}（PDF） ↗もご確認ください。" in adopt and f"{SITE}で写真を見る（PDF） ↗" in adopt
    assert f"{SITE}を見る（PDF） ↗" in _texts(tmp_path / "2", url, "stray")
    assert f"{SITE}へ（PDF）" in _texts(tmp_path / "3", "https://x.example/", "stray", source_row={"url": url})


@pytest.mark.parametrize("url", PAGES)
def test_links_to_pages_stay_as_they_are(tmp_path: Path, url: str) -> None:
    adopt = _texts(tmp_path / "1", url, "adoption", photo="pending")
    assert f"譲渡の条件や注意事項は、{SITE} ↗もご確認ください。" in adopt and f"{SITE}で写真を見る ↗" in adopt
    stray = _texts(tmp_path / "2", url, "stray")
    assert f"{SITE}を見る ↗" in stray and f"{SITE}へ" in stray
    assert not [t for t in adopt + stray if "PDF" in t]


def test_photo_credit_link_says_pdf_too(tmp_path: Path) -> None:
    row = {"license": "cc-by-4.0", "attribution": "X市"}
    assert "X市（PDF）" in _texts(tmp_path / "1", PDFS[0], "adoption", source_row=row)
    assert "X市" in _texts(tmp_path / "2", PAGES[0], "adoption", source_row=row)
