"""W006 2026-12-20 の通知の直し その 2: 0 頭の日の判定（ネットワークなし）。

香川県 中讃保健福祉事務所（迷い犬・迷い猫の情報）pref_kagawa_html-2: 12/20 の収集で「0 頭で empty_text も無い」（failed）。
  一覧の見出しの下が「現在、情報はありません。」になった（実ページに子はいない。この掲載元で初めて見た 0 頭の日）。
  今までの 0 頭の根拠（empty_absent）は、いつも出ている遺棄・虐待防止の画像（/images/374/ikigyakutai.png）にも none が
  当たるので、0 頭の日に効いていなかった。
  子のいる日（11/17・12/18 の実ページと Wayback の 3 版）には出ない文なので empty_text に足す（POLICY.md 方針 52）。
  「現在、掲載情報はありません」（Wayback 2025-03 の子のいる日にも出る）とは別の文で、そちらは今までどおり根拠にしない。
  また別の言い方に変わった日は、今までどおり failed で通知される。
あかし動物センター（飼い主募集の猫）city_akashi-3: 12/20 の audit_empty の通知（子がいた日の保存ページにも 0 頭の根拠が当たる）。
  empty_text の「現在、飼い主を募集している子猫は0頭です」が、成猫のいる日（12/20 は成猫 6 頭を読めている）にも出る。
  表の作りが変わって行が読めなくなった日に、成猫がいるのに 0 頭と出る穴になるので、子猫の文と成猫の文の両方が
  そろった日だけ 0 頭にする（empty_text_all。docs/RECIPE.md「節が複数あるページ」）。
fixture は script・style を落とした実ページ: 香川県は 12/20 の 0 頭の日と、12/18 の収集が保存した子のいる日。あかしは 12/20。
あかしの 0 頭の日と、表の作りが変わった日は、12/20 のページから作った合成（実物はまだ無い）。
"""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _hits(slug: str, html: str) -> list[str]:
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    doc = Doc(url=SOURCES[slug].url, html=html, soup=BeautifulSoup(html, "lxml"))
    return [h.kind for h in empty_hits(recipe, [doc], [doc])]


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


# --- 香川県 中讃保健福祉事務所（迷い犬・迷い猫の情報） ------------------------------------------------------------------
KAGAWA2 = "pref_kagawa_html-2"
KAGAWA2_SENTENCE = "現在、情報はありません"   # 一覧の見出し（h2）の下の p は「現在、情報はありません。」
KAGAWA2_ZERO = "w006_pref_kagawa_html-2_zero_20261220.html"
KAGAWA2_CHILD_DAYS = {   # 子のいる日 → 読める子の個体管理番号
    "w006_pref_kagawa_html-2_dogs_20261218.html": ["2630351", "2630350", "2630349", "2630306"],
    "w006_pref_kagawa_html-2_20261117.html": ["2630306", "2630301"],
    "w006_pref_kagawa_html-2_child_wb20250327.html": ["2430497", "2430445"],
    "w006_pref_kagawa_html-2_child_wb20250907.html": ["2530270", "2530211"],
    "w006_pref_kagawa_html-2_child_wb20260314.html": ["2530650", "2530645"],
}


def test_kagawa_chusan_dec20_zero_sentence_confirms_zero() -> None:
    html = _fx(KAGAWA2_ZERO)
    assert "現在、情報はありません。" in html
    assert "個体管理番号" not in html
    c = _collect(KAGAWA2, html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text"


def test_kagawa_chusan_zero_day_still_shows_the_image_that_defeats_empty_absent() -> None:
    """0 頭の日にも /images/374/ の画像（遺棄・虐待防止）が 1 枚出ている。empty_absent だけでは 0 頭と読めない理由。"""
    soup = BeautifulSoup(_fx(KAGAWA2_ZERO), "lxml")
    assert [img["src"].rsplit("/", 1)[-1] for img in soup.select("img[src*='/images/374/']")] == ["ikigyakutai.png"]


@pytest.mark.parametrize("name,want", list(KAGAWA2_CHILD_DAYS.items()))
def test_kagawa_chusan_zero_sentence_is_absent_on_days_with_animals(name: str, want: list[str]) -> None:
    html = _fx(name)
    assert KAGAWA2_SENTENCE not in html
    assert _hits(KAGAWA2, html) == []
    c = _collect(KAGAWA2, html)
    assert c.status == "ok", c.error
    assert c.result is not None
    assert [a["management_no"] for a in c.result.animals] == want


def test_kagawa_chusan_another_wording_is_not_zero() -> None:
    # また別の言い方に変わった日は、0 頭にせず failed で通知される
    html = _swap(_fx(KAGAWA2_ZERO), "現在、情報はありません。", "お知らせ")
    assert _collect(KAGAWA2, html).status == "failed"


def test_kagawa_chusan_the_sentence_shown_on_days_with_animals_is_not_evidence() -> None:
    """「現在、掲載情報はありません」は子のいる日（Wayback 2025-03）にも出るので、0 頭の根拠にしない。"""
    assert "現在、掲載情報はありません" in _fx("w006_pref_kagawa_html-2_child_wb20250327.html")
    html = _swap(_fx(KAGAWA2_ZERO), "現在、情報はありません。", "現在、掲載情報はありません。")
    assert _collect(KAGAWA2, html).status == "failed"


# --- あかし動物センター（飼い主募集の猫） ------------------------------------------------------------------------------
AKASHI3 = "city_akashi-3"
AKASHI3_TODAY = "w006_city_akashi-3_adults_20261220.html"   # 子猫 0 頭・成猫のいる日
KITTEN_ZERO = "現在、飼い主を募集している子猫は0頭です"
ADULT_ZERO = "現在、飼い主を募集している成猫は0頭です"
ADULT_TODAY = "現在、飼い主を募集している成猫は13頭です"


def _without_tables(html: str) -> str:
    """表の作りが変わって行が 1 つも読めない日（合成）: 1 頭ごとの table を div に変える。"""
    assert "<table" in html
    return html.replace("<table", "<div").replace("</table>", "</div>")


def test_akashi_cat_dec20_reads_the_six_adult_cats() -> None:
    html = _fx(AKASHI3_TODAY)
    assert KITTEN_ZERO in html and ADULT_TODAY in html
    c = _collect(AKASHI3, html)
    assert c.status == "ok", c.error
    assert c.result is not None
    # 「譲渡が決まりました！」の 4 頭（めんつゆ・ゆの・じゅん・いつき）は載せない
    assert [a["name"] for a in c.result.animals] == ["よつば", "ふたば", "みらい", "かつお", "へむ", "あかね"]


def test_akashi_cat_kitten_sentence_alone_is_not_zero_evidence_on_a_day_with_adult_cats() -> None:
    """audit_empty と同じ見方: 子のいる日のページに、0 頭の根拠が当たらない。"""
    assert _hits(AKASHI3, _fx(AKASHI3_TODAY)) == []


def test_akashi_cat_unreadable_rows_on_a_day_with_adult_cats_fail_instead_of_zero() -> None:
    """成猫がいる日に表の作りが変わったら、子猫の文があっても 0 頭にせず failed で通知する。"""
    c = _collect(AKASHI3, _without_tables(_fx(AKASHI3_TODAY)))
    assert c.status == "failed", (c.status, c.error)


def test_akashi_cat_adult_sentence_alone_is_not_zero_either() -> None:
    html = _swap(_swap(_fx(AKASHI3_TODAY), KITTEN_ZERO, "現在、飼い主を募集している子猫は3頭です"), ADULT_TODAY, ADULT_ZERO)
    assert _collect(AKASHI3, _without_tables(html)).status == "failed"


def test_akashi_cat_both_sentences_confirm_zero() -> None:
    """子猫も成猫も 0 頭の日（合成）: 両方の文がそろえば 0 頭。"""
    html = _without_tables(_swap(_fx(AKASHI3_TODAY), ADULT_TODAY, ADULT_ZERO))
    c = _collect(AKASHI3, html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None
    assert c.result.animals == [] and c.result.empty_evidence == "empty_text_all"
