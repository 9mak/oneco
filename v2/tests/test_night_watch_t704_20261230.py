"""W006 T704 ②: 0 頭と読めた晩のうち、0 頭に変わった晩と、0 頭のまま本文が変わった晩にも、AI に「いま載せるべき子がいるか」を聞く。

- AI も「いない」と読み、確かめも通ったら、今までの知らせ（T632・T669）を止める。聞けない・決められない晩は、今までどおり知らせる。
- AI が子を見つけたら、行の読み方が崩れたと見て、直るまで毎晩聞き直して知らせる。公開は 0 頭のまま変えない（載せるのは ③）。
本物の API もネットワークも使わない。
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
import yaml
from collector import night_ask
from collector import run as run_mod
from collector.claude_fallback import RepairError
from collector.registry import ROOT
from collector.state import load_state
from test_night_ask_t704_20261230 import ANIMALS, NEW, RECIPE, URL, Night, _answer, _li, _page, _src

OLD = "現在、保護している犬はいません"   # レシピの empty_text の文。これが出ていれば、レシピは 0 頭と読む
CALM = _page(text=OLD)
CHANGED = _page(text=OLD + "。次の譲渡会は 1 月です")
GONE = "26-0101 収容日 11月1日 飼い主のもとに戻りました"
LEFT = _page(_li("26-0101", note="飼い主のもとに戻りました"), text=OLD, ul="cards")   # 前にいた子の番号が残っている 0 頭
KEYS = {"ai_read", "ai_zero", "ai_saw", "still_listed", "empty_changed"}


@pytest.fixture
def night(tmp_path, monkeypatch) -> Night:
    return Night(tmp_path, monkeypatch)


def _drawn(init: Any) -> Any:
    """描画したページを読んだ夜の RecordingFetcher（rendered が立ち、控えに入らない）。"""
    def new(self: Any, *a: Any, **kw: Any) -> None:
        init(self, *a, **kw)
        self.rendered = True
    return new


def _seen(*numbers: str) -> dict:
    a = _answer("animals", animals=1)
    return {**a, "animals": [{**a["animals"][0], "management_no": no} for no in numbers]}


# --- 聞く晩・聞かない晩 -------------------------------------------------------------------------
def test_a_zero_that_goes_on_unchanged_is_not_asked(night):
    night.run("2026-12-01", CALM)
    assert night.asked == []
    night.run("2026-12-02", CALM)
    assert night.asked == [] and night.message("2026-12-02") == ""


def test_a_night_that_turned_to_zero_is_asked_without_the_zero_rules(night):
    night.run("2026-12-01", ANIMALS)
    out = night.run("2026-12-02", CALM, _answer(quote=OLD))
    (_, text), = night.asked
    assert "empty_text" not in text and OLD in text and "management_no: {regex:" in text   # 0 頭の決まりは渡さず、自分で読ませる
    assert (out["w1"]["status"], out["w1"]["error"]) == ("empty", None) and not KEYS & set(out["w1"])
    assert night.row("2026-12-02")["ai_read"]["state"] == "none" and night.message("2026-12-02") == ""
    night.run("2026-12-03", CALM)
    assert night.asked == []   # 0 頭が続くだけの晩は聞かない


def test_every_recipe_can_be_shown_without_its_zero_rules():
    for p in sorted((ROOT / "recipes").glob("*.yaml")):
        text = p.read_text(encoding="utf-8")
        cut = night_ask.without_zero_rules(text)
        want = {k: v for k, v in (yaml.safe_load(text) or {}).items() if not k.startswith("empty_")}
        assert (yaml.safe_load(cut) or {}) == want, p.name
        assert not re.search(r"^empty_", cut, re.M), p.name


def test_notes_about_other_rules_stay_when_the_zero_rules_are_cut():
    text = """# 1 頭 = 表の行
rows: "tr"
empty_absent:
  page: "h1"
# 11/24: 期限が先の行がある日は確定しない
  live_row: "tr:has(td)"
# 枠だけの行は子ではない
row_filter: {min_text_length: 5}
empty_text:
- "いません"

# 0 頭の文は 2 つある
# 電話は個体ごとに違う
# 10 頭ごとに次のページへ続く。募集を止めた２０頭は載せない
fields: {phone: "td"}   # 0 頭の日は出ない
"""
    assert night_ask.without_zero_rules(text) == """# 1 頭 = 表の行
rows: "tr"
# 枠だけの行は子ではない
row_filter: {min_text_length: 5}
# 電話は個体ごとに違う
# 10 頭ごとに次のページへ続く。募集を止めた２０頭は載せない
fields: {phone: "td"}   # 0 頭の日は出ない
"""


def test_the_switch_turns_only_the_watch_off(night, monkeypatch):
    monkeypatch.setattr(night_ask, "AI_WATCH", False)
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT)
    assert night.asked == [] and "残っているのは 26-0101" in night.message("2026-12-02")
    night.run("2026-12-03", _page(text=NEW), _answer(quote=NEW))
    assert night.row("2026-12-03")["ai_zero"] is True   # 読めなかった掲載元への問いは、別の止め方（AI_ZERO）


# --- 知らせを止める・止めない ---------------------------------------------------------------------
def test_an_animal_that_the_ai_explains_is_not_told(night):
    """番号が残っていても、その子は飼い主に戻ったと AI が読み、ページの文でも確かめられた晩。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT, _answer(quote=OLD, closed=(("26-0101", GONE),)))
    assert night.row("2026-12-02")["still_listed"]["found"] == ["26-0101"] and night.message("2026-12-02") == ""


@pytest.mark.parametrize(("answer", "text"), [
    (_answer(quote=OLD), "（AI の読み: いない「現在、保護している犬はいません」。知らせを止めなかった理由: "
                         "前にいた子の写真か、同じ形の番号が残っている（26-0101））"),
    (_answer(quote=OLD, closed=(("26-0101", GONE),), need=("/x",)), "知らせを止めなかった理由: AI がほかのページも見たいと答えた"),
    (_answer(quote=OLD, closed=(("26-0101", GONE),), animals=1), "知らせを止めなかった理由: 答えが食い違う"),
    (_answer("unclear", reason="一覧が空"), "（AI の読み: 決められない。一覧が空）"),
    (_answer("notice", reason="点検中"), "（AI の読み: 休止などのお知らせ。点検中）"),
    (RepairError("鍵が無い"), "（AI に聞けなかった: 鍵が無い）"),
])
def test_the_old_notice_stays_unless_the_ai_is_sure(night, answer, text):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT, answer)
    msg = night.message("2026-12-02")
    assert "- w1市: 前に読めた 2026-12-01 は 2 頭、今日は 0 頭。残っているのは 26-0101" in msg and text in msg


def test_a_number_with_a_space_in_it_is_found_on_the_page(tmp_path, monkeypatch):
    """「1 2026.11.9」のように空白の入った番号（一宮市）も、残っていれば知らせを止めない。"""
    night = Night(tmp_path, monkeypatch, _src(tmp_path, recipe=RECIPE.replace(r"番号\\s*(\\S+)", r"番号\\s*(\\S+ \\S+)")))
    night.run("2026-12-01", _page(_li("1 2026.11.9")))
    night.run("2026-12-02", _page(_li("1 2026.11.9"), text=OLD, ul="cards"), _answer(quote=OLD))
    assert "同じ形の番号が残っている（12026.11.9）" in night.message("2026-12-02")


@pytest.mark.parametrize(("answer", "told"), [
    (_answer(quote=OLD), ""), (_answer("unclear", reason="一覧が空"), "（AI の読み: 決められない。一覧が空）"), (RepairError("鍵が無い"), "（AI に聞けなかった: 鍵が無い）"),
])
def test_a_changed_page_that_still_has_nobody_is_not_told(night, answer, told):
    night.run("2026-12-01", CALM)
    night.run("2026-12-10", CHANGED, answer)   # 見張りの最初の 1 週間（記録だけ）が過ぎた後
    msg = night.message("2026-12-10")
    assert [a[0] for a in night.asked] == ["w1"] and night.row("2026-12-10")["empty_changed"]
    assert (msg == "") if not told else ("0 頭のまま本文が変わった自治体 1 件" in msg and "の 0 頭の日と比べて）" + told in msg)


def test_a_photo_never_seen_before_keeps_the_notice(night):
    """番号の無い新しい子を、レシピも AI も見落とした晩かもしれない。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", CALM, _answer(quote=OLD))
    night.run("2026-12-10", _page(text=OLD + "。次の譲渡会は 1 月です<img src='/img/b9.jpg'>"), _answer(quote=OLD))
    msg = night.message("2026-12-10")
    assert "0 頭のまま本文が変わった自治体 1 件" in msg and "子がいた日には無かった写真がある（b9.jpg）" in msg


def test_a_page_too_long_to_pass_whole_keeps_the_notice(night, monkeypatch):
    monkeypatch.setattr(night_ask, "MAX_CHARS", 60)
    night.run("2026-12-01", CALM)
    night.run("2026-12-10", CHANGED, _answer(quote=OLD))
    assert "知らせを止めなかった理由: ページが長くて全部は渡せなかった" in night.message("2026-12-10")


def test_an_unclear_night_that_had_no_notice_stays_quiet(night):
    """0 頭に変わっただけの晩（前の子の番号は残っていない）は、今までも知らせていない。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", CALM, _answer("unclear"))
    assert night.message("2026-12-02") == ""


# --- AI が子を見つけた -------------------------------------------------------------------------
HIDDEN = _page(_li("26-0201", "/img/b1.jpg"), _li("26-0202", "/img/b2.jpg"), text=OLD, ul="cards")   # 子がいるのに、レシピは 0 頭と読む


def test_animals_the_recipe_missed_are_told_every_night_until_it_reads_them(night):
    night.run("2026-12-01", ANIMALS)
    for day in ("2026-12-02", "2026-12-03"):   # 2 晩目は、0 頭が続くだけの晩でも聞き直す
        out = night.run(day, HIDDEN, _seen("26-0201", "26-0202"))
        assert [a[0] for a in night.asked] == ["w1"] and out["w1"]["status"] == "empty" and not KEYS & set(out["w1"])
        assert ("0 頭と読んだが、AI が子を見つけた自治体 1 件（行の読み方が崩れた可能性が高い。元のページを見て確かめる）\n"
                f"- w1市: 2 件（26-0201・26-0202） <{URL}>\n") in night.message(day)
    night.run("2026-12-04", HIDDEN, RepairError("クレジットが足りない"))
    assert f"- w1市: 2026-12-03 に見つけた（AI に聞けなかった: クレジットが足りない） <{URL}>" in night.message("2026-12-04")
    night.run("2026-12-05", CALM, _answer(quote=OLD))   # いないと確かめられた晩に、最後の 1 回を知らせる（黙って消さない）
    assert (f"- w1市: 2026-12-03 に見つけた子は、今夜は見つからない（AI の読み: いない「{OLD}」。続けては知らせない） <{URL}>\n"
            in night.message("2026-12-05"))
    night.run("2026-12-06", CALM)
    assert night.message("2026-12-06") == ""
    assert night.asked == []   # いないと確かめられたので、もう聞かない


def test_a_finding_is_told_also_on_a_night_without_the_ai(night, monkeypatch):
    """鍵が無い・手で AI なしで流した晩も、見つけたことを黙って消さない。見張りを止めたら（AI_WATCH）知らせない。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", HIDDEN, _seen("26-0201"))
    monkeypatch.setattr(night_ask, "default_question", lambda: None)
    out = night.run("2026-12-03", HIDDEN)
    assert f"- w1市: 2026-12-02 に見つけた（AI に聞けなかった: 今夜は聞いていない） <{URL}>" in night.message("2026-12-03")
    assert not KEYS & set(out["w1"])
    monkeypatch.setattr(night_ask, "AI_WATCH", False)
    night.run("2026-12-04", HIDDEN)
    assert night.message("2026-12-04") == ""


def test_reading_animals_by_itself_forgets_the_finding(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", HIDDEN, _seen("26-0201"))
    assert load_state(night.data / "state")["sources"]["w1"]["ai_saw"] == "2026-12-02"
    night.run("2026-12-03", ANIMALS)
    assert "ai_saw" not in load_state(night.data / "state")["sources"]["w1"]


def test_a_finding_replaces_the_weaker_notices(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT, _seen("26-0101"))
    msg = night.message("2026-12-02")
    assert "- w1市: 1 件（26-0101）" in msg and "残っているのは" not in msg


# --- 順番・記録 ------------------------------------------------------------------------------
def test_unread_sources_are_asked_and_repaired_before_the_watched_ones(tmp_path, monkeypatch):
    a, b = _src(tmp_path, "w1"), _src(tmp_path, "w2", "https://b.example.jp/")
    n = Night(tmp_path, monkeypatch, a, b)
    n.run("2026-12-01", {a.url: ANIMALS, b.url: ANIMALS})
    n.answers.update(w1=_answer(quote=OLD, closed=(("26-0101", GONE),)), w2=_seen("26-0101"))
    n.run("2026-12-02", {a.url: LEFT, b.url: _page(_li("26-0101"), ul="cards")})
    assert [x[0] for x in n.asked] == ["w2", "w1"] and [x[0] for x in n.repaired] == ["w2"]   # 0 頭と読めた w1 の修復は呼ばない
    monkeypatch.setattr(run_mod, "AI_NIGHT_S", 0)
    n.run("2026-12-03", {a.url: ANIMALS, b.url: ANIMALS})
    n.run("2026-12-04", {a.url: LEFT, b.url: ANIMALS})
    assert n.asked == [] and "時間を使い切った" in n.message("2026-12-04") and "残っているのは 26-0101" in n.message("2026-12-04")


def test_the_pages_and_the_answer_of_the_night_are_kept(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT, _answer(quote=OLD))
    day = night.data / "repair_attempts" / "2026-12-02"
    assert json.loads((day / "pages" / "w1" / "index.json").read_text(encoding="utf-8"))["docs"]
    (record,) = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in day.glob("w1-ask-*.yaml")]
    assert record["answer"]["quote"] == OLD and record["collect_error"] is None


def test_the_same_page_later_the_same_day_is_asked_again(night):
    """手でやり直した日も、同じ結果になる（止めた知らせが戻らない・見つけた子を忘れない）。"""
    night.run("2026-12-01", ANIMALS)
    for hour in (0, 9):
        night.run("2026-12-02", HIDDEN, _seen("26-0201"), hour=hour)
        assert "- w1市: 1 件（26-0201）" in night.message("2026-12-02")


def test_a_broken_list_does_not_stop_the_night(night):
    """AI の一覧の中身が壊れていても、収集は最後まで進み、今までの知らせが残る。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT, {**_answer("animals"), "animals": ["26-0101"]})
    assert "（AI に聞けなかった: AI の答えの形が違う" in night.message("2026-12-02") and "残っているのは 26-0101" in night.message("2026-12-02")


def test_a_page_drawn_by_the_browser_is_not_asked(night, monkeypatch):
    """描画したページは控えが無いので、AI に見せられない。今までの知らせだけにする。"""
    night.run("2026-12-01", ANIMALS)
    monkeypatch.setattr(run_mod.RecordingFetcher, "__init__", _drawn(run_mod.RecordingFetcher.__init__))
    night.run("2026-12-02", LEFT)
    assert night.asked == [] and "ai_read" not in night.row("2026-12-02") and "残っているのは 26-0101" in night.message("2026-12-02")


def test_nothing_is_asked_without_the_ai(night, monkeypatch):
    monkeypatch.setattr(night_ask, "default_question", lambda: None)
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", LEFT)
    assert "ai_read" not in night.row("2026-12-02") and "残っているのは 26-0101" in night.message("2026-12-02")
