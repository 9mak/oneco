"""熊本県動物愛護ホームページは、1 頭ずつのページまで読む（T715）。

一覧には種類・性別・番号・保健所・電話しかなく、毛色・年齢・捕獲場所・首輪の有無・備考は 1 頭ずつのページにだけある。
ID は管理番号から作る（写真のファイル名は、写真を差し替えると変わる）。

ここの HTML は、実際のページと同じ作りで中身を書き換えたもの。ネットワークなし。
"""

from __future__ import annotations

from typing import Any

import pytest
from collector.extract import CONTACT_REDACTED
from collector.fetch import FakeFetcher
from collector.recipe import Recipe
from collector.registry import ROOT, load_sources
from collector.run import Collected, collect_one

SITE = "https://www.kumamoto-doubutuaigo.jp"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
DOG_ADOPT, CAT_ADOPT = "kumamoto_doubutuaigo-1", "kumamoto_doubutuaigo-2"
WITH_COLLAR = [f"kumamoto_doubutuaigo-{i}" for i in (7, 8, 9, 10)]   # 迷子の犬・猫と、保健所・センターからの保護犬・保護猫
STRAY = WITH_COLLAR[:2]   # 迷子。名前は分からないので読まない
ALL = [DOG_ADOPT, CAT_ADOPT, *WITH_COLLAR]

NOTE = "愛称：こむぎ<br />\n<br />\n人が好きな子です。<br />\n散歩の練習中です。"


def _li(n: int, no: str, image: str) -> str:
    return (f'<li><a href="/animals/detail/{n}"><figure class="pht"><img src="{image}" alt=""/></figure><div class="txt"><dl>'
            f"<dt>種類</dt><dd>柴</dd><dt>性別</dt><dd>メス</dd><dt>個体管理ナンバー</dt><dd>{no}</dd>"
            "<dt>保健所</dt><dd>水俣保健所</dd><dt>電話番号</dt><dd>0966-63-4104</dd></dl></div></a></li>")


def _list(*rows: str) -> str:
    return f'<html><body><p>{len(rows)}件中 1～{len(rows)}件目を表示</p><ul class="list list-4col">{"".join(rows)}</ul></body></html>'


def _detail(no: str = "AM00201", images: tuple[str, ...] = ("/files/cache/a_1.jpg", "/files/cache/a_2.jpg"), **change: str | None) -> str:
    """1 頭ずつのページ。下に「ほかのページも見ています」の一覧が付く。change で項目を書き換える（None は項目ごと無い）。"""
    items: dict[str, str | None] = {
        "種類": "雑種（ミックス）", "毛色": "茶色系", "性別": "オス", "年齢": "2歳～5歳", "体重": "12kg", "首輪の有無": "有", "捕獲場所": "天草市本町",
        "保護した日": "2026年12月11日", "備考": NOTE, "連絡先": "天草保健所", "受付時間": "平日 8:30-17:15", "所在地": "天草市今釜新町3530",
        "電話番号": "0969-23-0299", **change}
    slides = "".join(f'<div class="sp-slide"><img src="{u}" class="sp-image" alt=""/></div>' for u in images)
    photo = f'<dt>写真</dt><dd><div class="sp-slides">{slides}</div><ul><li><a href="javascript:void(0);">自動スクロールを再生</a></li></ul></dd>'
    rest = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in items.items() if v is not None)
    others = f'<div class="recommend-area"><ul class="list list-4col">{_li(999, "DC00999", "/files/cache/other.png")}</ul></div>'
    return f'<html><body><dl class="animal-detail"><dt>ナンバー</dt><dd>{no}</dd>{photo}{rest}</dl>{others}</body></html>'


def _run(slug: str, details: dict[int, str | int], listed: str | None = None) -> Collected:
    """一覧に details の番号の子が並ぶ日。details の値は 1 頭ずつのページの HTML か、開けないときの HTTP の番号。"""
    page = listed if listed is not None else _list(*(_li(n, f"AM{n:05}", f"/files/cache/list_{n}.jpg") for n in details))
    url = {n: f"{SITE}/animals/detail/{n}" for n in details}
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: page, **{url[n]: h for n, h in details.items() if isinstance(h, str)}},
                                                  status={url[n]: h for n, h in details.items() if isinstance(h, int)}))


def _one(slug: str, html: str) -> dict[str, Any]:
    c = _run(slug, {201: html})
    assert c.status == "ok" and c.result is not None, c.error
    (a,) = c.result.animals
    return a


@pytest.mark.parametrize("slug", ALL)
def test_reads_the_page_of_each_animal(slug: str) -> None:
    a = _one(slug, _detail())
    assert {k: a[k] for k in ("management_no", "name", "breed", "color", "sex", "age", "location", "shelter_date", "kept_at", "phone")} == {
        "management_no": "AM00201", "name": None if slug in STRAY else "こむぎ", "breed": "雑種(ミックス)", "color": "茶色系", "sex": "オス", "age": "2歳~5歳",
        "location": "天草市本町", "shelter_date": "2026年12月11日", "kept_at": "天草保健所", "phone": "0969-23-0299"}
    assert a["source_url"] == f"{SITE}/animals/detail/201"
    assert a["image_url"] == f"{SITE}/files/cache/a_1.jpg"   # 何枚もある子は 1 枚目。下のほかの子の写真ではない


@pytest.mark.parametrize("slug", WITH_COLLAR)
def test_the_collar_and_the_note_help_the_owner_find_it(slug: str) -> None:
    assert _one(slug, _detail())["note"] == "首輪：有。愛称:こむぎ 人が好きな子です。 散歩の練習中です。"
    assert _one(slug, _detail(**{"備考": None}))["note"] == "首輪：有"


def test_the_note_of_cats_is_shown_but_the_note_of_adoption_dogs_is_not() -> None:
    # 譲渡犬のページの半分以上の備考に「写真や文章の無断転載はご遠慮ください」とある。写真は県の返事で載せているが、文章は聞いていない
    assert _one(CAT_ADOPT, _detail())["note"] == "愛称:こむぎ 人が好きな子です。 散歩の練習中です。"
    assert _one(DOG_ADOPT, _detail())["note"] is None


@pytest.mark.parametrize("slug", ALL)
def test_an_item_that_is_not_written_stays_empty(slug: str) -> None:
    # 項目が無いページで、ほかの項目や備考の中の日付を値として拾わない
    a = _one(slug, _detail(**{"捕獲場所": None, "保護した日": None, "備考": None}))
    assert (a["name"], a["location"], a["shelter_date"], a["kept_at"]) == (None, None, None, "天草保健所")
    assert _one(slug, _detail(**{"保護した日": None, "備考": "2026年10月30日に生まれました。"}))["shelter_date"] is None


@pytest.mark.parametrize(("note", "name"), [
    ("呼称：油淋鶏（ゆーりんちー）<br />食いしん坊です。", "油淋鶏(ゆーりんちー)"),
    ("名前：ポチ。人懐っこく、散歩が好きです。", "ポチ"),
    ("愛称：まだ決まっていないのでみなさんで考えてください", None),   # 名前に見えない長い文は、名前として出さない
    ("人懐っこい子です。", None),
])
def test_only_the_name_is_taken_from_the_note(note: str, name: str | None) -> None:
    assert _one(DOG_ADOPT, _detail(**{"備考": note}))["name"] == name


@pytest.mark.parametrize("no", ["DC00852", "AM00201", "AR01015", "AS00403", "HY00428", "KK00552", "MF00282", "MN00317", "UK00101", "YM00259", "YT00295"])
def test_the_id_does_not_move_when_the_photo_is_replaced(no: str) -> None:
    # 2026 年 12 月の 1 か月で、160 頭のうち 13 頭の ID（子のページの URL）が、写真の差し替えで変わっていた
    before, after = _one(CAT_ADOPT, _detail(no)), _one(CAT_ADOPT, _detail(no, images=("/files/cache/new.jpg",)))
    assert before["id"] == after["id"] and before["image_url"] != after["image_url"]
    assert before["id"] != _one(CAT_ADOPT, _detail(no[:-1] + "x"))["id"]


@pytest.mark.parametrize("slug", ALL)
def test_a_page_that_is_gone_drops_only_that_animal(slug: str) -> None:
    c = _run(slug, {201: _detail("AM00201"), 202: 404, 203: _detail("AM00203")})
    assert c.status == "ok" and c.result is not None, c.error
    assert [a["management_no"] for a in c.result.animals] == ["AM00201", "AM00203"]
    assert _run(slug, {201: _detail("AM00201"), 202: 503}).status == "failed"   # 開けないだけの子を、黙って減らさない


@pytest.mark.parametrize("slug", ALL)
def test_a_day_without_animals_is_empty_and_a_changed_list_is_not(slug: str) -> None:
    none = '<html><body><p>0件中 0～0件目を表示</p><ul class="list list-4col"></ul></body></html>'
    c = _run(slug, {}, none)
    assert c.status == "empty" and c.result is not None and c.result.animals == []
    changed = _list(_li(201, "AM00201", "/files/cache/list.jpg")).replace("list-4col", "list-3col")
    assert _run(slug, {201: _detail()}, changed).status == "failed"


@pytest.mark.parametrize("slug", ALL)
def test_a_private_mobile_number_in_the_note_is_not_shown(slug: str) -> None:
    a = _one(slug, _detail(**{"備考": "預かり先の連絡先：０９０－００００－００００"}))
    assert "0000" not in str(a) and (slug == DOG_ADOPT or CONTACT_REDACTED in a["note"])


def test_the_phone_of_each_animal_is_still_read_from_its_page() -> None:
    for slug in ALL:
        assert "phone" in Recipe.load(SOURCES[slug].recipe_path).fields
