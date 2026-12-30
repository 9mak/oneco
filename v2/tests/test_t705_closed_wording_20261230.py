"""T705（2026-12-30）: 掲載元が「返還した」「譲渡した」「募集を止めている」と書いた子を、言い方や絵の違いで載せ続けていた直し（POLICY.md 方針 21・22）。
今ある fixture の文を、掲載元に出ていた言い方に書き換えて確かめる。ネットワークなし。

- 茨城県（pref_ibaraki_pdf-2・-3）: 「おうちに帰れたワン！」の絵の文字が、管理番号の行の上に出る日と、下の欄の文字と混ざって「帰れた」が切れる日
- 那覇市（city_naha-1）: 写真の枠が joutosareta.png に替わった子（alt は子の名前のまま）
- 鳥取市（city_tottori-2）: 説明の文に「里親募集は停止しています」とある子。【トライアル決定】は【トライアル中】と同じく載せる
- 郡山市（city_koriyama-1）: 特記事項の「飼主へ返還」（「い」が無い）
- 川口市（city_kawaguchi-1）: 子ページの「※無事飼い主の元へ戻りました。」
- ながさき犬猫ネットの迷子（animal_net_nagasaki-3）: 備考の「無事見つかったとの連絡がありました」
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import Result, build
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _build(slug: str, html: str) -> Result:
    src = SOURCES[slug]
    return build(src, Recipe.load(ROOT / str(src.recipe)), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _nos(res: Result) -> list[str | None]:
    return [a["management_no"] for a in res.animals]


# --- 茨城県の公表 PDF ------------------------------------------------------------------------------------------
IBARAKI = ("pref_ibaraki_pdf-2", "pref_ibaraki_pdf-3")
IB_PDF = "https://www.pref.ibaraki.jp/hokenfukushi/doshise/hogo/documents/kouhyou1111.pdf"
IB_BANNER = "おうちに\n帰れたニャン！\n"


def _ibaraki(slug: str, text: str) -> list[str | None]:
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return _nos(build(SOURCES[slug], recipe, [Doc(url=IB_PDF, pdf_text=text, pdf_tables=[])]))


def _ib_text() -> str:
    """26-0834 と 26-0835 の 2 頭とも収容中の公表 PDF（fixture の 26-0835 から絵の文字を除いたもの）。"""
    text = _fx("w006_pref_ibaraki_pdf-2_returned_wb20261119.txt")
    return text.replace("雑種帰れた犬ワ猫種ン！", "雑種 犬猫種").replace("石岡市大砂\nおうちに\n", "石岡市大砂\n")


@pytest.mark.parametrize("slug", IBARAKI)
def test_ibaraki_banner_above_the_number_drops_that_animal(slug: str) -> None:
    # 絵は枠の中の写真の上に貼られることがあり、文字は管理番号の行より先に読まれる（2026-12-22 の公表分）
    text = _ib_text()
    assert _ibaraki(slug, text) == ["26-0834", "26-0835"]
    assert _ibaraki(slug, text.replace("26-0834 市町村", IB_BANNER + "26-0834 市町村")) == ["26-0835"]


@pytest.mark.parametrize("slug", IBARAKI)
def test_ibaraki_banner_in_the_lower_box_does_not_drop_the_animal_above(slug: str) -> None:
    # 同じ段の下の枠の写真に貼られた絵は、上の子の備考の行と下の子の番号の行の間に出る。外すのは下の子だけ
    lower = IB_BANNER + "26-0836 市町村地区名 水戸市\n収容日 2026/11/11 公表期限 2026/11/20\n種類 雑種 犬猫種 猫\n毛色 黒 性別 メス\n体格 中 首輪 無\n備考\n"
    text = _ib_text().replace("備考\n", "備考\n" + lower, 1)
    assert "26-0836" in text
    assert _ibaraki(slug, text) == ["26-0834", "26-0835"]


@pytest.mark.parametrize("slug", IBARAKI)
def test_ibaraki_banner_over_the_note_of_the_upper_box_drops_the_upper_animal_only(slug: str) -> None:
    # 「おうちに」が上の子の備考の行より前にあれば、絵は上の子のもの
    lower = "おうちに\n備考\n帰れたワン！\n26-0836 市町村地区名 水戸市\n収容日 2026/11/11 公表期限 2026/11/20\n種類 雑種 犬猫種 猫\n毛色 黒 性別 メス\n体格 中 首輪 無\n備考\n"
    text = _ib_text().replace("備考\n", lower, 1)
    assert _ibaraki(slug, text) == ["26-0836", "26-0835"]


@pytest.mark.parametrize("slug", IBARAKI)
@pytest.mark.parametrize("broken", ["マルチーズ風帰れ犬た猫種ワン！犬", "雑種 帰犬れ猫たワ種ン！犬"])
def test_ibaraki_banner_mixed_with_the_words_below_drops_that_animal(slug: str, broken: str) -> None:
    # 絵の文字の間に下の欄の文字が入ると「帰れた」の並びが切れる（2026-12-24 の公表分は「帰れ犬た猫種ワン！」）
    text = _fx("w006_pref_ibaraki_pdf-2_returned_wb20261119.txt").replace("雑種帰れた犬ワ猫種ン！", broken)
    assert broken in text and "帰れた" not in text
    assert _ibaraki(slug, text) == ["26-0834"]


@pytest.mark.parametrize("slug", IBARAKI)
def test_ibaraki_banner_over_the_number_line_does_not_drop_the_animal_before(slug: str) -> None:
    # 絵の文字が番号の行に重なって「市町村地区名」が崩れても、前の子の続きとして読まない
    text = _ib_text().replace("26-0835 市町村地区名 石岡市大砂\n", "26-0835 市お町う村ち地に区名 石岡市大砂\n帰れたワン！\n")
    assert _ibaraki(slug, text) == ["26-0834"]


# --- 那覇市（譲渡犬・譲渡猫） -------------------------------------------------------------------------------------
def test_naha_drops_the_animal_whose_photo_is_the_other_adopted_image() -> None:
    html = _fx("w006_city_naha-1_20261123.html").replace("joutosaremashita.jpg", "joutosareta.png").replace('alt="譲渡されました"', 'alt="まこ"')
    assert "joutosareta.png" in html and "譲渡されました" not in html
    assert [a["name"] for a in _build("city_naha-1", html).animals] == ["フーガ", "平次(へいじ)", "ちよ"]


# --- 鳥取市（譲渡） ----------------------------------------------------------------------------------------------
TOTTORI = "t656_city_tottori-2_20261129.html"


@pytest.mark.parametrize("words", ["里親募集は停止しています", "里親募集を一時停止しております", "募集は停止中です"])
def test_tottori_2_drops_the_cat_whose_description_says_recruiting_is_stopped(words: str) -> None:
    html = _fx(TOTTORI)
    assert "R6_TC52" in _nos(_build("city_tottori-2", html))
    stopped = html.replace("穏やかに過ごしています☆", f"穏やかに過ごしているので、{words}☆")
    assert stopped != html
    before, after = _nos(_build("city_tottori-2", html)), _nos(_build("city_tottori-2", stopped))
    assert after == [n for n in before if n != "R6_TC52"]


def test_tottori_2_lists_the_animal_whose_trial_was_decided() -> None:
    # 【トライアル決定】は譲渡の決定ではない。【トライアル中】と同じく載せる（2026-10-07 の決定）
    html = _fx(TOTTORI)
    row = html.index("<p>R8-TD3</p>")
    mark = html.rindex("【里親募集中】", 0, row)
    trial = html[:mark] + "【トライアル決定】" + html[mark + len("【里親募集中】"):]
    assert _nos(_build("city_tottori-2", trial)) == _nos(_build("city_tottori-2", html))
    decided = html[:mark] + "【トライアル決定】【譲渡決定】" + html[mark + len("【里親募集中】"):]
    assert "R8-TD3" not in _nos(_build("city_tottori-2", decided))


# --- 郡山市（保護している犬・猫） ----------------------------------------------------------------------------------
@pytest.mark.parametrize("words", ["飼主へ返還", "飼主に返還", "飼い主に返還", "飼い主様へ返還"])
def test_koriyama_1_drops_the_dog_returned_in_the_other_spelling(words: str) -> None:
    html = _fx("t519v_g3_koriyama1_202502.html")
    spelled = html.replace("飼い主へ返還", words)
    assert spelled != html
    assert _nos(_build("city_koriyama-1", spelled)) == ["16", "17"]


# --- 川口市（迷子・保護動物） ---------------------------------------------------------------------------------------
K1 = "city_kawaguchi-1"


def _kawaguchi(children: dict[str, str | None]) -> Collected:
    """入口に children（番号 → 子ページ。None は開けないページ）へのリンクが並ぶ日。"""
    url = SOURCES[K1].url
    base = url.rsplit("/", 1)[0]
    soup = BeautifulSoup(_fx("t519v_g4a_kawaguchi-1_20250605_zero.html"), "lxml")
    ul = soup.select_one("#contents-in ul.level1col2")
    assert ul is not None
    for no in children:
        li = soup.new_tag("li", attrs={"class": "page"})
        a = soup.new_tag("a", attrs={"href": f"{base}/{no}.html"})
        a.string = "令和8年11月9日収容【 犬・柴犬】"
        li.append(a)
        ul.append(li)
    pages = {url: str(soup)} | {f"{base}/{no}.html": html for no, html in children.items() if html is not None}
    return collect_one(SOURCES[K1], FakeFetcher(pages))


def _k1_child(returned: bool, where: str = "row") -> str:
    html = _fx("t519v_g4a_kawaguchi-1_20261021_child.html")
    if not returned:
        return html
    if where == "row":
        return html.replace("<p>収容日：令和8年10月20日</p>", "<p>収容日：令和8年10月20日</p>\n<p>※無事飼い主の元へ戻りました。</p>")
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    assert h1 is not None
    h1.append("※無事飼い主のもとへ戻りました")
    return str(soup)


@pytest.mark.parametrize("where", ["row", "heading"])
def test_kawaguchi_1_day_with_only_a_returned_animal_is_zero(where: str) -> None:
    c = _kawaguchi({"53114": _k1_child(True, where)})
    assert (c.status, c.error) == ("empty", None)


def test_kawaguchi_1_keeps_the_animal_that_is_not_returned() -> None:
    c = _kawaguchi({"53114": _k1_child(True), "53115": _k1_child(False)})
    assert c.status == "ok" and c.result is not None
    assert [a["shelter_date"] for a in c.result.animals] == ["令和8年10月20日"]


def test_kawaguchi_1_returned_animal_and_an_unread_page_is_not_zero() -> None:
    # もう 1 頭のページが開けない日に、返った子だけを見て 0 頭にしない
    assert _kawaguchi({"53114": _k1_child(True), "53115": None}).status != "empty"


# --- ながさき犬猫ネット（迷子） --------------------------------------------------------------------------------------
NAG = "https://animal-net.pref.nagasaki.jp"
NAG_NOS = ["20155", "20152", "20108", "20106", "20102"]


def _nagasaki(note: dict[str, str]) -> Collected:
    """note（番号 → 備考の頭に足す文）を入れた迷子の一覧。"""
    pages = {f"{NAG}/maigo/?animal-type={t}": _fx(f"w006_animal_net_nagasaki-3_list_{t}_20261107.html") for t in ("dog", "cat", "others")}
    for no in NAG_NOS:
        html = _fx(f"w006_animal_net_nagasaki-3_no{no}_20261107.html")
        if no in note:
            assert html.count("<p><span>備考</span></p>\n<p>") == 1
            html = html.replace("<p><span>備考</span></p>\n<p>", f"<p><span>備考</span></p>\n<p>{note[no]}<br/>\n")
        pages[f"{NAG}/animal/no-{no}/"] = html
    return collect_one(SOURCES["animal_net_nagasaki-3"], FakeFetcher(pages))


def test_nagasaki_3_drops_the_pet_that_was_found() -> None:
    c = _nagasaki({"20102": "☆（12/11）無事見つかったとの連絡がありました。ご覧いただき、ありがとうございました☆"})
    assert c.status == "ok" and c.result is not None
    assert _nos(c.result) == [n for n in _nos(_nagasaki({}).result) if n != "20102"]   # type: ignore[arg-type]


def test_nagasaki_3_keeps_the_pet_whose_owner_asks_to_be_told_when_it_is_found() -> None:
    c = _nagasaki({"20102": "見つかりましたら、ご連絡よろしくお願いします。無事に見つかりますように。"})
    assert c.result is not None and "20102" in _nos(c.result)


def test_nagasaki_3_day_when_every_pet_was_found_is_zero() -> None:
    c = _nagasaki(dict.fromkeys(NAG_NOS, "無事に見つかりました。"))
    assert (c.status, c.error) == ("empty", None)
