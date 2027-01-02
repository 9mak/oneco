"""AI が「ほかのページも見たい」と答えた晩は、そのページを 3 つまで開いて、もう 1 回だけ聞く（W006 T704）。"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from collector import night_ask, night_fix
from collector import run as run_mod
from collector.claude_fallback import PaidRepairError, RepairError
from collector.fetch import FakeFetcher
from test_night_ask_t704_20261230 import ANIMALS, HOST, LIST, NEW, URL, _answer, _li, _page, _src
from test_night_fix_run_t704_20261231 import (
    C1,
    FIXED,
    LIST_FIXED,
    OLD,
    FixNight,
    _cards,
    _child,
    _draft,
    _entry,
    _found,
)

MORE = f"{URL}list2.html"
ENTRY = _page(text="犬の一覧は<a href='list2.html'>こちら</a>")   # 一覧が別のページに移った
FOLLOW = 'steps:\n  - follow_all: "p a@href"\n    skip_errors: true\n' + FIXED
WANT = _answer("unclear", need=("list2.html",))


@pytest.fixture
def night(tmp_path, monkeypatch) -> FixNight:
    n = FixNight(tmp_path, monkeypatch)
    n.run("2026-12-01", ANIMALS)
    return n


def test_the_page_the_ai_asks_for_is_shown_and_its_animals_are_published(night):
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT, _draft(FOLLOW), again=_found("26-0102"))
    assert ["26-0102" in text for _, text in night.asked] == [False, True] and night.numbers("2026-12-02") == ["26-0102"]
    assert "$0.48" in night.message("2026-12-02")   # 問い 2 回と案 1 回
    kept = night.data / "repair_attempts" / "2026-12-02"
    assert any(b"26-0102" in p.read_bytes() for p in (kept / "pages" / "w1").glob("*.bin"))
    assert MORE in next(kept.glob("w1-ask-*.yaml")).read_text(encoding="utf-8")


@pytest.mark.parametrize("link, need", [
    ("<a href='list2.html'>一覧</a>", MORE),
    ("<a href='list2.html'>一覧</a>", " list2.html\n"),
    ("<a href='list2.html#dogs'>一覧</a>", "list2.html#dogs"),
    ("<a href='list2.html?a=1&amp;b=2'>一覧</a>", "list2.html?a=1&amp;b=2"),
    ("<map><area href='list2.html'></map>", "list2.html"),
    ("<iframe src='list2.html'></iframe>", "list2.html"),
    ("<a href='http://[x'>地図</a><a href='list2.html'>一覧</a>", "list2.html"),
], ids=["絶対の URL で答えた", "空白が付いた", "ページの中の位置つき", "HTML の書き方のまま", "地図のリンク", "埋め込んだページ", "壊れたリンクもあるページ"])
def test_the_link_is_found_however_the_ai_writes_it(night, link, need):
    url = f"{MORE}?a=1&b=2" if "?" in link else MORE
    night.run("2026-12-02", {URL: _page(text=link), url: _cards("26-0102")}, _answer("unclear", need=(need,)), _draft(FOLLOW), again=_found("26-0102"))
    assert len(night.asked) == 2 and "26-0102" in night.asked[1][1]


@pytest.mark.parametrize("need", [
    ("list2.html",), (MORE,), ("https://ads.example.com/x.html",), (f"{HOST}/other/",), ("list3.html",)],
    ids=["今夜のページに無いリンク", "今夜のページに無い URL", "ほかのサイト", "台帳の別の行", "開けないページ"])
def test_only_links_of_tonight_on_the_same_site_are_opened(tmp_path, monkeypatch, need):
    other = _src(tmp_path, slug="w2", url=f"{HOST}/other/")
    other.enabled = False
    night = FixNight(tmp_path, monkeypatch, _src(tmp_path), other)
    night.sources, night.registry = night.sources[:1], night.sources
    monkeypatch.setattr(night_fix, "load_sources", lambda: night.registry)
    night.run("2026-12-01", ANIMALS)
    page = _page(text="".join(f"<a href='{h}'>一覧</a>" for h in ("https://ads.example.com/x.html", "/other/", "list3.html")))
    night.run("2026-12-02", {URL: page, MORE: _cards("26-0102"), f"{HOST}/other/": _cards("26-0102"), "https://ads.example.com/x.html": _cards("26-0102")},
              _answer("unclear", need=need))
    assert len(night.asked) == 1 and "AI の読み: 決められない" in night.message("2026-12-02")


def test_three_pages_at_most_and_one_more_question(night):
    links = [f"p{n}.html" for n in range(1, 6)]
    page = _page(text="".join(f"<a href='{h}'>{h}</a>" for h in links))
    want = _answer("animals", animals=1, need=tuple(links))
    night.run("2026-12-02", {URL: page, **{f"{URL}{h}": _cards(f"26-010{n}") for n, h in enumerate(links)}}, want)
    assert len(night.asked) == 2 and [f"26-010{n}" in night.asked[1][1] for n in range(5)] == [True, True, True, False, False]
    assert "AI がほかのページも見たいと答えた" in night.message("2026-12-02") and night.numbers("2026-12-02") == []


def _none_with(*links: str) -> str:
    """いないと書いてあるが、別のページへのリンクもある入口。"""
    return _page(text=NEW + "".join(f"<br><a href='{h}'>収容した動物の情報</a>" for h in links))


def test_zero_is_published_when_every_page_the_ai_asked_for_was_shown(night):
    links = ("cat/", "dog/")
    out = night.run("2026-12-02", {URL: _none_with(*links), **{f"{URL}{h}": _page(text="お知らせ") for h in links}}, _answer("unclear", need=links), again=_answer(quote=NEW))
    assert len(night.asked) == 2 and out["w1"]["status"] == "empty" and night.row("2026-12-02")["ai_zero"]


@pytest.mark.parametrize("need, status", [
    (("cat/", "dog/"), 503), (("cat/", "dog/"), 404), (("cat/", "https://ads.example.com/dog/"), None), (("cat/", "gone.html"), None),
    (("1.html", "2.html", "3.html", "dog/"), None)],
    ids=["開けない", "消えた", "ほかのサイト", "リンクに無い", "4 つ目"])
def test_a_page_that_was_not_shown_stops_the_zero(night, need, status):
    """AI が見たいと答えたのに見せられなかったページには、子がいるかもしれない。2 回目の「いない」だけでは 0 頭にしない。"""
    page = _none_with(*(h for h in need if h != "gone.html"))
    night.run("2026-12-02", {URL: page, **{f"{URL}{h}": _page(text="お知らせ") for h in need}}, _answer("unclear", need=need),
              status={f"{URL}dog/": status} if status else None, again=_answer(quote=NEW))
    assert len(night.asked) == 2 and "AI がほかのページも見たいと答えた" in night.why("2026-12-02")


def test_a_night_that_stopped_halfway_is_not_zero_after_the_second_question(tmp_path, monkeypatch):
    """AI の求めたページは開けても、レシピが辿る途中で止まって開いていないページは残っている。"""
    night = FixNight(tmp_path, monkeypatch, _src(tmp_path, recipe=LIST))
    night.run("2026-12-01", {URL: _entry(f"1={C1}"), C1: _child(1)})
    page = _entry(f"1={C1}").replace("</main>", f"<p>{NEW}</p><p><a href='list2.html'>一覧</a></p></main>")
    night.run("2026-12-02", {URL: page, MORE: _page(text="お知らせ")}, WANT, status={C1: 403}, again=_answer(quote=NEW))
    assert len(night.asked) == 2 and "ページを辿る途中で止まり" in night.why("2026-12-02")


def test_the_watch_still_tells_when_a_page_was_not_shown(night):
    """0 頭のまま本文が変わった晩。見せられなかったページがあれば、2 回目の「いない」で知らせを止めない。"""
    for day in ("2026-12-02", "2026-12-03", "2026-12-09"):   # 0 頭に変わってから 7 日は、本文が変わっても見ない
        night.run(day, _page(text=OLD), _answer(quote=OLD))
    page = _none_with("cat/", "dog/").replace(NEW, OLD)
    night.run("2026-12-10", {URL: page, f"{URL}cat/": _page(text="お知らせ")}, _answer("unclear", need=("cat/", "dog/")), status={f"{URL}dog/": 503}, again=_answer(quote=OLD))
    assert len(night.asked) == 2 and "知らせを止めなかった理由: AI がほかのページも見たいと答えた" in night.message("2026-12-10")


@pytest.mark.parametrize("status, shown", [(503, []), (404, ["26-0102"])], ids=["開けない", "消えた"])
def test_a_list_without_a_page_that_failed_to_open_is_not_used(night, status, shown):
    """2 回目の一覧に、開けなかったページの子は入っていない。消えたページには子もいない。"""
    page = _page(text="犬の一覧は<a href='list2.html'>1</a> <a href='list3.html'>2</a>")
    night.run("2026-12-02", {URL: page, MORE: _cards("26-0102")}, _answer("unclear", need=("list2.html", "list3.html")), *([_draft(FOLLOW)] if shown else []),
              status={f"{URL}list3.html": status}, again=_found("26-0102"))
    assert len(night.asked) == 2 and night.numbers("2026-12-02") == shown
    assert shown or "途中のページを開けなかった（HTTP 503）" in night.message("2026-12-02")


def test_a_sentence_on_a_page_the_recipe_does_not_read_is_no_proof_of_zero(night):
    """子がいる日にも出ている文かどうかを、控えで確かめられない。"""
    night.run("2026-12-02", {URL: ENTRY, MORE: _page(text=NEW, ul="x")}, WANT, again=_answer(quote=NEW))
    assert len(night.asked) == 2 and "引用が、今のレシピで読むページに無い" in night.why("2026-12-02")


def test_the_watch_asks_again_too(night):
    """レシピは 0 頭と読んだが、AI が別のページに子を見つけた晩。"""
    night.run("2026-12-02", {URL: ENTRY.replace("犬の一覧は", f"{OLD}。犬の一覧は"), MORE: _cards("26-0102")}, WANT, _draft(FOLLOW), again=_found("26-0102"))
    assert night.numbers("2026-12-02") == ["26-0102"] and ["empty_text" in text for _, text in night.asked] == [False, False]


def test_the_watch_keeps_what_the_first_answer_found(night):
    """2 回目を聞けなくても、1 回目に見つけた子は忘れない（忘れると、0 頭のまま次の晩から聞かなくなる）。"""
    page = _page(_li("26-0102", "/img/a2.jpg"), text=f"{OLD}<br><a href='list2.html'>次のページ</a>", ul="cards")
    night.run("2026-12-02", {URL: page, MORE: _cards("26-0103")}, _found("26-0102", need=("list2.html",)), again=RepairError("混んでいる"))
    assert len(night.asked) == 2 and night.state()["ai_saw"] == "2026-12-02" and "26-0102" in night.message("2026-12-02")


@pytest.mark.parametrize("path, asked", [("/other/", 1), ("/other/?p=2", 1), ("/other/26-0102.html", 1), ("/stopped/26-0102.html", 1), ("/cats/", 1), ("/others.html", 2), ("/cats/?p=2", 2), ("/pets/list2.html", 2)],
                         ids=["入口", "入口の 2 ページ目", "入口の下", "止めている行の入口の下", "今夜読む行の入口", "名前が似たページ", "今夜読む行の 2 ページ目", "自分のページ"])
def test_pages_below_the_entry_of_a_row_we_do_not_read_are_not_opened(tmp_path, monkeypatch, path, asked):
    """リンクだけ載せる行（断られた自治体も）の子は、ほかの行からも読まない。自分の入口がその下にある行は、自分のページを開ける。"""
    entries = (f"{HOST}/other/", f"{HOST}/", "https://www.other.example.com/cats/", f"{HOST}/cats/", f"{HOST}/stopped/")
    rows = [_src(tmp_path, slug=f"r{n}", url=url) for n, url in enumerate(entries)]
    for r in rows[:3]:
        r.mode = "link_only"
    rows[4].enabled = False
    night = FixNight(tmp_path, monkeypatch, _src(tmp_path))
    monkeypatch.setattr(night_fix, "load_sources", lambda: [*night.sources, *rows])
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", {URL: _page(text=f"<a href='{path}'>一覧</a>"), f"{HOST}{path}": _page(text="お知らせ")}, _answer("unclear", need=(path,)))
    assert len(night.asked) == asked


def test_the_time_is_checked_again_after_the_pages_were_opened(night, monkeypatch):
    slept, get = [0.0], FakeFetcher.get
    monkeypatch.setattr(night_ask, "time", SimpleNamespace(monotonic=lambda: time.monotonic() + slept[0]))

    def slow(self, url, encoding=None):
        slept[0] += (run_mod.AI_NIGHT_S - night_ask.TIMEOUT_S + 1) * (url == MORE)
        return get(self, url, encoding)

    monkeypatch.setattr(FakeFetcher, "get", slow)
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT)
    assert len(night.asked) == 1 and "AI の読み: 決められない" in night.message("2026-12-02")


def test_there_must_be_time_for_another_question(night, monkeypatch):
    slept, ask = [0], night._question
    monkeypatch.setattr(night_ask, "time", SimpleNamespace(monotonic=lambda: time.monotonic() + slept[0]))
    monkeypatch.setattr(night_ask, "default_question", lambda: lambda *a: slept.insert(0, run_mod.AI_NIGHT_S - night_ask.TIMEOUT_S + 1) or ask(*a))
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT)
    assert len(night.asked) == 1 and "AI の読み: 決められない" in night.message("2026-12-02")


@pytest.mark.parametrize("error, cost", [
    (RepairError("混んでいる"), "$0.09・今月 $1.00"), (PaidRepairError("混んでいる", usage_note="Claude API（x）で読んだ（$0.50・今月 $1.50）"), "$0.59・今月 $1.50")],
    ids=["払っていない", "払った"])
def test_the_first_answer_stays_when_the_second_question_fails(night, error, cost):
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT, again=error)
    assert "（AI の読み: 決められない。理由の文（聞き直せなかった: 混んでいる））" in night.message("2026-12-02")
    assert cost in night.row("2026-12-02")["ai_read"]["note"]


def test_the_second_look_of_a_draft_opens_no_more_pages(tmp_path, monkeypatch):
    """案が開いたページも見せて聞き直した答えが、まだほかのページを見たいと言うなら、一覧は途中まで。"""
    pages = {URL: _entry(f"1={C1}", ul="new"), C1: _child(1).replace("</main>", "<a href='/p2.html'>次</a></main>"), f"{HOST}/p2.html": _child(2)}
    night = FixNight(tmp_path, monkeypatch, _src(tmp_path, recipe=LIST))
    night.run("2026-12-01", {URL: _entry(f"1={C1}"), C1: _child(1)})
    night.run("2026-12-02", pages, _found("26-0101", shelter_date=""), _draft(LIST_FIXED), again=_found("26-0101", need=("/p2.html",)))
    assert len(night.asked) == 2 and "ほかのページも見たい" in night.refused("2026-12-02")
