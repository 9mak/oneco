"""2026-12-06 の決定（POLICY.md 方針 58）: 沖縄県の迷い込み保護の掲示板（aniwel_okinawa-5・-6）で、保護したと書いていない
投稿のうち「見かけた」「見つけた」は目撃情報と同じく外す。「住み着いている」「敷地にいる」は保護中のまま載せる。
「保護しました」「保護しています」などと書いてあれば、「見かけた」の語があっても外さない（例:「見かけたので保護しました」）。

「見かけ」を含むだけで外すと保護した子まで消えるので、row_filter.text_lacks_unless（lacks のどれかを含み、unless のどれも
含まない行を捨てる）を足した。

fixture は 2026-12-06 に取った実ページ（猫の掲示板 -6。script・style を落とし、保護者の名前などを 〇〇 に伏せた）。ネットワークなし。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from collector.ai_repair import check_recipe_change
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.recipe_schema import validate_recipe_dict
from collector.registry import Source, load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
BOARDS = ("aniwel_okinawa-5", "aniwel_okinawa-6")
VIEW = "https://www.aniwel-pref.okinawa/animals/protection_view/"

# 外す例（保護したと書いていない「見かけた」「見つけた」）
DROP = {
    "26222": "見かけます",  # 「保護をした訳ではないのですが、…座っているのを見かけます」
    "26062": "見かけるように",  # 「数日前から見かけるようになり、声をかけるとすぐに寄ってきます」
    "26138": "見つけた",  # 「辺野古の山中で見つけた3匹の最後の子です」
}
# 残す例（住み着き・敷地・見かけたので保護）と、そのときの受付の番号・場所
KEEP = {
    "25881": ("住み着いています", "保護No.61", "沖縄市知花"),
    "26196": ("うちの敷地をウロウロ", "保護No.96", "沖縄市松本"),
    "26182": ("自宅敷地内に現れました", "保護No.94", "南風原町"),
    "26067": ("見かけ、4日に保護に至りました", "保護No.84", "名護市辺野古山の中"),
    "26118": ("見掛けて、保護をしています", "保護No.86", "名護市辺野古"),
    "25853": (
        "敷地内にいるところをみかけ",
        "保護No.58",
        "沖縄市知花〇丁目",
    ),  # 「みかけ」（ひらがな）は外す語に入れていない
}


def _fx(no: str) -> str:
    return (FIX / f"w006_aniwel_okinawa-6_{no}_20261206.html").read_text(encoding="utf-8")


def _build(slug: str, no: str, html: str | None = None) -> list[dict]:
    h = _fx(no) if html is None else html
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return build(
        SOURCES[slug], recipe, [Doc(url=VIEW + no, html=h, soup=BeautifulSoup(h, "lxml"))]
    ).animals


@pytest.mark.parametrize("slug", BOARDS)
@pytest.mark.parametrize("no", sorted(DROP))
def test_sighting_posts_that_do_not_say_protected_are_dropped(slug: str, no: str):
    html = _fx(no)
    assert DROP[no] in html
    assert _build(slug, no) == []


@pytest.mark.parametrize("slug", BOARDS)
@pytest.mark.parametrize("no", sorted(KEEP))
def test_settled_or_protected_posts_stay(slug: str, no: str):
    phrase, mgmt, place = KEEP[no]
    assert phrase in _fx(no)
    (a,) = _build(slug, no)
    assert a["management_no"].endswith(mgmt) and a["location"] == place
    assert a["kind"] == "sheltered"


@pytest.mark.parametrize("slug", BOARDS)
def test_seen_and_then_protected_stays(slug: str):
    html = _fx("26222")
    old = "保護をした訳ではないのですが、ここ1週間程、特に夜間学校の前に座っているのを見かけます"
    assert old in html
    for said in (
        "見かけたので保護しました",
        "見かけたので保護しています",
        "見つけたので保護をしています",
        "見かけたので保護しております",
    ):
        (a,) = _build(slug, "26222", html.replace(old, said))
        assert a["management_no"].endswith("保護No.102"), said
    # 保護していないと書いた投稿は今までどおり外す（text_lacks）
    assert _build(slug, "26222", html.replace(old, "見かけましたが保護はできていません")) == []


@pytest.mark.parametrize("slug", BOARDS)
def test_seen_but_not_protected_wordings_are_dropped(slug: str):
    html = _fx("26222")
    old = "保護をした訳ではないのですが、ここ1週間程、特に夜間学校の前に座っているのを見かけます"
    for said in (
        "近所で見かけました",
        "道で見掛けました",
        "公園で見つけました",
        "保護したかったのですが逃げられました。見かけた場所です",
    ):
        assert _build(slug, "26222", html.replace(old, said)) == [], said


def test_both_boards_use_the_same_words():
    rf = {
        n: yaml.safe_load((ROOT / "recipes" / f"{n}.yaml").read_text(encoding="utf-8"))[
            "row_filter"
        ]
        for n in BOARDS
    }
    a, b = rf[BOARDS[0]], rf[BOARDS[1]]
    assert a["text_lacks"] == b["text_lacks"] and a["text_lacks_unless"] == b["text_lacks_unless"]
    assert a["text_lacks_unless"]["lacks"] == ["見かけ", "見掛け", "見つけ"]
    assert (
        "保護しました" in a["text_lacks_unless"]["unless"]
        and "保護しています" in a["text_lacks_unless"]["unless"]
    )
    # 「保護をした訳ではない」に当たる語は保護した印にしない
    assert not any(w in "保護をした訳ではないのですが" for w in a["text_lacks_unless"]["unless"])
    for n in BOARDS:
        raw = yaml.safe_load((ROOT / "recipes" / f"{n}.yaml").read_text(encoding="utf-8"))
        assert validate_recipe_dict(raw, SOURCES[n].url) == []


def test_lost_boards_do_not_drop_sightings():
    # 行方不明の掲示板（-3・-4）は飼い主が目撃情報を求めて書くので、見かけた・見つけたで外さない
    for n in ("aniwel_okinawa-3", "aniwel_okinawa-4"):
        raw = yaml.safe_load((ROOT / "recipes" / f"{n}.yaml").read_text(encoding="utf-8"))
        assert "text_lacks_unless" not in (raw.get("row_filter") or {})


# --- エンジン: row_filter.text_lacks_unless ------------------------------------------------------------------------
SRC = Source(
    slug="t",
    name="t",
    municipality="t",
    prefecture="沖縄県",
    url="https://x.jp/",
    kind="sheltered",
    species="cat",
)
HTML = """<div class="post"><p>No.11</p><p>近所で見かけました</p></div>
<div class="post"><p>No.12</p><p>見かけたので保護しました</p></div>
<div class="post"><p>No.13</p><p>庭に住み着いています</p></div>"""


def _rows(row_filter: dict) -> list[str | None]:
    recipe = Recipe.from_dict(
        {
            "rows": "div.post",
            "row_filter": row_filter,
            "fields": {
                "management_no": {"regex": "No\\.(\\d+)"},
                "note": {"selector": "p:nth-of-type(2)"},
            },
        }
    )
    res = build(
        SRC, recipe, [Doc(url="https://x.jp/", html=HTML, soup=BeautifulSoup(HTML, "lxml"))]
    )
    return [a["management_no"] for a in res.animals]


def test_engine_drops_only_rows_with_a_lacks_word_and_no_unless_word():
    assert _rows({}) == [
        "11",
        "12",
        "13",
    ]  # 管理番号は 2 桁以上でないと動物とみなされない（looks_like_mgmt）
    assert _rows({"text_lacks_unless": {"lacks": ["見かけ"], "unless": ["保護しました"]}}) == [
        "12",
        "13",
    ]
    assert _rows({"text_lacks_unless": {"lacks": ["見かけ"], "unless": ["保護しています"]}}) == [
        "13"
    ]
    assert _rows({"text_lacks_unless": {"lacks": ["見つけ"], "unless": ["保護しました"]}}) == [
        "11",
        "12",
        "13",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        ["見かけ"],  # マッピングでない
        {"lacks": ["見かけ"]},  # unless が無い
        {"unless": ["保護しました"]},  # lacks が無い
        {"lacks": [], "unless": ["保護しました"]},  # 空
        {"lacks": ["見かけ"], "unless": []},
        {"lacks": [""], "unless": ["保護しました"]},  # 空の語はどの行にも当たる
        {"lacks": ["見かけ"], "unless": [""]},
        {"lacks": ["見かけ"], "unless": ["保護しました"], "x": ["y"]},  # 未知のキー
    ],
)
def test_schema_rejects_a_malformed_text_lacks_unless(bad: object):
    raw = {"rows": "div.post", "row_filter": {"text_lacks_unless": bad}, "fields": {"name": "p"}}
    assert any("text_lacks_unless" in e for e in validate_recipe_dict(raw, "https://x.jp/")), bad


def test_schema_accepts_a_well_formed_text_lacks_unless():
    raw = {
        "rows": "div.post",
        "row_filter": {"text_lacks_unless": {"lacks": ["見かけ"], "unless": ["保護しました"]}},
        "fields": {"name": "p"},
    }
    assert validate_recipe_dict(raw, "https://x.jp/") == []


def test_ai_repair_may_not_loosen_text_lacks_unless():
    rf = {"text_lacks_unless": {"lacks": ["見かけ", "見つけ"], "unless": ["保護しました"]}}
    old = {"rows": "div.post", "row_filter": rf, "fields": {"name": "p"}}

    def new(r: dict) -> dict:
        return {"rows": "div.post", "row_filter": r, "fields": {"name": "p"}}

    assert check_recipe_change(old, new(rf)) == []
    assert check_recipe_change(old, new({})), "消している"
    assert check_recipe_change(
        old, new({"text_lacks_unless": {"lacks": ["見かけ"], "unless": ["保護しました"]}})
    )
    assert check_recipe_change(
        old,
        new(
            {"text_lacks_unless": {"lacks": ["見かけ", "見つけ"], "unless": ["保護しました", "見"]}}
        ),
    )
    # 外す語を足す・例外を減らすのは止めない（絞り込みを強める変更）
    assert (
        check_recipe_change(
            old,
            new(
                {
                    "text_lacks_unless": {
                        "lacks": ["見かけ", "見つけ", "見掛け"],
                        "unless": ["保護しました"],
                    }
                }
            ),
        )
        == []
    )


@pytest.mark.parametrize("slug", BOARDS)
def test_posts_that_say_it_is_not_protected_are_dropped(slug):
    """「保護ではないのですが、…いました」も、見かけただけの投稿（2027-01-02 の No.107）。同じ投稿が「保護しました」なら今までどおり載せる。"""
    old = "保護をした訳ではないのですが、ここ1週間程、特に夜間学校の前に座っているのを見かけます"
    html = _fx("26222")
    assert old in html
    assert _build(slug, "26222", html.replace(old, "保護ではないのですが、店の裏の付近にいました")) == []
    (a,) = _build(slug, "26222", html.replace(old, "店の裏の付近にいたので保護しました"))
    assert a["management_no"].endswith("保護No.102")
