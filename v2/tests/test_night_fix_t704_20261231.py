"""W006 T704 ③: AI が「子がいる」と読んだ掲載元のレシピを直し、読めた子をその晩の公開データに入れる（2026-12-30 運営者の決定）。

- 直したレシピの読みが AI の一覧と 1 頭ずつ合い、今の検査を全部通ったときだけ入れる。公開するのは、いつもレシピの読み（AI の文は出さない）。
- 読みのうち、一覧で確かめられた値だけを出す。確かめられない値は空にする（2026-12-31 の見直し）。
- report・state・events は元の失敗か 0 頭のまま。印は ai_fixed。
いちばん避けたいのは、違う子や、違う子の写真・場所を出すこと。本物の API もネットワークも使わない。
"""

from __future__ import annotations

import pytest
from collector.extract import build
from collector.fix_match import FIELDS, compare, same_animal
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
    out = compare(res, [ONE, TWO] if listed is None else listed, kept=names - set(changed.split()), reads=names - set(never.split()), hosts={"www.city.example.jp"})
    HIDDEN[:] = [(res.animals.index(a), k, v) for a, values in out.hide for k, v in values.items()]
    return out.bad, out.notes


HIDDEN: list[tuple[int, str, object]] = []   # 最後に比べたときに、出さないことにした値（何番目の子の、どの値を、何にするか）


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
    said = f"1番目の子の{FIELDS[field]}が一覧と違う%s: 読み「{value}」 一覧「{ONE[field]}」"
    assert _match({**ONE, field: value}, TWO) == ([], [said % "ので出していない"]) and HIDDEN == [(0, field, None)]
    assert _match({**ONE, field: value}, TWO, changed=field) == ([said % ""], []) and HIDDEN == []


@pytest.mark.parametrize("field, long", [("location", "本町1丁目 収容期限12月8日"), ("shelter_date", "12月1日に田中さんの家で保護しました")])
def test_a_value_that_swallowed_other_text_is_not_shown(field, long):
    said = f"1番目の子の{FIELDS[field]}が一覧と違う%s: 読み「{long}」 一覧「{ONE[field]}」"
    assert _match({**ONE, field: long}, TWO, changed=field) == ([said % ""], [])
    assert _match({**ONE, field: long}, TWO) == ([], [said % "ので出していない"]) and HIDDEN == [(0, field, None)]
    assert _match({**ONE, "shelter_date": "令和8年12月1日（火曜日）午後5時頃"}, TWO) == ([], [])


@pytest.mark.parametrize("field, written, read", [("color", "黒白", "白"), ("location", "本町1丁目", "1丁目"), ("breed", "柴", "柴茶"), ("age", "約3歳", "3歳")])
def test_a_rule_the_ai_changed_must_read_whole_words(field, written, read):
    """「黒白」を「白」、「本町1丁目」を「1丁目」と読む指定を AI が書いた。人の指定がもとから短く読んでいるなら、いつもの値なので出す。"""
    listed = [{**ONE, field: written}, TWO]
    assert _match({**ONE, field: read}, TWO, listed=listed) == ([], [])
    assert _match({**ONE, field: read}, TWO, listed=listed, changed=field) == ([f"1番目の子の{FIELDS[field]}が一覧と違う: 読み「{read}」 一覧「{written}」"], [])


def test_a_value_the_list_does_not_have():
    listed = [{**ONE, "location": "", "photo": ""}, TWO]
    place, photo = "1番目の子の場所「本町1丁目」が、一覧には無い", "1番目の子の写真「https://www.city.example.jp/img/a1.jpg」が、一覧には無い"
    assert _match(ONE, TWO, listed=listed) == ([], [f"{photo}ので出していない", f"{place}ので出していない"])
    assert HIDDEN == [(0, "location", None), (0, "image_url", None), (0, "photo_withheld", True)]
    assert _match(ONE, TWO, listed=listed, changed="location photo") == ([place, photo], [])
    # 列の順や regex で読む指定は、書いた字が同じでも、表の作りが変わると別の値を読む（場所に犬種、番号に電話の一部）。どの項目も、一覧に無ければ出さない
    bare = {k: "" if k in FIELDS else v for k, v in ONE.items()}
    assert _match(ONE, TWO, listed=[bare, TWO])[0] == [] and HIDDEN == [(0, f, None) for f in FIELDS]


def test_what_is_told_about_many_animals_is_put_together():
    """12 頭の晩に 12 行になると、通知の途中で切れて、後ろの子の違いが届かない。同じことは 1 つにまとめ、写真とリンクを先に書く。"""
    three = {**TWO, "management_no": "26-0103", "name": "クロ", "photo": "/img/a3.jpg", "url": "/pets/103.html", "color": "茶", "location": "北町"}
    listed = [{**a, "location": ""} for a in (ONE, TWO, three)]
    _, notes = _match(ONE, TWO, {**three, "url": "/top.html"}, listed=listed)
    assert notes == ["3番目の子の個別ページが一覧と違うので出していない: 読み「https://www.city.example.jp/top.html」 一覧「/pets/103.html」",
                     "1番目の子の場所「本町1丁目」が、一覧には無いので出していない（ほか 2 頭も）"]


def test_a_value_of_another_animal_is_never_shown():
    said = "1番目の子の毛色「黒白」は、一覧ではほかの子の値"
    assert _match({**ONE, "color": "黒白"}, TWO) == ([said], [])
    assert _match({**ONE, "name": "ハナ"}, TWO)[0] == ["1番目の子の名前「ハナ」は、一覧ではほかの子の値"]
    # その子の値が一覧に無いときと、片方がもう片方を含むときは、たまたま同じだけのこともある（「雑種」や「茶」）。人の指定のままなら、値を空にして載せる
    listed = [{**ONE, "color": ""}, TWO]
    assert _match({**ONE, "color": "黒白"}, TWO, listed=listed) == ([], ["1番目の子の毛色「黒白」が、一覧には無いので出していない"]) and HIDDEN == [(0, "color", None)]
    assert _match({**ONE, "color": "黒白"}, TWO, listed=listed, changed="color") == ([said], [])
    a, b = {**ONE, "color": "黒"}, {**TWO, "color": "黒白"}
    swapped = {**a, "color": "黒白"}, {**b, "color": "黒"}
    assert _match(*swapped, listed=[a, b]) == ([], ["1番目の子の毛色が一覧と違うので出していない: 読み「黒白」 一覧「黒」（ほか 1 頭も）"]) and HIDDEN == [(0, "color", None), (1, "color", None)]
    assert _match(*swapped, listed=[a, b], changed="color")[0] == [f"{i}番目の子の毛色「{v}」は、一覧ではほかの子の値" for i, v in ((1, "黒白"), (2, "黒"))]


def test_the_same_animal_in_two_sources():
    """番号は一覧ごとに 1 から振る市がある（高崎市の保護と迷子。2026-12-31 の公開データで 30 組以上）。番号だけでは同じ子とみなさない。"""
    a = {"management_no": "2026-22", "shelter_date": "令和8年12月1日", "location": "本町1丁目", "sex": "オス", "species": "dog",
         "image_url": "https://www.city.example.jp/a.jpg", "source_url": "https://www.city.example.jp/pets/"}
    b = {**a, "image_url": None, "shelter_date": "12月1日", "location": None, "source_url": "https://www.city.example.jp/adopt/"}
    assert same_animal(a, b) and same_animal(b, a) and same_animal(a, {**a, "management_no": None, "shelter_date": None})
    for other in ({"shelter_date": "11月1日"}, {"location": "北町9丁目"}, {"sex": "メス"}, {"species": "cat"}, {"management_no": "2026-23"}, {"management_no": "22"},
                  {"shelter_date": None}, {"source_url": "https://www.city.example.lg.jp/adopt/"}):
        assert not same_animal(a, {**b, **other}), other
    assert not same_animal({**a, "management_no": "22"}, {**b, "management_no": "22"})   # 表の行の番号かもしれない


def test_an_animal_with_other_marks_does_not_take_the_place_of_a_missed_one():
    """読み落とした子の代わりに、もう見つかった子が載る（高知県の掲示板。番号も写真も無く、名前と個別ページだけが違う）。"""
    a = {**ONE, "management_no": "", "photo": "", "location": ""}
    b = {**a, "name": "ハナ", "url": "/pets/102.html"}
    gone = {**a, "name": "るい", "url": "/pets/99.html"}
    bad, _ = _match(a, gone, listed=[a, b])
    assert [x.split(":")[0] for x in bad] == ["一覧にいるのに、読めなかった子", "一覧に無いのに、読んだ子"]
    # 名前だけが目印のときも同じ。「ハナ」と「ハナコ」は別の子で、「ハナ（仮）」は同じ子
    a, b, gone, same = ({**x, "url": ""} for x in (a, b, {**b, "name": "ハナコ"}, {**b, "name": "ハナ（仮）"}))
    assert len(_match(a, gone, listed=[a, b])[0]) == 2 and _match(a, same, listed=[a, b]) == ([], [])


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


def test_another_photo_is_never_shown():
    """1 頭に何枚もある子の別の 1 枚か、「募集中」の印の画像かは、機械には分からない。人の指定のままか、同じ行の中の別の 1 枚なら、写真だけを出さない。
    AI が変えた指定が、行の中に無い写真を読んだら、案を使わない（直させる）。"""
    second = {**ONE, "photo": "/img/a1-back.jpg"}
    said = "1番目の子の写真が一覧と違う: 読み「https://www.city.example.jp/img/a1-back.jpg」 一覧「/img/a1.jpg」"
    hidden = [], [said.replace("違う", "違うので出していない")]
    assert _match(second, TWO) == hidden and HIDDEN == [(0, "image_url", None), (0, "photo_withheld", True)]
    assert _match(second, TWO, changed="photo") == ([said], []) and HIDDEN == []                  # 一覧の写真が行の中に無い
    assert _match(second, TWO, more="<img src='/img/a1.jpg'>", listed=[ONE], changed="photo")[0][0].startswith("一覧に無いのに")
    assert _match(second, more="<img src='/img/a1.jpg'>", listed=[ONE], changed="photo") == hidden   # 行の中のもう 1 枚
    assert HIDDEN == [(0, "image_url", None), (0, "photo_withheld", True)]
    both = "<img src='/img/a1.jpg'><img src='/img/a2.jpg'>"                                       # 行が隣の子の写真も含む
    assert said in _match(second, {**TWO, "photo": "/img/a2-back.jpg"}, more=both, changed="photo")[0]
    for changed in ("", "photo"):
        assert _match({**ONE, "photo": "/img/a2.jpg"}, TWO, changed=changed)[0] == ["1番目の子の写真「https://www.city.example.jp/img/a2.jpg」は、一覧ではほかの子の値"]


def test_photos_are_told_apart_by_the_whole_path():
    """どの子の写真も同じファイル名で、フォルダだけが違う掲載元（沖縄県・大分県など。12/31 の公開データで 197 頭）。"""
    a, b = {**ONE, "photo": "/image/101/large_image.jpeg"}, {**TWO, "photo": "/image/102/large_image.jpeg"}
    assert _match(a, b, listed=[a, b]) == ([], [])
    assert _match({**a, "photo": b["photo"]}, {**b, "photo": a["photo"]}, listed=[a, b])[0] == [
        f"{i}番目の子の写真「https://www.city.example.jp{x['photo']}」は、一覧ではほかの子の値" for i, x in ((1, b), (2, a))]
    near = {**ONE, "photo": "../image/101/large_image.jpeg?v=3"}   # 一覧は、ページに書いてあるままの src
    assert _match(a, TWO, listed=[near, TWO]) == ([], [])
    away = {**ONE, "photo": "https://other.example.com/img/a1.jpg"}   # 道が同じでも、よそのサイト
    assert _match(away, TWO)[0] == [] and HIDDEN[0] == (0, "image_url", None)
    assert _match(ONE, TWO, listed=[away, TWO])[1][0].startswith("1番目の子の写真が一覧と違う")


def test_the_link_must_lead_to_the_same_animal():
    assert _match({**ONE, "url": "/pets/102.html"}, TWO)[0] == ["1番目の子の個別ページ「https://www.city.example.jp/pets/102.html」は、一覧ではほかの子の値"]
    said = "1番目の子の個別ページが一覧と違う%s: 読み「https://www.city.example.jp/top.html」 一覧「/pets/101.html」"
    assert _match({**ONE, "url": "/top.html"}, TWO) == ([], [said % "ので出していない"]) and HIDDEN == [(0, "source_url", SRC.url)]   # 子が載っているページを出す
    assert _match({**ONE, "url": "/top.html"}, TWO, changed="detail") == ([said % ""], [])
    assert _match({**ONE, "url": ""}, TWO, listed=[ONE, TWO]) == ([], [])
    here = "1番目の子の個別ページが一覧と違う: 読み「https://www.city.example.jp/pets/」 一覧「/pets/101.html」"
    assert _match({**ONE, "url": "/pets/"}, TWO) == ([], [here]) and HIDDEN == []   # その子を読んだページそのものなら、出してよい


@pytest.mark.parametrize("url, listed", [("https://form.example.net/apply", ""), ("https://evil.example/pets/101.html", "/pets/101.html")])
def test_a_link_the_list_does_not_have_is_not_shown(url, listed):
    """子の枠の中に、申込フォームなど外のサイトへのリンクがある。「元のページ」として出さない。"""
    read, a = {**ONE, "url": url}, {**ONE, "url": listed}
    assert _match(read, TWO, listed=[a, TWO])[0] == [] and HIDDEN == [(0, "source_url", SRC.url)]
    bad, _ = _match(read, TWO, listed=[a, TWO], changed="detail")
    assert len(bad) == 1 and bad[0].startswith("1番目の子の個別ページ") and url in bad[0]


def test_the_kind_of_animal_must_match():
    assert _match(ONE, TWO, recipe=MIXED) == ([], [])
    assert _match({**ONE, "species": "猫"}, TWO, recipe=MIXED)[0] == ["1番目の子の動物の種類が一覧と違う: 読み「cat」 一覧「犬」"]
    assert _match({**ONE, "species": "不明"}, TWO, recipe=MIXED) == ([], ["1番目の子の動物の種類が読めていない（一覧では「犬」）"])
    # 一覧に種類が無い子。ページから読んだ種類は確かめられないので出さない。台帳で犬だけと決まっている掲載元は、そのまま出す
    said, listed = "1番目の子の動物の種類「dog」が、一覧には無い", [{**ONE, "species": ""}, TWO]
    assert _match(ONE, TWO, listed=listed, recipe=MIXED) == ([], [f"{said}ので出していない"]) and HIDDEN == [(0, "species", None)]
    assert _match(ONE, TWO, listed=listed, recipe=MIXED, changed="species") == ([said], [])
    assert _match(ONE, TWO, listed=listed, never="species") == ([], [])


def test_animals_with_nothing_in_common_are_not_paired():
    """名前と年齢しか無い掲載元。1 頭ずつでも、合う所が 1 つも無ければ同じ子とみなさない。"""
    only = {"management_no": "", "sex": "", "breed": "", "color": "", "size": "", "shelter_date": "", "location": "", "photo": "", "url": "/pets/101.html"}
    bad, _ = _match({**ONE, **only}, listed=[{**TWO, **only, "url": ""}])
    assert [b.split(":")[0] for b in bad] == ["一覧にいるのに、読めなかった子", "一覧に無いのに、読んだ子"]


def test_a_number_inside_another_number_is_not_the_same_value():
    bad, _ = _match({**ONE, "size": "15kg"}, TWO, listed=[{**ONE, "size": "5kg"}, TWO])
    assert bad == ["1番目の子の大きさが一覧と違う: 読み「15kg」 一覧「5kg」"]
    bad, _ = _match({**ONE, "location": "本町1丁目12"}, TWO, listed=[{**ONE, "location": "本町1丁目1"}, TWO])
    assert bad == ["1番目の子の場所が一覧と違う: 読み「本町1丁目12」 一覧「本町1丁目1」"]


def test_an_animal_read_twice_is_not_shown_twice():
    """1 頭の行が 2 つに分かれて読まれた（番号と写真のある行と、無い行）。一覧の 1 頭と組になるのは、よく合う方だけ。"""
    bad, _ = _match({**ONE, "management_no": "", "photo": "", "url": ""}, ONE, listed=[ONE])
    assert len(bad) == 1 and bad[0].startswith("一覧に無いのに、読んだ子: 名前=ポチ")


def test_animals_without_marks_are_paired_by_the_rest():
    a = {**ONE, "management_no": "", "name": "", "photo": "", "url": ""}
    b = {**TWO, "management_no": "", "name": "", "photo": "", "url": ""}
    assert _match(a, b, listed=[b, a]) == ([], [])
    assert _match({**a, "location": "南町2丁目"}, {**b, "location": "本町1丁目"}, listed=[b, a])[0]   # 場所だけが入れ替わった
    # 性別と日付しか分からない子でも、読み落としたのがどの子かを伝える
    a, b = ({**x, "breed": "", "color": "", "shelter_date": "12月1日", "location": ""} for x in (a, b))
    assert _match(b, listed=[a, b])[0] == ["一覧にいるのに、読めなかった子: 性別=オス・日付=12月1日"]
