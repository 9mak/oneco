"""W006 T665・T666（2026-12-09）: 公開の名前をサイトの名乗りにそろえ、福岡県動物愛護センターの掲載漏れを足す。ネットワークなし。

T666（名前）: 台帳の公開の名前が、いまのサイトの名乗りと違っていた。仙台市（POLICY.md 方針 64）と同じく name と municipality を直す。
- kyoto_ani_love-1・-2「京都市ペットラブ」: kyoto-ani-love.com の題と本文は「京都動物愛護センター」（京都市と京都府の共同設置・共同運営）で、
  「ペットラブ」の語はサイトに無い。同じサイトの -3・-4 は「京都動物愛護センター」になっている。
- zaidan_fukuoka_douai-1〜-8「福岡県動物愛護協会」: zaidan-fukuoka-douai.or.jp の題と og:site_name は「福岡県動物愛護センター」、
  運営者は「公益財団法人 福岡県動物愛護センター」で、「福岡県動物愛護協会」の語はサイトに無い。
動物の ID は slug から作るので、名前を変えても動物のページの URL は変わらない（collector.extract.make_id）。

T665（掲載漏れ）: 同じサイトの「犬や猫の飼い主になりたい方」「迷子の犬や猫をお探しの方」のうち、台帳に無かったページ。
- 個人間譲渡［犬］・［猫］（/personal-animals/kojin/）: 個人が譲渡先を探している犬猫の掲示（センターは関与しないと明記）。
  飼い主が自分のペットを手放すための譲渡なので、リンクのみ（方針 41）。-9・-10。
- 迷子を探しています［犬］・［猫］（/personal-animals/maigo/）: 飼い主が探している迷子の告知（区分は「飼い主が探してます」= kind lost）。
  一覧の作りは台帳にある「一般の方が保護しています」（-3・-4）と同じなので、同じ読み方で読む。写真はほかの行と同じく
  福岡県の返事待ちで pending（方針 1・5）。-11・-12。2026-12-09 は犬 10 件・猫 47 件。
fixture は 2026-12-09 の実ページから div.animals-list の部分を切り出し、行を 2 つずつに減らしたもの。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}

KYOTO = {"kyoto_ani_love-1": "京都動物愛護センター（迷子犬）", "kyoto_ani_love-2": "京都動物愛護センター（迷子猫）"}
FUKUOKA_OLD = {
    "zaidan_fukuoka_douai-1": "保健所収容犬", "zaidan_fukuoka_douai-2": "保健所収容猫",
    "zaidan_fukuoka_douai-3": "一般保護犬", "zaidan_fukuoka_douai-4": "一般保護猫",
    "zaidan_fukuoka_douai-5": "センター譲渡犬", "zaidan_fukuoka_douai-6": "センター譲渡猫",
    "zaidan_fukuoka_douai-7": "団体譲渡犬", "zaidan_fukuoka_douai-8": "団体譲渡猫",
}
FUKUOKA = "福岡県動物愛護センター"
BASE = "https://www.zaidan-fukuoka-douai.or.jp"
KOJIN = {"zaidan_fukuoka_douai-9": ("dog", "個人間譲渡犬"), "zaidan_fukuoka_douai-10": ("cat", "個人間譲渡猫")}
MAIGO = {"zaidan_fukuoka_douai-11": ("dog", "飼い主が探している迷子犬"), "zaidan_fukuoka_douai-12": ("cat", "飼い主が探している迷子猫")}


class _NoFetch:
    def get(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("link_only のページを取得しようとした")


def _run(slug: str, html: str) -> Any:
    src = SOURCES[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return build(src, recipe, [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


# --- T666: 名前 ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("slug", "name"), list(KYOTO.items()))
def test_kyoto_lost_pages_use_the_site_name(slug: str, name: str) -> None:
    s = SOURCES[slug]
    assert (s.name, s.municipality) == (name, "京都動物愛護センター")


@pytest.mark.parametrize(("slug", "kind"), list(FUKUOKA_OLD.items()))
def test_fukuoka_pages_use_the_site_name(slug: str, kind: str) -> None:
    s = SOURCES[slug]
    assert (s.name, s.municipality) == (f"{FUKUOKA}（{kind}）", FUKUOKA)


def test_old_names_are_gone_from_name_and_municipality() -> None:
    for s in SOURCES.values():
        for old in ("京都市ペットラブ", "福岡県動物愛護協会"):
            assert old not in s.name and old not in s.municipality, s.slug


# --- T665: 個人間譲渡（リンクのみ） ---------------------------------------------------------------------------------

@pytest.mark.parametrize("slug", list(KOJIN))
def test_kojin_boards_are_link_only(slug: str) -> None:
    species, label = KOJIN[slug]
    s = SOURCES[slug]
    assert (s.name, s.municipality, s.prefecture) == (f"{FUKUOKA}（{label}）", FUKUOKA, "福岡県")
    assert s.url == f"{BASE}/personal-animals/kojin/{species}"
    assert (s.kind, s.species, s.mode, s.enabled, s.photo) == ("adoption", species, "link_only", True, "no")
    assert (s.phone, s.address) == ("092-944-1281", "〒811-3135 福岡県古賀市小竹131-2")
    assert s.link_site == FUKUOKA
    assert "方針 41" in str(RAW[slug].get("note") or "")
    assert collect_one(s, _NoFetch()).status == "link_only"


# --- T665: 迷子を探しています（kind lost・一般保護と同じ読み方） ------------------------------------------------------

@pytest.mark.parametrize("slug", list(MAIGO))
def test_maigo_pages_are_lost_recipes_with_photos_held(slug: str) -> None:
    species, label = MAIGO[slug]
    s = SOURCES[slug]
    assert (s.name, s.municipality, s.prefecture) == (f"{FUKUOKA}（{label}）", FUKUOKA, "福岡県")
    assert s.url == f"{BASE}/personal-animals/maigo/{species}"
    # 2026-12-09 は recipe・photo pending で足した。2026-12-14 の福岡県の返事（写真と文字情報の掲載は不可）で
    # link_only・photo no になった（test_registry_w006_replies_1215.py）。レシピは残す
    assert (s.kind, s.species, s.mode, s.enabled, s.photo) == ("lost", species, "link_only", True, "no")
    assert (s.phone, s.address) == ("092-944-1281", "〒811-3135 福岡県古賀市小竹131-2")
    assert s.recipe_path.exists()


def test_maigo_dog_fixture_reads_date_place_number_and_photo() -> None:
    res = _run("zaidan_fukuoka_douai-11", (FIX / "w006_zaidan_fukuoka_douai_maigo_dog_20261209.html").read_text(encoding="utf-8"))
    got = [(a.get("management_no"), a.get("shelter_date"), a.get("location")) for a in res.animals]
    assert got == [
        ("No.2422", "2026年12月8日", "福岡県道55号線 福岡県鞍手郡鞍手町室木うどん屋仁店付近"),   # 全角の空白は読み取りで半角になる
        ("No.2405", "2022年3月27日", "粕屋郡篠栗町尾仲 花水木団地内公園"),
    ]
    assert all(str(a.get("image_url")).startswith(f"{BASE}/files/download/PersonalAnimals/") for a in res.animals)
    assert res.dropped == []


def test_maigo_cat_fixture_reads_two_cats() -> None:
    res = _run("zaidan_fukuoka_douai-12", (FIX / "w006_zaidan_fukuoka_douai_maigo_cat_20261209.html").read_text(encoding="utf-8"))
    assert [a.get("shelter_date") for a in res.animals] == ["2026年12月3日", "2026年11月25日"]
    assert [a.get("location") for a in res.animals] == ["北九州市八幡西区東鳴水", "田川郡添田町の自宅から迷子になりました。"]


@pytest.mark.parametrize("slug", list(MAIGO))
def test_maigo_empty_list_is_zero(slug: str) -> None:
    html = '<html><body><div class="thumb-list list-4col animals-list maigo-list"><ul>\n</ul></div></body></html>'
    res = _run(slug, html)
    assert res.animals == [] and res.empty_confirmed
