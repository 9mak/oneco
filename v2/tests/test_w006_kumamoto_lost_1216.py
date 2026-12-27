"""W006 熊本市の迷子猫（city_kumamoto-2）の掲載漏れ 1 頭（2026-12-16・ネットワークなし）。

12/15 に載った記事「迷い猫を保護しました」の子は、市民の方が保護していて写真が無く、保護日が「◯月上旬」。
管理番号も無いので「写真も管理番号も収容日も個体ページも無い」で捨てられ、12/16 の収集は failed（AI 修復も直せなかった）。
記事が 1 頭 1 枚の個体ページなので、エンジンが辿った記事を個体ページとみなすようにした（test_engine_own_page_1216.py。
熊本市専用の分岐は無い）。
2026-12-27: 12/25 の市の返事で、この猫（市民の方が保護している子）は載せなくなった（test_w006_kumamoto_shimin_1227.py）。
写真も管理番号も無い子を記事の URL で拾う読み方は残るので、文をセンターのものに替えた形で確かめる。

fixture は 2026-12-16 07:57 の実ページ（script・style を落とした。一覧は記事が 1 件の日の、script で記事へ飛ばす版）。記事は作りだけ
実ページのままで、番号・日付・場所・特徴を作り物にした架空の記事（掲載を控えてほしいと言われた子の写しを置かない。2026-12-27）。
電話・メールは市の代表のもの。
"""

import re
from pathlib import Path

from collector.extract import make_id
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
CAT = "city_kumamoto-2"
ARTICLE = "https://www.city.kumamoto.jp/doubutuaigo/kiji00399002/index.html"
REDIRECT = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/detail.aspx?c_id=3&id=99002&class_set_id=23&class_id=3615"
CENTER, CITIZEN = "センターで保護しています", "市民の方が保護しています"
NAMES = ("w006_city_kumamoto-2_list_redirect_20261216.html", "w006_city_kumamoto-2_fictional_nophoto_20261216.html")


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect():
    html = _fx(NAMES[1])
    assert CITIZEN in html
    pages = {SOURCES[CAT].url: _fx(NAMES[0]), REDIRECT: html.replace(CITIZEN, CENTER)}
    return collect_one(SOURCES[CAT], FakeFetcher(pages, {REDIRECT: ARTICLE}))


def test_fixtures_are_the_redirect_day_and_have_no_private_contact():
    assert f"location.href='{REDIRECT}'" in _fx(NAMES[0])
    assert CITIZEN in _fx(NAMES[1])
    for name in NAMES:
        text = _fx(name)
        assert "<style" not in text
        assert not re.search(r"0[5789]0[-‐ー\s]?\d{4}[-‐ー\s]?\d{4}", text), name   # 携帯・IP 電話
        assert set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)) <= {"doubutsuaigo@city.kumamoto.lg.jp"}, name
        assert set(re.findall(r"0\d{1,3}-\d{2,4}-\d{4}", text)) <= {"096-380-2153", "096-380-2185"}, name


def test_the_cat_without_photo_and_exact_date_is_listed():
    c = _collect()
    assert c.status == "ok", c.error
    (a,) = c.result.animals
    assert a["species"] == "cat"
    assert (a["breed"], a["color"], a["sex"], a["age"]) == ("猫", "キジトラ", "不明", "2歳くらい")
    assert a["location"] == "熊本市見本区架空町2丁目"
    assert a["shelter_date"] == "2026年1月上旬"
    assert a["note"] == "鈴をつけている"
    assert a["image_url"] is None and not a.get("photo_withheld")
    assert a["source_url"] == ARTICLE
    assert a["id"] == make_id(SOURCES[CAT], None, {}, detail=ARTICLE)
    assert not c.result.dropped
