"""辿った先の 1 枚 = 1 頭のページを、その子の個体ページとみなす（W006 2026-12-16。ネットワークなし）。

熊本市の迷子猫（city_kumamoto-2）は、一覧から記事を 1 頭 1 枚で辿り、記事を丸ごと 1 行（rows: body）で読む。
写真が無く、保護日が「2026年12月上旬」（日付として読めない）、管理番号も無い子は、種類・毛色・性別・場所まで読めているのに
「写真も管理番号も収容日も個体ページも無い」で捨てていた（掲載漏れ）。この記事こそがその子の個体ページなので、
follow・follow_all で辿った文書を丸ごと 1 行で読むときは、その文書の URL を個体ページ（detail）とみなす。

- 種類・毛色・性別・年齢・大きさ・場所・備考のうち 2 つ以上が読める文書だけ（お知らせ・メニューのページを動物にしない。
  AI 修復の採用条件 a・c が「必須項目なしで捨てた行」で雛形や無関係な行を見つける仕組みも、これで今までどおり働く）
- 入口の文書（辿っていない）・文書の中の一部を行にしたもの（1 枚に何頭も並ぶ）は今までどおり
- ID は 写真 → 管理番号 → 個体ページ の順のまま。写真の無い子は文書の URL から作るので、保護日が後から「12月5日」のように
  書き直されても ID は変わらない
"""

from bs4 import BeautifulSoup
from collector.extract import build, make_id
from collector.recipe import Doc, Recipe
from collector.registry import Source

SRC = Source(slug="t", name="t", municipality="t", prefecture="熊本県", url="https://x.jp/list/", kind="stray", species="cat")
LIST = "https://x.jp/list/"
PAGE = "https://x.jp/kiji001/index.html"
RECIPE = {
    "rows": "body",
    "image": "table.photo img@src",
    "fields": {
        "breed": {"label": "種類"},
        "color": {"label": "毛色"},
        "sex": {"label": "性別"},
        "location": {"label": "保護場所"},
        "shelter_date": {"regex": "保護日[:：]\\s*(\\S+)"},
    },
}
NO_ANCHOR = "写真も管理番号も収容日も個体ページも無い"


def _table(**cells: str) -> str:
    return "<table>" + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in cells.items()) + "</table>"


def _cat(date: str = "2026年12月上旬", photo: str = "") -> str:
    return (f"<h1>迷い猫を保護しました</h1><p>保護日：{date}</p><p>市民の方が保護しています</p>{photo}"
            + _table(保護場所="中央区架空町1丁目", 種類="猫", 毛色="ベージュ", 性別="オス"))


def _doc(body: str, url: str = PAGE, parent: str | None = LIST) -> Doc:
    html = f"<html><head><title>t</title></head><body>{body}</body></html>"
    return Doc(url=url, html=html, soup=BeautifulSoup(html, "lxml"), parent_url=parent)


def _build(*docs: Doc, recipe: dict | None = None):
    return build(SRC, Recipe.from_dict(recipe or RECIPE), list(docs))


def test_a_followed_page_without_photo_or_date_is_kept_as_its_own_page():
    res = _build(_doc(_cat()))
    (a,) = res.animals
    assert (a["breed"], a["color"], a["sex"], a["location"]) == ("猫", "ベージュ", "オス", "中央区架空町1丁目")
    assert a["shelter_date"] == "2026年12月上旬"
    assert a["image_url"] is None and not a.get("photo_withheld")
    assert a["source_url"] == PAGE
    assert a["id"] == make_id(SRC, None, {"shelter_date": "2026年12月上旬"}, detail=PAGE)
    assert a["id"] in res.detail_ids   # AI 修復の採用条件 a（根拠のある子）にも数える
    assert not res.dropped


def test_the_id_does_not_change_when_the_exact_date_is_written_later():
    early = _build(_doc(_cat("2026年12月上旬"))).animals[0]["id"]
    exact = _build(_doc(_cat("2026年12月5日"))).animals[0]["id"]
    assert early == exact == make_id(SRC, None, {}, detail=PAGE)


def test_two_followed_pages_are_two_animals():
    res = _build(_doc(_cat()), _doc(_cat(), url="https://x.jp/kiji002/index.html"))
    assert [a["source_url"] for a in res.animals] == [PAGE, "https://x.jp/kiji002/index.html"]
    assert len({a["id"] for a in res.animals}) == 2


def test_a_followed_page_with_fewer_than_two_items_is_still_dropped():
    notice = _doc("<h1>年末年始の休業のお知らせ</h1><p>12月29日から1月3日まで休みます。</p>")
    one_item = _doc("<h1>迷い猫を保護しました</h1>" + _table(保護場所="中央区架空町1丁目"), url="https://x.jp/kiji003/index.html")
    res = _build(notice, one_item)
    assert res.animals == []
    assert [d.reason for d in res.dropped] == [NO_ANCHOR, NO_ANCHOR]


def test_the_entry_page_itself_is_not_its_own_page():
    res = _build(_doc(_cat(), url=LIST, parent=None))
    assert res.animals == []
    assert [d.reason for d in res.dropped] == [NO_ANCHOR]


def test_rows_inside_a_followed_page_are_not_the_page():
    many = {**RECIPE, "rows": "div.animal"}
    body = "".join(f'<div class="animal">{_cat()}</div>' for _ in range(2))
    res = _build(_doc(body), recipe=many)
    assert res.animals == []
    assert [d.reason for d in res.dropped] == [NO_ANCHOR, NO_ANCHOR]


def test_the_photo_still_decides_the_id():
    photo = '<table class="photo"><tr><td><img src="/img/cat001.jpg"></td></tr></table>'
    (a,) = _build(_doc(_cat(photo=photo))).animals
    assert a["image_url"] == "https://x.jp/img/cat001.jpg"
    assert a["id"] == make_id(SRC, "/img/cat001.jpg", {})
    assert a["source_url"] == PAGE
