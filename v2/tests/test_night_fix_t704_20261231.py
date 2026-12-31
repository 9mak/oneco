"""W006 T704 ③: AI が「子がいる」と読んだ掲載元のレシピを直し、読めた子をその晩の公開データに入れる（2026-12-30 運営者の決定）。

- 直したレシピの読みが AI の一覧と 1 頭ずつ合い、今の検査を全部通ったときだけ入れる。公開するのは、いつもレシピの読み（AI の文は出さない）。
- report・state・events は元の失敗か 0 頭のまま。印は ai_fixed。
いちばん避けたいのは、違う子や、違う子の写真・場所を出すこと。本物の API もネットワークも使わない。
"""

from __future__ import annotations

import pytest
from collector.extract import build
from collector.fix_match import FIELDS, compare
from collector.recipe import Recipe, _make_doc
from collector.registry import Source

SRC = Source(slug="w1", name="w1市", municipality="w1市", prefecture="東京都", url="https://www.city.example.jp/pets/", kind="sheltered", species="dog")


# --- 行ごとの結果 -----------------------------------------------------------------------------
def test_build_keeps_what_became_of_each_row():
    recipe = Recipe.from_dict({"rows": "li", "fields": {"management_no": {"regex": r"番号 (\S+)"}}, "row_filter": {"text_lacks": ["見本"]}})
    html = "<ul><li>番号 26-0101 <img src='/a.jpg'></li><li>見本</li><li>案内の文</li><li>番号 26-0101 <img src='/a.jpg'></li></ul>"
    res = build(SRC, recipe, [_make_doc(SRC.url, html)])
    assert [(row.text()[:6], [a["management_no"] for a in animals], reason) for row, animals, reason in res.traced] == [
        ("番号 26-", ["26-0101"], ""), ("案内の文", [], "写真も管理番号も収容日も個体ページも無い"), ("番号 26-", [], "同じ ID の行が既にある")]


# --- 読みと一覧の突き合わせ ---------------------------------------------------------------------
ONE = {"management_no": "26-0101", "name": "ポチ", "sex": "オス", "age": "3歳", "breed": "柴", "color": "茶", "size": "中", "shelter_date": "12月1日",
       "location": "本町1丁目", "photo": "/img/a1.jpg", "url": "/pets/101.html", "species": "犬"}
TWO = {"management_no": "26-0102", "name": "ハナ", "sex": "メス", "age": "5歳", "breed": "雑種", "color": "黒白", "size": "大", "shelter_date": "12月2日",
       "location": "南町2丁目", "photo": "/img/a2.jpg", "url": "/pets/102.html", "species": "犬"}
FULL = {"rows": "li", "image": "img@src", "fields": {**{f: f".{f}" for f in FIELDS}, "detail": {"selector": "a", "attr": "href"}},
        "species": {"from": "field"}}
MIXED = {**FULL, "fields": {**FULL["fields"], "species": ".species"}}   # 犬か猫かもページから読む掲載元


def _match(*read: dict, listed: list[dict] | None = None, changed: str = "", never: str = "", more: str = "", recipe: dict | None = None):
    """read の子が載ったページを読み、listed（既定は ONE と TWO）と比べる。changed は AI が変えた指定、never は今のレシピが読まない項目。"""
    html = "".join("<li>" + "".join(f"<p class='{k}'>{v}</p>" for k, v in a.items() if k not in ("photo", "url") and v)
                   + (f"<img src='{a['photo']}'>" if a["photo"] else "") + (f"<a href='{a['url']}'>詳しく</a>" if a["url"] else "") + more + "</li>" for a in read)
    raw = recipe or FULL
    source = SRC if not recipe else Source(**{**SRC.__dict__, "species": "mixed"})
    res = build(source, Recipe.from_dict(raw), [_make_doc(SRC.url, f"<ul>{html}</ul>")])
    names = {*FIELDS, "photo", "detail", "species"}
    return compare(res, [ONE, TWO] if listed is None else listed, kept=names - set(changed.split()), reads=names - set(never.split()))


def test_same_animals_match_even_if_written_differently():
    assert _match(ONE, TWO) == ([], [])
    other = {**ONE, "management_no": "No.26-101", "sex": "♂（去勢済み）", "shelter_date": "令和8年12月1日", "location": "ほんまち 本町１丁目", "color": "茶（胸は白）",
             "photo": "https://www.city.example.jp/img/a1-300x246.jpg?v=2", "url": "101.html", "species": "イヌ"}
    assert _match(ONE, TWO, listed=[TWO, other], changed=" ".join(FIELDS)) == ([], [])


def test_every_animal_must_be_on_both_sides():
    assert _match(ONE) == (["一覧にいるのに、読めなかった子: 番号=26-0102・名前=ハナ・性別=メス・日付=12月2日・写真=/img/a2.jpg"], [])
    bad, _ = _match(ONE, TWO, listed=[ONE])
    assert len(bad) == 1 and bad[0].startswith("一覧に無いのに、読んだ子: 番号=26-0102")


@pytest.mark.parametrize("field, value", [("sex", "メス"), ("shelter_date", "12月11日"), ("management_no", "26-0111"), ("breed", "チワワ"), ("color", "白"),
                                          ("size", "小"), ("location", "北町9丁目")])
def test_a_wrong_value_stops_the_draft_even_if_the_rule_was_not_changed(field, value):
    bad, _ = _match({**ONE, field: value}, TWO)
    assert bad == [f"1番目の子の{FIELDS[field]}が一覧と違う: 読み「{value}」 一覧「{ONE[field]}」"]


@pytest.mark.parametrize("field, value", [("name", "犬 探しています"), ("age", "成犬")])
def test_name_and_age_may_differ_only_while_the_human_rule_is_kept(field, value):
    # 人が見出しごと名前に読ませている掲載元がある（旭川市）。保存ページで同じ値を求める検査（v4）と食い違わないようにする
    said = f"1番目の子の{FIELDS[field]}が一覧と違う: 読み「{value}」 一覧「{ONE[field]}」"
    assert _match({**ONE, field: value}, TWO) == ([], [said])
    assert _match({**ONE, field: value}, TWO, changed=field) == ([said], [])


def test_a_value_that_swallowed_other_text_stops_a_changed_rule():
    long = "本町1丁目 収容期限12月8日"
    said = f"1番目の子の場所が一覧と違う: 読み「{long}」 一覧「本町1丁目」"
    assert _match({**ONE, "location": long}, TWO, changed="location") == ([said], [])
    assert _match({**ONE, "location": long}, TWO) == ([], [said])


def test_a_value_the_list_does_not_have():
    listed = [{**ONE, "location": "", "photo": ""}, TWO]
    place, photo = "1番目の子の場所「本町1丁目」が、一覧には無い", "1番目の子の写真「https://www.city.example.jp/img/a1.jpg」が、一覧には無い"
    assert _match(ONE, TWO, listed=listed) == ([photo], [place])
    assert _match(ONE, TWO, listed=listed, changed="location") == ([place, photo], [])


def test_a_value_of_another_animal_always_stops_the_draft():
    said = "1番目の子の毛色「黒白」は、一覧ではほかの子の値"
    assert _match({**ONE, "color": "黒白"}, TWO) == ([said], [])
    assert _match({**ONE, "color": "黒白"}, TWO, listed=[{**ONE, "color": ""}, TWO]) == ([said], [])
    assert _match({**ONE, "name": "ハナ"}, TWO)[0] == ["1番目の子の名前「ハナ」は、一覧ではほかの子の値"]


def test_photo_date_number_and_place_must_not_be_lost():
    bad, notes = _match({**ONE, "shelter_date": "", "location": "", "photo": "", "color": ""}, TWO)
    assert bad == ["1番目の子の日付が読めていない（一覧では「12月1日」）", "1番目の子の場所が読めていない（一覧では「本町1丁目」）",
                   "1番目の子の写真が読めていない（一覧では「/img/a1.jpg」）"]
    assert notes == ["1番目の子の毛色が読めていない（一覧では「茶」）"]
    # 今のレシピも読んでいない項目（鹿児島県の写真など）は、直した後も読まなくてよい
    assert _match({**ONE, "photo": "", "location": ""}, TWO, never="photo location")[0] == []


def test_a_photo_that_is_not_shown_on_purpose_is_not_lost():
    held = {**MIXED, "image_if_text": ["センターで保護しています"]}
    assert _match(ONE, TWO, recipe=held) == ([], [])


def test_another_photo_is_fine_only_if_it_belongs_to_the_same_animal():
    second = {**ONE, "photo": "/img/a1-back.jpg"}
    said = "1番目の子の写真が一覧と違う: 読み「https://www.city.example.jp/img/a1-back.jpg」 一覧「/img/a1.jpg」"
    assert _match(second, TWO) == ([said], [])                                                    # 一覧の写真が行の中に無い
    assert _match(second, TWO, more="<img src='/img/a1.jpg'>", listed=[ONE]) [0][0].startswith("一覧に無いのに")
    assert _match(second, more="<img src='/img/a1.jpg'>", listed=[ONE]) == ([], [said])           # 1 頭に 2 枚。行の中のもう 1 枚
    both = "<img src='/img/a1.jpg'><img src='/img/a2.jpg'>"                                       # 行が隣の子の写真も含む
    assert said in _match(second, {**TWO, "photo": "/img/a2-back.jpg"}, more=both)[0]
    assert _match({**ONE, "photo": "/img/a2.jpg"}, TWO)[0] == ["1番目の子の写真「https://www.city.example.jp/img/a2.jpg」は、一覧ではほかの子の値"]


def test_the_link_must_lead_to_the_same_animal():
    assert _match({**ONE, "url": "/pets/102.html"}, TWO)[0] == ["1番目の子の個別ページ「https://www.city.example.jp/pets/102.html」は、一覧ではほかの子の値"]
    said = "1番目の子の個別ページが一覧と違う: 読み「https://www.city.example.jp/top.html」 一覧「/pets/101.html」"
    assert _match({**ONE, "url": "/top.html"}, TWO) == ([], [said])
    assert _match({**ONE, "url": "/top.html"}, TWO, changed="detail") == ([said], [])
    assert _match({**ONE, "url": ""}, TWO, listed=[ONE, TWO]) == ([], [])


def test_the_kind_of_animal_must_match():
    assert _match(ONE, TWO, recipe=MIXED) == ([], [])
    assert _match({**ONE, "species": "猫"}, TWO, recipe=MIXED)[0] == ["1番目の子の動物の種類が一覧と違う: 読み「cat」 一覧「犬」"]
    assert _match({**ONE, "species": "不明"}, TWO, recipe=MIXED) == ([], ["1番目の子の動物の種類が読めていない（一覧では「犬」）"])


def test_animals_without_marks_are_paired_by_the_rest():
    a = {**ONE, "management_no": "", "name": "", "photo": "", "url": ""}
    b = {**TWO, "management_no": "", "name": "", "photo": "", "url": ""}
    assert _match(a, b, listed=[b, a]) == ([], [])
    assert _match({**a, "location": "南町2丁目"}, {**b, "location": "本町1丁目"}, listed=[b, a])[0]   # 場所だけが入れ替わった
