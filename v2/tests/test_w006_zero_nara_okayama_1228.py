"""W006 T682（2026-12-28）: 募集中の子がいない日を「読めない」と出していた 2 つのページを、0 頭と読めるようにする（ネットワークなし）。

- 奈良県の譲渡候補猫・犬: 募集中の子がいない日は「※現在、１次募集中の譲渡候補猫はいません。」「※現在、2次募集中の…」と節ごとに出る。レシピがこの文を知らなかった。
- 岡山市の譲渡猫: 「1N2026047(イチ君)、譲渡が決まりました。…」の見出しだけが残った日に、その見出しを子の見出しと数えていた。
fixture は 2026-12-28 の収集で保存したページの本文だけを抜いたもの。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
NARA = (FIX / "w006_pref_nara-3_zero_20261228.html").read_text(encoding="utf-8")
OKAYAMA = (FIX / "w006_city_okayama-3_zero_20261228.html").read_text(encoding="utf-8")
FIRST, SECOND = "※現在、１次募集中の譲渡候補猫はいません。", "※現在、2次募集中の譲渡候補猫はいません。"


def _run(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def test_nara_day_without_cats_to_adopt_is_zero():
    assert NARA.count(FIRST) == NARA.count(SECOND) == 1 and "黒米♂" in NARA   # マッチング中の子は残っている（載せない）
    c = _run("pref_nara-3", NARA)
    assert (c.status, c.error) == ("empty", None)


def test_nara_dog_page_says_it_in_the_same_way():
    # 2026-12-28 の犬のページは、1次募集中の節に同じ形の文を出している（2次募集中には 4 頭いる）
    second = "※現在、2次募集中の譲渡候補犬はいません。"
    dogs = NARA.replace(FIRST, "※現在、1次募集中の譲渡候補犬はいません。").replace(SECOND, second)
    assert _run("pref_nara-2", dogs).status == "empty"
    assert _run("pref_nara-2", dogs.replace(second, "")).status == "failed"   # 2次に子がいる日の文だけでは 0 頭と言わない


@pytest.mark.parametrize("sentence", [FIRST, SECOND])
def test_nara_is_not_zero_when_only_one_section_says_no_cats(sentence: str):
    # 片方の節の文は、もう片方に子がいる日にも出る。文の無い節の子を読めなかった日を 0 頭にしない
    assert _run("pref_nara-3", NARA.replace(sentence, "")).status == "failed"


def test_okayama_day_with_only_decided_cats_is_zero():
    assert OKAYAMA.count("譲渡が決まりました") == 3
    c = _run("city_okayama-3", OKAYAMA)
    assert (c.status, c.error) == ("empty", None)


def test_okayama_heading_of_a_cat_that_is_not_decided_is_not_zero():
    # 名前の欄を読めなかった子の見出しが 1 つでも残っていれば、0 頭と言わない
    for head in ("1N2026047(イチ君)", "1N2026047（イチ君）、お声かかり中です。"):
        html = OKAYAMA.replace("1N2026047(イチ君)、譲渡が決まりました。ありがとうございました。", head)
        assert html != OKAYAMA and _run("city_okayama-3", html).status == "failed", head
