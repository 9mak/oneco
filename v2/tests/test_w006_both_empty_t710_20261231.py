"""W006 T710（2026-12-31）: 犬の「いません」と猫の「いません」の片方だけで、0 頭にしない（ネットワークなし）。

宇都宮市（迷子犬・負傷猫）city_utsunomiya: 12/31 の audit_empty の通知（子がいた日の保存ページにも 0 頭の根拠が当たる）。
  犬が 1 頭いる日にも、猫の見出しは「負傷猫（現在収容中の猫はいません）」と出る。empty_text はどちらか 1 つで 0 頭にするので、
  犬の見出しの作りが変わって読めなくなった日に、犬がいるのに 0 頭と出る。
神戸市動物管理センター（収容動物）city_kobe: 同じ書き方の指定。12/31 の実ページ（0 頭の日）に、犬と猫の文が両方出ているのを見た。
どちらも、両方の文がそろった日だけ 0 頭にする（empty_text_all。docs/RECIPE.md「節が複数あるページ」）。
宇都宮市の 0 頭の日は、11/13 の実ページの見出しを、12/31 の猫の見出しと同じ書き方に変えた合成（実物は保存していない）。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
UTSUNOMIYA = (Path(__file__).resolve().parent / "fixtures" / "w006_city_utsunomiya_20261113.html").read_text(encoding="utf-8")


def _utsunomiya(dog: str | None = None, cat: str | None = None) -> str:
    """11/13 の実ページ（犬 1 頭・猫 1 頭）の見出しの、かっこの中を変える。"""
    html = UTSUNOMIYA
    for name, text in (("迷子犬", dog), ("負傷猫", cat)):
        head = html.index(f"<h2>{name}（") + len(f"<h2>{name}（")
        html = html[:head] + text + html[html.index("）</h2>", head):] if text is not None else html
    return html


def _kobe(dog: str = "<p>現在、収容した犬はいません。</p>", cat: str = "<p>現在、収容した猫はいません。</p>") -> str:
    return ('<html><body><div id="tmp_contents"><p>動物管理センターに収容した犬猫の情報を公開しています。</p>'
            f"<h2>収容犬一覧</h2>{dog}<h2>収容猫一覧</h2>{cat}<h2>問い合わせ連絡先等</h2></div></body></html>")


ROW = ("<tr><td>令和8年12月28日</td><td><img src='/images/1/dog.jpg'></td><td>柴犬</td><td>オス</td><td>茶</td><td>中</td><td>北区</td></tr>")
NO_DOG, NO_CAT = "現在収容中の犬はいません", "現在収容中の猫はいません"


def _status(slug: str, html: str) -> tuple[str, int]:
    c = collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))
    return c.status, len(c.result.animals) if c.result else 0


@pytest.mark.parametrize("slug, html", [("city_utsunomiya", _utsunomiya(NO_DOG, NO_CAT)), ("city_kobe", _kobe())])
def test_both_sentences_make_a_zero_day(slug, html):
    assert _status(slug, html) == ("empty", 0)


@pytest.mark.parametrize("slug, html", [("city_utsunomiya", _utsunomiya(cat=NO_CAT)), ("city_utsunomiya", _utsunomiya(dog=NO_DOG)),
                                        ("city_kobe", _kobe(dog=f"<table>{ROW}</table>"))])
def test_the_other_kind_is_still_read(slug, html):
    assert _status(slug, html) == ("ok", 1)


@pytest.mark.parametrize("slug, html", [
    ("city_utsunomiya", _utsunomiya("公開期間 令和9年1月11日", NO_CAT)), ("city_utsunomiya", _utsunomiya(NO_DOG, "公開期間 令和9年1月11日")),
    ("city_kobe", _kobe(dog="<dl><dt>収容日</dt><dd>令和8年12月28日</dd></dl>")), ("city_kobe", _kobe(cat="<dl><dt>収容日</dt><dd>令和8年12月28日</dd></dl>"))])
def test_one_sentence_alone_is_not_a_zero_day(slug, html):
    """子のいる側の作りが変わって読めなくなった日。もう片方の「いません」だけで 0 頭にしない（読めなかったと知らせる）。"""
    assert _status(slug, html)[0] == "failed"
