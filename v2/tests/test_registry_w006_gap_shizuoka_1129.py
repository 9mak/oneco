"""静岡県動物愛護センターの「譲渡動物情報」を新しい掲載元（pref_shizuoka-2）として足す（POLICY.md 方針 13）。

里親募集の掲載元が 1 つも無かった静岡県（台帳は県と静岡市の迷い犬、浜松市の保護犬だけ。浜松市の譲渡は hama_aikyou-2・3、静岡市の「譲渡」のページは
子猫・成猫とも「直接お問い合わせください」の案内だけで一覧が無い）。県のページの譲渡候補猫の節は、1 頭ずつ「写真（YouTube の動画へのリンク）と 名前ちゃん（動画）」だけが並ぶ。
ネットワークなし。fixture は 2026-11-29 の実ページの本文（article#content。センターのメールアドレスは .lg.jp）。
"""

from pathlib import Path

from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
URL = "https://www.pref.shizuoka.jp/kenkofukushi/eiseiyakuji/dobutsuaigo/1081733/index.html"


def _html() -> str:
    return (FIX / "w006_pref_shizuoka-2_20261129.html").read_text(encoding="utf-8")


def _collect(html: str) -> Collected:
    return collect_one(SOURCES["pref_shizuoka-2"], FakeFetcher({URL: html}))


def test_new_source_is_an_adoption_recipe_with_photos_held() -> None:
    s = SOURCES["pref_shizuoka-2"]
    assert (s.mode, s.enabled, s.kind, s.species, s.photo, s.prefecture) == (
        "recipe",
        True,
        "adoption",
        "mixed",
        "pending",
        "静岡県",
    )
    assert s.url == URL
    assert (s.phone, s.address) == ("0545-30-6875", "〒417-0801 富士市大淵2158（動物愛護センター）")
    assert s.verified_phone_url == URL and s.verified_address_url == URL
    assert (ROOT / s.recipe).exists()
    # 同じ県の迷い犬情報（pref_shizuoka）とは別のページ
    assert SOURCES["pref_shizuoka"].url != URL


def test_reads_the_five_cats_and_not_the_facility_introduction() -> None:
    c = _collect(_html())
    assert c.status == "ok", c.error
    res = c.result
    assert res is not None
    assert [a["name"] for a in res.animals] == ["すみれ", "あずき", "なぎ", "きなこ", "しずく"]
    assert {a["species"] for a in res.animals} == {"cat"} and len(
        {a["id"] for a in res.animals}
    ) == 5
    assert not any("にゃんテラス" in (a["name"] or "") for a in res.animals)
    for a in res.animals:
        assert a["image_url"].startswith(
            "https://www.pref.shizuoka.jp/_res/projects/default_project/_page_/001/081/733/"
        )
        # 「元ページのリンク」は県のページ。YouTube の動画にしない
        assert a["source_url"] == URL
    # 「しずくちゃんの爪切り（動画）」は同じ子の 2 本目の動画で、別の子にしない
    assert [a["name"] for a in res.animals].count("しずく") == 1


def test_a_dog_in_the_dog_section_is_a_dog() -> None:
    html = _html()
    dog = (
        '<ul class="objectlink"><li class="imglink"><a href="https://www.youtube.com/watch?v=x" target="_blank">'
        '<img alt="ジョン（外部リンク・新しいウィンドウで開きます）" src="../../../../_res/projects/default_project/_page_/001/081/733/john.jpg"></a></li>'
        '<li><a href="https://www.youtube.com/watch?v=x">ジョンくん（動画）</a></li></ul>'
    )
    marker = "現在、譲渡可能な犬はいません。"
    assert marker in html
    res = _collect(html.replace(marker, marker + dog, 1)).result
    assert res is not None
    assert {a["name"]: a["species"] for a in res.animals} == {
        "すみれ": "cat",
        "あずき": "cat",
        "なぎ": "cat",
        "きなこ": "cat",
        "しずく": "cat",
        "ジョン": "dog",
    }


def test_no_animals_is_not_decided_as_zero() -> None:
    # 0 頭の日の書き方は未確認。猫の写真が 1 枚も無い日（作りが変わった日）は 0 頭と確定しない
    html = _html().replace('li class="imglink"', 'li class="imglinkx"')
    c = _collect(html)
    assert c.status not in {"empty", "ok"}


def test_a_cat_in_the_training_section_is_not_listed_for_adoption() -> None:
    # 「現在トレーニング中の犬猫」の節の子は、まだ譲渡候補ではない。見出しの「犬猫」で猫・犬の里親募集に入れない
    html = _html()
    marker = "現在、トレーニング中の動物はいません。"
    assert marker in html
    train = (
        '<ul class="objectlink"><li class="imglink"><a href="https://www.youtube.com/watch?v=t" target="_blank">'
        '<img alt="トラ（外部リンク・新しいウィンドウで開きます）" src="../../../../_res/projects/default_project/_page_/001/081/733/tora.jpg"></a></li>'
        '<li><a href="https://www.youtube.com/watch?v=t">トラちゃん（動画）</a></li></ul>'
    )
    res = _collect(html.replace(marker, marker + train, 1)).result
    assert res is not None
    assert [a["name"] for a in res.animals] == ["すみれ", "あずき", "なぎ", "きなこ", "しずく"]
    assert not any(a["species"] is None for a in res.animals)


def test_a_changed_section_heading_does_not_drop_the_cats_to_zero() -> None:
    # 節の見出しの色や言い方が変わって見出しを読めない日に、譲渡候補の子を全部捨てて 0 頭と確定しない（POLICY.md 方針 52）
    for old, new in (("eb6d8d", "123456"), ("譲渡候補猫", "譲渡できる猫")):
        html = _html()
        assert old in html
        c = _collect(html.replace(old, new))
        assert c.status != "empty"
        res = c.result
        assert res is not None
        assert [a["name"] for a in res.animals] == ["すみれ", "あずき", "なぎ", "きなこ", "しずく"]
