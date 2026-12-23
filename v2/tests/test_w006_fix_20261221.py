"""W006 2026-12-21 の通知の直し: 鹿児島市（保護犬）city_kagoshima-1 の「載っている子が全員返還済み」の日（ネットワークなし）。

12/18 から「0 頭で empty_text も無い（行 0・捨てた 0）」（failed）。ページに載っているのは 2 頭（No.260082・No.261522）で、
どちらも見出し（h2）に「（飼い主のもとへ戻りました）」が付いている。全員返還済みの日は、0 頭を示す文がページに出ない。
返還済みの子は row_filter の text_lacks が行を数える前に落とすので、「行 0・捨てた 0」になり 0 頭の根拠が無かった。

直し: 返還済みの行を、数える除外（row_filter.field_lacks）で落とす。落とす語は前と同じ「戻りました」。
読んだ行が全部これで落ちた日は、エンジンの「全行除外」の決まり（docs/RECIPE.md。本文の入れ物があること）で 0 頭と確定する。
この掲載元だけの 0 頭の根拠は足さない。子のいる日に読める子は変えない。
除外が 0 頭の根拠になるので、いる子を除外に数えないこと:
  - 返還済みの印は、見出し（h2）だけで見る。段落に「戻りました」がある子は、載っている子として読む。
  - 「No」も「戻りました」も無い見出しは、動物にせず、除外にも数えない（field_required）。1 つでもあれば、残りが全員返還済みでも 0 頭にしない。

fixture は script・style を落とした実ページ: 12/21 の全員返還済みの日と、12/17 の収集が保存した「6 頭のうち 5 頭が返還済みで、子が 1 頭」の日。
11/7 の子のいる日は既存の fixture（w006a_city_kagoshima-1_20261107.html）。それ以外の日は、実ページから作った合成。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "city_kagoshima-1"
ALL_RETURNED = "w006_city_kagoshima-1_all_returned_20261221.html"
ONE_LIVE = "w006_city_kagoshima-1_one_live_20261217.html"
NOV7 = "w006a_city_kagoshima-1_20261107.html"
RETURNED = "除外語（h2_text: 戻りました）"                                  # 返還済みの行を落とした理由（数える除外）
ALL_EXCLUDED = "all_excluded+container"                                   # エンジンの「全行除外」の決まりで確定した 0 頭
FIRST_H2 = "<h2>No.260082"                                                # 1 頭目（返還済み）の見出しの頭
AFTER_BODY = '<div id="tmp_inquiry">'                                     # 本文（#tmp_contents）のすぐ後ろ
MARKED_1 = 'No.260082<span class="txt_green">（飼い主のもとへ戻りました）</span>'
PHOTO = '<img alt="260099" src="/kenkofukushi/hokenjo/seiei-jueki/kurashi/dobutsu/kainushi/joho/images/260099.jpg"/>'
DETAILS = f"<p>{PHOTO}保護日：令和8年12月19日（土曜日）</p><p>保護場所：宇宿町</p><p>種類：雑種</p><p>性別：雄</p>"   # 新しい子の段落（合成）


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(html: str) -> Collected:
    return collect_one(SOURCES[SLUG], FakeFetcher({SOURCES[SLUG].url: html}))


def _hits(html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{SLUG}.yaml")
    doc = Doc(url=SOURCES[SLUG].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def _swap(html: str, old: str, new: str, count: int = -1) -> str:
    assert old in html, old
    return html.replace(old, new, count)


def _headings(html: str) -> list[str]:
    return [h.get_text("", strip=True) for h in BeautifulSoup(html, "lxml").select("#tmp_contents > h2")]


def _reasons(c: Collected) -> list[str]:
    assert c.result is not None
    return [d.reason for d in c.result.dropped]


# --- 実ページ ----------------------------------------------------------------------------------------------------------
def test_dec21_page_lists_two_dogs_and_both_are_returned() -> None:
    heads = _headings(_fx(ALL_RETURNED))
    assert heads == ["No.260082（飼い主のもとへ戻りました）", "No.261522（飼い主のもとへ戻りました）"]


def test_all_listed_dogs_returned_confirms_zero() -> None:
    c = _collect(_fx(ALL_RETURNED))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == ALL_EXCLUDED
    assert c.result.rows == 2 and _reasons(c) == [RETURNED, RETURNED]   # 読んだ 2 行が、どちらも返還済みとして数えられた


@pytest.mark.parametrize("name,want,returned", [
    (ONE_LIVE, ["261529"], 5),                        # 6 頭のうち 5 頭が返還済みで、子が 1 頭
    (NOV7, ["260039", "260075", "260073"], 2),        # 6 つの見出しのうち 2 つが返還済み・1 つが重複
])
def test_days_with_a_live_dog_are_read_as_before_and_are_not_zero(name: str, want: list[str], returned: int) -> None:
    html = _fx(name)
    assert _hits(html) == []                                          # 0 頭を示す文は、子のいる日のページに出ない
    c = _collect(html)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == want
    assert _reasons(c).count(RETURNED) == returned                    # 返還済みの子は、数えたうえで落ちる
    assert all("h2_text" not in a for a in c.result.animals)          # 除外判定用の項目は、子に出ない


def test_five_returned_dogs_with_blank_lines_at_the_end_confirm_zero() -> None:
    """12/17 のページから子（No.261529）の塊を抜いた日（合成）: 返還済みの 5 頭だけが残り、最後に空の行が 2 つある。"""
    html = _fx(ONE_LIVE)
    start, end = html.index("<h2>No.261529</h2>"), html.index("<h2>No.261522")
    html = html[:start] + html[end:]
    assert len(_headings(html)) == 5 and html.count("<p>\xa0</p>") == 2   # 空の行は &nbsp; だけの段落
    c = _collect(html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == ALL_EXCLUDED
    assert c.result.rows == 5 and _reasons(c) == [RETURNED] * 5


# --- 返還済みの印（合成） ------------------------------------------------------------------------------------------------
def test_returned_mark_removed_from_one_dog_reads_that_dog() -> None:
    """片方の印が消えた日（合成）: その子は載っている子として読む。"""
    c = _collect(_swap(_fx(ALL_RETURNED), MARKED_1, "No.260082", 1))
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == ["260082"]


def test_returned_word_changed_on_every_dog_is_not_zero() -> None:
    """印が別の言い方に変わった日（合成）は、0 頭の根拠にならない（子として読まれる）。"""
    html = _swap(_fx(ALL_RETURNED), "飼い主のもとへ戻りました", "新しい飼い主が決まりました")
    c = _collect(html)
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None and len(c.result.animals) == 2


def test_returned_mark_written_as_on_oct5_is_still_returned() -> None:
    """10/5 の実ページの書き方「（飼い主のもとに戻りました）」に戻った日（合成）: 落とす語は「戻りました」なので、返還済みのまま。"""
    html = _swap(_fx(ALL_RETURNED), "飼い主のもとへ戻りました", "飼い主のもとに戻りました")
    c = _collect(html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == ALL_EXCLUDED


# --- 返還済みの子が残ったまま、新しい子が載った日（合成）: 0 頭にしない ------------------------------------------------------
@pytest.mark.parametrize("note", [
    "<p>その他：一度飼い主のもとへ戻りましたが、再び保護されました。</p>",
    "<p>※「飼い主のもとへ戻りました」の表示がある犬は、返還済みです。</p>",
])
def test_live_dog_whose_paragraph_mentions_the_word_is_read(note: str) -> None:
    """見出しに印の無い子は、段落に「戻りました」があっても、載っている子として読む。"""
    c = _collect(_swap(_fx(ALL_RETURNED), FIRST_H2, f"<h2>No.260099</h2>{DETAILS}{note}" + FIRST_H2, 1))
    assert c.status == "ok", (c.status, c.result.empty_evidence if c.result else None)
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == ["260099"]


@pytest.mark.parametrize("heading", ["№260099", "Ｎｏ．260099"])
@pytest.mark.parametrize("body", [DETAILS, "<p>種類：雑種</p>"])
def test_heading_with_another_form_of_no_next_to_returned_dogs_is_not_zero(heading: str, body: str) -> None:
    """「No」を全角や記号で書いた見出しがある日は、残りが全員返還済みでも 0 頭にしない（字をそろえると「No」になる。写真か保護日があれば子として読み、どちらも無ければ failed）。"""
    c = _collect(_swap(_fx(ALL_RETURNED), FIRST_H2, f"<h2>{heading}</h2>{body}" + FIRST_H2, 1))
    assert c.status != "empty", (heading, c.result.empty_evidence if c.result else None)


@pytest.mark.parametrize("heading", ["NO.260099", "保護犬 260099", "260099", "お知らせ"])
@pytest.mark.parametrize("body", [DETAILS, "<p>種類：雑種</p>"])
def test_heading_without_no_next_to_returned_dogs_is_neither_a_dog_nor_zero(heading: str, body: str) -> None:
    """「No」の無い見出しは、写真や保護日が付いていても動物にしない。残りが全員返還済みでも 0 頭にもしない（failed。子かどうかを人が見る）。"""
    c = _collect(_swap(_fx(ALL_RETURNED), FIRST_H2, f"<h2>{heading}</h2>{body}" + FIRST_H2, 1))
    assert c.status == "failed", (heading, c.status, c.result.empty_evidence if c.result else None)


# --- 行が読めない日は 0 頭にしない（合成） ----------------------------------------------------------------------------------
def test_heading_level_changed_is_not_zero() -> None:
    """見出しの作りが全部変わった日（合成: h2 → h3）は、行が 1 つも読めないので 0 頭にしない。"""
    html = _swap(_swap(_fx(ALL_RETURNED), "<h2>", "<h3>"), "</h2>", "</h3>")
    assert _headings(html) == []
    c = _collect(html)
    assert c.status == "failed", (c.status, c.result.empty_evidence if c.result else None)


def test_day_with_the_zero_sentence_and_no_dog_is_still_zero() -> None:
    """子が 1 頭も載っていない日の文（今までの根拠）は、そのまま効く（合成: 子の塊を全部抜いて文を入れた日）。"""
    html = _fx(ALL_RETURNED)
    html = html[:html.index(FIRST_H2)] + "<p>現在、保護犬はいません。</p>\n</div>\n" + html[html.index(AFTER_BODY):]
    assert _headings(html) == []
    c = _collect(html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"
