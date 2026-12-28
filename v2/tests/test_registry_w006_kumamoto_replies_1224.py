"""W006 熊本市と熊本県の返事（2026-12-24）を台帳に入れる。

熊本市の返事の要旨:
- 「飼い主さんが探しています」の動物（不明犬・不明猫・不明動物の 3 ページ。city_kumamoto-3〜-5）は、写真だけでなく文字の情報や
  市のページへのリンクも含めて載せないでほしい。今載っている情報も取り下げてほしい。
  → 3 行を台帳から外す（POLICY.md 方針 10: 言われた範囲だけ外す。今回は写真・文字・リンクのすべて）。
    親の list03634 と 3 ページは、確認済みの一覧（discover_known.yaml の pages:）で excluded にする（月に 1 回の掲載漏れの点検
    discover --pages が、外したページを「足りないページ」として出し直さないように）。レシピのファイルと、試験用に保存していた
    3 ページの写しは、2026-12-25 に今の版から消した（git の履歴には残る）。点検からは確認済みの一覧だけで外れる。
  → site/build.py は、--registry を渡したとき、台帳に無い掲載元の行とその動物を出さない。held の日（latest.json を書き換えない）や
    rollback で、外す前の日の latest.json から組んでも、外した掲載元が戻らない。
- 愛護センターの譲渡犬・譲渡猫（city_kumamoto-6・-7）は写真を載せてよい。→ photo ok。
- 迷子犬・迷子猫（-1・-2）は、センターで保護している子だけ写真を出す今の扱いで相違ない。→ 変えない。
熊本県の返事の要旨: 熊本県動物愛護ホームページの保護犬・保護猫（kumamoto_doubutuaigo-9・-10）は写真を表示してよい。→ photo ok。

公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from collector.discover import load_known_pages, norm
from collector.discover_pages import find_pages
from collector.fetch import FakeFetcher
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}
DATE = "2026-12-24"
BASE = "https://www.city.kumamoto.jp/doubutuaigo/"
GONE = ("city_kumamoto-3", "city_kumamoto-4", "city_kumamoto-5")
PARENT = f"{BASE}list03634.html"   # 3 ページの合算（台帳には元から無い）
PAGES = [f"{BASE}list0363{n}.html" for n in (5, 6, 7)]   # 不明犬・不明猫・不明動物
PHOTO_OK = {"city_kumamoto-6": "熊本市", "city_kumamoto-7": "熊本市", "kumamoto_doubutuaigo-9": "熊本県", "kumamoto_doubutuaigo-10": "熊本県"}
# 返事で変わらない熊本の行の photo と mode（-1・-2 の「センターで保護している子だけ写真」は test_w006_kumamoto_photo_1202.py が確かめる）
UNCHANGED = {
    "city_kumamoto-1": ("ok", "recipe"), "city_kumamoto-2": ("ok", "recipe"), "city_kumamoto-8": ("no", "link_only"),
    "kumamoto_doubutuaigo-1": ("ok", "recipe"), "kumamoto_doubutuaigo-2": ("ok", "recipe"),
    "kumamoto_doubutuaigo-3": ("ok", "recipe"), "kumamoto_doubutuaigo-4": ("ok", "recipe"),
    "kumamoto_doubutuaigo-5": ("no", "link_only"), "kumamoto_doubutuaigo-6": ("no", "link_only"),
    "kumamoto_doubutuaigo-7": ("ok", "recipe"), "kumamoto_doubutuaigo-8": ("ok", "recipe"),
}


def _load_build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("site_build_kumamoto_1224", ROOT / "site" / "build.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _urls(s: object) -> set[str]:
    return {norm(u) for u in (getattr(s, "url", None), getattr(s, "verified_phone_url", None), getattr(s, "verified_address_url", None)) if u}


def test_the_three_lost_pages_of_kumamoto_city_are_gone_from_the_registry() -> None:
    assert [slug for slug in GONE if slug in SOURCES] == []
    lost = {norm(u) for u in [PARENT, *PAGES]}
    assert [s.slug for s in SOURCES.values() if _urls(s) & lost] == []
    assert [s.slug for s in SOURCES.values() if s.municipality == "熊本市" and s.kind == "lost"] == []


def test_the_pages_are_not_offered_again_by_page_discovery() -> None:
    """親の list03634 と 3 ページを確認済みの一覧で excluded にする（レシピのファイルは 2026-12-25 に消した）。"""
    known_pages = load_known_pages()
    for url in [PARENT, *PAGES]:
        k = known_pages[norm(url)]
        assert k.status == "excluded" and k.slugs == [], url
        assert DATE in k.note and "方針 10" in k.note and "熊本市" in k.note, url
        assert "レシピのファイルは残している" not in k.note, url
        rest = k.note.replace("飼い主さんが探しています", "")   # ページの名前の「さん」は除いて、担当者の名前が無いことを見る
        assert "@" not in rest and "様" not in rest and "さん" not in rest, url


def test_the_recipes_and_the_copies_of_the_pages_are_gone() -> None:
    """2026-12-25 に、3 ページのレシピと、試験用に保存していたページの写し（fixture）を今の版から消した（git の履歴には残る）。"""
    assert [slug for slug in GONE if (ROOT / "recipes" / f"{slug}.yaml").exists()] == []
    assert [p.name for slug in GONE for p in sorted(FIX.glob(f"w006_{slug}_*"))] == []


def test_page_discovery_skips_the_pages_by_the_known_list_alone(tmp_path: Path) -> None:
    """レシピが無くても、確認済みの一覧（discover_known.yaml）だけで、親と 3 ページを掲載漏れの候補に出さない。
    リンクの文字は点検の語（迷子）に当たるものにする。比べるために、同じページから架空の別ページへもリンクし、そちらは候補に出る。"""
    seed = SOURCES["city_kumamoto-1"]   # 台帳に残る熊本市の行（保護中の迷子犬）
    other = f"{BASE}list09999.html"   # 架空のページ
    links = [(PARENT, "迷子動物情報（飼い主さんが探しています）"), *((u, "迷子動物情報") for u in PAGES), (other, "迷子動物情報")]
    page = "<html><body>" + "".join(f'<a href="{u}">{t}</a>' for u, t in links) + "</body></html>"
    listing = "<html><body><p>オス メス オス メス 収容日 保護日</p></body></html>"
    fake = FakeFetcher({seed.url: page, **dict.fromkeys([PARENT, *PAGES, other], listing)})
    recipes = tmp_path / "recipes"
    recipes.mkdir()
    res = find_pages(fetcher_factory=lambda: fake, sources=[seed], latest_path=tmp_path / "latest.json", recipes_dir=recipes)
    assert [c["url"] for c in res.candidates] == [other]


def test_site_shows_nothing_from_the_lost_pages(tmp_path: Path) -> None:
    rows = [{k: v for k, v in dataclasses.asdict(s).items() if k != "legacy"} | {"status": "ok", "count": 0}
            for s in SOURCES.values() if s.prefecture == "熊本県"]
    data = {"date": "2026-12-25", "generated_at": "2026-12-25T00:20:00+09:00", "count": 0, "animals": [], "sources": rows}
    _load_build().build_site(data, {"google_form_url": "", "site_url": ""}, tmp_path)
    page = (tmp_path / "sources" / "index.html").read_text(encoding="utf-8")
    assert "熊本市（愛護センターの譲渡犬）" in page   # 熊本市のほかの行は残る
    assert "熊本市（飼い主が探している" not in page
    leaked = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
              if p.suffix in (".html", ".json", ".xml") and any(f"list0363{n}" in p.read_text(encoding="utf-8") for n in (4, 5, 6, 7))]
    assert leaked == []


@pytest.mark.parametrize("slug", list(PHOTO_OK))
def test_rows_with_the_ok_reply_show_photos(slug: str) -> None:
    assert SOURCES[slug].photo == "ok" and SOURCES[slug].mode == "recipe"
    note = NOTES[slug]
    assert note.count(DATE) == 1
    added = note[note.index(DATE):]
    assert PHOTO_OK[slug] in added and "返事" in added and "写真" in added
    assert "@" not in added and "様" not in added and "さん" not in added


@pytest.mark.parametrize("slug", list(UNCHANGED))
def test_other_kumamoto_rows_are_unchanged(slug: str) -> None:
    assert (SOURCES[slug].photo, SOURCES[slug].mode) == UNCHANGED[slug]
    assert DATE not in NOTES[slug]


def test_only_the_four_photo_rows_carry_this_answer() -> None:
    assert sorted(slug for slug, note in NOTES.items() if DATE in note) == sorted(PHOTO_OK)


# --- 外す前の日の latest.json から組んでも出さない（held の日・rollback） ------------------------------------------------

CFG = {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}
GONE_ID, KEEP_ID = "kumamotolost00004", "kumamotojouto00006"
GONE_ARTICLE = f"{BASE}kiji00399998/index.html"   # 架空の記事（取り下げた子の本物の記事は使わない）


def _stale_latest(tmp_path: Path) -> Path:
    """取り下げの前の日（12/24）の latest.json と同じ形。熊本市 -4（台帳から外した）と -6（残る）の行と 1 頭ずつ。"""
    gone_row = {"slug": "city_kumamoto-4", "name": "熊本市（飼い主が探している猫）", "municipality": "熊本市", "prefecture": "熊本県",
                "url": f"{BASE}list03636.html", "kind": "lost", "species": "cat", "mode": "recipe", "photo": "pending",
                "link_site": "熊本市公式ホームページ", "status": "ok", "count": 1}
    keep_row = {k: v for k, v in dataclasses.asdict(SOURCES["city_kumamoto-6"]).items() if k != "legacy"} | {"status": "ok", "count": 1}
    animals = [
        {"id": GONE_ID, "source": "city_kumamoto-4", "municipality": "熊本市", "prefecture": "熊本県", "kind": "lost", "species": "cat",
         "image_url": "https://www.city.kumamoto.jp/doubutuaigo/lost.jpg", "source_url": GONE_ARTICLE, "note": "取り下げの前の日の文"},
        {"id": KEEP_ID, "source": "city_kumamoto-6", "municipality": "熊本市", "prefecture": "熊本県", "kind": "adoption", "species": "dog",
         "image_url": "https://www.city.kumamoto.jp/doubutuaigo/jouto.jpg", "source_url": f"{BASE}kiji00399999/index.html"},
    ]
    data = {"date": "2026-12-24", "generated_at": "2026-12-24T00:20:00+09:00", "count": 2, "animals": animals, "sources": [gone_row, keep_row]}
    p = tmp_path / "latest.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def test_build_with_the_registry_drops_a_withdrawn_source_from_old_data(tmp_path: Path) -> None:
    build, latest, out = _load_build(), _stale_latest(tmp_path), tmp_path / "dist"
    build.build(latest, out, CFG, registry=REGISTRY)
    assert not (out / "animals" / GONE_ID).exists()
    assert (out / "animals" / KEEP_ID / "index.html").exists()   # 熊本市のほかの行は残る
    kept = build.registered_only(json.loads(latest.read_text(encoding="utf-8")), REGISTRY)   # ページを組む前のデータ
    assert [a["id"] for a in kept["animals"]] == [KEEP_ID]
    assert [s["slug"] for s in kept["sources"]] == ["city_kumamoto-6"]
    leaked = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.suffix in (".html", ".json", ".xml", ".txt")
              and any(x in p.read_text(encoding="utf-8") for x in (GONE_ID, GONE_ARTICLE, "list03636", "飼い主が探している猫"))]
    assert leaked == []


def test_build_refuses_an_empty_registry(tmp_path: Path) -> None:
    """台帳が空（読めない・中身が無い）なら組まない。空の台帳で組むと、外した掲載元も絞れずに出てしまう。"""
    reg = tmp_path / "sources.yaml"
    reg.write_text("sources: []\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        _load_build().build(_stale_latest(tmp_path), tmp_path / "dist", CFG, registry=reg)
