"""W006 T716 愛知県わんにゃんナビ: 子ごとのページに載っている支所の電話を出す（2027-01-03。ネットワークには出ない）。

一覧のページに電話が無いので台帳の電話は空にしてある（T628）が、子ごとのページの「お問い合わせ」に、その子がいる本所・支所の名前と電話がある。
17 頭の全部で「電話は自治体のページでご確認ください」と出ていた。
ページは 1/3 の実ページの要素の並びをまねた合成（番号・特徴・電話の数字は作りもの。電話の真ん中だけ font で囲む所は実物と同じ）。
"""

from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
SLUG = "wannyan_navi_aichi"
SOURCE = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}[SLUG]

CONTACT = ("<div><div>お問い合わせ</div><div><button><svg></svg></button><div><div>尾張支所(一宮市)</div>"
           "<div><div>0586-<font size=\"5\">00</font>-0001</div></div></div></div></div>")
# ページの下には、本所と支所の全部の所在地と電話が並ぶ（その子の連絡先ではない）
OFFICES = ("<div>愛知県動物愛護センター</div><div>本所</div><div>豊田市</div><div>0565-00-0002</div>"
           "<div>尾張支所</div><div>一宮市</div><div>0586-00-0001</div><div>知多支所</div><div>半田市</div><div>0569-00-0003</div>")


def _page(contact: str) -> str:
    return (
        "<html><body><div>犬猫一覧</div><div>犬の飼い方講習会</div><div>猫の飼い方講習会</div><div>掲載日:2026/12/20</div>"
        "<img src=\"https://example.cdn.bubble.io/cdn-cgi/image/w=1024,h=768/f1/dog.jpg\">"
        "<div>基本情報</div><div>No . 尾260001</div><div>尾張支所(一宮市)</div><div>雑種</div><div>茶</div><div>オス</div><div>9.90kg</div><div>3歳8ヵ月</div>"
        "<div>特徴</div><div>人が好きです。</div><div>譲渡をご希望の方</div><div>犬の飼い方講習会へ</div>"
        f"{contact}<div>＊</div><div>譲渡には「飼い方講習会」の受講が必須となります。</div>{OFFICES}</body></html>"
    )


def _animal(contact: str) -> dict[str, Any]:
    html = _page(contact)
    doc = Doc(url="https://wannyan-navi.pref.aichi.jp/?page=list_dc_m&no=1", html=html, soup=BeautifulSoup(html, "lxml"))
    (a,) = build(SOURCE, Recipe.load(SOURCE.recipe_path), [doc]).animals
    return a


def test_the_office_phone_on_the_page_of_the_animal_is_shown() -> None:
    a = _animal(CONTACT)
    assert a["phone"] == "0586-00-0001"
    assert (a["management_no"], a["species"], a["breed"], a["color"], a["sex"]) == ("尾260001", "dog", "雑種", "茶", "オス")


def test_the_list_of_all_offices_is_not_taken_as_the_contact() -> None:
    # 「お問い合わせ」の欄が無い日は、ページの下の一覧（別の支所かもしれない）から取らず、台帳のまま（空）にする
    assert SOURCE.phone is None
    assert _animal("")["phone"] is None


def test_a_mobile_number_in_the_contact_is_not_shown() -> None:
    a = _animal(CONTACT.replace("0586-<font size=\"5\">00</font>-0001", "090-<font size=\"5\">0000</font>-0001"))
    assert a["phone"] is None
