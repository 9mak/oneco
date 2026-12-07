"""2026-12-07 の決定: 「このサイトについて」の運営方針の文を、里親募集の子のページの案内（POLICY.md 方針 63）に合わせて直す。

里親募集の子のページでは「自治体の公式ページを見る ↗」のボタンを出さず、連絡の枠の文中のリンクにした（方針 63）ので、
「すべての子に「自治体の公式ページを見る」ボタンを付けています。」は事実と合わない。agy の案から運営者が選んだ文にする
（方針 54。「子」という呼び方は運営者が気にしたので、この文では「動物」と書く）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
NEW = (
    "どの動物のページにも、掲載元の自治体ページへのリンクやボタンを載せています。"
    "譲渡の申し込みや迷子の問い合わせは、必ず自治体に直接お願いします。oneco は仲介をしません。"
)
OLD = "すべての子に「自治体の公式ページを見る」ボタンを付けています。"


def _load_build():
    spec = importlib.util.spec_from_file_location(
        "oneco_site_build_about_1207", ROOT / "site" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _about(tmp_path: Path) -> str:
    animal: dict[str, Any] = {
        "id": "dog000000001",
        "source": "s1",
        "municipality": "テスト市",
        "prefecture": "徳島県",
        "kind": "adoption",
        "species": "dog",
        "source_url": "https://example.lg.jp/a",
        "phone": None,
        "address": None,
        "image_url": None,
        "name": None,
        "sex": None,
        "age": None,
        "breed": None,
        "color": None,
        "size": None,
        "management_no": "dog000000001",
        "shelter_date": None,
        "note": None,
        "location": None,
    }
    data = {
        "date": "2026-12-07",
        "animals": [animal],
        "sources": [
            {
                "slug": "s1",
                "name": "テスト",
                "municipality": "テスト市",
                "prefecture": "徳島県",
                "url": "https://example.lg.jp/a",
                "status": "ok",
                "count": 1,
            }
        ],
    }
    out = tmp_path / "dist"
    _load_build().build_site(data, CONFIG, out)
    return (out / "about" / "index.html").read_text(encoding="utf-8")


def test_policy_line_says_every_animal_page_links_to_the_municipality(tmp_path: Path) -> None:
    about = _about(tmp_path)
    assert NEW in about
    assert OLD not in about
