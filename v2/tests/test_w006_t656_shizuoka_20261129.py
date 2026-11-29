"""T656（2026-11-29 の確かめ）の直し: 静岡市 迷い犬情報（city_shizuoka-1）。h2 の無い書き方（h1 の下の写真の p と ul）の 1 頭を読み、0 頭の根拠を h2 の有無にしない（POLICY.md 方針 52）。ネットワークなし。"""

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


# --- 静岡市 迷い犬情報 -----------------------------------------------------------------------------------------


def test_shizuoka_reads_the_dog_written_without_h2():
    html = _fx("t656_city_shizuoka-1_20261129.html")
    assert "迷い犬情報1" not in html          # 犬ごとの h2 が無い書き方
    c = _run("city_shizuoka-1", html)
    assert c.status == "ok", c.error
    (a,) = c.result.animals
    assert a["species"] == "dog" and a["sex"] == "オス" and a["color"] == "ブラックタン"
    assert a["breed"] == "スパニエル系(推定)"           # 項目名は「犬種」でなく「種類」
    assert a["shelter_date"].startswith("令和8年11月25日")   # 全角の括弧は読むときに半角になる
    assert a["location"] == "清見潟公園内(清水区横砂)"
    assert a["age"] == "8歳以上(推定)" and "チョークチェーン" in a["note"]
    assert a["image_url"].endswith("/images/1856/img_9807.jpg")
    assert _hits("city_shizuoka-1", html) == []


def test_shizuoka_two_dogs_without_h2_take_their_own_photos():
    soup = BeautifulSoup(_fx("t656_city_shizuoka-1_20261129.html"), "lxml")
    p, ul = soup.select_one("div#tmp_contents p:has(> img)"), soup.select_one("div#tmp_contents ul")
    p2, ul2 = BeautifulSoup(str(p), "lxml").p, BeautifulSoup(str(ul), "lxml").ul
    p2.img["src"] = "/images/1856/img_0002.jpg"
    for li in ul2.find_all("li"):
        li.string = li.get_text().replace("オス", "メス").replace("ブラックタン", "白")
    ul.insert_after(p2)
    p2.insert_after(ul2)
    c = _run("city_shizuoka-1", str(soup))
    assert c.status == "ok", c.error
    assert [(a["sex"], a["color"], a["image_url"].rsplit("/", 1)[1]) for a in c.result.animals] == [
        ("オス", "ブラックタン", "img_9807.jpg"), ("メス", "白", "img_0002.jpg")]


def test_shizuoka_old_layout_with_h2_still_reads_and_zero_days_still_zero():
    for name, breed, note in (("t519v_g5_shizuoka_20250219.html", "ヨークシャーテリア", "首輪 水色"), ("t519v_g5_shizuoka_20240625.html", "雑種", None)):
        c = _run("city_shizuoka-1", _fx(name))
        assert c.status == "ok", c.error
        (a,) = c.result.animals
        assert a["breed"] == breed and a["image_url"] and a["shelter_date"], name
        if note:
            assert a["note"] == note
    for name in ("t519v_g5_shizuoka_20240714_empty.html", "t519v_g5_shizuoka_20260710_empty.html", "t519v_g5_shizuoka_today_empty.html"):
        assert _zero(_run("city_shizuoka-1", _fx(name))), name


def test_shizuoka_dog_that_cannot_be_read_is_never_zero_without_h2():
    html = _fx("t656_city_shizuoka-1_20261129.html")
    # 項目名が変わって行が読めなくなっても、写真・保護年月日の ul が残るので 0 頭にしない
    changed = html.replace("保護年月日", "保護日")
    assert not _zero(_run("city_shizuoka-1", changed))
    assert _hits("city_shizuoka-1", changed) == []
    # h2 の無い今日の書き方で、犬のいる ul と写真の p を消した日が 0 頭
    soup = BeautifulSoup(html, "lxml")
    for el in soup.select("div#tmp_contents p:has(> img), div#tmp_contents ul"):
        el.decompose()
    assert _zero(_run("city_shizuoka-1", str(soup)))
