"""T656（2026-11-29 の確かめ）の直し: 福島県 会津支所・相双支所の譲渡（1 頭 1 表のテンプレート）。thead の有無・表の置き場所に縛られずに読み、0 頭の根拠が表の写真に届く（POLICY.md 方針 52）。ネットワークなし。"""

from dataclasses import replace
from pathlib import Path

from bs4 import BeautifulSoup

from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _run(slug: str, html: str, url: str | None = None) -> Collected:
    s = SOURCES[slug]
    return collect_one(replace(s, enabled=True), FakeFetcher({url or s.url: html}))


def _hits(slug: str, html: str):
    s = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return empty_hits(recipe, [Doc(url=s.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _zero(c: Collected) -> bool:
    return c.status == "empty" and c.result is not None and c.result.animals == []


# --- 福島県 動物愛護センター 会津支所・相双支所（1 頭 1 表のテンプレート）------------------------------------------


def _no_thead_split(html: str) -> str:
    """表に thead が無く、表ごとに別の div.detail_free に入る書き方（2026-11-29 の会津支所の譲渡猫）に組み替える。"""
    soup = BeautifulSoup(html, "lxml")
    main = soup.select_one("div#main_body")
    h2_div = main.find("h2", string=lambda s: bool(s) and "現在飼い主さんを募集している" in s).parent
    last = h2_div
    for table in main.select("table"):
        thead = table.find("thead")
        tbody = table.find("tbody")
        if thead is not None:
            for tr in reversed(thead.find_all("tr")):
                for th in tr.find_all("th"):
                    th.name = "td"
                tbody.insert(0, tr.extract())
            thead.decompose()
        box = soup.new_tag("div", attrs={"class": "detail_free"})
        table.wrap(box)
        last.insert_after(box.extract())
        last = box
    return str(soup)


def test_aizu_cat_reads_four_cats_from_tables_without_thead():
    html = _fx("t656_pref_fukushima-10_20261129.html")
    assert "譲渡猫の情報が4件あります" in html and "<thead" not in html
    c = _run("pref_fukushima-10", html)
    assert c.status == "ok", c.error
    animals = c.result.animals
    assert [(a["management_no"], a["name"]) for a in animals] == [
        ("26-11-02", "エイル"), ("26-11-03", "エルデ"), ("26-11-04", "オリオン"), ("26-11-05", "ホムラ")]
    first = animals[0]
    assert (first["species"], first["breed"], first["color"], first["sex"], first["age"]) == ("cat", "雑種", "サバ白", "オス", "2ヵ月半齢")
    assert "ヒトに慣れています" in first["note"]
    assert all(a["image_url"] for a in animals) and len({a["id"] for a in animals}) == 4
    assert _hits("pref_fukushima-10", html) == []


def test_aizu_dog_and_soso_dog_read_in_the_layout_without_thead_and_with_split_divs():
    # 会津支所の譲渡犬: 子のいる日（今日 1 頭・Wayback 2026-10-16 の 2 頭）を、-10 と同じ組み方（thead なし・表ごとに div）にしても同じに読む
    for name, n in (("w006_pref_fukushima-8_20261117.html", 1), ("w006_pref_fukushima-8_child_wb20261016.html", 2)):
        html = _fx(name)
        base = _run("pref_fukushima-8", html)
        moved = _run("pref_fukushima-8", _no_thead_split(html))
        assert base.status == moved.status == "ok", (moved.error, name)
        assert len(base.result.animals) == len(moved.result.animals) == n, name
        assert [(a["management_no"], a["name"], a["breed"], a["sex"], a["age"]) for a in moved.result.animals] == [
            (a["management_no"], a["name"], a["breed"], a["sex"], a["age"]) for a in base.result.animals], name
        assert all(a["management_no"] and a["name"] for a in moved.result.animals), name
    # 相双支所: 譲渡猫（-9）の 7 頭の表を、譲渡犬（-11）の 0 頭の日の表と取り替えて、子のいる日を作る（同じテンプレート）
    cats = BeautifulSoup(_fx("w006_pref_fukushima-9_20261117.html"), "lxml").select("div#main_body table")
    soup = BeautifulSoup(_fx("w006_pref_fukushima-11_20261117.html"), "lxml")
    template = soup.select_one("div#main_body table")
    for t in cats[:2]:
        template.insert_before(BeautifulSoup(str(t), "lxml").table)
    template.decompose()
    day = str(soup)
    for html in (day, _no_thead_split(day)):
        c = _run("pref_fukushima-11", html)
        assert c.status == "ok", c.error
        assert [a["management_no"] for a in c.result.animals] == ["20260806_01", c.result.animals[1]["management_no"]]
        assert c.result.animals[0]["name"].replace("　", " ") == "うに くん" and all(a["species"] == "dog" for a in c.result.animals)


def test_zero_template_days_stay_zero_in_the_split_layout():
    for slug, name in (("pref_fukushima-10", "w006_pref_fukushima-10_20261117.html"), ("pref_fukushima-11", "w006_pref_fukushima-11_20261117.html"),
                       ("pref_fukushima-8", "w006_pref_fukushima-8_20261117.html")):
        html = _fx(name)
        if slug == "pref_fukushima-8":   # 子のいる日の写真を消して、0 頭の日の雛形にする
            soup = BeautifulSoup(html, "lxml")
            for t in soup.select("div#main_body table"):
                for img in t.select("img"):
                    img.decompose()
                for td in t.select("td, th"):
                    td.clear()
            html = str(soup)
        assert _zero(_run(slug, html)), slug
        assert _zero(_run(slug, _no_thead_split(html))), slug


def test_children_in_tables_elsewhere_than_under_the_heading_are_never_zero():
    # 行の読み方が崩れても（見出しの語が変わった）、表に子の写真があれば 0 頭にしない。写真が見出しの兄弟の div に無くても（今日の会津支所の猫）
    html = _fx("t656_pref_fukushima-10_20261129.html").replace("管理番号", "ID")
    assert not _zero(_run("pref_fukushima-10", html))
    assert _hits("pref_fukushima-10", html) == []
    for slug, name in (("pref_fukushima-8", "w006_pref_fukushima-8_20261117.html"), ("pref_fukushima-9", "w006_pref_fukushima-9_20261117.html")):
        for html in (_fx(name).replace("管理番号", "ID"), _no_thead_split(_fx(name)).replace("管理番号", "ID")):
            assert not _zero(_run(slug, html)), slug
            assert _hits(slug, html) == [], slug


def test_soso_cat_reads_without_thead_too():
    html = _no_thead_split(_fx("w006_pref_fukushima-9_20261117.html"))
    base = _run("pref_fukushima-9", _fx("w006_pref_fukushima-9_20261117.html"))
    moved = _run("pref_fukushima-9", html)
    assert moved.status == "ok", moved.error
    assert [(a["management_no"], a["name"], a["breed"], a["sex"], a["age"], a["size"]) for a in moved.result.animals] == [
        (a["management_no"], a["name"], a["breed"], a["sex"], a["age"], a["size"]) for a in base.result.animals]
    assert len(moved.result.animals) == 7
