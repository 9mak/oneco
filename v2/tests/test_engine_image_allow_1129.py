"""image.allow: 写真の URL が「ゴミ画像」の判定（collector.recipe._JUNK_IMAGE）に当たっても、allow に書いた形の URL は写真として使う。

三重県の県のサイト（pref.mie.lg.jp）は、動物の写真を /common/content/<番号>.jpg に置く。ゴミ画像の判定は /common/（サイト共通の部品）を捨てるので、
三重県動物愛護推進センター（あすまいる）の譲渡の 3 ページ（pref_mie-1〜3）は、動物の写真が取れず、管理番号も収容日も個体ページも無い行が
「動物でない行」として全部捨てられた。レシピごとに allow で、その写真の置き場だけを通す。ネットワークなし。
"""

from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe, extract_rows, image_url
from collector.recipe_schema import validate_recipe_dict
from collector.registry import Source

HTML = """<div class="center-body"><div class="section-image"><p><img alt="左寄せパターン" src="/common/content/001284110.jpg"></p>
<p class="section-image-caption">ジョニー</p></div></div>
<div class="center-body"><div class="section-image"><p><img alt="ロゴ" src="/common/images/logo.png"></p>
<p class="section-image-caption">ロゴだけの枠</p></div></div>"""


def _doc() -> Doc:
    return Doc(url="http://x.jp/ASMILE/dog.htm", html=HTML, soup=BeautifulSoup(HTML, "lxml"))


def _recipe(image: dict | str) -> Recipe:
    return Recipe.from_dict(
        {
            "rows": "div.center-body",
            "image": image,
            "fields": {"name": {"selector": "p.section-image-caption"}},
        }
    )


def _src() -> Source:
    return Source(
        slug="t",
        name="t",
        municipality="t",
        prefecture="三重県",
        url="http://x.jp/ASMILE/dog.htm",
        kind="adoption",
        species="dog",
    )


def test_common_path_photo_is_dropped_as_junk_by_default() -> None:
    recipe = _recipe({"selector": "div.section-image img@src"})
    rows = extract_rows(recipe, _doc())
    assert image_url(recipe, rows[0]) == (None, None)
    res = build(_src(), recipe, [_doc()])
    assert res.animals == [] and len(res.dropped) == 2  # 写真が無く、番号も日付も無い行は動物でない


def test_allow_lets_the_listed_photo_path_through() -> None:
    recipe = _recipe({"selector": "div.section-image img@src", "allow": ["^/common/content/"]})
    rows = extract_rows(recipe, _doc())
    assert image_url(recipe, rows[0]) == (
        "http://x.jp/common/content/001284110.jpg",
        "/common/content/001284110.jpg",
    )


def test_allow_does_not_open_the_other_common_images() -> None:
    recipe = _recipe({"selector": "div.section-image img@src", "allow": ["^/common/content/"]})
    rows = extract_rows(recipe, _doc())
    assert image_url(recipe, rows[1]) == (None, None)  # /common/images/logo.png は通さない
    res = build(_src(), recipe, [_doc()])
    assert [a["name"] for a in res.animals] == ["ジョニー"] and [
        "ロゴだけの枠" in d.text for d in res.dropped
    ] == [True]


def test_allow_does_not_override_exclude() -> None:
    recipe = _recipe(
        {
            "selector": "div.section-image img@src",
            "allow": ["^/common/content/"],
            "exclude": ["001284110"],
        }
    )
    assert image_url(recipe, extract_rows(recipe, _doc())[0]) == (None, None)


def test_schema_accepts_allow_as_a_string_list_and_rejects_a_mapping() -> None:
    base = {"rows": "div.center-body", "fields": {"name": {"selector": "p"}}}
    assert (
        validate_recipe_dict(
            {**base, "image": {"selector": "img@src", "allow": ["^/common/content/"]}},
            "http://x.jp/",
        )
        == []
    )
    assert (
        validate_recipe_dict(
            {**base, "image": {"selector": "img@src", "allow": {"a": 1}}}, "http://x.jp/"
        )
        != []
    )
