"""岡山市の「保護猫情報一覧」のページに直接載る猫を読む（city_okayama。W006 T690。ネットワークなし）。

2026-12-28 に、保護猫が個別の記事ではなく一覧のページの表（1 頭 = 1 つの表）に載った。レシピはこのページを読んでいなかった。
同じ日に「保護犬情報一覧」の表に中身の無い行が 1 つ残り、掲載期限の読めない犬がいると数えて「読めなかった」になった。
"""

import re
from pathlib import Path

from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


def _animals(c: Collected) -> list[dict[str, object]]:
    assert c.result is not None
    return c.result.animals


OKA = SOURCES["city_okayama"]
OKA_LIST_URL, OKA_CATS_URL = (f"https://www.city.okayama.jp/kurashi/{n}.html" for n in ("0000016464", "0000085613"))
OKA_CATS = _fx("w006_city_okayama_cats_20261229.html")
OKA_BLANK_LIST = _fx("w006_city_okayama_list_blankrow_20261229.html")   # 「現在、抑留期間中の犬はいません。」と、中身の無い行が 1 つ
CAT_TABLE = OKA_CATS[OKA_CATS.index('<div class="mol_tableblock'):OKA_CATS.index('<div class="mol_imageblock')]
CAT_PHOTO = OKA_CATS[OKA_CATS.index('<div class="mol_imageblock'):OKA_CATS.rindex("</div>")]
NO_CATS = _fx("w006_city_okayama_cats_none_20261229.html")


FIRST_BLANK = OKA_BLANK_LIST[OKA_BLANK_LIST.index("<tr><td"):OKA_BLANK_LIST.index("</tr>", OKA_BLANK_LIST.index("<tr><td"))]


def _okayama(cats: str, dogs: str = OKA_BLANK_LIST) -> Collected:
    return collect_one(OKA, FakeFetcher({OKA.url: _fx("w006_city_okayama_index_20261229.html"), OKA_LIST_URL: dogs, OKA_CATS_URL: cats}))


def test_okayama_cat_on_the_list_page_is_read() -> None:
    c = _okayama(OKA_CATS)
    assert c.status == "ok", c.error
    (a,) = _animals(c)
    assert (a["management_no"], a["species"], a["breed"], a["sex"], a["color"], a["age"]) == ("1N2026051", "cat", "雑種", "オス", "キジ白", "成猫")
    assert (a["shelter_date"], a["location"], a["source_url"]) == ("令和8年12月22日", "南区北浦", OKA_CATS_URL)
    assert str(a["image_url"]).endswith("/cmsfiles/contents/0000085/85613/IMG_4095.JPG")


def test_okayama_each_cat_gets_only_its_own_photo() -> None:
    def cat(no: str, photo: str | None) -> str:
        return CAT_TABLE.replace("1N2026051", no) + (CAT_PHOTO.replace("1N2026051", no).replace("IMG_4095", photo) if photo else "")

    for cats in (cat("1N2026061", None) + cat("1N2026062", "IMG_2"), cat("1N2026062", "IMG_2") + cat("1N2026061", None)):
        c = _okayama(OKA_CATS.replace(CAT_TABLE, cats).replace(CAT_PHOTO, ""))
        assert {a["management_no"]: str(a["image_url"]).rsplit("/", 1)[-1] for a in _animals(c)} == {"1N2026061": "None", "1N2026062": "IMG_2.JPG"}


def test_okayama_blank_row_in_the_dog_table_is_not_a_dog() -> None:
    assert "現在、抑留期間中の犬はいません。" in OKA_BLANK_LIST
    c = _okayama(NO_CATS)
    assert (c.status, c.error) == ("empty", None)
    # 猫の表が、中身の無い雛形で残った日も同じ
    template = re.sub(r"<td>.*?</td>", "<td> </td>", CAT_TABLE).replace("1N2026051", "現在、抑留期間中の猫はいません。")
    c = _okayama(OKA_CATS.replace(CAT_TABLE, template).replace(CAT_PHOTO, ""))
    assert (c.status, c.error) == ("empty", None)


def test_okayama_half_filled_row_in_the_dog_table_is_not_a_zero() -> None:
    # 保護場所だけでも書いてあれば、期限が読めなくても子がいるとみなす
    assert _okayama(NO_CATS, _swap(OKA_BLANK_LIST, FIRST_BLANK, FIRST_BLANK.replace("<br/>", "北区", 1))).status == "failed"


def test_okayama_cat_that_cannot_be_read_is_not_a_zero() -> None:
    assert _okayama(_swap(OKA_CATS, "保護日", "収容した日")).status == "failed"


def test_okayama_dog_article_and_cat_on_the_list_are_both_read() -> None:
    # 犬は個別記事、猫は一覧ページ。種別はどちらもページの h1 から、写真はどちらも個体番号で決まる
    dog_url = "https://www.city.okayama.jp/kurashi/0000060648.html"
    index = _swap(_fx("w006_city_okayama_index_20261229.html"), '<ul class="category_end">', '<ul class="category_end"><li><a href="./../0000060648.html">1D2026080保護犬個別情報</a></li>')
    c = collect_one(OKA, FakeFetcher({OKA.url: index, dog_url: _fx("w006_t653_city_okayama_dog_1D2026080_20261124.html"), OKA_LIST_URL: OKA_BLANK_LIST, OKA_CATS_URL: OKA_CATS}))
    assert c.status == "ok", c.error
    assert [(a["management_no"], a["species"], str(a["image_url"]).rsplit("/", 1)[-1]) for a in _animals(c)] == [("1D2026080", "dog", "IMG_3987.JPG"), ("1N2026051", "cat", "IMG_4095.JPG")]
