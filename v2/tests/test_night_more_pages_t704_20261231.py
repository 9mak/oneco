"""AI が「ほかのページも見たい」と答えた晩は、そのページを 3 つまで開いて、もう 1 回だけ聞く（W006 T704）。"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from collector import night_ask, night_fix
from collector import run as run_mod
from collector.claude_fallback import PaidRepairError, RepairError
from test_night_ask_t704_20261230 import ANIMALS, HOST, LIST, NEW, URL, _answer, _page, _src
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


def test_a_sentence_on_a_page_the_recipe_does_not_read_is_no_proof_of_zero(night):
    """子がいる日にも出ている文かどうかを、控えで確かめられない。"""
    night.run("2026-12-02", {URL: ENTRY, MORE: _page(text=NEW, ul="x")}, WANT, again=_answer(quote=NEW))
    assert len(night.asked) == 2 and "引用が、今のレシピで読むページに無い" in night.why("2026-12-02")


def test_the_watch_asks_again_too(night):
    """レシピは 0 頭と読んだが、AI が別のページに子を見つけた晩。"""
    night.run("2026-12-02", {URL: ENTRY.replace("犬の一覧は", f"{OLD}。犬の一覧は"), MORE: _cards("26-0102")}, WANT, _draft(FOLLOW), again=_found("26-0102"))
    assert night.numbers("2026-12-02") == ["26-0102"] and ["empty_text" in text for _, text in night.asked] == [False, False]


def test_there_must_be_time_for_another_question(night, monkeypatch):
    slept, ask = [0], night._question
    monkeypatch.setattr(night_ask, "time", SimpleNamespace(monotonic=lambda: time.monotonic() + slept[0]))
    monkeypatch.setattr(night_ask, "default_question", lambda: lambda *a: slept.insert(0, run_mod.AI_NIGHT_S - night_ask.TIMEOUT_S + 1) or ask(*a))
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT)
    assert len(night.asked) == 1 and "AI の読み: 決められない" in night.message("2026-12-02")


@pytest.mark.parametrize("error, cost", [
    (RepairError("混んでいる"), "$0.09・今月 $1.00"), (PaidRepairError("混んでいる", usage_note="Claude API（x）で読んだ（$0.50・今月 $1.50）"), "$0.59・今月 $1.50")],
    ids=["払っていない", "払った"])
def test_the_cost_of_both_questions_is_told_when_the_second_fails(night, error, cost):
    night.run("2026-12-02", {URL: ENTRY, MORE: _cards("26-0102")}, WANT, again=error)
    assert "（AI に聞けなかった: 混んでいる）" in night.message("2026-12-02") and cost in night.row("2026-12-02")["ai_read"]["note"]


def test_the_second_look_of_a_draft_opens_no_more_pages(tmp_path, monkeypatch):
    """案が開いたページも見せて聞き直した答えが、まだほかのページを見たいと言うなら、一覧は途中まで。"""
    pages = {URL: _entry(f"1={C1}", ul="new"), C1: _child(1).replace("</main>", "<a href='/p2.html'>次</a></main>"), f"{HOST}/p2.html": _child(2)}
    night = FixNight(tmp_path, monkeypatch, _src(tmp_path, recipe=LIST))
    night.run("2026-12-01", {URL: _entry(f"1={C1}"), C1: _child(1)})
    night.run("2026-12-02", pages, _found("26-0101", shelter_date=""), _draft(LIST_FIXED), again=_found("26-0101", need=("/p2.html",)))
    assert len(night.asked) == 2 and "ほかのページも見たい" in night.refused("2026-12-02")
