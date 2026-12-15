"""島根県 出雲保健所の迷子・収容のページを新しい掲載元（pref_shimane-9〜-13）として足す（POLICY.md 方針 7・13・26・41。W006 T662）。

出雲保健所のトップ（izumo_hoken/）から辿れるページのうち、台帳に無かったもの:
- -9  迷子動物・負傷動物情報一覧（maigodoubutuzyouhouitirann.html）: 保健所が収容した犬・猫の表（sheltered）
- -10 住民の方が保護及び捜索されている動物の情報（juuminnnokatagahogosareteirudoubutu.html）のうち、caption
      「住民の方が保護されている…」の表（住民が保護している迷子。sheltered。方針 7）
- -11 同じページの「いなくなった日時」「迷子になった日時」の表（住民の飼い犬・飼い猫がいなくなった。lost）
- -12 迷子になっている動物の情報（zumohokennshonomaigoninaxtuteirudoubutu.html。家庭で飼育していていなくなった動物。lost）
- -13 家庭で飼育中の動物の譲渡情報（kateidesiikutyuunodoubutunozyoutozyouhou.html）: 飼い主の手放しなのでリンクのみ（方針 41）
同じページの「住民が飼い主を探してます。」の表（見かけた日時・場所。住民が見かけた子で、保護しているとも飼い主が探しているとも
書いていない）は、目撃情報と同じく外す（POLICY.md 方針 58）のでどの slug でも読まない。
-11・-12 の 0 頭は「子の表が 1 つも無い日」（連絡先〔時間・電話〕の表と、-11 は保護の表・見かけた表を除いた表が無い日）。
見出しの言い方が変わった子の表（「行方不明になった日時」など）がある日は 0 頭と確定しない（2026-12-06 reviewer M3・方針 52）。
ネットワークなし。fixture は 2026-12-06 の実ページの本文と Wayback の版。-12 の Wayback 2026-04-22 の版は、いなくなった場所の
番地（個人の住所の可能性がある）を町名まで削った。公開データでは掲載元が書いた場所を番地までそのまま出す（方針 66）が、
個人の住所を fixture に残さないため。
"""

from pathlib import Path

import pytest
import yaml
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {
    d["slug"]: d
    for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))[
        "sources"
    ]
}
BASE = "https://www.pref.shimane.lg.jp/infra/nature/animal/izumo_hoken/"
LIST = BASE + "maigodoubutuzyouhouitirann.html"
JUUMIN = BASE + "juuminnnokatagahogosareteirudoubutu.html"
LOST = BASE + "zumohokennshonomaigoninaxtuteirudoubutu.html"
HANDOVER = BASE + "kateidesiikutyuunodoubutunozyoutozyouhou.html"
URL = {
    "pref_shimane-9": LIST,
    "pref_shimane-10": JUUMIN,
    "pref_shimane-11": JUUMIN,
    "pref_shimane-12": LOST,
    "pref_shimane-13": HANDOVER,
}
# 写真は 2026-12-14 の島根県の返事で -9〜-12 が ok（test_registry_w006_replies_1215.py）
KIND = {
    "pref_shimane-9": ("sheltered", "recipe", "ok"),
    "pref_shimane-10": ("sheltered", "recipe", "ok"),
    "pref_shimane-11": ("lost", "recipe", "ok"),
    "pref_shimane-12": ("lost", "recipe", "ok"),
    "pref_shimane-13": ("adoption", "link_only", "no"),
}
PHONE = "0853-21-8788"
ADDRESS = "〒693-0021 島根県出雲市塩冶町223-1"
IMG = "https://www.pref.shimane.lg.jp/infra/nature/animal/izumo_hoken/"


def _fx(name: str) -> str:
    return (FIX / f"w006_pref_shimane-{name}.html").read_text(encoding="utf-8")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({URL[slug]: html}))


def _ok(slug: str, html: str) -> list[dict[str, object]]:
    c = _collect(slug, html)
    assert c.status == "ok", c.error
    assert c.result is not None
    return c.result.animals


def _vals(a: dict[str, object], *keys: str) -> tuple[object, ...]:
    return tuple(a[k] for k in keys)


ROW = ("shelter_date", "location", "species", "breed", "sex", "color", "age", "size", "note")


# --- 台帳 -------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("slug", list(URL))
def test_registered_with_kind_mode_and_photo(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.kind, s.mode, s.photo, s.enabled, s.species) == (*KIND[slug], True, "mixed")
    assert (s.url, s.municipality, s.prefecture) == (URL[slug], "島根県 出雲保健所", "島根県")
    # 電話はどのページにも出雲保健所（動物管理課・動物担当）の 0853-21-8788、所在地はページ下の案内欄
    assert (s.phone, s.address) == (PHONE, ADDRESS)
    assert s.verified_phone_url == URL[slug] and s.verified_address_url == URL[slug]
    if s.mode == "recipe":
        assert (ROOT / s.recipe).exists()
    else:
        assert s.recipe is None


def test_handover_page_is_link_only_and_says_why() -> None:
    n = str(RAW["pref_shimane-13"].get("note") or "")
    assert "飼い主が自分のペットを手放すための掲示板なのでリンクのみ（POLICY.md 方針 41）" in n
    assert "2026-12-06" in n
    c = collect_one(SOURCES["pref_shimane-13"], FakeFetcher({}))
    assert c.status == "link_only" and c.result is None


def test_the_adoption_list_already_in_the_registry_is_not_added_again() -> None:
    # 「保健所にいる動物の譲渡情報」（zyoutodoubutuzyouhouitirann.html）は pref_shimane-5 で読んでいる
    urls = [s.url for s in SOURCES.values()]
    assert urls.count(BASE + "zyoutodoubutuzyouhouitirann.html") == 1
    assert SOURCES["pref_shimane-5"].url == BASE + "zyoutodoubutuzyouhouitirann.html"


# --- -9 迷子動物・負傷動物情報一覧 ------------------------------------------------------------------------------------------
def test_list_zero_days_are_the_table_without_animal_rows() -> None:
    # 2026-12-06: 見出し行だけ（caption「迷子動物」）。2026-06-07: 空の雛形の行（td が全部空）。2025-11-11: 空の雛形の行（th）
    for name in ("9_zero_20261206", "9_wb20260607", "9_wb20251111"):
        c = _collect("pref_shimane-9", _fx(name))
        assert c.status == "empty", (name, c.error)


def test_list_reads_two_injured_cats_of_2026_07() -> None:
    animals = _ok("pref_shimane-9", _fx("9_wb20260709"))
    got = {
        a["management_no"]: (
            _vals(a, *ROW),
            str(a["image_url"]).rsplit("/", 1)[-1],
            a["source_url"],
        )
        for a in animals
    }
    assert got == {
        "26c008": (
            (
                "令和8年6月17日",
                "大社町 稲佐の浜",
                "cat",
                None,
                "オス",
                "黒 (胸の部分が白)",
                None,
                "中",
                "負傷動物",
            ),
            "20260617_115601_20260617120018.jpg",
            LIST,
        ),
        "26c009": (
            ("令和8年7月3日", "塩冶町", "cat", None, "オス", "茶トラ白", None, "中", "負傷動物"),
            "1.jpg",
            LIST,
        ),
    }


def test_list_reads_the_older_table_written_with_th_cells() -> None:
    # 2026-03・04 の表は見出しの「管理番号」が td、動物の行は管理番号だけ td でほかは th。収容日の列は無い
    (dog,) = _ok("pref_shimane-9", _fx("9_wb20260316"))
    assert _vals(dog, "management_no", *ROW) == (
        "25d-032",
        None,
        "出雲市万田町",
        "dog",
        "雑種",
        "オス",
        "黒",
        None,
        "中",
        None,
    )
    assert dog["image_url"] == IMG + "maigodoubutuzyouhouitirann.data/17-sa1.jpg"
    (cat,) = _ok(
        "pref_shimane-9", _fx("9_wb20260410")
    )  # 「負傷のため画像は掲載しません。」で写真なし
    assert _vals(cat, "management_no", "location", "species", "breed", "sex", "color", "size") == (
        "26c001",
        "出雲市今市町",
        "cat",
        "雑種",
        "メス",
        "サバトラ",
        "大",
    )
    assert cat["image_url"] is None


def test_list_is_not_zero_when_the_table_changes() -> None:
    # 一覧の表の見出しが変わった日（「動物・品種」が無い）は 0 頭と言わない
    html = _fx("9_zero_20261206").replace("動物・品種", "動物種")
    assert _collect("pref_shimane-9", html).status != "empty"


def test_list_does_not_read_the_table_of_other_health_centers() -> None:
    # 同じページの「各保健所」の表（保健所名・電話・住所）は動物の行にしない
    c = _collect("pref_shimane-9", _fx("9_wb20260709"))
    assert c.result is not None and len(c.result.animals) == 2
    assert not any("保健所" in str(a.get("location")) for a in c.result.animals)


# --- -10 住民の方が保護されている動物 --------------------------------------------------------------------------------------
def test_residents_sheltered_reads_the_two_cats_of_today() -> None:
    animals = _ok("pref_shimane-10", _fx("10_20261206"))
    got = [(_vals(a, *ROW), str(a["image_url"]).rsplit("/", 1)[-1], a["kind"]) for a in animals]
    assert got == [
        (
            (
                "令和8年4月",
                "出雲市高松町",
                "cat",
                "雑種",
                "メス",
                "サビ",
                "不明",
                "中",
                "鈴とリボンのついた 白黒の首輪",
            ),
            "20260501.jpg",
            "sheltered",
        ),
        (
            # 動物の種類は「雑種」だけ。caption「住民の方が保護されている猫の情報２」で猫と分かる
            ("令和8年6月", "出雲市斐川町", "cat", "雑種", "不明", "黒", "不明(子猫)", "小", None),
            "20260612koneko.jpeg",
            "sheltered",
        ),
    ]


def test_residents_sheltered_reads_the_photo_below_the_table_of_2026_05() -> None:
    (a,) = _ok("pref_shimane-10", _fx("10_wb20260513"))
    assert _vals(a, *ROW) == (
        "令和8年4月",
        "出雲市高松町",
        "cat",
        "雑種",
        "メス",
        "サビ",
        "不明",
        "中",
        "鈴とリボンのついた白黒の首輪",
    )
    assert a["image_url"] == IMG + "juuminnnokatagahogosareteirudoubutu.data/20260501.jpg"


def test_residents_sheltered_does_not_read_the_lost_or_seen_tables() -> None:
    # 今日のページの「住民が飼い主を探してます。」（見かけた）と「住民が探してます。」（いなくなった）の表は読まない
    animals = _ok("pref_shimane-10", _fx("10_20261206"))
    assert {a["location"] for a in animals} == {"出雲市高松町", "出雲市斐川町"}


def test_residents_sheltered_old_layout_is_not_read_as_zero() -> None:
    # 2024-11 の版は caption が「詳細１」…で、保護していない子（「保護されていなが自宅によくに来る」）の表と見分けられない作り。読まず、0 頭とも言わない
    assert _collect("pref_shimane-10", _fx("10_wb20241113")).status == "failed"


# --- -11 住民の方の飼い犬・飼い猫がいなくなった（同じページ） --------------------------------------------------------------
def test_residents_lost_reads_the_cat_of_today_and_its_photo_below() -> None:
    (a,) = _ok("pref_shimane-11", _fx("10_20261206"))
    assert _vals(a, *ROW) == (
        "令和8年8月15日",
        "出雲市上塩冶町",
        "cat",
        "雑種",
        "オス (去勢済み)",
        "茶トラ白",
        "8~10歳",
        "中",
        None,
    )
    assert a["kind"] == "lost"
    assert a["image_url"] == IMG + "juuminnnokatagahogosareteirudoubutu.data/image1.jpeg"


def test_residents_lost_reads_the_2024_tables_headed_maigo_ni_natta() -> None:
    animals = _ok("pref_shimane-11", _fx("10_wb20241113"))
    got = {
        a["shelter_date"]: _vals(a, "location", "species", "breed", "sex", "color", "age", "size")
        for a in animals
    }
    assert got == {
        "令和6年10月10日": ("出雲市塩冶町南町", "cat", "雑種", "メス", "三毛", "2才", "やや小柄"),
        "令和5年10月31日": ("出雲市神門町", "cat", "雑種", "オス", "茶トラ", "5才", "中"),
    }


def test_residents_lost_zero_day_is_the_page_without_a_lost_table() -> None:
    # 2026-05-13 の版は保護している猫の表だけで、いなくなった子の表が無い
    c = _collect("pref_shimane-11", _fx("10_wb20260513"))
    assert c.status == "empty", c.error


# --- -12 迷子になっている動物の情報（飼い主が探している） ------------------------------------------------------------------
def test_lost_page_zero_day_has_no_table() -> None:
    c = _collect("pref_shimane-12", _fx("12_zero_20261206"))
    assert c.status == "empty", c.error


def test_lost_page_reads_two_cats_and_skips_the_empty_template_of_2026_04() -> None:
    animals = _ok("pref_shimane-12", _fx("12_wb20260422"))
    got = {
        a["shelter_date"]: (_vals(a, *ROW[1:]), str(a["image_url"]).rsplit("/", 1)[-1])
        for a in animals
    }
    assert got == {
        "令和6年1月1日": (
            (
                "出雲市塩冶町",
                "cat",
                "雑種",
                "オス",
                "チャコールグレー白",
                "約3歳",
                "中型",
                "カギ尻尾",
            ),
            "2323.jpg",
        ),
        "令和7年8月18日": (
            ("出雲市上塩冶町", "cat", "雑種", "オス", "茶トラ白", "約9才", "中", None),
            "image0.jpg",
        ),
    }


def test_lost_page_with_only_an_empty_template_is_not_zero() -> None:
    # 雛形の表だけが残る日は 0 頭と言い切らない（読めなかった扱い）
    html = _fx("12_wb20260422")
    start = html.index("<p>　迷子動物２</p>")
    end = html.index("</div>", start)
    assert _collect("pref_shimane-12", html[:start] + html[end:]).status != "empty"


# --- 0 頭の根拠は「子の表が 1 つも無い」こと（2026-12-06 reviewer M3・方針 52） -----------------------------------------
TAIL = '<h2 class="news">飼い犬・飼い猫を迷子にさせないために</h2>'
OTHER_WORDING = (
    "<table><tbody><tr><th>行方不明になった日時</th><th>場所</th><th>動物の種類</th><th>性別</th>"
    "<th>毛色</th><th>年齢</th><th>大きさ</th><th>その他</th></tr>"
    "<tr><th>令和8年12月1日</th><th>出雲市今市町</th><th>猫・雑種</th><th>メス</th><th>三毛</th>"
    "<th>3歳</th><th>中</th><th></th></tr></tbody></table>"
)


def test_lost_page_with_a_child_table_headed_in_other_words_is_not_zero() -> None:
    # 見出しが「行方不明になった日時」の子の表がある日は、読めなくても 0 頭と確定しない（読めなかった扱いで通知される）
    html = _fx("12_zero_20261206")
    assert html.count(TAIL) == 1
    c = _collect("pref_shimane-12", html.replace(TAIL, OTHER_WORDING + TAIL, 1))
    assert c.status != "empty"


def test_lost_page_zero_day_keeps_the_contact_table() -> None:
    # 0 頭の日にもある連絡先の表（caption「確認事項」。時間・電話）は子の表に数えない
    html = _fx("12_zero_20261206")
    assert "確認事項" in html and "電話" in html
    assert _collect("pref_shimane-12", html).status == "empty"


def test_residents_lost_with_a_child_table_headed_in_other_words_is_not_zero() -> None:
    # 2026-05-13 の版（保護の表だけ）に、見出しの言い方が違う子の表を足した日は 0 頭と確定しない
    html = _fx("10_wb20260513")
    assert html.count(TAIL) == 1
    c = _collect("pref_shimane-11", html.replace(TAIL, OTHER_WORDING + TAIL, 1))
    assert c.status != "empty"
    # 今日のいなくなった子の表の見出しだけが変わった日も同じ
    today = _fx("10_20261206").replace("いなくなった日時", "行方不明になった日時")
    assert _collect("pref_shimane-11", today).status != "empty"


def test_residents_lost_zero_day_ignores_the_sheltered_and_seen_tables() -> None:
    # 今日のページからいなくなった子の表を除くと、連絡先・保護・見かけたの表だけが残る。それは 0 頭
    html = _fx("10_20261206")
    start = html.index("<p>住民が探してます。</p>")
    end = html.index("</table>", start) + len("</table>")
    c = _collect("pref_shimane-11", html[:start] + html[end:])
    assert c.status == "empty", c.error
