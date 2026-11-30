"""W006 T630・T655（写真の表示のお伺いへの返事 2026-11-30）を台帳に入れる。

可（写真を出す）: 広島市 2 ページ・八戸市 2 ページ・小樽市の収容犬情報（条件つき。市のサーバーの画像を参照し保存しない・
  出典のリンク・電話と所在地は市のページの記載だけ）。
写真だけ不可（POLICY.md 方針 10）: 大津市。
リンクのみ（POLICY.md 方針 11。文字も含むかが分からない返事。レシピは残す）: 船橋市 4 ページ。
変えない: 小樽市の飼い主探しサポート（link_only）・姫路市。
"""

from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-11-30"

OK = ["city_hiroshima-1", "city_hiroshima-2", "city_hachinohe-1", "city_hachinohe-2", "city_otaru-1"]
FUNABASHI = [f"city_funabashi-{i}" for i in range(1, 5)]


class _NoFetch:
    def get(self, *a, **k):
        raise AssertionError("link_only のページを取得しようとした")


@pytest.mark.parametrize("slug", OK)
def test_pages_with_a_yes_show_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "ok")
    assert DATE in NOTES[slug]


def test_otaru_condition_is_in_the_note() -> None:
    assert "条件" in NOTES["city_otaru-1"] and "保存" in NOTES["city_otaru-1"]


def test_hachinohe_note_records_link_scope() -> None:
    # 画像・PDF への直接リンクは不可
    assert "PDF" in NOTES["city_hachinohe-1"]


def test_otsu_drops_only_the_photo() -> None:
    s = SOURCES["city_otsu"]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "no")
    assert DATE in NOTES["city_otsu"] and "方針 10" in NOTES["city_otsu"]


@pytest.mark.parametrize("slug", FUNABASHI)
def test_funabashi_is_link_only_until_asked_again(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert DATE in NOTES[slug] and "方針 11" in NOTES[slug]
    assert s.recipe_path.exists()
    assert collect_one(s, _NoFetch()).status == "link_only"


def test_untouched_pages_keep_their_state() -> None:
    assert (SOURCES["city_otaru-2"].mode, SOURCES["city_otaru-2"].photo) == ("link_only", "no")
    assert DATE not in NOTES["city_otaru-2"]
    assert DATE not in NOTES.get("city_himeji-1", "")


@pytest.mark.parametrize("slug", [*OK, "city_otsu", *FUNABASHI])
def test_notes_have_no_personal_names_or_mail_text(slug: str) -> None:
    added = NOTES[slug][NOTES[slug].index(DATE) :]  # 今回足した分だけ見る（既存の「仕様」などに当たらないように）
    assert "@" not in added and "様" not in added and "さん" not in added
