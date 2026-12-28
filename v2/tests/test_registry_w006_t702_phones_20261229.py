"""掲載元のページに書いてある電話と所在地を、台帳とサイトに戻す（W006 T702）。

2026-10-18（T628）に、掲載元のページで確かめられない電話と所在地を台帳から外した。そのうち次の掲載元は、いまのページに書いてある。
- 茨城県の 3 ページ: ページの下の「このページに関するお問い合わせ」に動物指導センターの番号がある（10/18 には県庁の代表番号しか無かった）
- 岡山市（保護動物情報）: 入口の一覧には無く、その先の保護犬・保護猫の一覧のページにある
- 島根県松江保健所: 外した番号（動物愛護推進課）は無いが、保健所の代表番号がある
- 青森県動物愛護センター: 子ごとの「連絡先」の欄に、預かっている駐在の番号がある
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ops"))

import verify_registry as vr
from collector.fetch import FakeFetcher
from collector.registry import Source, load_sources
from collector.run import collect_one

FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES: dict[str, Source] = {s.slug: s for s in load_sources()}

IBARAKI = ("0296-72-1200", "〒309-1606 茨城県笠間市日沢47")
OKAYAMA = ("086-803-1259", "〒700-8546 岡山市北区鹿田町一丁目1番1号")
MATSUE = ("0852-23-1313", "〒690-0011 島根県松江市東津田町1741-3（いきいきプラザ島根３階）")
IBARAKI_URL = "https://www.pref.ibaraki.jp/hokenfukushi/doshise/"
MATSUE_URL = "https://www.pref.shimane.lg.jp/infra/nature/animal/matsue_hoken/doubutu/"

ROWS = {
    "pref_ibaraki_pdf-1": (IBARAKI, IBARAKI_URL + "hogo/syuuyou.html", "w006_pref_ibaraki_pdf-1_inquiry_20261229.html"),
    "pref_ibaraki_pdf-2": (IBARAKI, IBARAKI_URL + "hogo/kouji.html", "t631_pref_ibaraki_pdf-2_entry_children_20261106.html"),
    "pref_ibaraki_pdf-3": (IBARAKI, IBARAKI_URL + "kanri/20190418.html", "t631_pref_ibaraki_pdf-3_entry_children_20261106.html"),
    "city_okayama": (OKAYAMA, "https://www.city.okayama.jp/kurashi/0000016464.html", "w006_t653_city_okayama_list_20261124.html"),
    "pref_shimane": (MATSUE, MATSUE_URL, "t521_shimane-2_20261005.html"),
    "pref_shimane-2": (MATSUE, MATSUE_URL + "hogozyouhou_kakobunn/syuyouari.html", "t521_shimane-2_20261005.html"),
}


def _fetch(pages: dict[str, str]) -> vr.Fetch:
    def fetch(url: str) -> vr.Fetched:
        if url in pages:
            return vr.Fetched(url=url, html=pages[url], error=None)
        return vr.Fetched(url=url, html=None, error="HTTP 404")

    return fetch


@pytest.mark.parametrize("slug", ROWS)
def test_registry_has_the_phone_and_address_written_on_the_source_page(slug: str) -> None:
    (phone, address), url, fixture = ROWS[slug]
    s = SOURCES[slug]
    assert (s.phone, s.address) == (phone, address)
    assert (s.verified_phone_url, s.verified_address_url, s.verified_at) == (url, url, "2026-12-29")
    g = vr.verify_group(_fetch({url: (FIX / fixture).read_text(encoding="utf-8")}), url, s.phone, s.address)
    assert g.phone_found and g.address_found and g.address_match == "full", g.reason


def test_okayama_group_is_checked_on_the_page_that_states_the_number() -> None:
    """岡山市の 3 行は同じ番号なので、次の突合では 1 組になる。番号の無い入口の一覧ではなく、番号のある譲渡のページで確かめる。"""
    rows = [SOURCES[k] for k in ("city_okayama", "city_okayama-2", "city_okayama-3")]
    assert len({(s.municipality, s.phone, s.address) for s in rows}) == 1
    pages = {s.url: "<html><body>電話: 086-803-1000（代表）</body></html>" for s in rows}
    stated = "<html><body>所在地: 〒700-8546 岡山市北区鹿田町一丁目1番1号 電話: 086-803-1259</body></html>"
    pages[rows[1].url] = stated
    res = vr.run(rows, _fetch(pages), workers=1)
    assert {vr.classify(r) for r in res.values()} == {"match"}


def test_group_without_its_own_page_is_checked_on_the_first_row() -> None:
    """番号を自分のページに持つ行が無い組は、これまでどおり 1 行目のページで確かめる。"""
    rows = [dataclasses.replace(SOURCES[k], verified_phone_url=None, verified_address_url=None)
            for k in ("city_okayama-2", "city_okayama-3")]
    calls: list[str] = []
    pages = {rows[0].url: "<html><body>086-803-1259 〒700-8546 岡山市北区鹿田町一丁目1番1号</body></html>"}

    def fetch(url: str) -> vr.Fetched:
        calls.append(url)
        return _fetch(pages)(url)

    res = vr.run(rows, fetch, workers=1)
    assert calls == [rows[0].url] and {vr.classify(r) for r in res.values()} == {"match"}


def test_aomori_dog_has_the_phone_of_the_office_that_keeps_it() -> None:
    s = SOURCES["aomori_animal"]
    assert s.phone is None and s.address is None   # 駐在ごとに番号が違うので、台帳には書かない
    text = (FIX / "w006c_aomori_animal_20261107.html").read_text(encoding="utf-8")
    c = collect_one(s, FakeFetcher({s.url: text}))
    assert c.status == "ok" and c.result is not None
    (a,) = c.result.animals
    assert a["phone"] == "0176-23-9511"
    assert a["note"] == "黒色首輪、赤いワイヤーリード付"
