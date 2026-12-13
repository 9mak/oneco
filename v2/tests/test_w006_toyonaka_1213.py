"""W006 2026-12-12・13 の通知の直し: 豊中市（迷子犬猫）spec_city_toyonaka が「0 頭で empty_text も無い」（ネットワークなし）。

10/04〜12/11 の収集は毎日 0 頭（no_info.gif の alt「現在、掲載する情報はありません」）で、子が載った日の作りは
確かめられていなかった。12/11 に初めて子が載った（猫 1・インコ 1）。今の作りは、1 頭 = <div class="img-area">
（写真と「12月11日に収容した猫」）＋直後の <div class="t-box2">（収容場所・種類・毛色・体格・性別・推定年齢・首輪・
その他の表）。今のレシピは img-area だけを行にし、行に「管理番号・収容日・収容場所」の語を求めていたので、行が 0 になり、
子がいるのに読めていなかった（掲載漏れ）。row_until で 2 つをまとめて 1 頭にする。
fixture は 12/13 に取った実ページと、Wayback 20260722 の 0 頭の日の同じページ（どちらも #main-nosub の中だけ）。
Wayback の版（2024-01〜2026-07 の 7 版）は全部 0 頭の日で、子のいる日の保存は無い。
"""

from pathlib import Path

from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

SLUG = "spec_city_toyonaka"
ENTRY = "https://www.city.toyonaka.osaka.jp/kurashi/pettp-inuneko/shuyou.html"   # レシピの url（台帳の url は案内の maigo.html）
DAY_1211 = "w006_spec_city_toyonaka_20261213.html"
ZERO_DAY = "w006_spec_city_toyonaka_zero_wb20260722.html"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(name: str):
    return collect_one(SOURCES[SLUG], FakeFetcher({ENTRY: _fx(name)}))


def test_both_animals_of_1211_are_read():
    c = _collect(DAY_1211)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert (len(c.result.animals), len(c.result.dropped)) == (2, 0)
    assert len({a["id"] for a in c.result.animals}) == 2


def test_cat_fields_come_from_its_own_table():
    c = _collect(DAY_1211)
    assert c.result is not None
    cat = c.result.animals[0]
    assert cat["species"] == "cat"
    assert (cat["breed"], cat["color"], cat["size"], cat["sex"], cat["age"]) == ("雑種", "黒白", "中", "オス", "6~7歳")   # 値はエンジンの NFKC で半角になる（～→~）
    assert cat["location"] == "豊中市長興寺南4丁目"
    assert cat["shelter_date"] == "12月11日"
    assert cat["note"] == "右耳カットあり、マイクロチップなし"
    assert cat["image_url"] is None   # 写真なしの日の no_image.gif は写真にしない


def test_cockatiel_is_kept_as_other_with_its_photo():
    c = _collect(DAY_1211)
    assert c.result is not None
    bird = c.result.animals[1]
    assert bird["species"] == "other"   # 見出し「12月11日に収容したインコ」。犬猫以外は「その他」で載せる
    assert (bird["breed"], bird["sex"], bird["age"]) == ("オカメインコ", "不明", "不明")
    assert bird["color"] == "ルチノー(羽毛:白、頭部:黄、頬:橙)"   # 全角のかっこ・コロンは NFKC で半角
    assert bird["location"] == "豊中市中桜塚5丁目" and bird["shelter_date"] == "12月11日"
    assert bird["note"] == "所有者明示なし"   # 下の案内（返還の手数料など）を取り込まない
    assert bird["image_url"] == "https://www.city.toyonaka.osaka.jp/kurashi/pettp-inuneko/shuyou.images/R81211inko.jpg"


def test_zero_day_is_still_confirmed_by_the_image_alt():
    c = _collect(ZERO_DAY)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


def test_zero_sentence_does_not_hold_on_the_day_with_animals():
    html = _fx(DAY_1211)
    assert "現在、掲載する情報はありません" not in html
    recipe = Recipe.load(ROOT / SOURCES[SLUG].recipe)
    doc = Doc(url=ENTRY, html=html, soup=BeautifulSoup(html, "lxml"))
    assert empty_hits(recipe, [doc], [doc]) == []


# --- reviewer（12/13）の指摘 M1・M2 ----------------------------------------------------------
def _collect_html(html: str):
    return collect_one(SOURCES[SLUG], FakeFetcher({ENTRY: html}))


def test_species_comes_from_the_caption_not_the_remarks():
    """種別は見出し（「12月11日に収容した猫」）だけで決める。「その他」の欄の語（猫に襲われた等）では決めない（M2）。"""
    html = _fx(DAY_1211).replace("所有者明示なし", "猫に襲われた形跡あり").replace(
        "右耳カットあり、マイクロチップなし", "犬と一緒に保護")
    c = _collect_html(html)
    assert c.result is not None
    assert [a["species"] for a in c.result.animals] == ["cat", "other"]


def test_two_animals_without_photos_on_the_same_day_are_both_kept():
    """写真・管理番号・名前の無い子は ID が「収容日」だけになり、同じ日に収容した 2 頭目が「同じ ID」で消えていた（M1）。
    先に載った子の ID は変えず、ぶつかった子だけ場所や種類も足して ID を作る。"""
    html = _fx(DAY_1211).replace("shuyou.images/R81211inko.jpg", "shuyou.images/no_image.gif")
    c = _collect_html(html)
    assert c.status == "ok" and c.result is not None
    assert [a["breed"] for a in c.result.animals] == ["雑種", "オカメインコ"]
    assert [a["image_url"] for a in c.result.animals] == [None, None]
    ids = [a["id"] for a in c.result.animals]
    assert len(set(ids)) == 2
    assert ids[0] == _collect(DAY_1211).result.animals[0]["id"]   # 先に載った子の ID は変わらない
