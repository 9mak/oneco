"""秋田県の収容犬情報（pref_akita-1）。2026-12-29 から、一覧に犬の記事ではない案内「飼い犬がいなくなったら！」が並んだ（ネットワークなし）。

案内だけの日は 0 頭、犬の記事が一緒に並んだ日はその子を読み、知らない記事が並んだ日は 0 頭にせず読めなかったことにする。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher, Page
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCE = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}["pref_akita-1"]
ARCHIVE = "https://www.pref.akita.lg.jp/pages/archive/"
GUIDE_URL, DOG_URL = f"{ARCHIVE}78", f"{ARCHIVE}101649"
END = '<div class="viewer-software-download"></div>'
TAIL = "</ul><!-- /archive -->"

GUIDE = (GUIDE_URL, "飼い犬がいなくなったら！", "2026-12-29")
DOG = (DOG_URL, "収容犬一覧（動物愛護センター県南支所（大仙保健所内）管内）　", "2026-12-25")


class Recorder(FakeFetcher):
    """開いた URL を残す。"""

    def __init__(self, pages: dict[str, str | bytes]) -> None:
        super().__init__(pages)
        self.opened: list[str] = []

    def get(self, url: str, encoding: str | None = None) -> Page:
        self.opened.append(url)
        return super().get(url, encoding)


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _list(*articles: tuple[str, str, str]) -> str:
    """2026-11-07 の一覧（記事なし）に、2026-12-30 の実ページと同じ形で記事を並べる。"""
    items = "".join(f'<li class="c-list__item"><a href="{url}" class="p-featured-list__text">{title}</a>'
                    f'&nbsp;[<time datetime="{day}">{day}</time>]</li>' for url, title, day in articles)
    html = _fx("w006_pref_akita-1_zero_20261107.html")
    if html.count(END) != 1:
        raise ValueError("保存ページの形が変わった")
    return html.replace(END, f'<!-- archive --><ul class="c-list--archive">{items}{TAIL}{END}')


GUIDE_PAGE = ('<html><body><div class="page-body"><p>もし、飼い犬が行方不明になったら、直ちにお近くの動物愛護センターにお問い合わせください。</p>'
              '<table><tr><th>相談窓口</th><th>電話番号</th></tr><tr><td>動物愛護センター</td><td>018-827-5051</td></tr></table></div></body></html>')


def _collect(list_html: str, **children: str) -> tuple[Collected, list[str]]:
    fetcher = Recorder({SOURCE.url: list_html, GUIDE_URL: GUIDE_PAGE, **{f"{ARCHIVE}{k[1:]}": v for k, v in children.items()}})
    return collect_one(SOURCE, fetcher), fetcher.opened


@pytest.mark.parametrize("title", [GUIDE[1], "愛犬がいなくなったら（年末年始の連絡先）"])
def test_day_with_only_the_guide_article_is_zero(title: str) -> None:
    c, opened = _collect(_list((GUIDE_URL, title, "2026-12-29")))
    assert (c.status, c.error) == ("empty", None)
    assert opened == [SOURCE.url]


@pytest.mark.parametrize("articles", [(GUIDE, DOG), (DOG, GUIDE)])
def test_dog_article_next_to_the_guide_is_read(articles: tuple[tuple[str, str, str], ...]) -> None:
    page = _list(*articles)
    kid = _fx("w006_pref_akita-1_child_wb20210303.html")
    c, opened = _collect(page, _101649=kid)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [(a["location"], a["breed"], a["sex"]) for a in c.result.animals] == [("大館市花岡町", "柴犬", "オス")]
    assert opened == [SOURCE.url, DOG_URL]
    docs = [Doc(url=u, html=h, soup=BeautifulSoup(h, "lxml")) for u, h in ((SOURCE.url, page), (DOG_URL, kid))]
    assert empty_hits(Recipe.load(ROOT / "recipes" / "pref_akita-1.yaml"), docs, docs[1:]) == []


NEW, PDF = f"{ARCHIVE}101700", "https://www.pref.akita.lg.jp/uploads/public/dogs.pdf"


@pytest.mark.parametrize("page", [
    _list((NEW, "迷い犬を保護しています", "2026-12-30")),
    _list(GUIDE, (NEW, "迷い犬を保護しています", "2026-12-30")),
    _list(GUIDE, (NEW, "飼い犬がいなくなったら！保護した犬はこちら", "2026-12-30")),
    _list(GUIDE, (f"{ARCHIVE}178", "迷い犬を保護しています", "2026-12-30")),
    _list(GUIDE, (PDF, "収容犬一覧（PDF）", "2026-12-30")),
    _list(GUIDE).replace(f"</li>{TAIL}", f'<a href="{PDF}">収容犬一覧（PDF）</a></li>{TAIL}'),
    _list(GUIDE).replace(TAIL, f"<li>柴犬 オス（大仙市で保護）</li>{TAIL}"),
    _list(GUIDE).replace(END, f"<table><tr><td>柴犬 オス</td></tr></table>{END}"),
    _list(),
], ids=["unknown", "guide+unknown", "guide_words_elsewhere", "url_ending_78", "pdf", "pdf_in_guide_item", "text_item", "table", "empty_list"])
def test_list_with_anything_but_the_guide_is_never_zero(page: str) -> None:
    kid = '<html><body><div class="page-body"><p>柴犬 オス 12月30日 大仙市</p></div></body></html>'
    c, _ = _collect(page, _101700=kid, _178=kid)
    assert c.status == "failed"
