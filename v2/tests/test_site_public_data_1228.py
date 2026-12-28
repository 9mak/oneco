"""W006 T681（2026-12-28）: 公開する data.json は、収集した日付だけにする。

これまでの data.json には動物の全部の行と掲載元の行が入っていて、サイトのどのページからもリンクしていないのに、だれでも 1 つの
ファイルで全部の動物の情報を持っていけた。自治体の中には、載せた情報の再転載を認めないところがある。
公開の data.json を読むのは、更新が止まったのを見張る .github/workflows/v2-deadman.yml と、日付を戻せたかを確かめる
ops/rollback.sh だけで、どちらも date しか見ない。収集・通知・点検は v2/data/ の中のファイルを読む。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
CONFIG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
DATE = "2026-12-28"


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("oneco_site_build_public_data", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _latest() -> dict[str, Any]:
    """収集の結果（v2/data/latest.json）と同じ形。中身は架空。"""
    animal = {"id": "publicdata01", "source": "s1", "municipality": "テスト市", "prefecture": "徳島県", "kind": "adoption", "species": "dog",
              "image_url": "https://example.lg.jp/photo/ponta.jpg", "source_url": "https://example.lg.jp/kiji/77.html",
              "phone": "088-000-0000", "address": "徳島県テスト市1-1", "name": "ポンタ", "sex": "オス", "management_no": "T-77",
              "note": "人が好きな犬です", "location": "テスト市東町"}
    source = {"slug": "s1", "name": "テスト市（譲渡犬）", "municipality": "テスト市", "prefecture": "徳島県", "url": "https://example.lg.jp/list.html",
              "mode": "recipe", "status": "ok", "count": 1, "photo": "ok", "phone": "088-000-0000", "error": None, "repair": None}
    return {"run_id": f"{DATE}T000506", "date": DATE, "generated_seconds": 1769, "animals": [animal], "held": False, "sources": [source]}


def _registry(tmp_path: Path) -> Path:
    p = tmp_path / "sources.yaml"
    p.write_text("sources:\n- slug: s1\n  name: テスト市（譲渡犬）\n  municipality: テスト市\n  prefecture: 徳島県\n"
                 "  url: https://example.lg.jp/list.html\n  kind: adoption\n  mode: recipe\n  photo: ok\n", encoding="utf-8")
    return p


@pytest.mark.parametrize("with_registry", [False, True], ids=["台帳なし", "台帳あり"])
def test_public_data_json_has_only_the_date(tmp_path: Path, with_registry: bool) -> None:
    latest, out = tmp_path / "latest.json", tmp_path / "dist"
    raw = json.dumps(_latest(), ensure_ascii=False)
    latest.write_text(raw, encoding="utf-8")
    _load_build().build(latest, out, CONFIG, registry=_registry(tmp_path) if with_registry else None)
    assert json.loads((out / "data.json").read_text(encoding="utf-8")) == {"date": DATE}
    # ページは今までどおり。元のファイルも変えない
    page = (out / "animals" / "publicdata01" / "index.html").read_text(encoding="utf-8")
    assert "ポンタ" in page and "https://example.lg.jp/photo/ponta.jpg" in page
    assert latest.read_text(encoding="utf-8") == raw


def test_the_two_readers_still_find_the_date(tmp_path: Path) -> None:
    """見張り（deadman）と、日付を戻す手順（rollback）の読み方のまま、日付が取れる。"""
    out = tmp_path / "dist"
    _load_build().build_site(_latest(), CONFIG, out)
    text = (out / "data.json").read_text(encoding="utf-8")
    deadman = (REPO / ".github" / "workflows" / "v2-deadman.yml").read_text(encoding="utf-8")
    assert 'json.load(open("data.json")).get("date")' in deadman and json.loads(text).get("date") == DATE
    rollback = (ROOT / "ops" / "rollback.sh").read_text(encoding="utf-8")
    assert "head -c 120 | tr -d '\\n '" in rollback and r'*"\"date\":\"$DATE\""*' in rollback
    assert f'"date":"{DATE}"' in text.encode("utf-8")[:120].decode("utf-8").replace("\n", "").replace(" ", "")


@pytest.mark.parametrize("name", ["README.md", "LICENSE"])
def test_documents_do_not_say_the_animals_are_in_data_json(name: str) -> None:
    assert "data.json" not in (REPO / name).read_text(encoding="utf-8")
