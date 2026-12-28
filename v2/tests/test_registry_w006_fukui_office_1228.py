"""福井県動物愛護センターの迷子の一覧（fapscsite-1）と譲渡の一覧（fapscsite-2）を、本所と嶺南支所の行に分けた確認
（2026-12-28 T686。ネットワークなし。HTML は作り物）。

1 つの一覧に本所（福井市）と嶺南支所（敦賀市）の子が混ざり、どちらにいるかは「収容場所」の欄に書いてある。
1 行で読んでいたので、嶺南支所の子のページにも本所の電話が出ていた。
"""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector import notify
from collector.extract import build
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import collect_one, run

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
PAIRS = [("fapscsite-1", "fapscsite-1_reinan"), ("fapscsite-2", "fapscsite-2_reinan")]


def _item(slug: str, no: str, office: str | None, label: str = "収容場所") -> str:
    base = SOURCES[slug].url
    rows = [("品種", "雑種"), ("性別", "メス"), ("年齢", "推定2歳"), ("体格", "中型"), ("毛種／毛色", "短毛／黒"), ("その他", "・人馴れしています。")]
    if slug.startswith("fapscsite-1"):
        rows = [("保護エリア", "みほん市"), ("保護した場所", "みほん町"), ("保護日", "2026-12-25"), *rows]
    if office is not None:
        rows.append((label, office))
    dl = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows)
    return (f'<article class="animal-item animal_kind-cat"><ul class="uk-slideshow-items"><li><img src="/photo/{no}.jpg"></li></ul>'
            f'<h2 class="entry-title">管理番号：{no}</h2><dl class="spec">{dl}</dl><a href="{base}{no}/">くわしく</a></article>')


HONSHO = [("HC1", "本所"), ("HC2", "ボランティア宅（問い合わせ：本所）"), ("No.8F-1", "保護主宅（福井エリア）　問い合わせ先：本所"), ("No.8F-2", "保護主宅"), ("HC3", None)]
REINAN = [("SC1", "嶺南支所"), ("SC2", "支所"), ("SC3", "ボランティア宅（お問い合わせ：嶺南支所）"), ("SC4", "ボランティア宅（問い合わせ：支所）")]


def _page(slug: str, animals: list[tuple[str, str | None]], label: str = "収容場所") -> str:
    return "<html><body><h1>一覧</h1><div>" + "".join(_item(slug, no, office, label) for no, office in animals) + "</div></body></html>"


def _collect(slug: str, html: str):
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _nos(c) -> list[str]:
    return [a["management_no"] for a in c.result.animals] if c.result else []


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_each_row_reads_only_the_animals_of_its_own_office(main: str, branch: str) -> None:
    html = _page(main, [HONSHO[0], REINAN[0], *HONSHO[1:], *REINAN[1:]])
    assert _nos(_collect(main, html)) == [no for no, _ in HONSHO]      # 収容場所の無い子と「保護主宅」だけの子は、今までどおり本所
    assert _nos(_collect(branch, html)) == [no for no, _ in REINAN]


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_phone_and_address_are_those_of_the_office_the_animal_is_in(main: str, branch: str) -> None:
    html = _page(main, [*HONSHO, *REINAN])
    assert {(a["phone"], a["address"]) for a in _collect(main, html).result.animals} == {("0776-38-2212", "〒918-8165 福井県福井市徳尾町18-1-1")}
    assert {(a["phone"], a["address"]) for a in _collect(branch, html).result.animals} == {("0770-22-3747", "福井県敦賀市開町6-5")}


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_office_without_animals_today_is_confirmed_zero(main: str, branch: str) -> None:
    only_main, only_branch = _page(main, HONSHO), _page(main, REINAN)
    assert (_collect(branch, only_main).status, _collect(main, only_main).status) == ("empty", "ok")
    assert (_collect(main, only_branch).status, _collect(branch, only_branch).status) == ("empty", "ok")


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_list_without_any_animal_is_still_unreadable_for_both_rows(main: str, branch: str) -> None:
    # 一覧に 1 頭もいない日の書き方は未確認なので、今までどおり「読めなかった」で通知に出す
    html = _page(main, [])
    assert (_collect(main, html).status, _collect(branch, html).status) == ("failed", "failed")


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_branch_is_not_confirmed_zero_when_the_office_column_is_gone(main: str, branch: str) -> None:
    # 「収容場所」の見出しが変わると支所の子が分からない。支所を 0 頭と決めず、前の日のデータを残して通知に出す
    html = _page(main, [*HONSHO, *REINAN], label="いる場所")
    assert _collect(branch, html).status == "ambiguous_empty"
    assert _collect(main, html).status == "ok"


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_notified_when_the_branch_is_written_in_another_way(main: str, branch: str, tmp_path: Path) -> None:
    # 「支所」を「嶺南」とだけ書くように変わると、支所の子は本所の行に入る。前の晩の子の番号がページに残っているので、その晩の通知に出る
    renamed = [(no, "嶺南") for no, _ in REINAN]
    for date, animals in (("2026-12-29", [*HONSHO, *REINAN]), ("2026-12-30", [*HONSHO, *renamed])):
        run([SOURCES[main], SOURCES[branch]], date, out_dir=tmp_path, fetcher=FakeFetcher({SOURCES[main].url: _page(main, animals)}), enabled=False)
    rows = json.loads((tmp_path / "report-2026-12-30.json").read_text(encoding="utf-8"))
    assert {x["slug"]: (x["status"], x["count"]) for x in rows} == {main: ("ok", len(HONSHO) + len(REINAN)), branch: ("empty", 0)}
    message = notify.build_message(rows, {})
    assert message and SOURCES[branch].name in message and "SC1" in message


@pytest.mark.parametrize(("main", "branch"), PAIRS)
def test_registry_rows(main: str, branch: str) -> None:
    m, b = SOURCES[main], SOURCES[branch]
    assert m.url == b.url and (m.kind, m.species, m.link_site, m.photo) == (b.kind, b.species, b.link_site, b.photo)
    assert b.enabled and b.mode == "recipe" and b.recipe == f"recipes/{branch}.yaml"
    assert m.name.startswith("福井県動物愛護センター本所（") and b.name == m.name.replace("本所（", "嶺南支所（")
    assert m.municipality.startswith("福井県動物愛護センター本所") and b.municipality == "福井県動物愛護センター嶺南支所"
    assert b.verified_phone_url and b.verified_address_url


def _saved(slug: str, name: str) -> list[dict]:
    src = SOURCES[slug]
    html = (FIX / name).read_text(encoding="utf-8")
    return build(src, Recipe.load(src.recipe_path), [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))]).animals


# 分ける前（1 行で読んでいた）の管理番号。保存ページを 2 行で読むと、どの子もどちらか 1 行にだけ載る
@pytest.mark.parametrize(("name", "main", "branch", "main_nos", "branch_nos"), [
    ("t519v_g3_fapscsite1_today.html", *PAIRS[0], ["HD26378", "No.8T-10-4", "No.7F-6-2", "No.6S-8-15"], ["HC26409"]),
    ("w006_fapscsite-2_p2_20261107.html", *PAIRS[1], None, None),
])
def test_saved_pages_split_into_the_same_animals_as_before(name: str, main: str, branch: str, main_nos: list[str] | None, branch_nos: list[str] | None) -> None:
    a, b = _saved(main, name), _saved(branch, name)
    na, nb = [x["management_no"] for x in a], [x["management_no"] for x in b]
    soup = BeautifulSoup((FIX / name).read_text(encoding="utf-8"), "lxml")
    assert len(na) + len(nb) == len(soup.select("article.animal-item")) and not set(na) & set(nb)
    if main_nos is not None:
        assert (na, nb) == (main_nos, branch_nos)
    else:
        assert nb and all("支所" in x["location"] for x in b) and not any("支所" in x["location"] for x in a)
