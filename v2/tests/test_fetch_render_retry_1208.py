"""Fetcher.render の取り直し（Playwright の TimeoutError だけ。新しいブラウザで最大 1 回、全部で 2 回まで）。

愛知県 wannyan_navi_aichi は 1 晩に約 26 回 render を呼ぶ。1 回の chromium 起動の時間切れ（BrowserType.launch）か
page.goto の時間切れ（60 秒）で掲載元ごと failed になっていた。CI に Playwright は無いので、偽の playwright.sync_api で試す。
"""

import sys
import types

import pytest
from collector import fetch as fetch_mod
from collector.fetch import Fetcher, FetchError

URL = "https://wannyan-navi.pref.aichi.jp/?page=list_dc_m&no=1"
HTML = "<html><body>" + "<p>本文です</p>" * 80 + "</body></html>"


class PWTimeoutError(Exception):
    """playwright.sync_api.TimeoutError の代わり。"""


def _fake(monkeypatch, plan: list[str]):
    """plan は試行ごとの結果。"ok" は成功、"launch" は起動が時間切れ、"goto" は goto が時間切れ、数字は HTTP ステータス。
    尽きたら成功。返す state に launches と closes（試行ごとの記録）が入る。"""
    state = types.SimpleNamespace(launches=0, closes=0, queue=list(plan), sleeps=[])

    class Resp:
        def __init__(self, st):
            self.status = st

    class Page:
        url = URL

        def __init__(self, step):
            self.step = step

        def goto(self, url, **kw):
            if self.step == "goto":
                raise PWTimeoutError("Page.goto: Timeout 60000ms exceeded.")
            return Resp(int(self.step)) if self.step.isdigit() else None

        def wait_for_selector(self, *a, **k): ...
        def wait_for_timeout(self, *a, **k): ...
        def content(self):
            return HTML

        def on(self, *a): ...

    class Browser:
        def __init__(self, step):
            self.step = step

        def new_page(self, **kw):
            return Page(self.step)

        def close(self):
            state.closes += 1

    def launch():
        state.launches += 1
        step = state.queue.pop(0) if state.queue else "ok"
        if step == "launch":
            raise PWTimeoutError("BrowserType.launch: Timeout 180000ms exceeded.")
        return Browser(step)

    class PW:
        chromium = types.SimpleNamespace(launch=launch)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: PW()
    mod.TimeoutError = PWTimeoutError
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", mod)
    monkeypatch.setattr(fetch_mod.time, "sleep", lambda s: state.sleeps.append(s))
    monkeypatch.setattr(fetch_mod, "backoff_seconds", lambda n: 0.0)
    return state


def _fetcher() -> Fetcher:
    return Fetcher(delay=0, respect_robots=False)


def test_launch_timeout_once_then_ok(monkeypatch):
    st = _fake(monkeypatch, ["launch", "ok"])
    page = _fetcher().render(URL)
    assert "本文です" in page.html
    assert st.launches == 2


def test_goto_timeout_once_then_ok_and_each_browser_is_closed(monkeypatch):
    st = _fake(monkeypatch, ["goto", "ok"])
    page = _fetcher().render(URL)
    assert "本文です" in page.html
    assert st.launches == 2
    assert st.closes == 2   # 時間切れの試行のブラウザも閉じる


def test_two_timeouts_raise_the_last_timeout_error_without_a_third_try(monkeypatch):
    st = _fake(monkeypatch, ["goto", "goto", "ok"])
    with pytest.raises(PWTimeoutError, match=r"Page\.goto: Timeout 60000ms"):
        _fetcher().render(URL)
    assert st.launches == 2
    assert st.closes == 2


def test_two_launch_timeouts_raise_the_launch_error(monkeypatch):
    st = _fake(monkeypatch, ["launch", "launch", "ok"])
    with pytest.raises(PWTimeoutError, match=r"BrowserType\.launch"):
        _fetcher().render(URL)
    assert st.launches == 2


def test_http_404_is_not_retried(monkeypatch):
    st = _fake(monkeypatch, ["404", "ok"])
    with pytest.raises(FetchError) as ei:
        _fetcher().render(URL)
    assert ei.value.info.kind == "http" and ei.value.info.status == 404 and ei.value.info.phase == "render"
    assert st.launches == 1
    assert st.closes == 1


def test_other_exceptions_are_not_retried(monkeypatch):
    st = _fake(monkeypatch, ["ok"])
    monkeypatch.setattr(Fetcher, "_throttle", lambda self, url: None)
    sys.modules["playwright.sync_api"].sync_playwright = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        _fetcher().render(URL)
    assert st.launches == 0


def test_retry_waits_backoff_and_throttles_and_logs(monkeypatch, caplog):
    st = _fake(monkeypatch, ["goto", "ok"])
    monkeypatch.setattr(fetch_mod, "backoff_seconds", lambda n: 1.5)
    throttled: list[str] = []
    monkeypatch.setattr(Fetcher, "_throttle", lambda self, url: throttled.append(url))
    with caplog.at_level("INFO", logger=fetch_mod.log.name):
        _fetcher().render(URL)
    assert st.sleeps == [1.5]
    assert throttled == [URL, URL]   # 試行ごとに同一ホストの間隔を守る
    assert any("render: timeout のため 1.5 秒後に取り直す（1/2 回目の失敗）" in r.getMessage() and URL in r.getMessage()
               for r in caplog.records)


def test_captured_json_is_reset_per_attempt(monkeypatch):
    _fake(monkeypatch, ["goto", "ok"])
    page = _fetcher().render(URL, capture="x")
    assert page.captured == []
