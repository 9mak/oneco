"""W006 T671: AI の案で読み直しても 0 頭の日に、確かめた 0 頭の文だけを今のレシピに足した案を下書き PR に残す。

残すのは、足した文が今日のページに出ていて、子がいた日の保存ページには出ない案だけ。AI のレシピのほかの変更は使わない。
案を出した掲載元は、同じページの間は AI を呼ばない。ネットワークなし（git・gh・AI は偽物）。
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from collector import ai_repair, empty_proposal, repair_gate
from collector import propose as pr
from collector.empty_proposal import insert_texts
from collector.fetch import FakeFetcher
from collector.last_ok import RecordingFetcher, save_last_ok
from collector.registry import Source
from collector.repair_gate import skip_reason
from collector.run import JST, run
from test_propose import BODY, HEADER, Recorder

URL = "https://x.test/animals/"
CHILD = "https://x.test/animals/list.html"
TEXT = "保護犬の情報はございません"
OLD = '# 人が書いたコメント\nrows: "ul.animals > li"   # 1 頭 = li\nfields:\n  sex: {label: "性別"}\nempty_text:\n  - "いま保護犬はいません"   # 2026-10 の書き方\n'
AI = f'# AI の書き直し\nrows: "div.new > p.dog"\nfields:\n  sex: "span.sex"\nempty_text: ["{TEXT}"]\n'
ZERO = f"<html><body><h2>保護犬情報</h2><p>現在、{TEXT}。</p><p>お問い合わせは窓口へ</p></body></html>"
KIDS = '<html><body><h2>保護犬情報</h2><ul class="animals"><li><img src="d1.jpg">性別 メス</li></ul></body></html>'


@pytest.fixture(autouse=True)
def _dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(ai_repair, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(ai_repair, "LAST_OK_DIR", tmp_path / "last_ok")
    monkeypatch.setattr(empty_proposal, "load_sources", list)  # 本物の台帳を読まない（1 回 0.6 秒）


def _source(tmp_path: Path, recipe: str = OLD, slug: str = "x_test") -> Source:
    p = tmp_path / "x_test.yaml"
    p.write_text(recipe, encoding="utf-8")
    return Source(slug=slug, name="テスト市（保護犬）", municipality="テスト市", prefecture="テスト県", url=URL,
                  kind="sheltered", species="dog", recipe=str(p))


def _saved(tmp_path: Path, pages: dict[str, str], slug: str = "x_test") -> None:
    """子がいた日の保存ページ（last_ok）を作る。"""
    rec = RecordingFetcher(FakeFetcher(pages))
    for url in pages:
        rec.get(url)
    assert save_last_ok(tmp_path / "last_ok", slug, "2026-12-20", rec, 1)


def _repair(src: Source, ai: str = AI, page: str = ZERO, **pages: str):
    return ai_repair.repair(src, fetcher=FakeFetcher({URL: page, **pages}), error="0 頭で empty_text も無い（行 0・捨てた 0）",
                            ask=lambda prompt, schema, timeout: {"recipe_yaml": ai, "note": "0 頭の文を足した"}, run_date="2026-12-27")


# --- 案にする ---------------------------------------------------------------------
def test_only_the_text_is_added_to_the_current_recipe(tmp_path):
    src = _source(tmp_path)
    _saved(tmp_path, {URL: KIDS})
    r = _repair(src)
    assert r.status == "ok" and r.count == 0 and r.empty_texts == [TEXT] and r.saved
    assert src.recipe_path.read_text(encoding="utf-8") == OLD  # 本番のレシピは書かない
    lines = r.proposal_path.read_text(encoding="utf-8").split("\n")
    assert lines[0].startswith("# proposal:") and "取れた頭数 0" in lines[0]
    assert lines[1].startswith("# 0 頭の文: {") and lines[1].isascii() is False and lines[1].split(": ", 1)[1].isascii()
    assert lines[2] == "# agy note: 0 頭の文を足した"
    body = "\n".join(lines[3:])
    assert body == OLD + f'  - "{TEXT}"\n'  # 今のレシピ + 1 行。AI の rows・fields・コメントは入らない
    info = json.loads(lines[1].split(": ", 1)[1])
    assert info["texts"] == [TEXT] and info["urls"] == [URL] and info["peers"] == []
    assert info["context"] == [f"保護犬情報 現在、{TEXT}。 お問い合わせは窓口へ"]
    assert info["saved"] == [{"slug": "x_test", "date": "2026-12-20", "count": 1, "docs": 1}]
    assert (tmp_path / "proposals" / "x_test.today.html").read_text(encoding="utf-8") == ZERO


def test_texts_that_are_not_on_the_page_are_left_out(tmp_path):
    ai = AI.replace(f'["{TEXT}"]', f'["保護犬はおりません", "{TEXT}", "いま保護犬はいません"]')
    assert _repair(_source(tmp_path), ai).empty_texts == [TEXT]


def test_text_in_an_image_alt_is_found(tmp_path):
    page = f'<html><body><h2>保護犬情報</h2><img src="none.png" alt="{TEXT}"></body></html>'
    r = _repair(_source(tmp_path), page=page)
    assert r.empty_texts == [TEXT]


def test_source_without_a_saved_page_is_kept_and_marked(tmp_path):
    r = _repair(_source(tmp_path))
    info = json.loads(r.proposal_path.read_text(encoding="utf-8").split("\n")[1].split(": ", 1)[1])
    assert r.status == "ok" and info["saved"] == [{"slug": "x_test", "date": None}]


@pytest.mark.parametrize("text", ["現在の収容頭数は0頭です", "収容頭数は（0件）です"])
def test_zero_in_the_middle_of_a_text_is_kept(tmp_path, text):
    r = _repair(_source(tmp_path), AI.replace(TEXT, text), ZERO.replace(TEXT, text))
    assert r.empty_texts == [text]


# --- 案にしない（今までどおり failed） ---------------------------------------------------
@pytest.mark.parametrize(
    "saved",
    [
        {URL: KIDS.replace("<ul", f"<p>{TEXT}</p><ul")},
        {URL: KIDS.replace("<ul", f'<img src="n.png" alt="{TEXT}"><ul')},
        {URL: KIDS, CHILD: f"<html><body><nav>{TEXT}</nav></body></html>"},  # 辿った文書のメニュー
    ],
    ids=["本文", "img の alt", "2 つ目の文書"],
)
def test_text_that_was_there_on_a_day_with_animals_is_dropped(tmp_path, saved):
    _saved(tmp_path, saved)
    r = _repair(_source(tmp_path))
    assert r.status == "failed" and r.proposal_path is None and r.empty_texts == []
    assert "新レシピでも 0 頭" in r.error and "子がいた日のページにも出ている" in r.error
    assert not (tmp_path / "proposals").exists()


@pytest.mark.parametrize("text", ["12月27日現在、保護犬はいません", "令和８年度の保護犬はいません", "0頭です", "０頭です"])
def test_text_with_a_date_or_starting_with_a_digit_is_dropped(tmp_path, text):
    r = _repair(_source(tmp_path), AI.replace(TEXT, text), ZERO.replace(TEXT, text))
    assert r.status == "failed" and "数字を含む" in r.error


def test_text_with_a_contact_is_dropped(tmp_path):
    """足す文は公開の PR とレシピに残る。個人の連絡先に見えるものが入った文は使わない。"""
    text = "保護犬の情報は masked@example.jp へ"
    r = _repair(_source(tmp_path), AI.replace(TEXT, text), ZERO.replace(TEXT, text))
    assert r.status == "failed" and "連絡先" in r.error


def test_text_put_together_from_two_documents_is_dropped(tmp_path):
    """empty_hits は全部の文書をつないで探すので、2 つの文書の継ぎ目にだけある文も当たる。"""
    text = "窓口へ 一覧"
    entry = '<html><body><a class="list" href="list.html">一覧</a></body></html>'
    r = _repair(_source(tmp_path, OLD + 'steps:\n  - follow: "a.list@href"\n'), AI.replace(TEXT, text), entry, **{CHILD: ZERO})
    assert r.status == "failed" and "今日のページに無い" in r.error


def test_unreadable_saved_page_is_not_the_same_as_none(tmp_path):
    """保存があるのに読めない日は確かめていない。「保存が無い」の注意つきの案にしない。"""
    _saved(tmp_path, {URL: KIDS})
    (tmp_path / "last_ok" / "x_test" / "index.json").write_text("{", encoding="utf-8")
    r = _repair(_source(tmp_path))
    assert r.status == "failed" and "保存ページを読めない" in r.error


@pytest.mark.parametrize(
    ("ai", "why"),
    [
        ('rows: "ul.animals > li"\n', "足した文が無い"),
        (AI.replace(TEXT, "保護犬はおりません"), "今日のページに無い"),
        ('rows: "p"\nfields:\n  sex: "span"\nrow_filter:\n  field_lacks: {sex: ["x"]}\n', "足した文が無い"),
    ],
)
def test_zero_without_a_confirmed_text_is_still_failed(tmp_path, ai, why):
    r = _repair(_source(tmp_path), ai)
    assert r.status == "failed" and "新レシピでも 0 頭" in r.error and why in r.error


@pytest.mark.parametrize("key", ["empty_text_all", "empty_text_each", "empty_text_entries"])
def test_recipe_that_checks_each_section_is_not_touched(tmp_path, key):
    r = _repair(_source(tmp_path, OLD.replace("empty_text:", f"{key}:")))
    assert r.status == "failed" and "節や一覧ごとに" in r.error


def test_page_where_the_current_recipe_reads_an_animal_is_not_zero(tmp_path):
    """AI の読み方だけが 0 頭で、今のレシピでは子が読めるページ（手で修復を呼んだ日など）。文があっても案にしない。"""
    r = _repair(_source(tmp_path), page=KIDS.replace("<ul", f"<p>{TEXT}</p><ul"))
    assert r.status == "failed" and "0 頭と確定できない" in r.error


def test_saved_pages_of_every_source_sharing_the_recipe_are_checked(tmp_path, monkeypatch):
    src = _source(tmp_path)
    monkeypatch.setattr(empty_proposal, "load_sources", lambda: [src, dataclasses.replace(src, slug="y_test")])
    _saved(tmp_path, {URL: KIDS})
    info = json.loads(_repair(src).proposal_path.read_text(encoding="utf-8").split("\n")[1].split(": ", 1)[1])
    assert info["peers"] == ["y_test"] and [(s["slug"], s["date"]) for s in info["saved"]] == [("x_test", "2026-12-20"), ("y_test", None)]
    _saved(tmp_path, {"https://y.test/": f"<html><body>{TEXT}</body></html>"}, slug="y_test")
    r = _repair(src)
    assert r.status == "failed" and "子がいた日のページにも出ている" in r.error


def test_unexpected_error_while_checking_does_not_stop_the_night(tmp_path, monkeypatch):
    monkeypatch.setattr(empty_proposal, "load_replay", lambda *a: 1 / 0)
    r = _repair(_source(tmp_path))
    assert r.status == "failed" and "新レシピでも 0 頭" in r.error


# --- レシピに文を足す ----------------------------------------------------------------
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('# a\nempty_text:\n  - "A"   # 書き方 1\n# b\nmax_pages: 3\n', '# a\nempty_text:\n  - "A"   # 書き方 1\n  - "B"\n# b\nmax_pages: 3\n'),
        ('empty_text: ["A"]   # 書き方 1\nmax_pages: 3\n', 'empty_text: ["A", "B"]   # 書き方 1\nmax_pages: 3\n'),
        ('rows: "li"   # 1 頭\n', 'rows: "li"   # 1 頭\nempty_text:\n  - "B"\n'),
        ('empty_text:\n- "A"', 'empty_text:\n- "A"\n- "B"'),
    ],
    ids=["複数行", "1 行", "無い", "字下げなし・末尾の改行なし"],
)
def test_insert_texts_keeps_every_other_line(before, after):
    assert insert_texts(before, ["B"]) == after
    assert insert_texts(after, ["B"]) == after  # もうある文は足さない
    assert yaml.safe_load(after)["empty_text"][-1] == "B"


# --- 案を出した後の呼び出しと通知（run） ----------------------------------------------------
def _run(tmp_path: Path, date: str, page: str = ZERO, ai: str = AI, recipe: str = OLD) -> tuple[dict, list[str]]:
    calls: list[str] = []

    def ask(prompt, schema, timeout):
        calls.append(date)
        return {"recipe_yaml": ai, "note": ""}

    ai_repair.ask_agy = ask
    out = run([_source(tmp_path, recipe)], date, out_dir=tmp_path / "data", fetcher=FakeFetcher({URL: page}), enabled=True,
              now=datetime(*map(int, date.split("-")), 0, 5, tzinfo=JST))
    return out["sources"][0], calls


@pytest.fixture
def _agy(monkeypatch):
    monkeypatch.setattr(ai_repair, "ask_agy", ai_repair.ask_agy)  # _run が差し替えた値を終わりに戻す
    monkeypatch.setattr(ai_repair.shutil, "which", lambda name: "/usr/local/bin/agy")


def test_night_note_names_the_text_and_the_same_page_is_not_asked_again(tmp_path, _agy, monkeypatch):
    row, calls = _run(tmp_path, "2026-12-01")
    assert calls and row["status"] == "failed"  # 本番のレシピは変わらないので、マージまで failed のまま
    assert row["repair"] == f"AI が 0 頭の文の案を書いた（「{TEXT}」を足す。下書き PR で確かめる）"
    for day in ("2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"):
        row, calls = _run(tmp_path, day)
        assert calls == [] and "同じページの案をもう書いた" in row["repair"]
    _, calls = _run(tmp_path, "2026-12-06", ZERO.replace("窓口へ", "窓口まで"))  # ページが変わった日は呼ぶ
    assert calls
    _, calls = _run(tmp_path, "2026-12-07", ZERO.replace("窓口へ", "窓口まで"))
    assert calls == []
    monkeypatch.setattr(repair_gate, "context_hash", lambda: "changed")  # コードか RECIPE.md が変わった日も呼ぶ
    _, calls = _run(tmp_path, "2026-12-08", ZERO.replace("窓口へ", "窓口まで"))
    assert calls


def test_page_is_asked_again_after_the_recipe_has_changed(tmp_path, _agy):
    """案を書いた後に人がレシピを直したのに、同じページで同じ失敗が続く日。前の案は古いので PR にならない。AI をもう一度呼ぶ。"""
    changed = OLD.replace("ul.animals", "ol.animals")
    assert _run(tmp_path, "2026-12-01")[1]
    assert _run(tmp_path, "2026-12-02")[1] == []
    assert _run(tmp_path, "2026-12-03", recipe=changed)[1]
    assert _run(tmp_path, "2026-12-04", recipe=changed)[1] == []


def test_ordinary_proposal_is_not_asked_again_either(tmp_path, _agy):
    page = KIDS.replace("ul", "ol")  # 一覧のタグが変わった日。AI は 1 頭読める案を書く
    ai = OLD.replace("ul.animals", "ol.animals")
    row, calls = _run(tmp_path, "2026-12-01", page, ai)
    assert calls and "AI がレシピ案を書いた（1 頭" in row["repair"]
    row, calls = _run(tmp_path, "2026-12-02", page, ai)
    assert calls == [] and "同じページの案をもう書いた" in row["repair"]


def test_quarantine_wins_and_old_state_without_the_flag_still_works():
    st = {"sources": {"a": {"repair": {"date": "2026-12-01", "kind": "parser", "status": None, "body_sha": "s", "ctx": "c",
                                       "quarantined": True, "tries": 3}}}}
    args = ("a", "h", "2026-12-02", None, "u", "parser", None, "s", "c")
    assert skip_reason(st, *args) == "quarantined"
    st["sources"]["a"]["repair"].update(quarantined=False, tries=1)
    assert skip_reason(st, *args) is None
    st["sources"]["a"]["repair"]["proposed"] = True
    assert skip_reason(st, *args) == "proposed"


# --- 下書き PR（propose） ------------------------------------------------------------
@pytest.fixture
def env(tmp_path, monkeypatch):
    clone = tmp_path / "clone"
    monkeypatch.setenv("ONECO_REPAIR_CLONE", str(clone))
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    (clone / ".git").mkdir(parents=True)
    (clone / "v2" / "recipes").mkdir(parents=True)
    sent: list[str] = []
    monkeypatch.setattr(pr, "_notify", sent.append)
    rec = Recorder()
    monkeypatch.setattr(pr.subprocess, "run", rec)
    return clone, rec, sent


def _arg(rec: Recorder, flag: str) -> str:
    create = next(c for c in rec.calls if c[:3] == ["gh", "pr", "create"])
    return create[create.index(flag) + 1]


def test_pr_adds_only_the_text_and_says_what_to_check(tmp_path, env, monkeypatch):
    clone, rec, sent = env
    src = _source(tmp_path)
    _saved(tmp_path, {URL: KIDS})
    page = ZERO.replace("窓口へ", "窓口 @oneco ``` 090-1234-5678 へ")
    assert _repair(src, page=page).status == "ok"
    # 台帳では、この掲載元は別の名前のレシピを使っている（共有）。main のレシピは夜の後に人が 1 行直している
    monkeypatch.setattr(pr, "load_sources", lambda: [dataclasses.replace(src, recipe="recipes/shared.yaml")])
    main = OLD.replace("# 人が書いたコメント", "# 昼に人が直したコメント")
    (clone / "v2" / "recipes" / "shared.yaml").write_text(main, encoding="utf-8")
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 0
    assert (clone / "v2" / "recipes" / "shared.yaml").read_text(encoding="utf-8") == main + f'  - "{TEXT}"\n'
    assert not (clone / "v2" / "recipes" / "x_test.yaml").exists()
    names = [" ".join(c) for c in rec.calls]
    assert any(c.endswith("add v2/recipes/shared.yaml") for c in names)
    assert _arg(rec, "--title") == "v2 repair: テスト市（保護犬）（x_test）に 0 頭の文を足す案" and "--draft" in " ".join(names)
    body = _arg(rec, "--body")
    before, inside, after = body.split("```")  # ページの文にある ``` では囲みを抜けられない
    assert f"「{TEXT}」" in inside and "お問い合わせは窓口 @oneco" in inside and "090-1234" not in body
    assert "@oneco" not in before + after and "0 頭の文を足した" not in body  # AI の説明は、使わないレシピの話なので出さない
    assert "2026-12-20（1 頭・1 文書）には出ていない" in after and URL in after
    assert "休止・点検・移転のお知らせ" in after and "読めていない子が載っていないか" in after
    assert any("commit -m v2 repair: x_test に 0 頭の文を足す案（" in c for c in names)
    assert sent == [f"0 頭の文を足す案 PR: https://github.test/pr/9（テスト市（保護犬））「{TEXT}」"]
    assert (tmp_path / "proposals" / "done" / "x_test-20261227.yaml").exists()


def test_pr_warns_when_there_is_no_saved_page(tmp_path, env, monkeypatch):
    clone, rec, _ = env
    src = _source(tmp_path)
    assert _repair(src).status == "ok"
    monkeypatch.setattr(pr, "load_sources", list)
    (clone / "v2" / "recipes" / "x_test.yaml").write_text(OLD, encoding="utf-8")
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 0
    assert "- x_test: **保存が無い。子がいた日のページでは確かめていない**" in _arg(rec, "--body")


def test_proposal_is_stale_when_the_recipe_on_main_has_changed(tmp_path, env, monkeypatch):
    """文は、確かめた時のレシピに足して 0 頭になると見た。main のレシピの中身が変わっていたら、その確かめは当てにならない。"""
    clone, rec, sent = env
    assert _repair(_source(tmp_path)).status == "ok"
    monkeypatch.setattr(pr, "load_sources", list)
    main = OLD.replace("ul.animals", "ol.animals")
    (clone / "v2" / "recipes" / "x_test.yaml").write_text(main, encoding="utf-8")
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 0
    assert not any("push" in c or "create" in c for c in rec.calls) and sent == []
    assert (clone / "v2" / "recipes" / "x_test.yaml").read_text(encoding="utf-8") == main
    assert (tmp_path / "proposals" / "stale" / "x_test-20261227.yaml").exists()


def test_broken_mark_does_not_stop_the_next_proposal(tmp_path, env, monkeypatch):
    _, rec, _ = env
    (tmp_path / "proposals").mkdir()
    (tmp_path / "proposals" / "city_a.yaml").write_text("# proposal: 途中で切れた案\n# 0 頭の文: {\n" + BODY, encoding="utf-8")
    (tmp_path / "proposals" / "city_b.yaml").write_text(HEADER + BODY, encoding="utf-8")
    monkeypatch.setattr(pr, "load_sources", list)
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 1
    assert _arg(rec, "--title") == "v2 repair: city_b（city_b）のレシピ案"
    assert (tmp_path / "proposals" / "city_a.yaml").exists()


def test_broken_recipe_on_main_does_not_stop_the_next_proposal(tmp_path, env, monkeypatch):
    clone, rec, _ = env
    assert _repair(_source(tmp_path)).status == "ok"
    (tmp_path / "proposals" / "z_city.yaml").write_text(HEADER + BODY, encoding="utf-8")
    (clone / "v2" / "recipes" / "x_test.yaml").write_text("rows: [", encoding="utf-8")
    monkeypatch.setattr(pr, "load_sources", list)
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 1
    assert _arg(rec, "--title") == "v2 repair: z_city（z_city）のレシピ案"


def test_mark_in_a_comment_of_an_ordinary_proposal_is_ignored(tmp_path, env, monkeypatch):
    clone, rec, _ = env
    (tmp_path / "proposals").mkdir()
    fake = HEADER + '# 0 頭の文: {"texts": ["x"]}\n' + BODY
    (tmp_path / "proposals" / "city_a.yaml").write_text(fake, encoding="utf-8")
    monkeypatch.setattr(pr, "load_sources", list)
    assert pr.propose(proposals_dir=tmp_path / "proposals", today="20261227") == 0
    assert _arg(rec, "--title").endswith("のレシピ案") and (clone / "v2" / "recipes" / "city_a.yaml").read_text(encoding="utf-8") == fake
