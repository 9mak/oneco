"""W006 T704 ④: AI が「いない」の根拠に引いた文を、レシピの 0 頭の文に足す下書き（propose.py が draft PR にする）。

- 足すのは、夜の確かめ（night_ask.why_not_zero）を通った文だけ。AI はもう 1 度呼ばない。今のレシピとの差分は、足した文の行だけ。
- 下書きを置けなくても、その晩の 0 頭は変えない。理由は朝の通知に出す。
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from collector import empty_proposal, night_fix, propose
from collector.empty_proposal import insert_texts, read_info
from collector.fetch import FakeFetcher
from test_night_ask_t704_20261230 import ANIMALS, HOST, NEW, RECIPE, URL, ZERO, _answer, _page, _src
from test_night_fix_run_t704_20261231 import OLD, FixNight, _cards, _draft, _found

NOTE = "レシピにこの文を足す下書きは作れなかった: "


def _follow(night: FixNight, monkeypatch: pytest.MonkeyPatch) -> FixNight:
    for module in (empty_proposal, propose):
        monkeypatch.setattr(module, "load_sources", lambda: night.sources)
    return night


@pytest.fixture
def night(tmp_path, monkeypatch) -> FixNight:
    return _follow(FixNight(tmp_path, monkeypatch), monkeypatch)


def _left(night: FixNight, slug: str = "w1") -> str:
    p = night.data / "proposals" / f"{slug}.yaml"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _made(night: FixNight, day: str) -> None:
    """下書き PR にしたところまで進める。"""
    propose._put_away(night.data / "proposals" / "w1.yaml", "done", day)


def test_the_sentence_becomes_a_draft_that_only_adds_it(night, capsys):
    night.run("2026-12-01", ANIMALS)
    out = night.run("2026-12-02", ZERO, _answer(quote=NEW, reason="いないと書いてある"))
    text = _left(night)
    info = read_info(text)
    assert info is not None and info["texts"] == [NEW] and info["urls"] == [URL] and [(s["slug"], s["date"]) for s in info["saved"]] == [("w1", "2026-12-01")]
    assert text.endswith("\n" + insert_texts(RECIPE, [NEW])) and "# claude note: いないと書いてある\n" in text and "元の失敗理由 0 頭で empty_text も無い" in text
    assert (night.data / "proposals" / "w1.today.html").read_text(encoding="utf-8") == ZERO
    assert len(night.asked) == 1 and night.wrote == [] and night.repaired == []   # AI は 1 回だけ
    assert out["w1"]["status"] == "empty" and "zero_draft" not in out["w1"] and NOTE not in night.message("2026-12-02")
    assert propose.propose(dry_run=True, proposals_dir=night.data / "proposals", report_dir=night.data) == 0
    assert "w1: PR を作る予定（repair/w1・0 頭）" in capsys.readouterr().out


def test_a_zero_without_such_a_sentence_leaves_no_draft(night):
    """残っている子が全部「決まりました」なので 0 頭にした晩。「決まりました」は 0 頭の文ではない。"""
    words = "26-0101 収容日 11月1日 飼い主が決まりました"
    night.run("2026-12-01", _page("<li>管理番号 26-0101 収容日 11月1日</li>"))
    out = night.run("2026-12-02", _page(f"<li>管理番号 {words}</li>", ul="cards"), _answer(quote="飼い主が決まりました", closed=(("26-0101", words),)))
    assert out["w1"]["status"] == "empty" and _left(night) == "" and "zero_draft" not in out["w1"]   # 公開の行には出さない
    assert f"{NOTE}0 頭の根拠が、残っている子の「決まりました」などで、足せる文が無い" in night.message("2026-12-02")


@pytest.mark.parametrize("quote, kept", [("おりません", False), ("犬は", False), ("保護中の犬", False), ("保護中の犬はおりません", True)])
def test_a_piece_of_the_sentence_does_not_become_a_draft(night, quote, kept):
    """「おりません」だけを足すと、子がいる日の「窓口に職員はおりません」でも 0 頭になる。引用だけで、いないと言い切っている文に限る。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", ZERO, _answer(quote=quote))
    assert night.row("2026-12-02")["ai_zero"] and bool(_left(night)) == kept
    assert (f"{NOTE}引用が文の一部だけで、0 頭の文にできない" in night.message("2026-12-02")) == (not kept)


def test_a_sentence_in_wide_letters_becomes_a_draft(night):
    wide = "現在、保護中の犬は ０ 頭です"
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _page(text=wide), _answer(quote=wide))
    assert night.row("2026-12-02")["ai_zero"] and _left(night).endswith(insert_texts(RECIPE, [wide]))


def test_a_shared_recipe_is_not_changed(tmp_path, monkeypatch):
    """足した文は、同じレシピを使うほかの掲載元も 0 頭にする。"""
    one, two = _src(tmp_path), _src(tmp_path, "w2", f"{HOST}/cats/")
    two.recipe = one.recipe
    night = _follow(FixNight(tmp_path, monkeypatch, one, two), monkeypatch)
    pages = {URL: ANIMALS, two.url: ANIMALS.replace("26-", "27-").replace("/a", "/b")}
    night.run("2026-12-01", pages)
    out = night.run("2026-12-02", {**pages, URL: ZERO}, _answer(quote=NEW))
    assert out["w1"]["status"] == "empty" and _left(night) == "" and f"{NOTE}同じレシピを使う掲載元がほかにもある" in night.message("2026-12-02")


def test_a_sentence_made_into_a_pr_before_is_not_left_again(night):
    """PR が開いている間も、採らずに閉じた後も、同じ案は 2 度作らない。ほかの文か、人が直したレシピなら作る。"""
    other = "収容中の犬はおりません"
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", ZERO, _answer(quote=NEW))
    _made(night, "20261202")
    night.run("2026-12-03", ZERO, _answer(quote=NEW))
    assert _left(night) == "" and night.row("2026-12-03")["ai_zero"] and NOTE not in night.message("2026-12-03")
    night.run("2026-12-04", _page(text=other), _answer(quote=other))
    assert other in _left(night)
    _made(night, "20261204")
    night.run("2026-12-05", ZERO, _answer(quote=NEW))
    assert _left(night) == ""
    night.sources[0].recipe_path.write_text(RECIPE.replace("ul.animals li", "ul.animals > li"), encoding="utf-8")
    night.run("2026-12-06", ZERO, _answer(quote=NEW))
    assert _left(night).endswith(insert_texts(RECIPE.replace("ul.animals li", "ul.animals > li"), [NEW]))


def test_the_same_text_for_another_source_is_left(night):
    """中身の同じレシピを、別のファイルで使う掲載元。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", ZERO, _answer(quote=NEW))
    left = _left(night)
    _made(night, "20261202")
    done = night.data / "proposals" / "done"
    (done / "w1-20261202.yaml").rename(done / "w2-20261202.yaml")
    night.run("2026-12-03", ZERO, _answer(quote=NEW))
    assert left and _left(night).endswith(insert_texts(RECIPE, [NEW]))


def test_the_night_shown_with_a_repaired_recipe_is_the_last_day_with_animals(night):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft())
    assert night.numbers("2026-12-02") == ["26-0102"]
    night.run("2026-12-03", ZERO, _answer(quote=NEW))
    info = read_info(_left(night))
    assert night.row("2026-12-03")["ai_zero"] and info is not None and info["saved"][0]["date"] == "2026-12-02"


@pytest.mark.parametrize("sentence, why", [("12月2日現在、保護中の犬はおりません", "数字"), ("ただいま保護中の犬はおりません（電話 0297-72-1200）", "連絡先")])
def test_a_sentence_that_fits_only_one_day_is_told(night, sentence, why):
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _page(text=sentence), _answer(quote=sentence))
    assert night.row("2026-12-02")["ai_zero"] and _left(night) == ""
    told = night.message("2026-12-02").split(NOTE)[1]
    assert why in told and "Error" not in told


def test_the_night_goes_on_when_the_draft_cannot_be_left(night, monkeypatch):
    def broken(*a: Any) -> None:
        raise OSError("disk full @everyone")

    monkeypatch.setattr(night_fix, "write_proposal", broken)
    night.run("2026-12-01", ANIMALS)
    out = night.run("2026-12-02", ZERO, _answer(quote=NEW))
    assert out["w1"]["status"] == "empty" and night.row("2026-12-02")["ai_zero"]
    assert f"{NOTE}OSError: disk full ＠everyone" in night.message("2026-12-02")


def test_the_form_is_not_sent_again_and_no_page_is_opened(tmp_path, monkeypatch):
    step = 'steps:\n  - submit_form: {form: "form[name=type]", set: {kind: lost}}\n'
    entry = f"<html><body><main><h1>保護した犬</h1><form name='type' method='post' action='{URL}'><input type='hidden' name='kind' value=''></form></main></body></html>"
    night = _follow(FixNight(tmp_path, monkeypatch, _src(tmp_path, recipe=step + RECIPE)), monkeypatch)
    night.run("2026-12-01", {URL: entry, f"{URL}#post1": ANIMALS})
    sent: list[str] = []   # 今夜の取得だけ（控えを読み直す分は数えない）
    get, post = FakeFetcher.get, FakeFetcher.post
    monkeypatch.setattr(FakeFetcher, "get", lambda self, url, encoding=None: (sent.append(url) if self.status else None) or get(self, url, encoding))
    monkeypatch.setattr(FakeFetcher, "post", lambda self, url, *a, **kw: (sent.append(f"{url}#post") if self.status else None) or post(self, url, *a, **kw))
    night.run("2026-12-02", {URL: entry, f"{URL}#post1": ZERO}, _answer(quote=NEW), status={f"{HOST}/gone": 404})
    info = read_info(_left(night))
    assert info is not None and info["texts"] == [NEW] and sent == [URL, f"{URL}#post"]


def test_a_night_the_recipe_itself_read_as_zero_leaves_no_draft(night):
    """0 頭の見張り（レシピは 0 頭と読めた）に AI も「いない」と答えた晩。足す文は要らない。"""
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _page(text=OLD))
    night.run("2026-12-03", _page(text=f"{OLD}。{NEW}。お問い合わせは動物愛護センターへ"), _answer(quote=NEW))
    assert night.asked and night.row("2026-12-03")["status"] == "empty" and _left(night) == "" and "zero_draft" not in json.dumps(night.report("2026-12-03"))
