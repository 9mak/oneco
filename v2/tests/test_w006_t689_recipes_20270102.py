"""T689: 大阪府の猫の節の名前を note に出す・新着の印（new.gif）を写真にしない・町田市の場所を空白で切らない（2027-01-02・ネットワークなし）。"""

from pathlib import Path

import collector
from bs4 import BeautifulSoup
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(collector.__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _animals(slug: str, html: str) -> list[dict]:
    c = collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))
    assert c.status == "ok" and c.result is not None, c.error
    return c.result.animals


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_osaka_cat_in_the_care_section_says_so_in_note() -> None:
    # 2027-01-02 は「持続的なケアが必要な猫」の節に 2 頭いて、性別も年齢も note も空だった。11/17 の版では節に子がいないので、写真を 1 枚その節へ移して同じ形を作る
    soup = BeautifulSoup(_fx("w006_pref_osaka_joto-2_20261117.html"), "lxml")
    head = soup.select_one("#tmp_contents h3:-soup-contains('持続的なケアが必要な猫')")
    link = soup.select_one("#tmp_contents a[href$='.pdf']:has(> img)")
    assert head is not None and link is not None
    moved = link.img["src"]
    head.insert_after(link.extract())
    animals = _animals("pref_osaka_joto-2", str(soup))
    by = {a["image_url"].rsplit("/", 1)[-1]: a for a in animals}
    one = by[moved.rsplit("/", 1)[-1]]
    assert one["note"] == "持続的なケアが必要な猫(10歳齢以上の猫、または持病のある猫)"
    assert one["sex"] is None and one["age"] is None
    # 性別と年齢だけの節（「1歳齢以上の雄(オス)猫」「雌（メス）」）の子の note には、見出しを入れない
    assert len(animals) == 15 and [a["note"] for a in animals if a is not one] == [None] * 14
