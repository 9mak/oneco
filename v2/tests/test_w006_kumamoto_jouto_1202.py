"""W006 T643 熊本市動物愛護センター「愛護センターからの譲渡」の譲渡犬・譲渡猫の追加（2026-12-02・ネットワークなし）。

12/1 の熊本市の返事: 当センターで譲渡先を募集している動物も紹介してほしい。
- 親の list03629（愛護センターからの譲渡）は 44 件だが、実際の譲渡犬・譲渡猫の全件ではない。記事の分類の違いで、センターの「譲渡犬」の検索結果
  （SearchList.aspx?c_id=3&kbn=jdog 63 件・kbn=jcat 26 件）にあって list03629 に無い子がいる（犬 55 頭・猫 2 頭）。list03629 には「譲渡後（あの子は今）」の記事 12 件も混ざる。
  そこで、犬猫を分けて全件を 10 件ずつのページ送りで出すセンター自身の検索結果ページを読む（JavaScript も POST も不要。GET で 200）。
- 1 頭 = 1 記事（迷子と同じ CMS）。一覧のリンクは detail.aspx で、記事（kijiNNNNNNNN）へ転送される。
- fixture は 2026-12-02 に取得した実ページ（script・style を落とし、本文 #cont_body だけにした）。犬 63 件（7 ページ）・猫 26 件（3 ページ）。
"""

import re
from pathlib import Path

from bs4 import BeautifulSoup
from collector.discover import load_known_pages, norm
from collector.extract import empty_hits
from collector.fetch import FakeFetcher
from collector.recipe import Doc, Recipe
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}

DOG, CAT = "city_kumamoto-6", "city_kumamoto-7"
BASE = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/"
LIST = {DOG: f"{BASE}SearchList.aspx?c_id=3&kbn=jdog", CAT: f"{BASE}SearchList.aspx?c_id=3&kbn=jcat"}
PAGES = {DOG: 7, CAT: 3}
KBN = {DOG: "jdog", CAT: "jcat"}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _site(slug: str) -> tuple[dict[str, str], dict[str, str]]:
    """一覧のページ送り + 記事（detail.aspx → kijiNNNNNNNN の転送）を FakeFetcher 用に組む。"""
    n = slug.split("-")[1]
    pages: dict[str, str] = {}
    redirects: dict[str, str] = {}
    for pg in range(1, PAGES[slug] + 1):
        html = _fx(f"w006_city_kumamoto-{n}_list{pg}_20261202.html")
        pages[LIST[slug] if pg == 1 else f"{LIST[slug]}&pg={pg}"] = html
        soup = BeautifulSoup(html, "lxml")
        for a in soup.select("ul.fukugolist li.loadbox div.kijiTitle a"):
            href = a["href"]
            id_ = re.search(r"[?&]id=(\d+)", href).group(1)
            kiji = f"https://www.city.kumamoto.jp/doubutuaigo/kiji{int(id_) + 300000:08d}/index.html"
            pages[href] = _fx(f"w006_city_kumamoto-{n}_kiji{int(id_) + 300000:08d}_20261202.html")
            redirects[href] = kiji
    return pages, redirects


def _collect(slug: str) -> Collected:
    pages, redirects = _site(slug)
    return collect_one(SOURCES[slug], FakeFetcher(pages, redirects=redirects))


def test_registry_entries():
    for slug, species in ((DOG, "dog"), (CAT, "cat")):
        s = SOURCES[slug]
        assert s.url == LIST[slug]
        assert (s.kind, s.species, s.mode, s.enabled) == ("adoption", species, "recipe", True)
        assert (s.municipality, s.prefecture) == ("熊本市", "熊本県")
        # 電話・所在地は掲載元ページのフッターに書いてあるもの（方針 17）
        assert s.phone == "096-380-2153" and s.address == "〒861-8045 熊本市東区小山2丁目11-1"
        assert s.verified_phone_url == s.verified_address_url == LIST[slug] and s.verified_at
        # 12/1 の返事に譲渡の子の写真の可否が書かれていなかった（迷子の写真の話だけ）ので、市に聞いた（方針 1・【決定 D2】）。
        # 2026-12-24 に熊本市から、写真を載せてよいと返事（test_registry_w006_kumamoto_replies_1224.py）
        assert s.photo == "ok"
        assert s.recipe_path.exists()
    # 迷子（-1・-2）の入口は別（list03612・list03615）。譲渡の入口と重ならない
    others = [s.url for slug, s in SOURCES.items() if slug not in (DOG, CAT)]
    assert LIST[DOG] != LIST[CAT] and not {LIST[DOG], LIST[CAT]} & set(others)


def test_list03629_is_covered_by_the_two_sources():
    known = load_known_pages()[norm("https://www.city.kumamoto.jp/doubutuaigo/list03629.html")]
    assert known.status == "covered" and set(known.slugs) == {DOG, CAT}


def test_dogs_read_all_seven_pages_and_drop_the_decided_one():
    c = _collect(DOG)
    assert c.status == "ok", c.error
    animals = c.result.animals
    # 一覧は 63 件（7 ページ）。うち 1 頭（しじみ）は「新しい飼い主さんが決まりました」なので載せない（方針 21）
    assert len(animals) == 62 and len({a["id"] for a in animals}) == 62
    assert {a["source"] for a in animals} == {DOG} and {a["species"] for a in animals} == {"dog"} and {a["kind"] for a in animals} == {"adoption"}
    assert "しじみ" not in {a["name"] for a in animals}
    assert all(a["source_url"].startswith("https://www.city.kumamoto.jp/doubutuaigo/kiji") for a in animals)
    assert all(a["name"] and "トライアル" not in a["name"] and "決まりました" not in a["name"] for a in animals)


def test_dog_fields_and_trial_state():
    animals = {a["name"]: a for a in _collect(DOG).result.animals}
    sosuke = animals["草助(そうすけ)"]
    # 「トライアル中です。(草助(そうすけ))」: 名前は見出しから状態の語を除いた「草助(そうすけ)」。トライアル中は note に出す（2026-10-07 方針。前例 city_tottori-2）
    # 写真の alt は名前でない子がいる（「中型」「パイン」）ので名前に使わない
    assert (sosuke["breed"], sosuke["sex"], sosuke["age"], sosuke["size"]) == ("雑種", "オス", "10歳(2026年)", "中")
    assert {"陣(じん)", "ペークル", "つな", "ベルガー", "みそじー"} <= set(animals) and "中型" not in animals
    assert sosuke["note"].startswith("トライアル中") and "去勢手術が必要です。" in sosuke["note"]
    assert sosuke["source_url"] == "https://www.city.kumamoto.jp/doubutuaigo/kiji00364460/index.html"
    # トライアル中でない子の note にはトライアルの語が無い
    assert "トライアル" not in animals["レイン"]["note"]
    assert (animals["レイン"]["breed"], animals["レイン"]["sex"]) == ("シーズー系", "オス(去勢済)")
    trial = {n for n, a in animals.items() if "トライアル" in (a["note"] or "")}
    assert trial == {"つな", "ベルガー", "草助(そうすけ)"}


def test_cats_read_all_three_pages_with_trial_notes():
    c = _collect(CAT)
    assert c.status == "ok", c.error
    animals = c.result.animals
    assert len(animals) == 26 and len({a["id"] for a in animals}) == 26
    assert {a["source"] for a in animals} == {CAT} and {a["species"] for a in animals} == {"cat"} and {a["kind"] for a in animals} == {"adoption"}
    by_name = {a["name"]: a for a in animals}
    tetsuko, kurebo = by_name["てつこ"], by_name["クレボ"]
    assert (tetsuko["sex"], tetsuko["age"]) == ("メス", "1ー2歳")
    assert tetsuko["note"].startswith("トライアル中(~12/8)")   # 掲載元は全角のかっこと「～」。取り込みで半角にそろう
    assert kurebo["note"].startswith("トライアル中 11/28まで")
    assert {n for n, a in by_name.items() if "トライアル" in (a["note"] or "")} == {"クレボ", "てつこ"}
    # 子猫（キョロ・ふみ）は list03629 には無いが、センターの譲渡猫の検索結果にはいる
    assert {"キョロ", "ふみ"} <= set(by_name)


def test_notes_do_not_double_the_period():
    # 備考が「…必要です。」で終わる子に、次の項目を「。」でつなぐと「。。」になっていた（12/2 reviewer minor。タフ・キョロ・ふみ・草助）
    for slug in (DOG, CAT):
        notes = [a["note"] for a in _collect(slug).result.animals if a.get("note")]
        assert notes and not [n for n in notes if "。。" in n], slug


def test_ids_come_from_the_photo_and_do_not_move_when_a_cat_leaves_the_list():
    pages, redirects = _site(CAT)
    a = {x["name"]: x["id"] for x in collect_one(SOURCES[CAT], FakeFetcher(pages, redirects=redirects)).result.animals}
    # 先頭の子（てつこ）が譲渡されて一覧から消え、ほかの子がページ境界をまたいで繰り上がっても、残った子の ID は変わらない
    html = pages[LIST[CAT]]
    first, second = html.index('<li class="loadbox'), html.index('<li class="loadbox', html.index('<li class="loadbox') + 1)
    pages[LIST[CAT]] = html[:first] + html[second:]
    b = {x["name"]: x["id"] for x in collect_one(SOURCES[CAT], FakeFetcher(pages, redirects=redirects)).result.animals}
    assert "てつこ" in a and "てつこ" not in b
    assert {k: v for k, v in a.items() if k != "てつこ"} == b
    # ID は写真から作る（写真の無い子の記事は無い。本文の写真の 1 枚目）。写真の URL が変わらない限り同じ
    assert len(set(a.values())) == len(a) == 26


def test_zero_day_needs_the_no_data_message_and_the_frame():
    # 検索結果が 0 件の日の文言は実物で確かめた（ページ送りの範囲外 pg=4 に出る「データがありません。」。0 頭の日はこれが 1 ページ目に出る作り）。子のいる日には出ない
    nodata = _fx("w006_city_kumamoto-7_nodata_20261202.html")
    for slug in (DOG, CAT):
        c = collect_one(SOURCES[slug], FakeFetcher({LIST[slug]: nodata}))
        assert c.status == "empty" and c.result.animals == [] and c.result.empty_confirmed, slug
        recipe = Recipe.load(SOURCES[slug].recipe_path)
        live = _fx("w006_city_kumamoto-7_list1_20261202.html")
        assert not empty_hits(recipe, [Doc(url=LIST[slug], html=live, soup=BeautifulSoup(live, "lxml"))]), slug
    # 文言が無く子もいない日（ブロック画面・作り替え）は 0 頭にしない
    blocked = "<html><body><div id=\"cont_body\"><p>アクセスが集中しています</p></div></body></html>"
    c = collect_one(SOURCES[CAT], FakeFetcher({LIST[CAT]: blocked}))
    assert c.status == "failed"


def test_a_missing_page_in_the_middle_is_not_read_as_fewer_animals():
    pages, redirects = _site(DOG)
    del pages[f"{LIST[DOG]}&pg=4"]
    c = collect_one(SOURCES[DOG], FakeFetcher(pages, redirects=redirects))
    assert c.status == "failed"
