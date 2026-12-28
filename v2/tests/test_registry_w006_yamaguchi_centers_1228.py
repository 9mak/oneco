"""W006 T683（2026-12-28 山口県の返事）: 写真は表示してよい。掲載元・所在地・連絡先は、犬・猫を収容している各健康福祉センターのものに。

入口のページ 1 件（pref_yamaguchi。全部の子に山口県動物愛護センターの名前・電話・所在地を付けていた）を、健康福祉センターの
8 ページに分け、各ページの問い合わせ欄にある電話・所在地をそのまま出す（富山県を 8 件に分けた 2026-10-29 と同じ形）。
ページの下の枠にある山口県動物愛護センターの電話（083-973-8315）と所在地は使わない。

0 頭の日の形はセンターごとに違う（文が出る・値の無い雛形の表・中身の無い表・表そのものが無い）。どの形も 0 頭と確定し、
表の作りが変わって子が読めなくなった日は 0 頭にしない。

公開リポジトリなので、県のページの写しは置かない。ここの HTML は作り物（表の作りだけを実ページに合わせた）。ネットワークなし。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup
from collector.extract import build
from collector.fetch import Page
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import run

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
BASE = "https://www.pref.yamaguchi.lg.jp/site/doubutuaigo/"

# slug: (ページ, 名称, 電話, 所在地)。電話・所在地は 2026-12-28 に各ページの問い合わせ欄で確認した値。
# 防府保健部のページには所在地が無い（POLICY.md 方針 17: 掲載元に無い値は載せない）
CENTERS: dict[str, tuple[str, str, str, str | None]] = {
    "pref_yamaguchi_shunan": ("10022.html", "山口県周南健康福祉センター", "0834-33-6426", "〒745-0004 山口県周南市毛利町二丁目38"),
    "pref_yamaguchi_ube": ("10023.html", "山口県宇部健康福祉センター", "0836-39-9862", "〒755-0033 山口県宇部市琴芝町一丁目1-50"),
    "pref_yamaguchi_hofu": ("10019.html", "山口県山口健康福祉センター防府保健部", "0835-22-3740", None),
    "pref_yamaguchi_hagi": ("10018.html", "山口県萩健康福祉センター", "0838-25-2665", "〒758-0041 山口県萩市大字江向531-1"),
    "pref_yamaguchi_yanai": ("10025.html", "山口県柳井健康福祉センター", "0820-22-3631", "〒742-0031 山口県柳井市南町三丁目9-3"),
    "pref_yamaguchi_iwakuni": ("10020.html", "山口県岩国健康福祉センター", "0827-29-1527", "〒740-0016 山口県岩国市三笠町一丁目1-1"),
    "pref_yamaguchi_yamaguchi": ("10024.html", "山口県山口健康福祉センター", "083-934-2535", "〒753-8588 山口市吉敷下東三丁目1番1号"),
    "pref_yamaguchi_nagato": ("10021.html", "山口県長門健康福祉センター", "0837-27-0794", "〒759-4101 長門市東深川1344-1"),
}
AIGO_CENTER_PHONE = "083-973-8315"
LABELS = ("管理番号", "保護収容年月日", "保護場所", "動物種", "品種", "性別", "大きさ", "毛色", "その他特徴等")


def _page(center: str, rows: str) -> str:
    """健康福祉センターのページの骨組み（案内の文・表・問い合わせ欄。下の枠に動物愛護センターの電話）。"""
    return (f'<html><body><div id="main_body"><p>当ページでは、{center}（管轄：試験市）において保護・収容している犬・猫の情報を掲載しています。</p>'
            f'<p>令和3年6月7日から受付の方法を変えました。</p>{rows}<p>このページに関するお問い合わせ先</p></div>'
            f'<div id="author_info"><p>山口県動物愛護センター 電話 {AIGO_CENTER_PHONE}</p></div></body></html>')


def _table(values: dict[str, str], img: str = "") -> str:
    """1 頭 = table 1 つ。写真は 1 行目の右のセルにある。"""
    trs = []
    for i, label in enumerate(LABELS):
        photo = f'<td rowspan="{len(LABELS)}">{img}</td>' if i == 0 else ""
        trs.append(f"<tr><td>{label}</td><td>{values.get(label, '')}</td>{photo}</tr>")
    return f"<table><tbody>{''.join(trs)}</tbody></table>"


DOG = {"管理番号": "9-9-101", "保護収容年月日": "令和8年12月20日", "保護場所": "試験市中央", "動物種": "犬", "品種": "雑種",
       "性別": "オス", "大きさ": "中", "毛色": "茶"}
CAT = {"管理番号": "9-9-102", "保護収容年月日": "R8.12.21", "保護場所": "試験市港町", "動物種": "猫", "品種": "雑種",
       "性別": "メス", "大きさ": "小", "毛色": "三毛"}
DOG_IMG = '<img src="/uploaded/image/900101.jpg" alt="101">'
CAT_IMG = '<img src="/uploaded/image/900102.jpg" alt="102">'


def _read(slug: str, rows: str) -> Any:
    src = SOURCES[slug]
    html = _page(CENTERS[slug][1].removeprefix("山口県"), rows)
    return build(src, Recipe.load(ROOT / src.recipe), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


# --- 台帳 --------------------------------------------------------------------------------------------------------

def test_yamaguchi_is_split_into_the_eight_centers() -> None:
    assert "pref_yamaguchi" not in SOURCES
    boards = {f"pref_yamaguchi-{n}" for n in (2, 3, 4, 5)}
    assert {s for s in SOURCES if s.startswith("pref_yamaguchi")} == set(CENTERS) | boards


@pytest.mark.parametrize("slug", CENTERS)
def test_each_center_has_its_own_name_and_contact(slug: str) -> None:
    page, center, phone, address = CENTERS[slug]
    s = SOURCES[slug]
    assert s.url == BASE + page
    assert (s.name, s.municipality) == (f"{center}（収容動物）", center)
    assert (s.phone, s.address) == (phone, address)
    # 電話・所在地はそのページに載っている値（動物愛護センターのページからは取らない）
    assert s.verified_phone_url == s.url
    assert s.verified_address_url == (s.url if address else None)
    assert s.contact_scope == "facility"     # 収容している健康福祉センターそのものの連絡先
    assert s.photo == "ok"                   # 2026-12-28 山口県 生活衛生課「写真の掲載は差し支えない」
    assert s.recipe == "recipes/pref_yamaguchi.yaml"
    assert (s.prefecture, s.kind, s.species, s.mode, s.enabled) == ("山口県", "sheltered", "mixed", "recipe", True)
    assert s.link_site == "山口県公式ホームページ"


def test_recipe_reads_one_center_page_and_follows_no_links() -> None:
    # センターごとの行が入口のページや別のセンターを辿ると、子に別のセンターの連絡先が付く
    assert Recipe.load(ROOT / "recipes" / "pref_yamaguchi.yaml").steps == []


def test_owner_boards_stay_link_only() -> None:
    for n in (2, 3, 4, 5):
        s = SOURCES[f"pref_yamaguchi-{n}"]
        assert (s.mode, s.phone) == ("link_only", AIGO_CENTER_PHONE), s.slug


# --- 子の読み取り ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("slug", CENTERS)
def test_animals_carry_the_contact_of_the_center_that_keeps_them(slug: str) -> None:
    page, center, phone, address = CENTERS[slug]
    res = _read(slug, _table(DOG, DOG_IMG) + _table(CAT, CAT_IMG))
    assert [(a["management_no"], a["species"], a["sex"]) for a in res.animals] == [("9-9-101", "dog", "オス"), ("9-9-102", "cat", "メス")]
    for a, img in zip(res.animals, ("900101", "900102"), strict=True):
        assert (a["municipality"], a["phone"], a["address"], a["contact_scope"]) == (center, phone, address, "facility")
        assert a["source_url"] == BASE + page
        assert a["image_url"] == f"https://www.pref.yamaguchi.lg.jp/uploaded/image/{img}.jpg"


# --- 0 頭の日 ----------------------------------------------------------------------------------------------------

EMPTY_DAYS = {
    "文が出る（表なし）": "<p>現在収容中の動物はいません。</p>",
    "雛形の表に文が出る": _table({"管理番号": "現在、収容されている犬・猫はいません。"}),
    "雛形の番号と年が残った表に文が出る": _table({"管理番号": "9-9-<br>現在収容中の動物はいません", "保護収容年月日": "令和8年　月　日"}),
    "雛形の番号が残った表に別の文が出る": _table({"管理番号": "9-9-<br>現在、収容している犬・猫はいません。"}),
    "値の無い雛形の表": _table({}),
    "中身の無い表": "<table><tbody></tbody></table>",
    "空の表と雛形の表": "<table><tbody></tbody></table><table><tbody></tbody></table>" + _table({}),
    "表も文も無い": "",
}


@pytest.mark.parametrize("rows", EMPTY_DAYS.values(), ids=EMPTY_DAYS.keys())
def test_every_form_of_a_day_without_animals_is_confirmed(rows: str) -> None:
    res = _read("pref_yamaguchi_hagi", rows)
    assert res.animals == [] and res.empty_confirmed is True


BROKEN_DAYS = {
    "表をやめて div で組み、写真も無い": "<div><p>保護場所 試験市中央</p><p>性別 オス</p></div>",
    "写真だけある": f"<div>{DOG_IMG}</div>",
    "番号の書き方が変わった": _table({"管理番号": "第101号"}),
    "0 頭の文の表が残り、別の表の子が読めない": _table({"管理番号": "9-9-<br>現在収容中の動物はいません"}) + _table({"管理番号": "第101号"}),
}


@pytest.mark.parametrize("rows", BROKEN_DAYS.values(), ids=BROKEN_DAYS.keys())
def test_a_page_with_traces_of_animals_is_not_taken_as_empty(rows: str) -> None:
    # 子がいるのに読めなくなった日を「本日は 0 頭」にしない（読めなかったと知らせる）
    res = _read("pref_yamaguchi_nagato", rows)
    assert res.animals == [] and res.empty_confirmed is False


def test_a_moved_page_is_not_taken_as_empty() -> None:
    src = SOURCES["pref_yamaguchi_ube"]
    html = '<html><body><div id="main_body"><p>収容動物情報のページは移転しました。</p></div></body></html>'
    res = build(src, Recipe.load(ROOT / src.recipe), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])
    assert res.animals == [] and res.empty_confirmed is False


# --- 公開ページ（収集 → site/build.py） ----------------------------------------------------------------------------

class _Fetcher:
    """url → HTML。無い URL を取りに行ったら落とす。"""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages

    def get(self, url: str, **_: Any) -> Page:
        html = self.pages[url]
        return Page(url, url, 200, html.encode(), html, "text/html")


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("oneco_site_build_yamaguchi", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_public_pages_show_each_center_with_photo_and_never_the_aigo_center(tmp_path: Path) -> None:
    rows = {"pref_yamaguchi_shunan": _table(DOG, DOG_IMG), "pref_yamaguchi_hofu": _table(CAT, CAT_IMG)}
    pages = {SOURCES[s].url: _page(CENTERS[s][1].removeprefix("山口県"), r) for s, r in rows.items()}
    out = run([SOURCES[s] for s in rows], "2026-12-29", out_dir=tmp_path / "data", fetcher=_Fetcher(pages), enabled=False)  # type: ignore[arg-type]
    assert {s["slug"]: s["count"] for s in out["sources"]} == dict.fromkeys(rows, 1)
    dist = tmp_path / "dist"
    _load_build().build_site(out, {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}, dist)
    html = {a["source"]: (dist / "animals" / a["id"] / "index.html").read_text(encoding="utf-8") for a in out["animals"]}
    for slug, img in (("pref_yamaguchi_shunan", "900101"), ("pref_yamaguchi_hofu", "900102")):
        _, center, phone, _ = CENTERS[slug]
        assert f"<dt>掲載元</dt><dd>{center}</dd>" in html[slug]
        assert f"{phone} に電話する" in html[slug]
        assert f'src="https://www.pref.yamaguchi.lg.jp/uploaded/image/{img}.jpg"' in html[slug]
        assert AIGO_CENTER_PHONE not in html[slug] and "動物愛護センター" not in html[slug]
    assert "<dt>所在地</dt><dd>〒745-0004 山口県周南市毛利町二丁目38</dd>" in html["pref_yamaguchi_shunan"]
    assert "<dt>所在地</dt>" not in html["pref_yamaguchi_hofu"]   # 掲載元に所在地が無いセンターは、所在地の行を出さない
