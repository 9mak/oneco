"""写真・管理番号・個体ページの無い子の ID のぶつかり（W006 2026-12-13。豊中市のレビュー M1）。ネットワークなし。

ID は 写真 → 管理番号 → 個体ページ → 名前＋収容日 の順で作る。名前も無いページでは「収容日」だけになり、同じ日に収容した
別の子が「同じ ID の行が既にある」で捨てられていた（掲載漏れ）。先に載った子の ID は変えず、ぶつかった行だけ、場所・種類・
毛色・性別・体格・年齢も足して作る（写真を共有する子の救い〔埼玉 南支所〕と同じ考え）。項目まで同じ行は今までどおり捨てる。
"""

from bs4 import BeautifulSoup
from collector.extract import build, make_id
from collector.recipe import Doc, Recipe
from collector.registry import Source

SRC = Source(slug="t", name="t", municipality="t", prefecture="大阪府", url="https://x.jp/a/", kind="stray", species="mixed")
RECIPE = {
    "rows": "div.animal",
    "fields": {"shelter_date": {"label": "収容日"}, "location": {"label": "場所"}, "breed": {"label": "種類"}},
    "species": {"from": "text", "map": {"犬": "dog", "猫": "cat"}},
}


def _row(date: str, place: str, breed: str) -> str:
    return (f'<div class="animal"><table><tr><td>収容日</td><td>{date}</td></tr><tr><td>場所</td><td>{place}</td></tr>'
            f"<tr><td>種類</td><td>{breed}</td></tr></table></div>")


def _build(*rows: str):
    html = "<html><body>" + "".join(rows) + "</body></html>"
    return build(SRC, Recipe.from_dict(RECIPE), [Doc(url="https://x.jp/a/", html=html, soup=BeautifulSoup(html, "lxml"))])


def test_two_animals_of_the_same_day_without_photos_are_both_kept():
    res = _build(_row("12月11日", "北町1丁目", "雑種の猫"), _row("12月11日", "南町2丁目", "柴犬"))
    assert [a["location"] for a in res.animals] == ["北町1丁目", "南町2丁目"]
    assert len({a["id"] for a in res.animals}) == 2
    assert res.animals[0]["id"] == make_id(SRC, None, {"shelter_date": "12月11日"})   # 先の子の ID は今までどおり


def test_the_same_animal_twice_is_still_dropped():
    res = _build(_row("12月11日", "北町1丁目", "雑種の猫"), _row("12月11日", "北町1丁目", "雑種の猫"))
    assert len(res.animals) == 1
    assert [d.reason for d in res.dropped] == ["同じ ID の行が既にある"]
