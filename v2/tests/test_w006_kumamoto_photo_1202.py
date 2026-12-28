"""W006 熊本市の迷子（city_kumamoto-1・-2）の写真を子ごとに出し分ける（2026-12-02・ネットワークなし）。

12/1 の返事（熊本市動物愛護センター）: 迷子の情報には、センターで収容している動物と一般の方が保護している動物が混ざる。
一般の方が保護している動物は写真を控えてほしい。センターが収容している動物だけ写真を含めて載せることは可能。
【決定 D1】子ごとに出し分ける。記事の本文に「センターで保護しています」がある子だけ写真を出す（許すものを数える）。

- レシピの `image_if_text`（汎用。熊本市専用の分岐はコードに無い）: 行の文にこの文のどれかがある子だけ写真を出す。
- 写真を出さない子も ID は今までどおり写真の URL から作る。収集の結果に image_url を残さず、「写真は止めている」の印（photo_withheld）を付ける。
- 2026-12-27: 12/25 の市の返事で、「市民の方が保護しています」の子は写真だけでなく子ごと載せなくなった（test_w006_kumamoto_shimin_1227.py）。
  写真だけを止めるのは、どちらの文も無い子（書き方が変わった子）になったので、市民の記事の文を消した形で確かめる。
- fixture は 2026-12-02 の実ページ（script・style を落とした。センターの記事 kiji00374061 ほか）。市民の記事は、作りだけ実ページのままの架空の記事。
  電話・メールは市の代表のもの。
"""

import importlib.util
import re
from pathlib import Path

import yaml
from collector.ai_repair import check_recipe_change
from collector.fetch import FakeFetcher
from collector.recipe import Recipe
from collector.recipe_schema import validate_recipe_dict
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
BASE = "https://www.city.kumamoto.jp/doubutuaigo/"
DOG, CAT = "city_kumamoto-1", "city_kumamoto-2"
CENTER = "センターで保護しています"
CITIZEN = "市民の方が保護しています"
CAT_DETAIL = "https://www.city.kumamoto.jp/dynamic/doubutuaigo/hpkiji/pub/detail.aspx?c_id=3&id=99001&class_set_id=23&class_id=3615"
CAT_ARTICLE = "w006_city_kumamoto-2_fictional_photo_20261202.html"

# 変更前（写真を全部出していた main）の 12/2 の ID。写真の URL から作る ID は、写真を出さなくなっても変わらない
IDS = {"374061": "ab237e80cf8e", "374060": "9f0f48b6c225", "373906": "8c1cd20cae25"}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _dog_pages(**overrides: str) -> dict[str, str]:
    pages = {SOURCES[DOG].url: _fx("w006_city_kumamoto-1_list_20261202.html")}
    for n in ("374061", "374060", "373906"):
        pages[f"{BASE}kiji00{n}/index.html"] = _fx(f"w006_city_kumamoto-1_kiji00{n}_20261202.html")
    for n, html in overrides.items():
        pages[f"{BASE}kiji00{n}/index.html"] = html
    return pages


def _dogs(**overrides: str) -> dict[str, dict]:
    c = collect_one(SOURCES[DOG], FakeFetcher(_dog_pages(**overrides)))
    assert c.status == "ok", c.error
    return {a["source_url"].split("kiji00")[1][:6]: a for a in c.result.animals}


def _cat(sentence: str = "") -> dict:
    """写真のある猫の記事を、市民の文を sentence に替えて読む（既定は、どちらの文も無い形）。"""
    pages = {SOURCES[CAT].url: _fx("w006_city_kumamoto-2_list_redirect_20261202.html"),
             CAT_DETAIL: _fx(CAT_ARTICLE).replace(CITIZEN, sentence)}
    c = collect_one(SOURCES[CAT], FakeFetcher(pages, {CAT_DETAIL: f"{BASE}kiji00399001/index.html"}))
    assert c.status == "ok", c.error
    (a,) = c.result.animals
    return a


def test_fixtures_have_the_two_sentences_and_no_private_contact():
    assert CENTER in _fx("w006_city_kumamoto-1_kiji00374061_20261202.html")
    assert CITIZEN in _fx(CAT_ARTICLE)
    for name in FIX.glob("w006_city_kumamoto-[12]_*_20261202.html"):
        text = name.read_text(encoding="utf-8")
        assert not re.search(r"0[5789]0[-‐ー\s]?\d{4}[-‐ー\s]?\d{4}", text), name.name   # 携帯・IP 電話
        assert set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)) <= {"doubutsuaigo@city.kumamoto.lg.jp"}, name.name
        assert set(re.findall(r"0\d{1,3}-\d{2,4}-\d{4}", text)) <= {"096-380-2153", "096-380-2185"}, name.name


def test_center_articles_show_the_photo():
    dogs = _dogs()
    assert len(dogs) == 3
    for n, a in dogs.items():
        assert a["image_url"] and a["image_url"].startswith(f"{BASE}kiji00{n}/"), n
        assert not a.get("photo_withheld"), n


def test_article_with_neither_sentence_has_no_photo_and_is_marked_withheld():
    a = _cat()
    assert a["image_url"] is None
    assert a["photo_withheld"] is True
    # 写真以外の項目は載る（保護しているのが市民の方かどうか分からない子は、文字の情報とリンクだけを出す）
    assert (a["species"], a["sex"], a["shelter_date"], a["location"]) == ("cat", "メス", "2026年1月1日", "熊本市見本区架空町1番地")


def test_article_without_the_sentence_fails_closed():
    html = _fx("w006_city_kumamoto-1_kiji00374061_20261202.html")
    assert CENTER in html   # 本文のほか meta などにも出る。全部置き換えて確かめる
    a = _dogs(**{"374061": html.replace(CENTER, "")})["374061"]
    assert a["image_url"] is None and a["photo_withheld"] is True
    # 言い方が変わった日（「センターが保護しています」）も出さない
    a = _dogs(**{"374061": html.replace(CENTER, "センターが保護しています")})["374061"]
    assert a["image_url"] is None and a["photo_withheld"] is True
    # 市民の文が付いた子は、写真だけでなく子ごと載せない（2026-12-25 の市の返事）
    assert set(_dogs(**{"374061": html.replace(CENTER, CITIZEN)})) == {"374060", "373906"}
    # 隣の子は出る（子ごとに決まる）
    others = _dogs(**{"374061": html.replace(CENTER, "")})
    assert others["374060"]["image_url"] and others["373906"]["image_url"]


def test_ids_do_not_change_when_the_photo_is_withheld():
    dogs = _dogs()
    assert {n: a["id"] for n, a in dogs.items()} == {n: IDS[n] for n in ("374061", "374060", "373906")}
    html = _fx("w006_city_kumamoto-1_kiji00374061_20261202.html").replace(CENTER, "")
    assert _dogs(**{"374061": html})["374061"]["id"] == IDS["374061"]
    shown = _cat(CENTER)
    assert shown["image_url"] and _cat()["id"] == shown["id"]


def test_withheld_child_is_still_an_animal_when_it_has_no_other_key():
    """写真しか手がかりが無い行でも、写真を止めた理由で動物から落とさない（採否は写真を見つけたかで決める）。"""
    html = _fx("w006_city_kumamoto-1_kiji00374061_20261202.html").replace(CENTER, "")
    assert "374061" in _dogs(**{"374061": html})


def test_published_files_have_no_photo_of_withheld_children(tmp_path: Path):
    spec = importlib.util.spec_from_file_location("oneco_site_build_k1", ROOT / "site" / "build.py")
    build = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(build)
    a = _cat()
    dog = _dogs()["374061"]
    data = {"date": "2026-12-02", "animals": [a, dog], "sources": [
        {"slug": DOG, "name": "熊本市（迷子犬一覧）", "municipality": "熊本市", "prefecture": "熊本県", "kind": "stray", "photo": "ok", "status": "ok"},
        {"slug": CAT, "name": "熊本市（迷子猫一覧）", "municipality": "熊本市", "prefecture": "熊本県", "kind": "stray", "photo": "ok", "status": "ok"}]}
    out = tmp_path / "site"
    build.build_site(data, {"site_name": "oneco", "base_url": "https://oneco.pages.dev", "affiliate": []}, out)
    assert a["image_url"] is None and dog["image_url"]
    files = {p: p.read_text(encoding="utf-8") for p in out.rglob("*") if p.suffix in (".html", ".json", ".xml", ".txt")}
    assert dog["image_url"] in files[out / "animals" / dog["id"] / "index.html"]   # 出してよい子の写真は出る
    photo = "3_99001_2_up_fictional2.jpg"
    assert _cat(CENTER)["image_url"].endswith(photo)   # 止めなければ、この写真が出る
    assert [p for p, text in files.items() if photo in text] == []
    # 出さない子の個体ページ: ほかの止めている子と同じ枠（写真は自治体のページでご確認ください）と「自治体のページで写真を見る」ボタン
    page = (out / "animals" / a["id"] / "index.html").read_text(encoding="utf-8")
    assert "写真は自治体のページでご確認ください" in page
    assert "自治体のページで写真を見る" in page and a["source_url"] in page
    assert photo not in page
    # 出す子は写真が出る
    assert dog["image_url"] in (out / "animals" / dog["id"] / "index.html").read_text(encoding="utf-8")
    # 一覧にも写真の URL は出ない
    assert photo not in (out / "pref" / "熊本県" / "index.html").read_text(encoding="utf-8")


def test_registry_ok_with_basis_and_other_kumamoto_pages_unchanged():
    raw = {s["slug"]: s for s in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
    for slug in (DOG, CAT):
        s = raw[slug]
        assert s["photo"] == "ok"
        note = str(s["note"])
        assert "2026-12-01" in note and "センターで保護している子だけ写真を出す" in note and "記事の文で判定" in note
        assert yaml.safe_load((ROOT / s["recipe"]).read_text(encoding="utf-8"))["image_if_text"] == [CENTER]
    # 飼い主さんが探しています（-3〜-5）は、2026-12-24 の市の返事（写真・文字・リンクとも載せない）で台帳から外した
    assert not {"city_kumamoto-3", "city_kumamoto-4", "city_kumamoto-5"} & set(raw)


def test_recipe_key_is_generic_and_validated():
    r = Recipe.from_dict({"rows": "body", "image_if_text": ["A"]})
    assert r.image_if_text == ["A"]
    assert Recipe.from_dict({"rows": "body", "image_if_text": "A"}).image_if_text == ["A"]   # 文字列 1 つでもよい（empty_text と同じ）
    url = "https://www.city.kumamoto.jp/doubutuaigo/list03612.html"
    raw = yaml.safe_load((ROOT / "recipes" / "city_kumamoto-1.yaml").read_text(encoding="utf-8"))
    assert validate_recipe_dict(raw, url) == []
    assert validate_recipe_dict({**raw, "image_if_text": [1]}, url)
    assert validate_recipe_dict({**raw, "image_if_text": [""]}, url)   # 空の文はどの行にも含まれ、全部の子に写真を出してしまう
    assert validate_recipe_dict({**raw, "image_if_text": []}, url)
    assert "image_if_text" in (ROOT / "docs" / "RECIPE.md").read_text(encoding="utf-8")


def test_ai_repair_cannot_remove_or_widen_the_photo_condition():
    old = {"rows": "body", "image_if_text": [CENTER]}
    assert check_recipe_change(old, {"rows": "body", "image_if_text": [CENTER]}) == []
    assert check_recipe_change(old, {"rows": "body"})   # 消すと全部の子に写真が出る
    assert check_recipe_change(old, {"rows": "body", "image_if_text": []})
    assert check_recipe_change(old, {"rows": "body", "image_if_text": [CENTER, "保護しています"]})   # 広げる
    assert check_recipe_change({"rows": "body"}, {"rows": "body"}) == []
