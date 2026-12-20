"""W006 2026-12-21 の通知の直し: 鹿児島市（保護犬）city_kagoshima-1 の「載っている子が全員返還済み」の日（ネットワークなし）。

12/18 から「0 頭で empty_text も無い（行 0・捨てた 0）」（failed）。ページに載っているのは 2 頭（No.260082・No.261522）で、
どちらも見出し（h2）に「（飼い主のもとへ戻りました）」が付いている。全員返還済みの日は、0 頭を示す文がページに出ない。
返還済みの子は row_filter の text_lacks が行を数える前に落とすので、「行 0・捨てた 0」になり 0 頭の根拠が無かった。

0 頭の根拠（empty_absent）は、次の全部がそろった日だけにする。
  - 子の見出し（#tmp_contents > h2）がある。
  - ページの見出し（h2）が全部「（飼い主のもとへ戻りました）」の付いた返還済みの子。
  - 返還済みの子の塊の外に、子の気配が無い。気配は、別の作りの入れ物（h3・div・表）、写真、「保護日」の行。
1 つでも欠けた日は 0 頭にしない（failed で通知される）。新しい子が別の作りで載った日に、黙って 0 頭と出さないため。
印の書き方が変わった日も 0 頭にしない（新しい書き方は、見てから足す）。

fixture は script・style を落とした実ページ: 12/21 の全員返還済みの日と、12/17 の収集が保存した「6 頭のうち 5 頭が返還済みで、子が 1 頭」の日。
11/7 の子のいる日は既存の fixture（w006a_city_kagoshima-1_20261107.html）。それ以外の日は、実ページから作った合成。
"""

import re
from pathlib import Path

import pytest
import yaml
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
CHILD_DAYS = {   # 子のいる日 → 読める子の管理番号
    ONE_LIVE: ["261529"],                                                       # 6 頭のうち 5 頭が返還済みで、子が 1 頭
    "w006a_city_kagoshima-1_20261107.html": ["260039", "260075", "260073"],    # 6 つの見出しのうち 2 つが返還済み・1 つが重複
}
PHOTO = '<img align="left" alt="260099" height="315" src="/kenkofukushi/hokenjo/seiei-jueki/kurashi/dobutsu/kainushi/joho/images/260099.jpg" width="420"/>'
REST = "<p>保護期限：令和8年12月28日（月曜日）</p><p>保護場所：宇宿町</p><p>種類：雑種</p><p>性別：雄</p><p>体格：中</p><p>推定年齢：3歳</p><p>首輪他：なし</p>"
DETAILS = f"<p>{PHOTO}保護日：令和8年12月19日（土曜日）</p>{REST}"          # 新しい子の 8 行（合成）
FIRST_H2 = "<h2>No.260082"                                                # 1 頭目（返還済み）の見出しの頭
LAST_P = "<p>首輪他：ハーネス・黒柄リード付き</p>"                           # 2 頭目（返還済み）の最後の行
AFTER_BODY = '<div id="tmp_inquiry">'                                     # 本文（#tmp_contents）のすぐ後ろ
MARKED_1 = 'No.260082<span class="txt_green">（飼い主のもとへ戻りました）</span>'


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


def _before_first(html: str, extra: str) -> str:
    return _swap(html, FIRST_H2, extra + FIRST_H2, 1)


def _headings(html: str) -> list[str]:
    return [h.get_text("", strip=True) for h in BeautifulSoup(html, "lxml").select("#tmp_contents > h2")]


# --- 実ページ ----------------------------------------------------------------------------------------------------------
def test_dec21_page_lists_two_dogs_and_both_are_returned() -> None:
    heads = _headings(_fx(ALL_RETURNED))
    assert heads == ["No.260082（飼い主のもとへ戻りました）", "No.261522（飼い主のもとへ戻りました）"]


def test_all_listed_dogs_returned_confirms_zero() -> None:
    c = _collect(_fx(ALL_RETURNED))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_absent"


@pytest.mark.parametrize("name,want", list(CHILD_DAYS.items()))
def test_days_with_a_live_dog_are_read_as_before_and_are_not_zero(name: str, want: list[str]) -> None:
    html = _fx(name)
    assert any("戻りました" in h for h in _headings(html))   # 返還済みの子も同じページに載っている日
    assert _hits(html) == []
    c = _collect(html)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == want


def test_five_returned_dogs_with_blank_lines_at_the_end_confirm_zero() -> None:
    """12/17 のページから子（No.261529）の塊を抜いた日（合成）: 返還済みの 5 頭だけが残り、最後に空の行が 2 つある。"""
    html = _fx(ONE_LIVE)
    start, end = html.index("<h2>No.261529</h2>"), html.index("<h2>No.261522")
    html = html[:start] + html[end:]
    assert len(_headings(html)) == 5 and html.count("<p>\xa0</p>") == 2   # 空の行は &nbsp; だけの段落
    c = _collect(html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_absent"


# --- 返還済みの子が残ったまま、新しい子が別の作りで載った日（合成）: 0 頭にしない -------------------------------------------
NEW_DOG_ELSEWHERE = {
    "h3 の見出し": lambda h: _before_first(h, f"<h3>No.260099</h3>{DETAILS}"),
    "div で包んだ塊": lambda h: _before_first(h, f"<div><h2>No.260099</h2>{DETAILS}</div>"),
    "太字の段落の見出し": lambda h: _before_first(h, f"<p><strong>No.260099</strong></p>{DETAILS}"),
    "見出しの無い表": lambda h: _before_first(
        h, "<table><tr><th>保護日</th><td>令和8年12月19日</td></tr><tr><th>種類</th><td>雑種</td></tr></table>"),
    "本文の外の塊": lambda h: _swap(h, AFTER_BODY, f"<div><h2>No.260099</h2>{DETAILS}</div>" + AFTER_BODY, 1),
    "注意事項のリストの中の見出し": lambda h: _swap(
        h, "</ul>\n" + FIRST_H2, f"<li><h2>No.260099</h2>{DETAILS}</li></ul>\n" + FIRST_H2, 1),
    "見出しの無い段落（返還済みの子の前）": lambda h: _before_first(h, DETAILS),
    "見出しの無い段落（返還済みの子の後ろ・写真なし）": lambda h: _swap(
        h, LAST_P, LAST_P + "<p>保護日：令和8年12月19日（土曜日）</p>" + REST, 1),
    "見出しの無い段落（返還済みの子の後ろ・項目名が違う）": lambda h: _swap(
        h, LAST_P, LAST_P + f"<p>{PHOTO}収容日：令和8年12月19日</p><p>収容場所：宇宿町</p>", 1),
    "返還済みの見出しの下に 2 頭分": lambda h: _swap(h, LAST_P, LAST_P + DETAILS, 1),
}


@pytest.mark.parametrize("label", list(NEW_DOG_ELSEWHERE))
def test_new_dog_listed_in_another_shape_next_to_returned_dogs_is_not_zero(label: str) -> None:
    html = NEW_DOG_ELSEWHERE[label](_fx(ALL_RETURNED))
    assert len([h for h in _headings(html) if "（飼い主のもとへ戻りました）" in h]) == 2   # 返還済みの 2 頭は元のまま
    c = _collect(html)
    assert c.status == "failed", (label, c.status, c.result.empty_evidence if c.result else None)


def test_live_dog_whose_heading_is_wrapped_is_not_zero() -> None:
    """12/17 のページで、子（No.261529）の見出しだけが div に包まれた日（合成）。行には読めないが、0 頭にもしない。"""
    html = _swap(_fx(ONE_LIVE), "<h2>No.261529</h2>", "<div><h2>No.261529</h2></div>", 1)
    assert _collect(html).status == "failed"


def test_new_dog_under_an_unusual_heading_is_not_zero() -> None:
    """返還済みの 2 頭の上に、「No」の無い見出しで新しい子が載った日（合成）。行には読めないが、0 頭にもしない。"""
    c = _collect(_before_first(_fx(ALL_RETURNED), f"<h2>保護犬 260099</h2>{DETAILS}"))
    assert c.status == "failed", (c.status, c.error)


# --- 見出しの文（合成） ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("heading", [
    "No.260099（先に保護された犬は飼い主のもとへ戻りました）",   # 別の子の話が見出しに入った
    "No.260099（飼い主が戻りましたらご連絡ください）",           # 「戻りました」が別の意味で入った
])
def test_new_dog_whose_heading_mentions_the_word_in_another_sense_is_not_zero(heading: str) -> None:
    c = _collect(_before_first(_fx(ALL_RETURNED), f"<h2>{heading}</h2>{DETAILS}"))
    assert c.status == "failed", (heading, c.status)


@pytest.mark.parametrize("mark", ["(飼い主のもとへ戻りました)", "（飼い主のもとに戻りました）", "【戻りました】"])
def test_returned_mark_written_in_a_new_way_is_not_zero(mark: str) -> None:
    """印の書き方が変わった日（合成）: 行は今までどおり落ちるが、0 頭の根拠にはしない（新しい書き方は、見てから足す）。"""
    html = _swap(_fx(ALL_RETURNED), "（飼い主のもとへ戻りました）", mark, 1)
    assert _collect(html).status == "failed"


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


def test_heading_level_changed_is_not_zero() -> None:
    """見出しの作りが全部変わった日（合成: h2 → h3）は、子の見出しが見つからないので 0 頭にしない。"""
    html = _swap(_swap(_fx(ALL_RETURNED), "<h2>", "<h3>"), "</h2>", "</h3>")
    assert _headings(html) == []
    assert _collect(html).status == "failed"


# --- レシピの中のつじつま ------------------------------------------------------------------------------------------------
def test_every_heading_counted_as_returned_is_also_dropped_from_the_rows() -> None:
    """0 頭の根拠が「返還済み」とみなす見出しは、行の除外（text_lacks）でも必ず落ちること。
    根拠の印（長い言い方）が、行の除外語（短い言い方）を含んでいれば成り立つ。逆向きにずれた日は failed になるだけで、0 頭にはならない。"""
    raw = yaml.safe_load((ROOT / "recipes" / f"{SLUG}.yaml").read_text(encoding="utf-8"))
    lacks = raw["row_filter"]["text_lacks"]
    marks = re.findall(r"h2:not\(:-soup-contains\(([^)]*)\)\)", raw["empty_absent"]["none"])
    phrases = [p for m in marks for p in re.findall(r"'([^']+)'", m)]
    assert phrases, raw["empty_absent"]["none"]
    assert all(any(w in p for w in lacks) for p in phrases), (phrases, lacks)


def test_day_with_the_zero_sentence_and_no_dog_is_still_zero() -> None:
    """子が 1 頭も載っていない日の文（今までの根拠）は、そのまま効く（合成: 子の塊を全部抜いて文を入れた日）。"""
    html = _fx(ALL_RETURNED)
    html = html[:html.index(FIRST_H2)] + "<p>現在、保護犬はいません。</p>\n</div>\n" + html[html.index(AFTER_BODY):]
    assert _headings(html) == []
    c = _collect(html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"
