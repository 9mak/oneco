"""島根県 雲南保健所の「保護収容動物情報」（迷子・収容）を新しい掲載元（pref_shimane-8）として足す（POLICY.md 方針 13・26。W006 T662）。

台帳の島根県の迷子・収容は松江保健所の 2 ページ（pref_shimane・-2）だけだった。雲南保健所のトップから辿れる「保護収容動物情報」
（unnan_hoken/hogo/）は、保健所が収容した迷子の犬・猫を【猫】【犬】の節に 1 頭ずつ（写真の p と、縦に項目が並ぶ表）で載せる。
0 頭の日は、節ごとに「・現在、迷子の猫の収容はありません。」「・現在、迷子の犬の収容はありません。」が出る。片方の文は、もう片方の節に
子がいる日にも出る（2026-03-14 は犬 1 頭の日に猫の文が出ている）ので、両方が出た日だけ 0 頭にする（empty_text_all）。
ネットワークなし。fixture は 2026-12-06 の実ページの本文（0 頭）と、子のいた日の Wayback（2026-03-14 は犬 1 頭、
2024-07-15 は猫 2 頭を PDF への箇条書きで載せていた古い作り）。
"""

from pathlib import Path

from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
SLUG = "pref_shimane-8"
URL = "https://www.pref.shimane.lg.jp/infra/nature/animal/unnan_hoken/hogo/"


def _fx(name: str) -> str:
    return (FIX / f"w006_pref_shimane-8_{name}.html").read_text(encoding="utf-8")


def _collect(html: str) -> Collected:
    return collect_one(SOURCES[SLUG], FakeFetcher({URL: html}))


def _hits(html: str) -> list[object]:
    doc = Doc(url=URL, html=html, soup=BeautifulSoup(html, "lxml"))
    return list(empty_hits(Recipe.load(ROOT / SOURCES[SLUG].recipe), [doc]))


def test_registered_as_a_sheltered_recipe_with_photos_held() -> None:
    s = SOURCES[SLUG]
    # 写真は 2026-12-14 の島根県の返事で ok（test_registry_w006_replies_1215.py）
    assert (s.mode, s.enabled, s.kind, s.species, s.photo) == (
        "recipe",
        True,
        "sheltered",
        "mixed",
        "ok",
    )
    assert (s.url, s.municipality, s.prefecture) == (URL, "島根県 雲南保健所", "島根県")
    # 電話はこのページの「電話番号:0854-42-9515」（譲渡のページ pref_shimane-4 の 0854-42-9667 とは別）、所在地はページ下の案内欄
    assert (s.phone, s.address) == ("0854-42-9515", "〒699-1396 島根県雲南市木次町里方531-1")
    assert s.verified_phone_url == URL and s.verified_address_url == URL
    assert (ROOT / s.recipe).exists()


def test_zero_day_has_both_section_sentences() -> None:
    c = _collect(_fx("zero_20261206"))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_reads_the_dog_of_2026_03_from_its_table_and_the_photo_above_it() -> None:
    c = _collect(_fx("wb20260314"))
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None and len(res.animals) == 1
    a = res.animals[0]
    assert (
        (
            a["management_no"],
            a["shelter_date"],
            a["location"],
            a["species"],
            a["size"],
            a["breed"],
            a["sex"],
            a["age"],
            a["color"],
            a["note"],
        )
        == (
            "雲犬25-0012",
            "2026/3/7",
            "雲南市木次町下熊谷(松江道下り線三刀屋木次IC付近)",  # 公開データの値（項目は NFKC で全角の括弧が半角になる）
            "dog",
            "大",
            "雑種",
            "オス",
            "不明",
            "グレー",
            None,
        )
    )
    assert a["kind"] == "sheltered"
    assert (
        a["image_url"]
        == "https://www.pref.shimane.lg.jp/infra/nature/animal/unnan_hoken/hogo/index.data/inu260307.png"
    )
    assert a["source_url"] == URL


def test_one_section_sentence_alone_is_not_zero() -> None:
    # 犬のいた日にも猫の節の文は出ている。犬の表が読めなくなった日（表が消えた日）も 0 頭にしない
    html = _fx("wb20260314")
    assert "現在、迷子の猫の収容はありません" in html
    assert _hits(html) == []
    start, end = html.index("<table"), html.index("</table>") + len("</table>")
    c = _collect(html[:start] + html[end:])
    assert c.status != "empty"


def test_old_pdf_list_of_2024_is_not_read_as_zero() -> None:
    # 2024-07 は猫 2 頭を「・令和6年7月4日保護_オス・雑種・キジトラ(詳細はこちら)」の箇条書き（PDF へのリンク）で載せていた。
    # 今の作りの表ではないので読まないが、猫の節の文が無いので 0 頭とも言わない（読めなかった扱いで通知される）
    html = _fx("wb20240715")
    assert "240704_hogo_cat1.pdf" in html
    assert _hits(html) == []
    assert _collect(html).status == "failed"


def test_two_animals_each_get_the_photo_just_above_their_table() -> None:
    # 猫の節にも 1 頭いる日（写真の p と表を猫の節に足す）。写真は自分の表の直前の 1 枚だけ（前の子の写真を取らない）
    html = _fx("wb20260314")
    start, end = html.index("<p>\n<img"), html.index("</table>") + len("</table>")
    dog = html[start:end]
    cat = (
        dog.replace("inu260307.png", "neko261201.jpg")
        .replace("雲犬25-0012", "雲猫26-0001")
        .replace('<td style="width:500px">犬</td>', '<td style="width:500px">猫</td>')
    )
    html = html.replace(
        "<p>・現在、迷子の猫の収容はありません。</p>",
        "<p>・現在、迷子の猫を保護しています。</p>\n" + cat,
        1,
    )
    c = _collect(html)
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    got = {
        a["management_no"]: (a["species"], a["image_url"].rsplit("/", 1)[-1]) for a in res.animals
    }
    assert got == {
        "雲猫26-0001": ("cat", "neko261201.jpg"),
        "雲犬25-0012": ("dog", "inu260307.png"),
    }
