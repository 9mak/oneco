"""W006 T704 ③: レシピを当てる計算に上限を付ける。

検査（recipe_schema）を通る正規表現でも、ページの文しだいで終わらなくなる。終わらないと、夜の収集がそこで止まり、
ほかの掲載元の子も公開されない（サイトは前の日のまま）。AI の案も、人が入れたレシピも同じ所を通る。
"""

from __future__ import annotations

import dataclasses
import signal
import threading
import time

import pytest
import yaml
from collector import night_fix
from collector import recipe as recipe_mod
from collector.ai_repair import adoption_of, repair
from collector.empty_proposal import check
from collector.fetch import FakeFetcher, Page
from collector.recipe import Recipe, RecipeError, SlowRecipeError, cpu_limit
from collector.recipe_schema import validate_recipe_dict
from collector.run import collect_one, run
from test_night_ask_t704_20261230 import ANIMALS, NEW, RECIPE, URL, Night, _answer, _li, _page, _src
from test_night_fix_run_t704_20261231 import FIXED, _cards, _draft, _found, night  # noqa: F401

SLOW = RECIPE.replace("empty_text", "  color: {regex: '毛色\\s*((?:\\S+\\s*)+?)体格'}\nempty_text")
LONG = "毛色 茶白 とても人なつこく、おだやかな性格の男の子です。散歩が大好きで、ほかの犬とも仲よくできます"   # 後ろに「体格」が無い、ふつうの文
STUCK = _page(_li("26-0101", "/img/a1.jpg", LONG))
SLOW_FIXED = SLOW.replace('"ul.animals li"', '"ul.animals li, ul.cards li"')
WHY = "計算が 0.3 秒で終わらない（正規表現か CSS の書き方が重い）"


@pytest.fixture(autouse=True)
def _short(monkeypatch):
    monkeypatch.setattr(recipe_mod, "CPU_S", 0.3)


def _stuck() -> None:
    while True:
        pass


def test_the_slow_recipe_passes_the_schema_and_is_quick_on_an_ordinary_page():
    """この試験の前提。検査は、試しの文字（a・空白・あ・数字など）でしか測らない。"""
    raw = yaml.safe_load(SLOW)
    assert validate_recipe_dict(raw, URL) == [] and raw["fields"]["color"]["regex"].endswith("体格")


@pytest.mark.parametrize("key", ["exclude", "allow"])
def test_the_schema_checks_the_patterns_for_photos(key):
    """写真のファイル名に当てる式も正規表現（recipe.py の pick_image）。ほかの項目の式と同じ検査をする。"""
    raw = {"rows": "li", "image": {"selector": "img@src", key: [r"(?:[\w-]+)+\.gif$"]}}
    assert any(f"image.{key}[0]" in x and "ReDoS" in x for x in validate_recipe_dict(raw, URL))
    assert validate_recipe_dict({**raw, "image": {"selector": "img@src", key: ["spacer.gif", r"\d{3}-\d{3}"]}}, URL) == []


@pytest.mark.parametrize(("n", "ok"), [(2, True), (4, True), (5, False), (1_000_000_000, False), ("2", False)])
def test_the_schema_limits_the_columns_of_a_pdf(n, ok):
    """段の数だけページを切り分ける。大きな数では、上限の時間のうちにメモリを使い切る。"""
    assert (validate_recipe_dict({"rows_regex": "^.+$", "pdf": {"mode": "text", "columns": n}}, URL) == []) is ok


# --- 上限そのもの ----------------------------------------------------------------------------
def test_a_calculation_that_never_ends_is_stopped():
    t = time.monotonic()
    with pytest.raises(SlowRecipeError, match=r"計算が 0\.3 秒で終わらない") as e, cpu_limit():
        _stuck()
    assert time.monotonic() - t < 20 and isinstance(e.value, RecipeError) and e.value.info.kind == "recipe"


def test_the_stop_is_not_swallowed_on_the_way():
    with pytest.raises(SlowRecipeError), cpu_limit():
        while True:
            try:
                _stuck()
            except Exception:
                pass


def test_nothing_is_left_after_a_calculation_that_ended():
    before = signal.getsignal(signal.SIGPROF)
    with cpu_limit():
        pass
    with pytest.raises(ValueError, match="別の失敗"), cpu_limit():
        raise ValueError("別の失敗")
    assert signal.getsignal(signal.SIGPROF) is before and signal.getitimer(signal.ITIMER_PROF) == (0.0, 0.0)
    t = time.process_time()
    while time.process_time() - t < 0.5:   # 前の上限を過ぎても止められない
        pass


def test_time_spent_waiting_is_not_counted():
    with cpu_limit():
        time.sleep(0.6)


def test_a_browser_is_not_stopped_half_way(tmp_path, monkeypatch):
    """ブラウザで描画している途中で止めると、返事を待ったまま戻らず、収集の全部が止まる。描画の後の計算は、残りの時間で止める。"""
    stopped = []

    def render(self: FakeFetcher, url: str, **kw: object) -> Page:
        t = time.process_time()
        try:
            while time.process_time() - t < 0.6:   # 上限の 2 倍
                pass
        except BaseException:
            stopped.append(url)
            raise
        return self.get(url)

    monkeypatch.setattr(FakeFetcher, "render", render)
    step = "steps: [{render: true}]\n"
    c = collect_one(_src(tmp_path, recipe=step + RECIPE), FakeFetcher({URL: ANIMALS}))
    assert (c.status, stopped) == ("ok", [])
    c = collect_one(_src(tmp_path, recipe=step + SLOW), FakeFetcher({URL: STUCK}))
    assert (c.status, stopped) == ("failed", []) and WHY in c.error


def test_another_thread_runs_without_a_limit():
    got = []

    def work() -> None:
        with cpu_limit():
            got.append("終わった")

    th = threading.Thread(target=work)
    th.start()
    th.join()
    assert got == ["終わった"]


# --- 夜の収集（人が入れたレシピ） ----------------------------------------------------------------
def test_one_slow_recipe_does_not_stop_the_other_sources(tmp_path):
    a = _src(tmp_path, recipe=SLOW)
    b = _src(tmp_path, "w2", "https://y.example.lg.jp/animals/")
    pages = {URL: STUCK, b.url: ANIMALS}
    c = collect_one(a, FakeFetcher(pages))
    assert (c.status, c.error_info["kind"]) == ("failed", "recipe") and "計算が 0.3 秒で終わらない" in c.error
    out = run([a, b], "2026-12-02", out_dir=tmp_path / "data", fetcher=FakeFetcher(pages), enabled=False)
    assert [(s["slug"], s["status"], s["count"]) for s in out["sources"]] == [("w1", "failed", 0), ("w2", "ok", 2)]


def test_a_pdf_that_never_ends_is_shown_to_the_ai_without_text(tmp_path, monkeypatch):
    """線の多い PDF は、文字を取り出すだけで何分もかかる。収集を止めた後、AI に見せる文を作る所でも止める。中身を見ていないので、0 頭にはしない。"""
    n = Night(tmp_path, monkeypatch, _src(tmp_path, recipe=RECIPE.replace("rows:", 'steps: [{pdf_links: "a.pdf@href"}]\nrows:', 1)))
    monkeypatch.setattr(recipe_mod, "_make_pdf_doc", lambda url, content, columns=1: _stuck())
    page = _page(text=f"{NEW}</p><p><a class='pdf' href='list.pdf'>一覧</a>")
    n.run("2026-12-02", {URL: page, f"{URL}list.pdf": b"%PDF-1.4 lines"}, _answer(quote=NEW))
    row = n.row("2026-12-02")
    assert "計算が 0.3 秒で終わらない" in row["error"] and row["status"] == "failed" and "ai_zero" not in row
    assert any("文字を取り出せない PDF" in w for w in row["ai_read"]["why_not"])


# --- AI の案（night_fix） ----------------------------------------------------------------------
def test_a_draft_that_never_ends_is_refused_and_the_next_one_is_published(night):   # noqa: F811
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102", more=LONG), _found("26-0102", color="茶白"), _draft(SLOW_FIXED), _draft(FIXED))
    assert night.numbers("2026-12-02") == ["26-0102"] and f"- {WHY}" in night.wrote[1].split("## 1 回目に書いた案")[1]


def test_a_kept_draft_that_stops_ending_is_written_again(night):   # noqa: F811
    """使えた案も、書き方の少し違う子が増えた晩に終わらなくなる。AI を呼ばずに当てる所。"""
    more = "毛色 茶白 体格 中"
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102", more=more), _found("26-0102", color="茶白"), _draft(SLOW_FIXED))
    assert night.animals("2026-12-02")[0]["color"] == "茶白"
    night.run("2026-12-03", _cards("26-0103", more=LONG), _found("26-0103", color="茶白"), _draft(FIXED))
    assert night.numbers("2026-12-03") == ["26-0103"] and WHY in night.wrote[0].split("## 前の晩に使えた案")[1]


def test_the_rows_shown_to_the_ai_stop_too(night, monkeypatch):   # noqa: F811
    """通らなかった案の行ごとの読まれ方を AI に見せる所。当てる計算が上限の手前で終わっても、行ごとの分は何倍かかかる。"""
    monkeypatch.setattr(night_fix, "_rows", lambda read, result: iter(_stuck, None))
    night.run("2026-12-01", ANIMALS)
    night.run("2026-12-02", _cards("26-0102", "26-0103"), _found("26-0102"), _draft(), _draft(), _draft())
    assert f"- 行ごとの読まれ方は出せない（{WHY}）" in night.wrote[1] and "AI は直せなかった" in night.refused("2026-12-02")


# --- 前からの修復と、採用の検査 -------------------------------------------------------------------
def test_the_older_repair_refuses_a_slow_draft(tmp_path):
    r = repair(_src(tmp_path), fetcher=FakeFetcher({URL: STUCK}), ask=lambda *a: {"recipe_yaml": SLOW, "note": ""}, save=False, last_ok_dir=tmp_path / "last_ok")
    assert r.status == "failed" and "新レシピが動かない: SlowRecipeError: 計算が 0.3 秒で終わらない" in r.error


def test_a_draft_that_is_slow_on_the_saved_page_is_a_violation(night):   # noqa: F811
    """今夜のページでは終わっても、前に子がいた日のページで終わらない案は採らない（merge すると、同じ文が並んだ晩に終わらない）。"""
    night.run("2026-12-01", STUCK)
    src = dataclasses.replace(night.sources[0])
    raw, new = yaml.safe_load(RECIPE), yaml.safe_load(SLOW)
    recipe = Recipe.from_dict(new)
    res = collect_one(night.sources[0], FakeFetcher({URL: ANIMALS})).result
    a = adoption_of(src, raw, new, recipe, res, night.data / "last_ok", 1)
    assert a.violations == [f"子がいた日のページに当てると、{WHY}"]


def test_the_zero_sentence_check_stops_too(tmp_path):
    """人のレシピが今夜のページで終わらない晩に、0 頭の文の案を確かめる所。"""
    src = _src(tmp_path, recipe=SLOW)
    with pytest.raises(SlowRecipeError):
        check(src, SLOW, dataclasses.replace(Recipe.from_dict(yaml.safe_load(SLOW)), empty_text=["お知らせはありません"]),
              FakeFetcher({URL: _page(_li("26-0101", "/img/a1.jpg", LONG), text="お知らせはありません")}), tmp_path / "last_ok")


def test_a_zero_day_is_read_as_before(tmp_path):
    assert collect_one(_src(tmp_path, recipe=SLOW), FakeFetcher({URL: _page(text="現在、保護している犬はいません")})).status == "empty"
