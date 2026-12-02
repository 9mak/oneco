"""W006 T655 枚方市（譲渡動物）city_hirakata-2（https://www.city.hirakata.osaka.jp/0000021704.html）（2026-12-03・ネットワークなし）。

2026-12-02 に枚方市保健所 保健衛生課から「収容動物のページは迷子の犬猫だけなので、譲渡動物のページも情報源に足してほしい」と依頼があった。
1 頭 = h3「譲渡猫【く】」（見出しの印は【あ】【い】…【1】【2】のように順に振った印で、名前ではない）→ 写真のブロック（1〜3 枚）
→ 説明のブロック（1 つ目の p が「雑種、サバトラ、約5~8歳、去勢オス、体重約4kg」）。犬・猫は節の見出し h2「譲渡犬情報」「譲渡猫情報」。
fixture の ..._wb<日付>.html は Wayback Machine の保存ページの本文（div#mol_contents）だけを抜いたもの（10 版）。
写真は台帳 photo: no（2026-12-02 の返事）。収集の結果には写真の URL が残り（ID に使う）、公開のときに外れる。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "city_hirakata-2"
URL = "https://www.city.hirakata.osaka.jp/0000021704.html"
IMG = "https://www.city.hirakata.osaka.jp/cmsfiles/contents/0000021/21704/"

# Wayback の版 → (犬, 猫)。本文の見出しと写真のブロックを数えた。2020-11・2021-12 は h3「譲渡猫」の下に h4「譲渡猫1」… が 1 頭
DAYS = {"20190720": (0, 1), "20201119": (0, 8), "20211207": (0, 2), "20221202": (2, 5), "20230927": (2, 2),
        "20240530": (0, 27), "20250424": (0, 10), "20250924": (0, 4), "20260114": (0, 2), "20260606": (1, 1)}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _today() -> str:
    return _fx("w006_hirakata_jouto_21704_20261203.html")


def _wb(day: str) -> str:
    return _fx(f"w006_hirakata_jouto_21704_wb{day}.html")


def _run(html: str) -> Collected:
    s = SOURCES[SLUG]
    return collect_one(replace(s, enabled=True), FakeFetcher({s.url: html}))


def _facts(a: dict) -> tuple:
    return (a.get("breed"), a.get("color"), a.get("age"), a.get("sex"), a.get("size"))


def test_today_one_dog_and_six_cats_with_their_marks():
    c = _run(_today())
    assert c.status == "ok", c.error
    animals = c.result.animals
    assert [a["species"] for a in animals] == ["dog"] + ["cat"] * 6
    assert [a.get("management_no") for a in animals] == ["の", "く", "み", "ほ", "も", "や", "ゆ"]
    assert all(not a.get("name") for a in animals)   # 見出しの印は名前ではない
    assert all(a["source_url"] == URL for a in animals)
    assert [a["image_url"] for a in animals] == [IMG + f for f in (
        "inu1.JPG", "gon.png", "mimi2.JPG", "ten1.jpg", "mosa1.jpg", "siro1.jpg", "kuro1.jpg")]


def test_today_facts_from_the_first_line_of_the_description():
    animals = _run(_today()).result.animals
    assert [_facts(a) for a in animals] == [
        ("柴犬", "茶色", "10歳以上", "去勢オス", "体重約10kg"),
        ("雑種", "サバトラ", "約5~8歳", "去勢オス", "体重約4kg"),
        ("雑種", "黒色", "約5歳", "去勢オス", "体重約5kg"),
        ("雑種", "茶色", "約3~5歳", "メス(不妊手術歴不明)", "体重3kg"),
        (None, "灰色", "約3~5歳", "メス(不妊手術歴不明)", "体重3kg"),   # 「も」は種類が書かれていない（猫種は不明と本文にある）
        ("雑種", "白色", "推定5~6歳", "オス(去勢済)", "体重4kg"),
        ("雑種", "黒色", "推定4~5歳", "メス(不妊手術歴不明)", "体重2kg"),
    ]


def test_today_note_is_the_description_of_that_child_only():
    animals = _run(_today()).result.animals
    dog, ku, yu = animals[0], animals[1], animals[-1]
    assert "無駄吠えもありません" in dog["note"] and "フィラリア陰性" in dog["note"]
    assert "シャーシャー" not in dog["note"]          # 次の子（く）の文が混ざらない
    assert "シャーシャー" in ku["note"] and "交通事故" not in ku["note"]
    assert "猫じゃらし" in yu["note"]
    assert "お問い合わせ" not in yu["note"] and "保健衛生課" not in yu["note"]   # 最後の子にページの下の欄が混ざらない


@pytest.mark.parametrize("day", list(DAYS))
def test_wayback_days_read_as_many_as_the_page_shows(day: str):
    c = _run(_wb(day))
    assert c.status == "ok", (day, c.error)
    dogs, cats = DAYS[day]
    assert [a["species"] for a in c.result.animals] == ["dog"] * dogs + ["cat"] * cats, day
    assert all(a.get("image_url", "").startswith(IMG) for a in c.result.animals), day


def test_wayback_2020_children_under_h4_are_each_one():
    animals = _run(_wb("20201119")).result.animals
    assert [a.get("management_no") for a in animals] == [str(i) for i in range(1, 9)]
    assert _facts(animals[0]) == ("雑種", None, "推定5歳", "去勢オス", "約5kg")   # この頃は毛色が無い


def test_wayback_2022_mixed_breed_with_parentheses():
    dog = _run(_wb("20221202")).result.animals[0]
    assert dog.get("management_no") == "1"
    assert _facts(dog) == ("Mix(M.ピンシャー×スキッパーキ)", None, "約5歳", "メス", "体重約6kg")


def test_wayback_2026_06_dog_without_a_mark():
    dog, cat = _run(_wb("20260606")).result.animals
    assert dog["species"] == "dog" and dog.get("management_no") is None
    assert _facts(dog) == ("柴犬", None, "10歳以上", "去勢オス", "体重約10kg")
    assert cat.get("management_no") == "く"


def test_wayback_2024_numbered_and_kana_marks():
    marks = [a.get("management_no") for a in _run(_wb("20240530")).result.animals]
    assert marks[:4] == ["1", "2", "あ", "い"] and marks[-1] == "ふ" and len(set(marks)) == 27


def test_no_children_with_unseen_wording_is_not_called_zero():
    """犬も猫もいない日の文は未観測。0 頭とは言わず読めなかった扱いにする（POLICY.md 方針 52。読めなくなったら足す）。"""
    empty = (
        '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"></head><body><div id="main_outline"><div id="mol_contents">'
        '<div class="mol_textblock"><p>また、現在譲渡対象となっている犬・猫については、以下のとおりです。</p></div>'
        '<h2>譲渡犬情報</h2><div class="mol_textblock"><p>現在、譲渡対象の犬はいません。</p></div>'
        '<h2>譲渡猫情報</h2><div class="mol_textblock"><p>現在、譲渡対象の猫はいません。</p></div>'
        "</div></div></body></html>"
    )
    c = _run(empty)
    assert c.status in ("failed", "ambiguous_empty"), c.status


def test_page_whose_headings_changed_is_not_called_zero():
    c = _run(_today().replace("<h3", "<h5").replace("</h3>", "</h5>"))
    assert c.status in ("failed", "ambiguous_empty"), c.status
