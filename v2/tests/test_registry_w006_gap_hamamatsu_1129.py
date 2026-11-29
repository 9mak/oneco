"""浜松市動物愛護教育センター（はぴまるの丘）の「市から犬・猫を譲り受けたい」の犬・猫 2 ページを新しい掲載元（hama_aikyou-2・3）として足す（POLICY.md 方針 13）。

里親募集の掲載元が 1 つも無かった静岡県（台帳は浜松市の保護犬 hama_aikyou・静岡県と静岡市の迷い犬だけ）。環境省リンク集の浜松市のページ（hama-aikyou.jp/hogoinu/）と同じサイトに
譲渡のページ（/jouto/yuzuriuke/・/jouto/cat/）がある。1 頭 = カード 1 つ（名前のリンク・写真・状態の短い文）。個別ページは写真 1 枚だけで文字の情報が無いので辿らない。
ネットワークなし。fixture は 2026-11-29 の実ページの本文（#main）と、犬のページの Wayback 2 版（状態の文の違い）。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
URL = {
    "hama_aikyou-2": "https://www.hama-aikyou.jp/jouto/yuzuriuke/index.html",
    "hama_aikyou-3": "https://www.hama-aikyou.jp/jouto/cat/index.html",
}


def _fx(name: str) -> str:
    return (FIX / f"w006_{name}.html").read_text(encoding="utf-8")


def _collect(slug: str, name: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({URL[slug]: _fx(name)}))


@pytest.mark.parametrize("slug", list(URL))
def test_new_sources_are_adoption_recipes_with_photos_held(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.kind, s.photo, s.prefecture) == (
        "recipe",
        True,
        "adoption",
        "pending",
        "静岡県",
    )
    assert s.url == URL[slug]
    # 住所は掲載元のページの下の欄にある。電話はこのページに無いので載せない（POLICY.md 方針 17）
    assert s.phone is None
    assert s.address == "〒431-1209 静岡県浜松市中央区舘山寺町199番地"
    assert s.verified_address_url == URL[slug]
    assert (ROOT / s.recipe).exists()


def test_species_follow_the_pages_and_do_not_overlap_the_stray_page() -> None:
    assert (SOURCES["hama_aikyou-2"].species, SOURCES["hama_aikyou-3"].species) == ("dog", "cat")
    old = SOURCES["hama_aikyou"]
    assert old.url == "https://www.hama-aikyou.jp/hogoinu/index.html" and old.kind == "stray"
    assert old.url not in URL.values()


def test_dog_page_reads_the_three_cards_and_keeps_the_applicant_note() -> None:
    c = _collect("hama_aikyou-2", "hama_aikyou-2_20261129")
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert (res.rows, len(res.animals), len(res.dropped)) == (3, 3, 0)
    assert [a["name"] for a in res.animals] == ["リク", "りんご", "オルビス"]
    assert {a["species"] for a in res.animals} == {"dog"} and len(
        {a["id"] for a in res.animals}
    ) == 3
    riku = res.animals[0]
    # 「希望者あり」は決まったという意味ではないので載せ、状態を note に出す（一覧の頭数「2頭」は数えていない。人の判断の点）
    assert riku["note"] == "希望者あり" and res.animals[1]["note"] is None
    assert riku["source_url"] == "https://www.hama-aikyou.jp/jouto/yuzuriuke/riku/index.html"
    assert riku["image_url"] == "https://www.hama-aikyou.jp/media/20260731-112127-435.jpg"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "hama_aikyou-2_wb20260513",
            {
                "リョウ": None,
                "タク": None,
                "ミルク": "※譲渡は抽選制とします。詳しくはリンク先の個別ページをご覧ください。",
                "はるき": "※譲渡に際して条件があります。詳しくはリンク先の個別ページをご覧ください。",
            },
        ),
        (
            "hama_aikyou-2_wb20250916",
            {"リョウ": None, "ふみか": "お散歩修行中", "タクロー": None, "ショウ": "トライアル中"},
        ),
    ],
)
def test_dog_page_reads_the_older_status_wordings(
    name: str, expected: dict[str, str | None]
) -> None:
    c = _collect("hama_aikyou-2", name)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert {a["name"]: a["note"] for a in c.result.animals} == expected


def test_cat_page_reads_the_adult_cats_and_not_the_kitten_counts() -> None:
    c = _collect("hama_aikyou-3", "hama_aikyou-3_20261129")
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert [a["name"] for a in res.animals] == [
        "アナベル",
        "バーボン",
        "スコッチ",
        "翔(かける)",
        "リック",
        "とらこ",
        "ナリ",
        "ロト",
    ]
    assert {a["species"] for a in res.animals} == {"cat"} and len(res.dropped) == 0
    by = {a["name"]: a for a in res.animals}
    assert by["ロト"]["note"] == "トライアル中" and by["アナベル"]["note"] is None
    assert by["アナベル"]["source_url"] == "https://www.hama-aikyou.jp/jouto/cat/anabel/index.html"
    # 6 か月未満の猫の頭数だけの表（「現在の頭数10頭」）を動物にしない
    assert not any("頭数" in (a["name"] or "") for a in res.animals)
    assert len({a["id"] for a in res.animals}) == 8
