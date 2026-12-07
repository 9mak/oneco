"""2026-12-06 の決定（POLICY.md 方針 63・T663。Codex の案 A）: 里親募集の子のページの連絡の枠。

里親募集（kind == adoption）の子だけ、「お迎えのご相談は掲載元の自治体へ」と電話のボタンの間に
「譲渡の条件や注意事項は、自治体のページもご確認ください。」を出し、「自治体のページ」を元ページ（source_url）への
リンクにする（別タブ・rel="noopener"・↗ は今のボタンに合わせる）。下の「自治体の公式ページを見る ↗」のボタンは外す。
電話の無い子でも同じ一文を出す。元ページの URL が無い子（action-none の文が出る子）には出さない。
迷子情報の子（sheltered・stray・lost）は今のまま。文中のリンクも GA4 の external_link_click に送る（押した場所の印つき）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures"
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
NOTE = "譲渡の条件や注意事項は、自治体のページ ↗もご確認ください。"


def _mod():
    spec = importlib.util.spec_from_file_location(
        "oneco_site_build_adoption_1206", ROOT / "site" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _mod()
SAGA = json.loads((FIX / "animals_saga.json").read_text(encoding="utf-8"))
BASE: dict[str, Any] = SAGA["animals"][0]  # 佐賀県・保護中の犬・電話あり・元ページの URL あり


def _a(id_: str, **kw: Any) -> dict[str, Any]:
    return {**BASE, "id": id_, **kw}


def _page(tmp_path: Path, a: dict[str, Any], cfg: dict[str, Any] | None = None) -> str:
    out = tmp_path / "dist"
    B.build_site(
        {"date": "2026-12-06", "animals": [a], "sources": SAGA["sources"]}, cfg or CONFIG, out
    )
    return (out / "animals" / a["id"] / "index.html").read_text(encoding="utf-8")


def _card(html: str):
    card = BeautifulSoup(html, "lxml").select_one(".action-card")
    assert card is not None
    return card


def _shape(html: str) -> list[str]:
    """連絡の枠の中の並び（要素の class）。"""
    return [" ".join(el.get("class") or []) for el in _card(html).find_all(recursive=False)]


def test_adoption_child_has_the_note_between_the_lead_and_the_phone(tmp_path: Path):
    h = _page(tmp_path, _a("adop00000001", kind="adoption"))
    assert _shape(h) == ["action-lead", "action-note", "btn-primary"]
    card = _card(h)
    assert card.select_one(".action-lead").get_text() == "お迎えのご相談は掲載元の自治体へ"
    note = card.select_one(".action-note")
    assert note.get_text() == NOTE
    (link,) = note.select("a")
    assert link.get_text() == "自治体のページ ↗" and link["href"] == BASE["source_url"]
    assert (
        link["target"] == "_blank"
        and link["rel"] == ["noopener"]
        and "action-link" in link["class"]
    )
    assert card.select_one("a.btn-primary")["href"] == "tel:0952301350"
    assert "btn-secondary" not in h and "自治体の公式ページを見る" not in h


@pytest.mark.parametrize("kind", ["sheltered", "stray", "lost"])
def test_missing_children_keep_the_lead_and_both_buttons(tmp_path: Path, kind: str):
    h = _page(tmp_path, _a("miss00000001", kind=kind))
    assert _shape(h) == ["action-lead", "btn-primary", "btn-secondary"]
    card = _card(h)
    assert (
        card.select_one(".action-lead").get_text() == "お心当たりのある方は掲載元へご連絡ください"
    )
    src = card.select_one("a.btn-secondary")
    assert src.get_text() == "自治体の公式ページを見る ↗" and src["href"] == BASE["source_url"]
    assert "譲渡の条件や注意事項" not in h and "action-note" not in h


def test_adoption_child_without_phone_still_has_the_note(tmp_path: Path):
    h = _page(tmp_path, _a("adop00000002", kind="adoption", phone=None))
    assert _shape(h) == ["action-lead", "action-note"]
    assert _card(h).select_one(".action-note").get_text() == NOTE
    assert "<dt>電話</dt><dd>自治体のページでご確認ください</dd>" in h
    assert "btn-primary" not in h and "btn-secondary" not in h


def test_adoption_child_without_source_url_has_no_note(tmp_path: Path):
    h = _page(tmp_path, _a("adop00000003", kind="adoption", source_url="javascript:alert(1)"))
    assert _shape(h) == ["action-lead", "btn-primary", "action-none"]
    assert "元ページの URL が取れていません。佐賀県にお問い合わせください。" in _card(h).get_text()
    assert "譲渡の条件や注意事項" not in h and "action-note" not in h and "javascript:" not in h


def test_note_link_is_sent_to_ga4_with_where_it_was_pressed(tmp_path: Path):
    js = B.GA4_CLICK_JS
    assert "a.classList.contains('action-link')" in js
    assert "link_place" in js and "'action_text'" in js
    on = _page(
        tmp_path / "on", _a("adop00000004", kind="adoption"), {**CONFIG, "ga4_id": "G-TEST12345"}
    )
    assert "action-link" in on.split("<script>")[-1] and "external_link_click" in on
    off = _page(tmp_path / "off", _a("adop00000004", kind="adoption"))
    assert "external_link_click" not in off


def test_note_link_looks_like_a_link():
    css = B.CSS
    rule = css.split(".action-note a{", 1)[1].split("}", 1)[0]
    assert "text-decoration:underline" in rule and "color:var(--accent)" in rule
    assert ".action-note{" in css
