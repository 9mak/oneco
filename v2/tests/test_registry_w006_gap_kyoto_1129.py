"""京都動物愛護センターの「飼い主さんを募集している犬猫」2 ページを新しい掲載元（kyoto_ani_love-3・4）として足す（POLICY.md 方針 13）。

台帳には同じセンターの迷子の 2 ページ（kyoto_ani_love-1・2。/lost-animal/）と京都府の保健所の迷子 5 ページ（pref_kyoto-1〜5）だけで、
里親募集のページ（/recruit-animal/dog/・/recruit-animal/cat/）が無かった。ネットワークなし。
fixture は 2026-11-29 の実ページの本文の枠（div.information-owner-recruit-content。個人の連絡先なし）。
1 頭 = div.content 1 つ（h2 が「センター名：◯◯」、table.info が 種類・性別・年齢・体重・性格、備考は div.note）。
"""

from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {
    d["slug"]: d
    for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))[
        "sources"
    ]
}
URL = {
    "kyoto_ani_love-3": "https://kyoto-ani-love.com/recruit-animal/dog/",
    "kyoto_ani_love-4": "https://kyoto-ani-love.com/recruit-animal/cat/",
}


def _run(slug: str, html: str):
    src = SOURCES[slug]
    return build(
        src,
        Recipe.load(ROOT / src.recipe),
        [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))],
    )


def _fixture(slug: str) -> str:
    return (FIX / f"w006_{slug}_20261129.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("slug", list(URL))
def test_new_sources_are_adoption_recipes_with_photos_held(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.kind, s.photo) == ("recipe", True, "adoption", "pending")
    assert s.url == URL[slug]
    # 電話・所在地は掲載元のページ（センターの案内欄）に書いてある値だけ（POLICY.md 方針 17）
    assert s.phone == "075-671-0336"
    assert s.address == "〒601-8103 京都市南区上鳥羽仏現寺町11番地（京都動物愛護センター）"
    assert (ROOT / s.recipe).exists()
    assert RAW[slug]["verified_phone_url"].startswith("https://kyoto-ani-love.com/")


def test_species_follow_the_page() -> None:
    assert SOURCES["kyoto_ani_love-3"].species == "dog"
    assert SOURCES["kyoto_ani_love-4"].species == "cat"


def test_pages_do_not_overlap_the_existing_kyoto_sources() -> None:
    new = {SOURCES[s].url for s in URL}
    old = {s.url for s in SOURCES.values() if s.prefecture == "京都府" and s.slug not in URL}
    assert old and not (new & old)
    # 既存の同じセンターの掲載元は迷子の /lost-animal/ だけ（里親募集は別のパス）
    assert all("/lost-animal/" in u for u in old if "kyoto-ani-love.com" in u)
    assert all("/recruit-animal/" in u for u in new)


def test_dog_page_reads_the_dogs_still_looking_for_a_home() -> None:
    res = _run("kyoto_ani_love-3", _fixture("kyoto_ani_love-3"))
    assert (res.rows, len(res.animals)) == (11, 6)
    assert [a["name"] for a in res.animals] == [
        "レミー",
        "ビリー",
        "コン",
        "ドビー",
        "キュー",
        "むぎ",
    ]
    # 「新しい飼い主さんが決まりました」の 5 頭は載せない（POLICY.md 方針 21）。見出しの表記ゆれ（飼い主・飼主）の両方
    assert len(res.dropped) == 5
    assert {a["species"] for a in res.animals} == {"dog"}
    assert len({a["id"] for a in res.animals}) == 6
    a = res.animals[0]
    assert (a["breed"], a["sex"], a["age"], a["size"]) == (
        "雑種",
        "メス(避妊済)",
        "推定6~7歳",
        "16.0kg",
    )
    assert a["note"].startswith("とてもフレンドリーで優しい性格のレミーちゃんです。")
    assert a["source_url"] == URL["kyoto_ani_love-3"]
    assert a["image_url"].startswith("https://kyoto-ani-love.com/wp-content/uploads/")
    by = {x["name"]: x for x in res.animals}
    assert (by["ビリー"]["breed"], by["ビリー"]["sex"], by["ビリー"]["age"]) == (
        "トイプードル",
        "オス",
        "推定10歳",
    )
    assert "噛み癖あり" in by["ビリー"]["note"]
    # 性格の文末の「。」に、備考をつなぐ区切りの「。」が重ならない
    assert all("。。" not in (a["note"] or "") for a in res.animals)
    assert (by["キュー"]["breed"], by["キュー"]["size"]) == ("柴", "10kg")


def test_decided_dogs_are_not_in_the_output_even_when_the_name_has_a_status() -> None:
    res = _run("kyoto_ani_love-3", _fixture("kyoto_ani_love-3"))
    text = " ".join(str(v) for a in res.animals for v in a.values() if v)
    for gone in ("モンブラン", "ほわ", "チャロ", "サリー", "ボルト", "決まりました"):
        assert gone not in text


def test_cat_page_reads_the_cats_and_keeps_the_kitten_group_as_one() -> None:
    res = _run("kyoto_ani_love-4", _fixture("kyoto_ani_love-4"))
    assert (res.rows, len(res.animals)) == (6, 5)
    assert [a["name"] for a in res.animals] == ["ハイジ", "けい", "ジジ", "子猫たち", "ともえ"]
    assert {a["species"] for a in res.animals} == {"cat"}
    assert len(res.dropped) == 1  # おから（新しい飼い主さんが決まりました！）
    by = {x["name"]: x for x in res.animals}
    # 掲載元が写真 1 枚・1 件にまとめた「子猫たち」はまとめたまま 1 件（POLICY.md 方針 24）。性別も掲載元の書き方のまま
    assert (by["子猫たち"]["sex"], by["子猫たち"]["age"], by["子猫たち"]["size"]) == (
        "オス・メス",
        "子猫(3~6ヶ月齢)",
        "1~2kg",
    )
    assert by["ハイジ"]["note"].startswith("馴れバツグンの温厚なマイペース女子。")
    assert "左後ろ足を動かすことができません" in by["ハイジ"]["note"]


def test_status_in_the_heading_is_kept_in_the_note_not_the_name() -> None:
    # 見出しに「（検討中の方がおられます）」「（支所で飼育管理中）」が付く子は、名前から外して note に残す（Wayback の過去の版の書き方）
    html = _fixture("kyoto_ani_love-3").replace(
        "センター名：ビリー", "センター名：ビリー（検討中の方がおられます）", 1
    )
    res = _run("kyoto_ani_love-3", html)
    by = {a["name"]: a for a in res.animals}
    assert "ビリー" in by and "検討中の方がおられます" in by["ビリー"]["note"]
    html2 = _fixture("kyoto_ani_love-3").replace(
        "センター名：コン", "センター名：まるる(支所で飼育管理中)", 1
    )
    res2 = _run("kyoto_ani_love-3", html2)
    by2 = {a["name"]: a for a in res2.animals}
    assert "まるる" in by2 and "支所で飼育管理中" in by2["まるる"]["note"]
