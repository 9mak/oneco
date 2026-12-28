"""W006 T616（reviewer F-01）: 県のまとめページの電話・所在地は運営元のもので、収容先そのものではない。

台帳の `contact_scope: operator` を個体に引き継ぎ、個体ページでは「電話」「所在地」でなく「問い合わせ先」と出す。
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"

# 富山県（pref_toyama）は 2026-10-29 に厚生センター・支所の 8 ページへ分けたので外れた（T630・test_registry_t630_toyama_centers.py）
OPERATOR_SLUGS = sorted([
    "mie_dakc", "spec_pref_gifu", "pref_iwate", "shuyojoho_tokyo-1", "shuyojoho_tokyo-2",
    "pref_ishikawa", "pref_fukushima-1", "pref_fukushima-2", "animal_net_nagasaki-1", "animal_net_nagasaki-2",
    "animal_net_nagasaki-3", "animal_net_nagasaki-4", "pref_shizuoka", "kochi_apc", "pref_tottori",
    # 鹿児島県動物愛護ホームページ（2026-11-07 W006）: 個体ごとの問い合わせ先は各保健所。-2・-8（センター管理の譲渡対象）は facility
    "pref_kagoshima-1", "pref_kagoshima-3", "pref_kagoshima-4", "pref_kagoshima-5", "pref_kagoshima-6", "pref_kagoshima-7",
    "pref_kagoshima-9", "pref_kagoshima-10", "pref_kagoshima-11", "pref_kagoshima-12",
    # 掲載漏れの棚卸し 2 回目（2026-11-17 W006 T640）: 高知県の迷子情報と、鳥取県の捜しています・保護しています（県のまとめページ）
    "kochi_apc-2", "pref_tottori-2", "pref_tottori-3",
    # 掲載漏れの棚卸し 3 回目（2026-11-18 W006 T640）: 高知県アニマルステーション（市民の掲示板）の迷子 4 区分
    "kochi_apc-3", "kochi_apc-4", "kochi_apc-5", "kochi_apc-6",
    # 掲載漏れの棚卸し 4 回目（2026-11-29 W006 T640）: 東京都の譲渡動物情報。個体ごとの管理支所（本所・多摩支所）の問い合わせ先が違うので、台帳の電話・所在地は運営（センター）の窓口
    "tokyo_jouto-1", "tokyo_jouto-2",
    # 岐阜県の譲渡犬猫情報（2026-11-30 W006 T659）: 保健所・センターのまとめ（link_only）。保健所ごとに子の居場所が違うので、台帳の電話・所在地は県の窓口（生活衛生課）
    "pref_gifu_jouto-1",
    # 長崎犬猫ネットの募集中一覧（保健所収容）の公示中の子（2026-12-06 POLICY.md 方針 57 で -1 から分けた）。電話・所在地は -1 と同じ県の窓口
    "animal_net_nagasaki-5",
    # 高知県アニマルステーションの「譲りたい人」（手放しの掲示板。link_only。2026-12-08 方針 41）。迷子の 4 区分と同じ県の窓口
    "kochi_apc-7", "kochi_apc-8",
    # 山形県の飼い主探し掲示板（2026-12-28）: 4 つの保健所のページをまとめて読むので、台帳の電話・所在地は県庁の窓口
    "pref_yamagata",
])


def _load_build():
    spec = importlib.util.spec_from_file_location("oneco_site_build", ROOT / "site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _animals() -> dict[str, Any]:
    a = json.loads((FIX / "animals_tokushima.json").read_text(encoding="utf-8"))
    return {"date": "2026-09-28", "animals": a["animals"], "sources": a["sources"]}


def test_registry_contact_scope_defaults_to_facility_and_operator_is_the_15_hubs():
    srcs = load_sources()
    scopes = {s.contact_scope for s in srcs}
    assert scopes <= {"facility", "operator"}
    ops = sorted(s.slug for s in srcs if s.contact_scope == "operator")
    assert ops == OPERATOR_SLUGS
    by = {s.slug: s for s in srcs}
    assert all(by[s].phone and by[s].address for s in OPERATOR_SLUGS)
    assert by["city_yokkaichi_pdf"].contact_scope == "facility"


def test_extract_copies_contact_scope_to_each_animal():
    src = next(s for s in load_sources() if s.slug == "pref_fukushima-4")
    html = (FIX / "fix1009_fukushima-4_20261005.html").read_text(encoding="utf-8")
    recipe = Recipe.load(ROOT / src.recipe)
    docs = [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))]
    res = build(dataclasses.replace(src, contact_scope="operator"), recipe, docs)
    assert res.animals and all(a["contact_scope"] == "operator" for a in res.animals)
    res2 = build(src, recipe, docs)
    assert res2.animals and all(a["contact_scope"] == "facility" for a in res2.animals)


def test_site_labels_operator_contact_as_inquiry(tmp_path: Path):
    data = _animals()
    op = dict(data["animals"][0])
    op.update({"id": "operator0001", "phone": "03-3302-3507", "address": "〒156-0056 東京都世田谷区八幡山二丁目9番地11号",
               "contact_scope": "operator"})
    fac = dict(data["animals"][1])
    fac.update({"id": "facility0001", "phone": "088-621-2104", "address": "徳島市中前川町"})
    legacy = dict(data["animals"][2])
    legacy.update({"id": "legacy000001", "phone": "088-621-2104", "address": "徳島市中前川町"})
    legacy.pop("contact_scope", None)  # 旧データには項目が無い → facility 扱い
    data["animals"] += [op, fac, legacy]
    out = tmp_path / "dist"
    _load_build().build_site(data, {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}, out)

    d = (out / "animals" / "operator0001" / "index.html").read_text(encoding="utf-8")
    # 2026-11-15 UI 刷新: 電話番号は連絡の枠のボタンにだけ出す。運営窓口（operator）はボタンにも「問い合わせ先」と書く
    assert '<a class="btn-primary" href="tel:0333023507">問い合わせ先 03-3302-3507 に電話する</a>' in d
    assert "<dt>問い合わせ先の所在地</dt>" in d and "八幡山" in d
    assert "<dt>所在地</dt>" not in d and "この連絡先は掲載元ページの運営窓口です" in d
    assert "<dt>電話</dt>" not in d and "<dt>問い合わせ先</dt>" not in d   # 電話は表に重ねて出さない（#126 Codex）
    for aid in ("facility0001", "legacy000001"):
        f = (out / "animals" / aid / "index.html").read_text(encoding="utf-8")
        assert '<a class="btn-primary" href="tel:0886212104">088-621-2104 に電話する</a>' in f
        assert "<dt>所在地</dt>" in f and "問い合わせ先" not in f and "運営窓口" not in f
