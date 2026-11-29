"""W006 さいたま市の譲渡犬・譲渡猫（city_saitama-3・-4）の読み方の穴（2026-11-29・ネットワークなし）。

POLICY 方針 13（掲載漏れが無いこと）。11/19 に見つかった 2 つの症状を、今のページでなく作りを模した保存ページで再現する。
- 作りの混ざった日: 犬の Wayback 2025-03 は 1 頭だけ今の作り（見出しの p・写真の p・名前の p が別）で、あとの 6 頭は見出し・写真・名前が 1 つの p。
  今のレシピは「譲渡No を含む p」を行にせず、今の作りの 1 頭（ニナ）だけを読んで ok にしていた（あとの 3 頭は載っているのに落ちる）。
- 見出しの無い頭: 名前の欄より前の直近の「譲渡No」の見出しから印（トライアル中・飼い主さんが決まりました）を取るので、見出しの無い頭は前の頭の印を引き継ぐ
  （前の頭が決まった印だと、見出しの無い頭が丸ごと消える）。
"""

from pathlib import Path

from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

CAT, DOG = "city_saitama-3", "city_saitama-4"
IMG = "https://www.city.saitama.lg.jp/008/004/003/005/"


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _run(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


# --- 犬: 作りの混ざった日 --------------------------------------------------------------------
def test_dog_mixed_layout_day_reads_every_dog_not_only_the_new_layout_one():
    c = _run(DOG, _fx("w006_city_saitama-4_wb20250325.html"))
    assert c.status == "ok", c.error
    animals = c.result.animals
    # 譲渡No.1 むくじろう（トライアル予定あり）・No.4 ミント・No.6 ソラ・No.7 ニナ。No.2・3・5 は「飼い主さんが決まりました」で載せない
    assert [a["name"] for a in animals] == ["むくじろう", "ミント", "ソラ", "ニナ"]
    assert [a["management_no"] for a in animals] == ["譲渡No.1", "譲渡No.4", "譲渡No.6", "譲渡No.7"]
    assert [a["image_url"] for a in animals] == [IMG + f"jyoutokensyoukai_d/img/{n}_s.jpg" for n in ("084", "091", "095", "111")]
    assert len({a["id"] for a in animals}) == 4
    by = {a["name"]: a for a in animals}
    assert "トライアル予定あり" in by["むくじろう"]["note"]
    # 印の無い頭は、前の頭の印（ミントの前は「飼い主さんが決まりました」）を引き継がない
    for n in ("ミント", "ソラ", "ニナ"):
        assert "トライアル" not in (by[n].get("note") or "") and "決まりました" not in (by[n].get("note") or "")
    assert (by["ソラ"]["breed"], by["ソラ"]["sex"], by["ソラ"]["size"], by["ソラ"]["age"]) == ("雑種", "男の子", "中型", "3歳")


def test_dog_old_layout_only_day_is_read_not_failed():
    # 2024-11 は見出し・写真・名前が 1 つの p の作りだけの日（1 頭）。読めない日として failed にせず、載っている 1 頭を読む
    c = _run(DOG, _fx("w006_city_saitama-4_wb20241102.html"))
    assert c.status == "ok", c.error
    assert [a["name"] for a in c.result.animals] == ["むくじろう"]
    assert "トライアル予定あり" in c.result.animals[0]["note"]


# --- 犬: 見出しの無い頭 --------------------------------------------------------------------------
def test_dog_without_heading_does_not_inherit_the_previous_dogs_mark():
    html = _fx("w006_city_saitama-4_20261118.html")
    no3 = "譲渡No.3　<strong>トライアル中！</strong><br />"
    assert no3 in html
    # 前の頭（ロン）が決まった印、黒姫の見出しは無い: 黒姫は載せる（前の印で丸ごと消えない）
    decided = html.replace("譲渡No.2<br />", "譲渡No.2　<strong>飼い主さんが決まりました</strong><br />", 1).replace(no3, "", 1)
    names = [a["name"] for a in _run(DOG, decided).result.animals]
    assert names == ["アル", "黒姫"]
    # 前の頭がトライアル中でも、見出しの無い黒姫に印は付かない
    trial = html.replace("譲渡No.2<br />", "譲渡No.2　<strong>トライアル中！</strong><br />", 1).replace(no3, "", 1)
    by = {a["name"]: a for a in _run(DOG, trial).result.animals}
    assert sorted(by) == ["アル", "ロン", "黒姫"]
    assert "トライアル" in by["ロン"]["note"] and "トライアル" not in by["黒姫"]["note"]
    assert by["黒姫"]["management_no"] is None


# --- 猫: 見出しの無い頭 --------------------------------------------------------------------------
def test_cat_without_heading_does_not_inherit_the_previous_cats_mark():
    html = _fx("w006_city_saitama-3_20261118.html")
    assert html.count("<strong>譲渡No.3</strong>") == 1
    # かえで（No.2）が決まり、すずしろ（No.3）の見出しが無い: すずしろは載せる
    decided = html.replace("<strong>譲渡No.2</strong>", "<strong>譲渡No.2　飼い主さんが決まりました</strong>", 1).replace("<strong>譲渡No.3</strong>", "", 1)
    names = [a["name"] for a in _run(CAT, decided).result.animals]
    assert "かえで" not in names and "すずしろ" in names and len(names) == 18
    # かえでがトライアル中でも、見出しの無いすずしろに印は付かない
    trial = html.replace("<strong>譲渡No.2</strong>", "<strong>譲渡No.2　トライアル中！</strong>", 1).replace("<strong>譲渡No.3</strong>", "", 1)
    by = {a["name"]: a for a in _run(CAT, trial).result.animals}
    assert len(by) == 19
    assert "トライアル中" in by["かえで"]["note"] and "トライアル中" not in by["すずしろ"]["note"]
    assert by["すずしろ"]["management_no"] is None and by["かえで"]["management_no"] == "譲渡No.2"
