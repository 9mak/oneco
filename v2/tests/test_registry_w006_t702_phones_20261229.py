"""掲載元のページに書いてある電話と所在地を、台帳とサイトに戻す（W006 T702）。

2026-10-18（T628）に、掲載元のページで確かめられない電話と所在地を台帳から外した。そのうち次の掲載元は、いまのページに書いてある。
- 茨城県の 3 ページ: ページの下の「このページに関するお問い合わせ」に動物指導センターの番号がある（10/18 には県庁の代表番号しか無かった）
- 岡山市（保護動物情報）: 入口の一覧には無く、その先の保護犬・保護猫の一覧のページにある
- 島根県松江保健所: 収容の一覧のページに「保護・収容動物についてのお問い合わせ先 動物愛護推進課」の番号がある。10/18 は、同じ番号の行をまとめて
  1 行目のページだけで確かめたので、番号のあるページを見ていなかった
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
MATSUE = ("0852-61-8875", "〒690-0011 島根県松江市東津田町1741-3（いきいきプラザ島根３階）")
IBARAKI_URL = "https://www.pref.ibaraki.jp/hokenfukushi/doshise/"
MATSUE_URL = "https://www.pref.shimane.lg.jp/infra/nature/animal/matsue_hoken/doubutu/hogozyouhou_kakobunn/syuyouari.html"

ROWS = {
    "pref_ibaraki_pdf-1": (IBARAKI, IBARAKI_URL + "hogo/syuuyou.html", "w006_pref_ibaraki_pdf-1_inquiry_20261229.html"),
    "pref_ibaraki_pdf-2": (IBARAKI, IBARAKI_URL + "hogo/kouji.html", "t631_pref_ibaraki_pdf-2_entry_children_20261106.html"),
    "pref_ibaraki_pdf-3": (IBARAKI, IBARAKI_URL + "kanri/20190418.html", "t631_pref_ibaraki_pdf-3_entry_children_20261106.html"),
    "city_okayama": (OKAYAMA, "https://www.city.okayama.jp/kurashi/0000016464.html", "w006_t653_city_okayama_list_20261124.html"),
    "pref_shimane": (MATSUE, MATSUE_URL, "t521_shimane-2_20261005.html"),
    "pref_shimane-2": (MATSUE, MATSUE_URL, "t521_shimane-2_20261005.html"),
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
    pages[rows[1].url] = "<html><body>所在地: 〒700-8546 岡山市北区鹿田町一丁目1番1号 電話: 086-803-1259</body></html>"
    res = vr.run(rows, _fetch(pages), workers=1)
    assert {(vr.classify(r), r.phone_url) for r in res.values()} == {("match", rows[1].url)}


def test_matsue_group_is_checked_on_the_page_that_states_the_number() -> None:
    """松江保健所の 1 行目（いまの一覧）には代表番号しか無い。動物愛護推進課の番号がある 2 行目のページで確かめる。"""
    rows = [SOURCES[k] for k in ("pref_shimane", "pref_shimane-2")]
    assert len({(s.municipality, s.phone, s.address) for s in rows}) == 1 and rows[1].url == MATSUE_URL
    pages = {rows[0].url: "<html><body>〒690-0011 島根県松江市東津田町1741-3 TEL 0852-23-1313(代表)</body></html>",
             rows[1].url: (FIX / "t521_shimane-2_20261005.html").read_text(encoding="utf-8")}
    res = vr.run(rows, _fetch(pages), workers=1)
    assert {(vr.classify(r), r.phone_url) for r in res.values()} == {("match", MATSUE_URL)}


def test_row_with_only_the_address_on_its_own_page_is_not_chosen() -> None:
    """自分のページに所在地しか無い行は選ばない。電話と所在地の両方を自分のページで確かめてある行を選ぶ。"""
    a, b = (SOURCES[k] for k in ("city_okayama-2", "city_okayama-3"))
    a = dataclasses.replace(a, verified_phone_url="https://example.jp/other", verified_address_url=a.url)
    b = dataclasses.replace(b, verified_phone_url=b.url, verified_address_url=b.url)
    stated = "<html><body>086-803-1259 〒700-8546 岡山市北区鹿田町一丁目1番1号</body></html>"
    res = vr.run([a, b], _fetch({a.url: "<html><body>〒700-8546 岡山市北区鹿田町一丁目1番1号</body></html>", b.url: stated}), workers=1)
    assert {(vr.classify(r), r.phone_url) for r in res.values()} == {("match", b.url)}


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


AOMORI_CELL = "動物愛護センター十和田市駐在<BR>TEL: 0176-23-9511"


@pytest.mark.parametrize(("cell", "note", "phone"), [
    (AOMORI_CELL, "黒色首輪、赤いワイヤーリード付", "0176-23-9511"),                                   # 12/29 までの書き方
    ("動物愛護センター十和田市駐在<BR>FAX: 0176-23-9512<BR>TEL: 0176-23-9511", "黒色首輪", "0176-23-9511"),   # FAX が先に書いてある日
    ("", "首輪に 0176-00-0000 の札", None),                                                          # 連絡先が空の日に、特徴の欄の番号を出さない
])
def test_aomori_dog_has_the_phone_of_the_office_that_keeps_it(cell: str, note: str, phone: str | None) -> None:
    s = SOURCES["aomori_animal"]
    assert s.phone is None and s.address is None   # 駐在ごとに番号が違うので、台帳には書かない
    text = (FIX / "w006c_aomori_animal_20261107.html").read_text(encoding="utf-8")
    assert text.count(AOMORI_CELL) == 1 and text.count("黒色首輪、赤いワイヤーリード付") == 1
    text = text.replace(AOMORI_CELL, cell).replace("黒色首輪、赤いワイヤーリード付", note)
    c = collect_one(s, FakeFetcher({s.url: text}))
    assert c.status == "ok" and c.result is not None
    (a,) = c.result.animals
    assert a["phone"] == phone and a["breed"] == "雑種"
