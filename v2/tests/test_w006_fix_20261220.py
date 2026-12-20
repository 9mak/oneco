"""W006 2026-12-20 の通知の直し（ネットワークなし）。

熊本市（迷子犬一覧）city_kumamoto-1: 12/20 の収集で「HTTP 404: …/kiji00373906/index.html」（failed）。
  一覧（全 4 件）に、消えた記事 kiji00373906（11/18 保護）へのリンクが残っていた。残りの 3 記事は読める。
  子の 404 が 1 本あるだけで掲載元の全部が読めなくなるので、follow_all に skip_errors を付け、
  404・410 の子だけ捨てて残りの子を読む（docs/RECIPE.md。群馬県・岐阜県と同じ指定）。
  捨てた子は trace（report.json の skipped）に残る。
  辿った子が全部消えた日と、子がサーバーエラー（5xx）の日は、今までどおり failed で通知される。
  夜の AI 修復が書いた案も、同じ指定（skip_errors）を足すものだった。
fixture は script・style を落とした 12/20 の実ページ（一覧と、読める 3 記事）。電話・メールは市のセンターのもの。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "city_kumamoto-1"
BASE = "https://www.city.kumamoto.jp/doubutuaigo/"
LIVE = ("374098", "374101", "374061")  # 12/20 に読める 3 記事
GONE = "373906"  # 一覧にリンクだけ残っている、消えた記事


def _url(n: str) -> str:
    return f"{BASE}kiji00{n}/index.html"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _pages(live: tuple[str, ...] = LIVE) -> dict[str, str | bytes]:
    pages: dict[str, str | bytes] = {SOURCES[SLUG].url: _fx("w006_city_kumamoto-1_list_20261220.html")}
    for n in live:
        pages[_url(n)] = _fx(f"w006_city_kumamoto-1_kiji00{n}_20261220.html")
    return pages


def _collect(pages: dict[str, str | bytes], status: dict[str, int]) -> Collected:
    return collect_one(SOURCES[SLUG], FakeFetcher(pages, status=status))


def test_fixture_list_links_four_articles_including_the_gone_one():
    html = _fx("w006_city_kumamoto-1_list_20261220.html")
    assert "全4件" in html
    for n in (*LIVE, GONE):
        assert _url(n) in html, n


@pytest.mark.parametrize("code", [404, 410])
def test_gone_child_is_skipped_and_the_other_three_dogs_are_read(code: int):
    c = _collect(_pages(), {_url(GONE): code})
    assert c.status == "ok", c.error
    by_no = {a["source_url"].split("kiji00")[1][:6]: a for a in c.result.animals}
    assert sorted(by_no) == sorted(LIVE)
    assert len(c.result.animals) == 3
    # 捨てた子は trace に残る（run が report.json の skipped に写す）
    assert [t for t in c.trace if t.startswith("skip ")] == [f"skip {_url(GONE)}: HTTP {code}: {_url(GONE)}"]
    # 読める子の中身は今までどおり（センターで保護している子は写真も出す）
    lab = by_no["374098"]
    assert (lab["species"], lab["breed"], lab["sex"], lab["shelter_date"]) == ("dog", "ラブラドールレトリバー", "オス", "2026年12月2日")
    for n in LIVE:
        assert by_no[n]["image_url"].startswith(f"{BASE}kiji00{n}/"), n
        assert not by_no[n].get("photo_withheld"), n


@pytest.mark.parametrize("code", [404, 410])
def test_all_children_gone_still_fails(code: int):
    """辿った子が全部消えた日は、0 頭にも ok にもせず failed で通知する（一覧の作りが変わった・サイトの不調）。"""
    c = _collect(_pages(live=()), {_url(n): code for n in (*LIVE, GONE)})
    assert c.status == "failed"
    assert f"HTTP {code}" in (c.error or "")


@pytest.mark.parametrize("code", [500, 503])
def test_child_server_error_still_fails(code: int):
    """捨てるのは「ページが無い」（404・410）の子だけ。サーバーエラーの子は捨てず、掲載元ごと failed にする。"""
    c = _collect(_pages(), {_url(GONE): code})
    assert c.status == "failed"
    assert f"HTTP {code}" in (c.error or "")


def test_no_gone_child_reads_all_listed_dogs():
    """消えた記事が無い日（一覧の 4 件が全部読める）は、4 頭とも読む。"""
    pages = _pages()
    pages[_url(GONE)] = _fx("w006_city_kumamoto-1_kiji00373906_20261202.html")
    c = _collect(pages, {})
    assert c.status == "ok", c.error
    assert sorted(a["source_url"] for a in c.result.animals) == sorted(_url(n) for n in (*LIVE, GONE))
