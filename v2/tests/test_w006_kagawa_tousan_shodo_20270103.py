"""W006 T716 香川県 東讃保健所・小豆保健所の「迷い犬・迷い猫の情報」を台帳に足す（2027-01-03。ネットワークには出ない）。

収容動物の PDF（pref_kagawa_pdf-1・-4）とは別の一覧で、公開期間（収容日の翌日から 7 日間）を過ぎても保護が続いている子が載る
（中讃 pref_kagawa_html-2・西讃 pref_kagawa_html-3 と同じ関係）。中讃と西讃は 2026-11-17 に足したが、この 2 つは漏れていた。
1/3 はどちらも 0 頭（「現在、情報はありません。」）で、子のいる日の作りはまだ見ていない。同じ県の中讃と西讃の両方の書き方を読み、
どちらとも違う作りの日は 0 頭にせず failed にして知らせる。
fixture は 1/3 に取った実ページの本文（div#voice）だけを残したもの。子のいる日は、西讃の同じ日の 2 頭・中讃の 12/18 の子の部分を
0 頭の文の所へ移した合成。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Tag
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

H = "https://www.pref.kagawa.lg.jp"
TOU, SHO = "pref_kagawa_html-1", "pref_kagawa_html-4"
ROWS = {   # slug → (入口, 電話, 所在地, 名前, 自治体)
    TOU: (H + "/kenko/eisei/1022076/1004103/1004104.html", "0879-29-8272",
          "さぬき市津田町津田930番地2 大川合同庁舎3階（東讃保健福祉事務所）",
          "香川県東讃保健福祉事務所（迷い犬・迷い猫の情報）", "香川県東讃保健福祉事務所"),
    SHO: (H + "/kenko/hokenfukushi/1004225/1004239/1004241.html", "0879-62-1374",
          "小豆郡土庄町渕崎甲2079-5（小豆保健所）",
          "香川県小豆保健所（迷い犬・迷い猫の情報）", "香川県小豆保健所"),
}
ZERO = "<p>現在、情報はありません。</p>"
AFTER = ("公開中の保健所収容動物", "お探しの動物がいる場合")   # 一覧の下の案内の文。最後の子に付いてはいけない


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _page(slug: str) -> str:
    return _fx(f"w006_{slug}_20270103.html")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _with(slug: str, children: str) -> str:
    html = _page(slug)
    assert html.count(ZERO) == 1
    return html.replace(ZERO, children)


def _blocks(name: str, head: str) -> str:
    """実ページから、最初の「個体管理番号」の見出しから次の h2・hr の手前までを取り出す。"""
    soup = BeautifulSoup(_fx(name), "lxml")
    first = next(h for h in soup.select(head) if "個体管理番号" in h.get_text())
    out = [str(first)]
    for el in first.find_next_siblings():
        if not isinstance(el, Tag) or el.name in ("h2", "hr"):
            break
        out.append(str(el))
    return "\n".join(out)


SEISAN = _blocks("w006_pref_kagawa_html-3_20270103.html", "h3")        # h3 →（p の並び | ul の並び）→ 写真。項目名は「保護場所」「動物種」
CHUSAN = _blocks("w006_pref_kagawa_html-2_dogs_20261218.html", "h5")   # h5 → ul → 写真。項目名は「保護された場所」「動物の種類」


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_the_row_is_on_the_list_with_the_contact_written_on_the_page(slug: str) -> None:
    url, phone, address, name, municipality = ROWS[slug]
    s = SOURCES[slug]
    assert (s.url, s.phone, s.address, s.name, s.municipality, s.prefecture) == (url, phone, address, name, municipality, "香川県")
    assert (s.mode, s.enabled, s.kind, s.species) == ("recipe", True, "stray", "mixed")
    text = BeautifulSoup(_page(slug), "lxml").get_text(" ", strip=True).replace("\u3000", " ")
    assert phone in text
    assert address.split("（")[0] in text


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_the_photo_waits_for_the_answer_about_these_pages(slug: str) -> None:
    # 2026-12-02 の県の了承は、11/24 に示した 7 ページについてのもの。この 2 ページは入っていない（POLICY.md 方針 1・2）
    assert SOURCES[slug].photo == "pending"


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_the_day_without_animals_is_zero_by_the_sentence(slug: str) -> None:
    c = _collect(slug, _page(slug))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_animals_written_like_seisan_are_read_synthetic(slug: str) -> None:
    c = _collect(slug, _with(slug, SEISAN))
    assert c.status == "ok" and c.result is not None, (c.status, c.error)
    a, b = c.result.animals
    assert [a[k] for k in ("management_no", "species", "shelter_date", "location", "color", "sex", "size", "age", "note")] == [
        "2640179", "dog", "令和8年12月28日", "三豊市高瀬町新名", "茶色", "オス", "中", "10歳超", "茶色布製首輪 リード金具付"]
    assert [b[k] for k in ("management_no", "species", "shelter_date", "location", "breed", "color", "sex", "size", "age")] == [
        "2640168", "dog", "令和8年11月30日", "観音寺市大野原町大野原", "雑種", "茶色", "メス", "中", "2~6歳"]   # エンジンは「～」を半角にそろえる（西讃の行の値と同じ）
    assert str(a["image_url"]).endswith("/081228-2640179-1.jpg") and str(b["image_url"]).endswith("/2640168-1.jpg")
    assert not any(w in str(x.get(k) or "") for x in (a, b) for k in x for w in AFTER)


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_animals_written_like_chusan_are_read_synthetic(slug: str) -> None:
    c = _collect(slug, _with(slug, CHUSAN))
    assert c.status == "ok" and c.result is not None, (c.status, c.error)
    same_day = collect_one(SOURCES["pref_kagawa_html-2"], FakeFetcher({
        SOURCES["pref_kagawa_html-2"].url: _fx("w006_pref_kagawa_html-2_dogs_20261218.html")}))
    assert same_day.result is not None
    keys = ("management_no", "species", "shelter_date", "location", "breed", "color", "sex", "age", "note")
    assert [[x[k] for k in keys] for x in c.result.animals] == [[x[k] for k in keys] for x in same_day.result.animals]
    assert len(c.result.animals) == 4


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_an_animal_returned_to_the_owner_is_not_listed_synthetic(slug: str) -> None:
    one = SEISAN.replace("個体管理番号2640179", "個体管理番号2640179【飼い主さんに返還されました】")
    c = _collect(slug, _with(slug, one))
    assert c.status == "ok" and c.result is not None, (c.status, c.error)
    assert [x["management_no"] for x in c.result.animals] == ["2640168"]


@pytest.mark.parametrize("slug", [TOU, SHO])
def test_an_unknown_way_of_writing_is_not_read_as_zero_synthetic(slug: str) -> None:
    c = _collect(slug, _with(slug, SEISAN.replace("個体管理番号", "番号")))
    assert c.status == "failed", (c.status, c.error)


# 西讃の 2640168 は、写真の下に「※リードと首輪は保健所のものです。」とある（飼い主が首輪で見分けるときに要る）。特徴の欄が無い子でも、メモに出す
@pytest.mark.parametrize("slug", ["pref_kagawa_html-3", TOU, SHO])
def test_the_words_under_the_photo_are_kept_in_the_note(slug: str) -> None:
    c = _collect(slug, _page(slug) if slug == "pref_kagawa_html-3" else _with(slug, SEISAN))
    assert c.status == "ok" and c.result is not None, (c.status, c.error)
    assert [(x["management_no"], x["note"]) for x in c.result.animals] == [
        ("2640179", "茶色布製首輪 リード金具付"), ("2640168", "※リードと首輪は保健所のものです。")]


def test_the_words_under_the_photo_follow_the_features_synthetic() -> None:
    html = _page("pref_kagawa_html-3")
    old = "<li>推定年齢：2～6歳</li>"
    assert html.count(old) == 1
    c = _collect("pref_kagawa_html-3", html.replace(old, old + "<li>特徴：右耳に傷</li>"))
    assert c.result is not None
    assert c.result.animals[1]["note"] == "右耳に傷 ※リードと首輪は保健所のものです。"
