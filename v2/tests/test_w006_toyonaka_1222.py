"""W006 2026-12-22 の通知の直し: 豊中市（迷子犬猫）spec_city_toyonaka が「0 頭で empty_text も無い（行 1・捨てた 1）」（ネットワークなし）。

12/21 に収容した猫の見出しが「令和8年12月21に収容した猫」で、「日」が無く、元号の年が付いていた。収容日の regex は
「(\\d+月\\d+日)に収容した」で「日」を求めていたので収容日が取れず、写真（no_image.gif）も管理番号も無いこの子は
ID を作れずに捨てられていた（掲載漏れ）。元号の年と「日」を任意にする。
fixture は 12/22 に取った実ページ（#main-nosub の中だけ。12/13 の fixture と同じ切り方）。
"""

import importlib.util
from datetime import date
from pathlib import Path

from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

SLUG = "spec_city_toyonaka"
ENTRY = "https://www.city.toyonaka.osaka.jp/kurashi/pettp-inuneko/shuyou.html"


def _collect(name: str):
    return collect_one(SOURCES[SLUG], FakeFetcher({ENTRY: (FIX / name).read_text(encoding="utf-8")}))


def _build():
    spec = importlib.util.spec_from_file_location("oneco_site_build_toyonaka_1222", ROOT / "site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_cat_of_1221_without_day_mark_is_read():
    c = _collect("w006_spec_city_toyonaka_20261222.html")
    assert c.status == "ok", c.error
    assert c.result is not None
    assert (len(c.result.animals), len(c.result.dropped)) == (1, 0)
    cat = c.result.animals[0]
    assert cat["species"] == "cat"
    assert cat["shelter_date"] == "令和8年12月21"
    assert (cat["breed"], cat["color"], cat["size"], cat["location"]) == ("雑種", "キジ白", "中", "豊中市上野西2丁目")
    assert cat["image_url"] is None


def test_site_shows_and_sorts_that_date():
    b = _build()
    assert b.norm_date("令和8年12月21") == "2026年12月21日"
    assert b.parse_shelter_date("令和8年12月21", date(2026, 12, 22)) == date(2026, 12, 21)


def test_day_of_1211_still_reads_the_same():
    c = _collect("w006_spec_city_toyonaka_20261213.html")
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["shelter_date"] for a in c.result.animals] == ["12月11日", "12月11日"]
