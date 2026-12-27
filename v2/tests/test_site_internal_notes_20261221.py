"""W006 2026-12-21: 収集の記録の文（repair・error）を、公開する data.json に載せない。

掲載元の行の repair は、読めなかった日の AI 修復の結果の文。利用額・モデル名・レシピ案の手元のパスが入る。
error は読めなかった理由の文で、ブラウザの起動に失敗した日は、起動の記録（手元のパス）がそのまま入る（12/6 に 1 件）。
どちらも運用の通知のための文で、通知は report-<日付>.json から読む。読めなかったことは status で分かる。
収集の側で外さず、公開の出口（site/build.py）で外す。回線断で前日の latest.json を使う日や、過去の日へ戻す日（ops/rollback.sh）にも効く。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
REPAIR = "AI 修復に失敗: 新レシピでも 0 頭（行 0・捨てた 0）。Claude API（claude-opus-5-5）で書いた（$0.10・今月 $1.00）"
PROPOSED = "AI がレシピ案を書いた（2 頭・/Users/me/v2/data/proposals/s3.yaml）"
ERROR = "TimeoutError: BrowserType.launch: Timeout 180000ms exceeded.\nCall log:\n  - <launching> /Users/me/Library/Caches/ms-playwright/chrome"
INTERNAL = ("修復", "レシピ案", "claude-opus", "$0.10", "/Users/me", "TimeoutError", "Call log")


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("oneco_site_build_notes", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _source(slug: str, status: str, error: str | None, repair: str | None) -> dict[str, Any]:
    return {"slug": slug, "name": f"テスト（{slug}）", "municipality": "テスト市", "prefecture": "徳島県",
            "url": f"https://example.lg.jp/{slug}", "mode": "recipe", "status": status, "count": 0,
            "error": error, "repair": repair, "photo": "ok"}


def _data() -> dict[str, Any]:
    return {"date": "2026-12-21", "animals": [],
            "sources": [_source("s1", "empty", None, None),
                        _source("s2", "failed", ERROR, REPAIR),
                        _source("s3", "failed", "0 頭で empty_text も無い（行 0・捨てた 0）", PROPOSED)]}


def _check(out: Path) -> None:
    text = (out / "data.json").read_text(encoding="utf-8")
    assert [w for w in INTERNAL if w in text] == []
    src = {s["slug"]: s for s in json.loads(text)["sources"]}
    assert all(s.get("repair") is None and s.get("error") is None for s in src.values())
    # 読めなかったことと、ほかの欄はそのまま
    assert [src[k]["status"] for k in ("s1", "s2", "s3")] == ["empty", "failed", "failed"]
    assert src["s2"]["name"] == "テスト（s2）" and src["s2"]["url"] == "https://example.lg.jp/s2"


def test_public_data_json_has_no_repair_or_error_text(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    _load_build().build_site(_data(), CONFIG, out)
    _check(out)


def test_same_when_built_from_a_data_file_written_before(tmp_path: Path) -> None:
    """文が入ったままの latest.json（回線断の日・過去の日へ戻した日）から組んでも外れる。元のファイルは変えない。"""
    f = tmp_path / "latest.json"
    f.write_text(json.dumps(_data(), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "dist"
    _load_build().build_site(json.loads(f.read_text(encoding="utf-8")), CONFIG, out, data_path=f)
    _check(out)
    kept = json.loads(f.read_text(encoding="utf-8"))["sources"][1]
    assert kept["repair"] == REPAIR and kept["error"] == ERROR


def test_public_data_json_has_no_urls_of_gone_articles(tmp_path: Path) -> None:
    """2026-12-27: 一覧に残っていて、開くと 404 だった記事の URL（skipped）も、収集の記録なので公開しない。

    掲載を控えてほしいと言われた子の記事でも、消えた後に URL だけが data.json に残っていた。記録は report-<日付>.json に残る。
    """
    url = "https://example.lg.jp/kiji/1.html"
    data = _data()
    data["sources"][0]["skipped"] = [f"{url}: HTTP 404: {url}"]
    data["sources"][1]["skipped"] = []
    out = tmp_path / "dist"
    _load_build().build_site(data, CONFIG, out)
    text = (out / "data.json").read_text(encoding="utf-8")
    assert url not in text
    assert all(not s.get("skipped") for s in json.loads(text)["sources"])
    assert data["sources"][0]["skipped"]   # 元のデータは変えない


def test_pages_do_not_show_the_text(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    _load_build().build_site(_data(), CONFIG, out)
    html = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
    assert "テスト（s2）" in html
    assert [w for w in INTERNAL if w in html] == []
