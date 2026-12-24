"""W006 熊本市「飼い主さんが探しています」3 ページ（不明犬・不明猫・不明動物）の追加（2026-11-29・ネットワークなし）。

POLICY 方針 13（同じ自治体の別ページの掲載漏れが無いこと）。熊本市動物愛護センターの「迷子動物情報」には
「迷子犬・迷子猫・犬猫以外を保護しています」（保護中。city_kumamoto-1・-2 など）と「飼い主さんが探しています」（飼い主が探している迷子）がある。後者の 3 ページを足す。
- list03635 不明犬 / list03636 不明猫 / list03637 不明動物（犬・猫以外）。親の list03634 は 3 ページの合算なので台帳に足さない。
- 保護中のページと同じ CMS（一覧 div.kijiArea → 記事 kijiNNNNNNNN）。記事の作りは違い、「不明情報」の表（table.__wys_table）が 1 頭分。1 つの記事に 2 頭いる日がある（11/26 の記事）。
- fixture は 2026-11-29 に取得した実ページ（script・style を落とした）。不明犬・不明動物は 0 頭の日、不明猫は 4 記事（5 頭）の日。
- 2026-12-24 熊本市の返事（写真・文字・リンクとも載せないでほしい）で、3 行は台帳から外した（方針 10。
  test_registry_w006_kumamoto_replies_1224.py）。レシピのファイルは、掲載漏れの点検（discover --pages）が外したページを
  出し直さないように残すので、レシピの試験はこのファイルの中で行を作って続ける。
"""

from pathlib import Path

from bs4 import BeautifulSoup
from collector.discover import load_known_pages, norm
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import Source, load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

DOG, CAT, OTHER = "city_kumamoto-3", "city_kumamoto-4", "city_kumamoto-5"
BASE = "https://www.city.kumamoto.jp/doubutuaigo/"
# 台帳から外した 3 行（2026-12-24）。レシピの試験のために、外す前の台帳の行と同じ形で作る（写真は出さない）
LOST = {
    slug: Source(slug=slug, name=name, municipality="熊本市", prefecture="熊本県", url=f"{BASE}list{list_id}.html",
                 kind="lost", species=species, mode="recipe", recipe=f"recipes/{slug}.yaml", photo="no")
    for slug, list_id, species, name in ((DOG, "03635", "dog", "熊本市（飼い主が探している犬）"),
                                         (CAT, "03636", "cat", "熊本市（飼い主が探している猫）"),
                                         (OTHER, "03637", "mixed", "熊本市（飼い主が探しているその他の動物）"))
}
KIJI = {n: f"{BASE}kiji00{n}/index.html" for n in ("374004", "373934", "373917", "373887")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _cat_pages() -> dict[str, str]:
    pages = {LOST[CAT].url: _fx("w006_city_kumamoto-4_list_20261129.html")}
    for n, url in KIJI.items():
        pages[url] = _fx(f"w006_city_kumamoto-4_kiji00{n}_20261129.html")
    return pages


def _collect(slug: str, pages: dict[str, str], **kw) -> Collected:
    return collect_one(LOST[slug], FakeFetcher(pages, **kw))


def test_registry_no_longer_has_the_three_lost_pages_of_kumamoto_city():
    # 2026-12-24 熊本市の返事で外した（方針 10）。行を戻すには、市の了承が要る
    assert [slug for slug in (DOG, CAT, OTHER) if slug in SOURCES] == []
    assert all(LOST[slug].recipe_path.exists() for slug in (DOG, CAT, OTHER))


def test_the_three_pages_are_not_read_by_any_other_kumamoto_source():
    urls = {norm(LOST[s].url) for s in (DOG, CAT, OTHER)}
    assert len(urls) == 3
    assert not urls & {norm(s.url) for s in SOURCES.values()}
    # 保護中の迷子（-1・-2）は別の一覧（list03612・list03615）。記事の URL も重ならない（探している子は記事の本文が「猫を探しています」）
    assert SOURCES["city_kumamoto-1"].url.endswith("list03612.html") and SOURCES["city_kumamoto-2"].url.endswith("list03615.html")
    # 親の list03634 は 3 ページの合算。確認済みの一覧で excluded にして、discover --pages が毎月拾わないようにする
    known = load_known_pages()[norm(f"{BASE}list03634.html")]
    assert known.status == "excluded" and known.slugs == []


def test_cat_page_reads_five_cats_from_four_articles_including_two_in_one_article():
    c = _collect(CAT, _cat_pages())
    assert c.status == "ok", c.error
    animals = c.result.animals
    assert len(animals) == 5 and len({a["id"] for a in animals}) == 5
    assert {a["source"] for a in animals} == {CAT} and {a["species"] for a in animals} == {"cat"} and {a["kind"] for a in animals} == {"lost"}
    by_color = {a["color"]: a for a in animals}
    # 11/26 の記事は 2 頭（キジ・茶トラ）。写真の先頭は 2 頭で共通の「一緒」の写真なので、頭ごとの写真（その頭の写真の並びの最後）から ID を作る
    kiji, chatora = by_color["キジ"], by_color["茶トラ"]
    assert (kiji["sex"], kiji["age"], kiji["shelter_date"], kiji["location"]) == ("オス", "推定3歳", "令和8年11月20日午後", "熊本市南区八幡11丁目")
    assert (chatora["age"], chatora["shelter_date"]) == ("推定1歳4か月", "令和8年11月21日午後")
    assert kiji["image_url"].endswith("3_74004_525920_up_45iw6hlw.jpg") and chatora["image_url"].endswith("3_74004_525922_up_sg0gnt76.jpg")
    assert "赤い首輪" in kiji["note"] and "鍵尻尾" in kiji["note"] and "シマシマ" in chatora["note"]
    assert kiji["source_url"] == chatora["source_url"] == KIJI["374004"]
    # 種類の欄は「猫」だけ（品種ではない）。品種として出さない
    assert all(a["breed"] is None for a in animals)
    # 体格の欄は空・首輪が「なし」の子も読める
    shiro = by_color["白キジ"]
    assert (shiro["sex"], shiro["location"], shiro["shelter_date"]) == ("不明", "熊本市東区下江津7丁目", "令和8年10月28日") and "顔が大きい" in shiro["note"]
    long = next(a for a in animals if a["color"].startswith("薄茶・白・黒"))
    assert long["sex"] == "オス(去勢済み、耳カットなし)" and long["shelter_date"] == "令和8年5月25日朝"
    assert next(a for a in animals if a["color"] == "茶白")["age"] == "1歳半"


def test_cat_single_article_day_follows_the_script_redirect():
    # 記事が 1 件の日は一覧を出さず、script の location.href で記事へ飛ばす（保護中の迷子と同じ CMS。city_kumamoto-2 の 2026-11-13 の転送ページを借りる）
    detail = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/detail.aspx?c_id=3&id=73813&class_set_id=23&class_id=3615"
    redirect = _fx("w006_city_kumamoto-2_list_redirect_20261113.html")
    assert detail in redirect
    pages = {LOST[CAT].url: redirect, detail: _fx("w006_city_kumamoto-4_kiji00374004_20261129.html")}
    c = _collect(CAT, pages, redirects={detail: KIJI["374004"]})
    assert c.status == "ok", c.error
    assert sorted(a["color"] for a in c.result.animals) == ["キジ", "茶トラ"]


def test_dog_and_other_zero_days_are_zero_only_when_the_frame_is_there():
    for slug, name in ((DOG, "w006_city_kumamoto-3_zero_20261129.html"), (OTHER, "w006_city_kumamoto-5_zero_20261129.html")):
        c = _collect(slug, {LOST[slug].url: _fx(name)})
        assert c.status == "empty" and c.result.animals == [] and c.result.empty_confirmed, slug
        # 枠の見出しが変わった日（ブロック画面・作り替え）は 0 頭にしない
        recipe = Recipe.load(LOST[slug].recipe_path)
        html = _fx(name).replace("classTitle", "classTitleX")
        assert not empty_hits(recipe, [Doc(url=LOST[slug].url, html=html, soup=BeautifulSoup(html, "lxml"))]), slug
        assert _collect(slug, {LOST[slug].url: html}).status == "failed", slug


def test_dog_page_reads_breed_and_species_from_the_registry():
    # 不明犬の 1 頭の日を、不明猫の 1 記事から合成（種類の欄は「柴犬」）。台帳が dog なので種別は犬、種類は品種として出す
    article = _fx("w006_city_kumamoto-4_kiji00373934_20261129.html").replace("<p>猫</p>", "<p>柴犬</p>")
    assert "柴犬" in article
    listing = _fx("w006_city_kumamoto-4_list_20261129.html").replace("不明猫", "不明犬")
    url = LOST[DOG].url
    c = _collect(DOG, {url: listing, **dict.fromkeys(KIJI.values(), article)})
    assert c.status == "ok", c.error
    assert {a["species"] for a in c.result.animals} == {"dog"} and {a["breed"] for a in c.result.animals} == {"柴犬"}


def test_other_animal_page_takes_the_species_from_the_kind_column():
    # 不明動物（犬・猫以外）の日は 1 頭もいない（2026-11-29）。作りは同じなので、不明猫の記事の「種類」を書き換えて合成する
    article = _fx("w006_city_kumamoto-4_kiji00373934_20261129.html").replace("<p>猫</p>", "<p>うさぎ</p>")
    listing = _fx("w006_city_kumamoto-4_list_20261129.html").replace("不明猫", "不明動物（犬・猫以外）")
    url = LOST[OTHER].url
    c = _collect(OTHER, {url: listing, **dict.fromkeys(KIJI.values(), article)})
    assert c.status == "ok", c.error
    assert {a["species"] for a in c.result.animals} == {"other"} and {a["breed"] for a in c.result.animals} == {"うさぎ"}
    assert all(a["kind"] == "lost" for a in c.result.animals)


def test_cat_article_with_two_cats_is_not_read_as_one():
    # 2 頭目の写真の遡りが 1 頭目の写真（同じ記事の前の塊）に届かない。1 頭目の表の前の写真だけが 1 頭目の写真
    c = _collect(CAT, _cat_pages())
    two = [a for a in c.result.animals if a["source_url"] == KIJI["374004"]]
    assert len(two) == 2 and two[0]["image_url"] != two[1]["image_url"]
    assert "525922" not in two[0]["image_url"] and "525920" not in two[1]["image_url"]

