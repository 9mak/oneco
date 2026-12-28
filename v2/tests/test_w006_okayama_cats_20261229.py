"""岡山市の「保護猫情報一覧」のページに直接載る猫を読む（city_okayama。W006 T690。ネットワークなし）。

2026-12-28 に、保護猫が個別の記事ではなく一覧のページの表（1 頭 = 1 つの表）に載った。レシピはこのページを読んでいなかった。
11/07 にこのページを読まないと決めたのは、個別記事が消えた後も番号だけが残り、いない猫を載せうるため（PR #106）。今回も番号だけの行は読まず、
1 頭分の表がある猫だけを、表に書いてある掲載期限の日まで載せる。
同じ日に「保護犬情報一覧」の表に中身の無い行が 1 つ残り、掲載期限の読めない犬がいると数えて 0 頭と確定できなかった。
"""

from datetime import date
from pathlib import Path

import pytest
from collector import extract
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


@pytest.fixture(autouse=True)
def _on_the_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "_today", lambda: date(2026, 12, 29))


def _photo(animal: dict[str, object]) -> str:
    return str(animal["image_url"]).rsplit("/", 1)[-1]


OKA = SOURCES["city_okayama"]
OKA_LIST_URL, OKA_CATS_URL, ARTICLE_URL = (f"https://www.city.okayama.jp/kurashi/{n}.html" for n in ("0000016464", "0000085613", "0000060648"))
OKA_CATS = _fx("w006_city_okayama_cats_20261229.html")
OKA_BLANK_LIST = _fx("w006_city_okayama_list_blankrow_20261229.html")   # 「現在、抑留期間中の犬はいません。」と、中身の無い行が 1 つ
CAT_TABLE = OKA_CATS[OKA_CATS.index('<div class="mol_tableblock'):OKA_CATS.index('<div class="mol_imageblock')]
CAT_PHOTO = OKA_CATS[OKA_CATS.index('<div class="mol_imageblock'):OKA_CATS.rindex("</div>")]
NO_CATS = _fx("w006_city_okayama_cats_none_20261229.html")


SAYS_NO_DOG, SAYS_NO_CAT = "現在、抑留期間中の犬はいません", "現在、抑留期間中の猫はいません"
LIVE_DOG_LIST = _fx("w006_t653_city_okayama_list_20261124.html").replace("令和8年11月27日", "令和30年1月1日")   # 掲載期限が先の犬が 2 頭
EXPIRED_DOG_LIST = LIVE_DOG_LIST.replace("令和30年1月1日", "令和8年11月1日")


def _okayama(cats: str, dogs: str = OKA_BLANK_LIST, article: str = "", article_page: str = "") -> Collected:
    index = _swap(_fx("w006_city_okayama_index_20261229.html"), '<ul class="category_end">', f'<ul class="category_end">{f"<li>{article}</li>" if article else ""}')
    return collect_one(OKA, FakeFetcher({OKA.url: index, OKA_LIST_URL: dogs, OKA_CATS_URL: cats, ARTICLE_URL: article_page}))


def test_okayama_cat_on_the_list_page_is_read() -> None:
    c = _okayama(OKA_CATS)
    assert c.status == "ok", c.error
    (a,) = _animals(c)
    assert (a["management_no"], a["species"], a["breed"], a["sex"], a["color"], a["age"]) == ("1N2026051", "cat", "雑種", "オス", "キジ白", "成猫")
    assert (a["shelter_date"], a["location"], a["source_url"]) == ("令和8年12月22日", "南区北浦", OKA_CATS_URL)
    assert str(a["image_url"]).endswith("/cmsfiles/contents/0000085/85613/IMG_4095.JPG")


def test_okayama_cat_is_listed_until_its_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    # 掲載期限は令和9年1月5日。期限の日までは載せ、過ぎたら、ページに残っていても載せず 0 頭と読む（読めなかった扱いにして毎日通知しない）
    for day, status, count in ((5, "ok", 1), (6, "empty", 0)):
        monkeypatch.setattr(extract, "_today", lambda day=day: date(2027, 1, day))
        c = _okayama(OKA_CATS, EXPIRED_DOG_LIST)
        assert (c.status, len(_animals(c))) == (status, count), (day, c.error)


def test_okayama_dog_article_is_listed_as_long_as_the_city_shows_it(monkeypatch: pytest.MonkeyPatch) -> None:
    # 個別記事は期限のころに消えるので、これまでどおり期限では外さない（1D2026065 は期限の 3 日後まで載っていた）
    monkeypatch.setattr(extract, "_today", lambda: date(2026, 11, 30))
    c = _okayama(NO_CATS, article='<a href="./../0000060648.html">1D2026080保護犬個別情報</a>', article_page=_fx("w006_t653_city_okayama_dog_1D2026080_20261124.html"))
    assert [a["management_no"] for a in _animals(c)] == ["1D2026080"]


@pytest.mark.parametrize(("old", "new"), [("掲載期限", "掲載の期限日"), ("令和9年1月5日", "未定")])
def test_okayama_cat_with_an_unreadable_deadline_is_never_a_zero(old: str, new: str) -> None:
    assert _okayama(_swap(OKA_CATS, old, new), EXPIRED_DOG_LIST).status not in ("empty",)


def test_okayama_number_left_on_the_cat_page_is_not_a_cat() -> None:
    # 11/07 の実物。個別記事が消えた後も、番号 1N2026046 だけが箇条書きで残っていた
    page = _fx("w006_city_okayama_cats_number_20261107.html")
    assert "<li>1N2026046</li>" in page
    c = _okayama(page, article='<a href="./../0000060648.html">1D2026080保護犬個別情報</a>', article_page=_fx("w006_t653_city_okayama_dog_1D2026080_20261124.html"))
    assert [a["management_no"] for a in _animals(c)] == ["1D2026080"]


def test_okayama_notice_of_a_cats_death_is_not_listed() -> None:
    # 個別記事では題名に「（負傷により死亡）」と付いた。一覧の表では caption に付くとみて、同じように載せない
    assert _animals(_okayama(_swap(OKA_CATS, "<caption>1N2026051</caption>", "<caption>1N2026051（負傷により死亡）</caption>"))) == []


@pytest.mark.parametrize("size", ["medium", "defaultimgsize"])
def test_okayama_photo_is_found_whatever_its_display_size(size: str) -> None:
    # 岡山市のページの写真には、表示の大きさが 2 通りある（2025-01 の犬の記事の 2 枚目が defaultimgsize）
    (a,) = _animals(_okayama(OKA_CATS.replace("mol_imageblock_img_medium", f"mol_imageblock_img_{size}")))
    assert _photo(a) == "IMG_4095.JPG"


def test_okayama_each_cat_gets_only_its_own_photo() -> None:
    def cat(no: str, photo: str | None) -> str:
        return CAT_TABLE.replace("1N2026051", no) + (CAT_PHOTO.replace("1N2026051", no).replace("IMG_4095", photo) if photo else "")

    for cats in (cat("1N2026061", None) + cat("1N2026062", "IMG_2"), cat("1N2026062", "IMG_2") + cat("1N2026061", None)):
        c = _okayama(OKA_CATS.replace(CAT_TABLE, cats).replace(CAT_PHOTO, ""))
        assert {a["management_no"]: _photo(a) for a in _animals(c)} == {"1N2026061": "None", "1N2026062": "IMG_2.JPG"}


def test_okayama_day_when_both_lists_say_none_is_a_zero() -> None:
    # 犬の一覧の表に中身の無い行が残っていても、2 つの一覧が両方「いません」と書いた日は 0 頭
    c = _okayama(NO_CATS)
    assert (c.status, c.error) == ("empty", None)


@pytest.mark.parametrize(("cats", "dogs"), [
    (NO_CATS.replace(SAYS_NO_CAT, "準備中"), OKA_BLANK_LIST), (NO_CATS, OKA_BLANK_LIST.replace(SAYS_NO_DOG, "")), (NO_CATS, LIVE_DOG_LIST),
    (NO_CATS.replace(SAYS_NO_CAT, "現在、保護猫はいません"), LIVE_DOG_LIST)], ids=["犬だけがいないと書いた", "猫だけがいないと書いた", "犬の一覧に期限が先の犬", "同じで、猫の文が別の言い方"])
def test_okayama_one_list_saying_none_is_not_a_zero(cats: str, dogs: str) -> None:
    assert _okayama(cats, dogs).status == "failed"


@pytest.mark.parametrize(("notice", "dogs", "status"), [
    ("現在、保護犬はいません", EXPIRED_DOG_LIST, "empty"), ("現在、保護犬はいません", LIVE_DOG_LIST, "failed"), ("現在、保護猫はいません", LIVE_DOG_LIST, "failed"),
    ("飼い主さんはいませんか", EXPIRED_DOG_LIST, "failed")])
def test_okayama_notice_article_does_not_hide_a_dog(notice: str, dogs: str, status: str) -> None:
    # 入口の一覧に「現在、保護犬はいません」のお知らせが出る日がある。お知らせだけで 0 頭とせず、犬の一覧の表も見る
    assert _okayama(NO_CATS.replace(SAYS_NO_CAT, ""), dogs, article=f'<a href="./../0000099999.html">{notice}</a>').status == status


def test_okayama_cat_that_cannot_be_read_is_not_a_zero() -> None:
    assert _okayama(_swap(OKA_CATS, "保護日", "収容した日")).status == "failed"


def test_okayama_dog_article_and_cat_on_the_list_are_both_read() -> None:
    # 犬は個別記事、猫は一覧ページ。種別はどちらもページの h1 から、写真はどちらも個体番号で決まる
    c = _okayama(OKA_CATS, article='<a href="./../0000060648.html">1D2026080保護犬個別情報</a>', article_page=_fx("w006_t653_city_okayama_dog_1D2026080_20261124.html"))
    assert c.status == "ok", c.error
    assert [(a["management_no"], a["species"], _photo(a)) for a in _animals(c)] == [("1D2026080", "dog", "IMG_3987.JPG"), ("1N2026051", "cat", "IMG_4095.JPG")]


def test_okayama_cat_with_both_an_article_and_a_list_entry_is_listed_once() -> None:
    article = f"<html><body><h1>1N2026051保護猫個別情報</h1>{CAT_TABLE}{CAT_PHOTO.replace('IMG_4095', 'IMG_4096')}</body></html>"
    c = _okayama(OKA_CATS, article='<a href="./../0000060648.html">1N2026051保護猫個別情報</a>', article_page=article)
    assert c.status == "ok", c.error
    assert [(a["management_no"], _photo(a)) for a in _animals(c)] == [("1N2026051", "IMG_4096.JPG")]
