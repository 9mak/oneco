"""W006 T669: 子がいたページが 0 頭に変わった晩に、前に読めた子の管理番号（使えなければ写真のファイル名）が今夜のページに残っていれば、
毎日の通知に出す。status も公開データも変えない。ネットワークなし。

- 香川県 西讃の迷い犬（pref_kagawa_html-3）は、ページの作りが変わった 2026-12-23 から 0 頭と出たが、前の日と同じ番号の子が載っていた。
- 大分県 北部保健所（pref_oita-2）は、正しい 0 頭でも空の枠に番号だけを残す。通知には出るが、それ以外は何も変えない。
fixture: 西讃は 11/17（移転前）と 12/25（移転後）の実ページ。大分北部は 11/7（a-808 がいる日）と 12/27（a-808 の枠が空になった日）の実ページ。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector import empty_watch
from collector import run as run_mod
from collector.fetch import FakeFetcher
from collector.notify import build_message
from collector.recipe import Doc
from collector.registry import Source, load_sources
from collector.state import JST, load_state

FIX = Path(__file__).resolve().parent / "fixtures"
URL = "https://www.city.example.jp/pets/"
ZERO = "現在、保護している犬はいません"
# 0 頭の文が子のいる日にも出る作り（行の読み方だけが崩れると、子がいるのに 0 頭になる）
RECIPE = f"""rows: "ul.animals li"
image: "img@src"
fields:
  management_no: {{regex: "管理番号\\\\s*(\\\\S+)"}}
  shelter_date: {{regex: "収容日\\\\s*(\\\\S+)"}}
empty_text:
  - "{ZERO}"
"""


def _src(tmp_path: Path, slug: str = "w1", url: str = URL, recipe: str = RECIPE) -> Source:
    p = tmp_path / f"{slug}.yaml"
    p.write_text(recipe, encoding="utf-8")
    return Source(slug=slug, name=f"{slug}市", municipality=f"{slug}市", prefecture="東京都", url=url, kind="stray",
                  species="dog", recipe=str(p))


def _li(no: str = "", img: str = "") -> str:
    return f"<li>{f'管理番号 {no} ' if no else ''}収容日 11月1日 {f'<img src={img!r}>' if img else ''}</li>"


def _ok(*rows: str) -> str:
    return f"<html><body><main><p>{ZERO}</p><ul class='animals'>{''.join(rows)}</ul></main></body></html>"


def _broken(*rows: str) -> str:
    """作りが変わって、行の選び方（ul.animals li）に当たらなくなったページ。中身は同じ。"""
    return _ok(*rows).replace("<ul class='animals'>", "<ul class='cards'>")


class Nights:
    """同じ置き場で、夜の収集を 1 晩ずつ走らせる。"""

    def __init__(self, tmp_path: Path, src: Source) -> None:
        self.data, self.src = tmp_path / "data", src

    def run(self, date: str, html: str, hour: int = 0, sources: list[Source] | None = None) -> dict:
        y, m, d = (int(x) for x in date.split("-"))
        return run_mod.run(sources or [self.src], date, out_dir=self.data, fetcher=FakeFetcher({self.src.url: html}),
                           enabled=False, now=datetime(y, m, d, hour, 5, tzinfo=JST))

    def rows(self, date: str) -> list[dict]:
        return json.loads((self.data / f"report-{date}.json").read_text(encoding="utf-8"))

    def row(self, date: str) -> dict:
        return next(r for r in self.rows(date) if r["slug"] == self.src.slug)

    def message(self, date: str) -> str | None:
        return build_message(self.rows(date), load_state(self.data / "state"))

    def assert_not_public(self, date: str, out: dict) -> None:
        """今夜の公開データに、印も、残っていた番号そのものも出ない（掲載を控えてほしいと言われた子の番号も入りうる）。"""
        found = self.row(date)["still_listed"]["found"]
        assert out["animals"] == [] and all("still_listed" not in s for s in out["sources"])
        for name in ("latest.json", f"animals-{date}.json"):
            text = (self.data / name).read_text(encoding="utf-8")
            assert not any(word in text for word in ("still_listed", *found)) and json.loads(text)["animals"] == []


@pytest.fixture
def nights(tmp_path):
    return Nights(tmp_path, _src(tmp_path))


# --- 実物の形 ---------------------------------------------------------------------------
KAGAWA_OLD = """rows: "p:has(> strong:-soup-contains('個体管理番号')), h5:-soup-contains('個体管理番号')"
row_until: "p:has(> strong:-soup-contains('個体管理番号')), h5, h2, ul:has(> li):has(strong)"
image: "img@src"
fields:
  management_no: {regex: "個体管理番号\\\\s*[:：]?\\\\s*(\\\\d+)"}
  shelter_date: {regex: "保健所収容日[:：]\\\\s*(\\\\S+)"}
empty_absent:
  page: "h2:-soup-contains('保護している迷い犬・迷い猫の情報一覧')"
  none: "p:has(> strong:-soup-contains('個体管理番号')), h5:-soup-contains('個体管理番号'), img[src*='/images/6281/']"
"""   # 作りが変わる前（2026-12-24 まで）のレシピ


def test_kagawa_the_child_is_still_there_after_the_layout_changed(tmp_path):
    n = Nights(tmp_path, _src(tmp_path, "pref_kagawa_html-3", recipe=KAGAWA_OLD))
    before = (FIX / "w006_pref_kagawa_html-3_20261117.html").read_text(encoding="utf-8").replace("2640145", "2640168")
    n.run("2026-12-22", before)
    assert n.row("2026-12-22")["count"] == 5 and "still_listed" not in n.row("2026-12-22")
    out = n.run("2026-12-23", (FIX / "w006_pref_kagawa_html-3_moved_20261225.html").read_text(encoding="utf-8"))
    row = n.row("2026-12-23")
    assert row["status"] == "empty" and row["still_listed"] == {"from": "2026-12-22", "count": 5, "found": ["2640168"]}
    msg = n.message("2026-12-23") or ""
    assert "0 頭に変わったが、前にいた子の番号か写真がページに残っている自治体 1 件" in msg
    assert "- pref_kagawa_html-3市: 前に読めた 2026-12-22 は 5 頭、今日は 0 頭。残っているのは 2640168\n" in msg
    n.assert_not_public("2026-12-23", out)


def test_oita_hokubu_blank_frame_with_the_number_is_only_notified(tmp_path):
    src = next(s for s in load_sources() if s.slug == "pref_oita-2")
    n = Nights(tmp_path, src)
    n.run("2026-12-18", (FIX / "w006_pref_oita-2_20261107.html").read_text(encoding="utf-8"))
    out = n.run("2026-12-20", (FIX / "w006_pref_oita-2_zero_20261227.html").read_text(encoding="utf-8"))
    row = n.row("2026-12-20")
    assert row["still_listed"] == {"from": "2026-12-18", "count": 1, "found": ["a-808"]}
    assert row["status"] == "empty" and row["error"] is None and row["repair"] is None   # 0 頭のまま。failed にも AI 修復にもしない
    n.assert_not_public("2026-12-20", out)
    assert (n.message("2026-12-20") or "").count("- ") == 1


@pytest.mark.parametrize("tonight, found", [
    (_broken(_li("26-0123")), ["26-0123"]),
    (_ok(), None),                                      # 子がいなくなった、ふつうの 0 頭
    (_broken(_li("26-0124")), None),                    # 別の子（番号が違う）
])
def test_only_a_number_left_on_the_page_is_notified(nights, tonight, found):
    nights.run("2026-11-01", _ok(_li("26-0123", "/a/26-0123.jpg")))
    nights.run("2026-11-02", tonight)
    assert nights.row("2026-11-02")["status"] == "empty"
    assert nights.row("2026-11-02").get("still_listed", {}).get("found") == found
    assert (nights.message("2026-11-02") is not None) == bool(found)


# --- どの晩の子と比べるか -----------------------------------------------------------------
def test_goes_back_over_unreadable_skipped_and_only_nights(nights, tmp_path):
    nights.run("2026-11-01", _ok(_li("26-0123")))
    nights.run("2026-11-02", "<html><body>ページを移しました</body></html>")
    assert nights.row("2026-11-02")["status"] == "failed"                     # 読めなかった晩
    other = _src(tmp_path, "w2", "https://b.example.jp/")
    run_mod.run([other], "2026-11-04", out_dir=nights.data, fetcher=FakeFetcher({other.url: _ok(_li("26-0999"))}), enabled=False,
                now=datetime(2026, 11, 4, 0, 5, tzinfo=JST))                  # 11/3 は収集なし、11/4 は別の掲載元だけ（run --only）
    nights.run("2026-11-05", _broken(_li("26-0123")))
    assert nights.row("2026-11-05")["still_listed"] == {"from": "2026-11-01", "count": 1, "found": ["26-0123"]}


def test_rerun_on_the_same_day_repeats_it_and_the_next_night_is_silent(nights):
    nights.run("2026-11-01", _ok(_li("26-0123")))
    nights.run("2026-11-02", _broken(_li("26-0123")))
    first = nights.row("2026-11-02")["still_listed"]
    nights.run("2026-11-02", _broken(_li("26-0123")), hour=12)
    assert nights.row("2026-11-02")["still_listed"] == first == {"from": "2026-11-01", "count": 1, "found": ["26-0123"]}
    nights.run("2026-11-03", _broken(_li("26-0123")))
    assert "still_listed" not in nights.row("2026-11-03") and nights.message("2026-11-03") is None


def test_compares_with_the_held_night_not_with_the_kept_latest(nights, tmp_path):
    nights.run("2026-11-01", _ok(_li("26-0001")))
    down = [_src(tmp_path, f"x{i}", f"https://x{i}.example.jp/") for i in range(3)]
    out = nights.run("2026-11-02", _ok(_li("26-0002")), sources=[nights.src, *down])
    assert out["held"] is True   # 回線断とみなし、latest.json は 11/1 のまま
    assert json.loads((nights.data / "latest.json").read_text(encoding="utf-8"))["date"] == "2026-11-01"
    nights.run("2026-11-03", _broken(_li("26-0002")))
    assert nights.row("2026-11-03")["still_listed"] == {"from": "2026-11-02", "count": 1, "found": ["26-0002"]}


# --- 照合の決まり -------------------------------------------------------------------------
def _doc(body: str) -> Doc:
    return Doc(url=URL, html=body, soup=BeautifulSoup(f"<html><body>{body}</body></html>", "lxml"))


@pytest.mark.parametrize("no, page, hit", [
    ("26-0123", "<p>個体管理番号26-0123（保護中）</p>", True),
    ("26-0123", "<td><b>26-</b><b>0123</b></td>", True),        # タグの境目の空白
    ("26-0123", "<p>２６－０１２３</p>", True),                  # 全角
    ("7西ーD0092", "<p>7西‐D0092</p>", True),                   # ハイフンの字の違い（ー・‐・-）
    ("a-808", "<p>A-８０８</p>", True),
    ("26-012", "<p>26-0123</p>", False),                         # 続きの数字がある別の番号
    ("26-0123", "<p>126-0123</p>", False),
    ("2026-11", "<p>更新日 2026-11-05</p>", False),              # 日付の一部
    ("No.14", "<p>No.140</p>", False),
    ("J8014、J8015", "<p>J8014、J8015</p>", True),                # 1 欄に 2 頭の番号
    ("J8014、J8015", "<p>J8015</p>", False),
    ("1", "<p>1 頭</p>", False),                                 # 短い番号と、数字の無い番号は使わない
    ("62", "<p>62</p>", False),
    ("の", "<p>犬の情報</p>", False),
])
def test_number_is_matched_as_a_whole(no, page, hit):
    assert empty_watch.still_listed([_doc(page)], [{"management_no": no}]) == ([no] if hit else [])


@pytest.mark.parametrize("no, image, page, found", [
    (None, "https://a.jp/old/081130.jpg", "<img src='/new/081130.JPG?w=300'>", ["081130.jpg"]),        # 置き場所が変わっても名前で当てる
    (None, "https://a.jp/%E7%8A%AC081130.jpg", "<img data-src='/x/犬081130.jpg'>", ["犬081130.jpg"]),  # 遅延読み込み・URL の書き方
    (None, "https://a.jp/b/081130.jpg", "<a href='/b/081130.jpg'>写真</a>", ["081130.jpg"]),
    ("1", "https://a.jp/b/081130.jpg", "<img src='/b/081130.jpg'>", ["081130.jpg"]),                    # 番号が短い子は写真で見る
    ("26-0123", "https://a.jp/b/081130.jpg", "<img src='/b/081130.jpg'>", []),                          # 番号が使える子は番号だけで見る
    (None, "https://a.jp/b/noimage.jpg", "<img src='/b/noimage.jpg'>", []),                             # 共通の画像
    (None, "https://a.jp/b/01.jpg", "<img src='/b/01.jpg'>", []),                                       # 並び順だけの名前
    (None, None, "<img src='/b/081130.jpg'>", []),                                                      # 番号も写真も無い子
])
def test_photo_name_is_used_when_there_is_no_usable_number(no, image, page, found):
    assert empty_watch.still_listed([_doc(page)], [{"management_no": no, "image_url": image}]) == found


def test_looks_at_pdf_text_image_alt_and_every_document(tmp_path):
    kids = [{"management_no": x} for x in ("8中-D0304", "26-0123", "26-0456")]
    pool = [Doc(url=URL + "a.pdf", pdf_text="番号 8中‐D0304\n種類 雑種"), _doc("<img alt='26-0123 の写真' src='x.jpg'>"), _doc("26-0456")]
    assert empty_watch.still_listed(pool, kids) == ["8中-D0304", "26-0123", "26-0456"]


def test_number_is_not_put_together_from_two_documents():
    assert empty_watch.still_listed([_doc("<p>受付番号 26-</p>"), _doc("<p>0123 件目</p>")], [{"management_no": "26-0123"}]) == []


def test_looks_at_the_list_page_when_the_links_to_children_are_gone(tmp_path):
    recipe = RECIPE.replace('rows: "ul.animals li"', 'steps:\n  - follow_all: "a.child@href"\nrows: "div.one"')
    n = Nights(tmp_path, _src(tmp_path, recipe=recipe))
    child = f"{URL}1.html"
    entry = f"<html><body><p>{ZERO}</p><p>26-0123 <a class='child' href='1.html'>くわしく</a></p></body></html>"
    fetch = FakeFetcher({URL: entry, child: "<html><body><div class='one'>管理番号 26-0123 収容日 11月1日</div></body></html>"})
    run_mod.run([n.src], "2026-11-01", out_dir=n.data, fetcher=fetch, enabled=False, now=datetime(2026, 11, 1, tzinfo=JST))
    assert n.row("2026-11-01")["status"] == "ok"
    n.run("2026-11-02", entry.replace("class='child'", "class='more'"))
    assert n.row("2026-11-02")["still_listed"]["found"] == ["26-0123"]


# --- 収集を止めない -----------------------------------------------------------------------
@pytest.mark.parametrize("breakage", ["raise", "broken report", "no animals file"])
def test_errors_in_the_watch_do_not_stop_the_run(nights, monkeypatch, caplog, breakage):
    nights.run("2026-11-01", _ok(_li("26-0123")))
    if breakage == "raise":
        def boom(*a):
            raise RuntimeError("boom")
        monkeypatch.setattr(empty_watch, "still_listed", boom)
    elif breakage == "broken report":
        (nights.data / "report-2026-11-01.json").write_text("{", encoding="utf-8")
    else:
        (nights.data / "animals-2026-11-01.json").unlink()
    out = nights.run("2026-11-02", _broken(_li("26-0123")))
    assert out["date"] == "2026-11-02" and nights.row("2026-11-02")["status"] == "empty"
    assert "still_listed" not in nights.row("2026-11-02")
    assert "前に読めた子が残っているかを見られない" in caplog.text


@pytest.mark.parametrize("result", [("empty", None, None, []), run_mod.Collected("empty")])
def test_a_result_without_pages_is_left_alone(nights, monkeypatch, result):
    nights.run("2026-11-01", _ok(_li("26-0123")))
    monkeypatch.setattr(run_mod, "collect_one", lambda s, f: result)
    nights.run("2026-11-02", "")
    assert nights.row("2026-11-02")["status"] == "empty" and "still_listed" not in nights.row("2026-11-02")


# --- 通知の文 -----------------------------------------------------------------------------
def _listed(found: list[str]) -> dict:
    return {"slug": "a", "name": "A市", "status": "empty", "count": 0, "error": None,
            "still_listed": {"from": "2026-12-22", "count": 5, "found": found}}


def test_message_comes_before_long_failures_and_shortens_the_list():
    failed = {"slug": "c", "name": "C市", "status": "failed", "count": 0, "error": "x" * 2500, "error_info": {"kind": "parser"}}
    msg = build_message([failed, _listed([f"26-010{i}" for i in range(5)])], None)
    assert msg is not None and len(msg) == 1900   # 長い失敗で切れる晩でも残る（1 回しか出ないので）
    assert msg.index("0 頭に変わったが") < msg.index("新たに読めなくなった自治体")
    assert "- A市: 前に読めた 2026-12-22 は 5 頭、今日は 0 頭。残っているのは 26-0100・26-0101・26-0102 ほか 2 件\n" in msg


def test_message_is_separate_from_the_changed_zero_page():
    changed = {"slug": "b", "name": "B市", "status": "empty", "count": 0, "error": None, "empty_changed": {"from": "2026-12-22", "chars": [100, 90]}}
    lines = (build_message([_listed(["26-0100"]), changed], None) or "").split("\n")
    heads = [x for x in lines if not x.startswith("- ")]
    assert heads[0].startswith("0 頭に変わったが、") and heads[1].startswith("0 頭のまま本文が変わった自治体 1 件")
    assert lines[1].startswith("- A市: ") and lines[3].startswith("- B市: ")
