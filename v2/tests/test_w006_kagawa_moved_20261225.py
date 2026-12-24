"""W006 香川県のホームページの作り替え（12/23 の収集の時点で、台帳の旧 URL は 301 で移転先へ移っていた）。ネットワークには出ない。

12/23・12/24 の収集で sanuki_kagawa・pref_kagawa_pdf-2・pref_kagawa_pdf-3 が「0 頭で empty_text も無い」（failed）、
pref_kagawa_html-3 が ok（1 頭）から empty になった（子が載っているのに 0 頭）。
- PDF の置き場が /documents/<番号>/ から /_res/projects/default_project/_page_/001/004/<ページ ID の下 3 桁>/ に変わり、
  pdf_links のセレクタが 1 本も当たらなくなった（中讃は SNS 運用ポリシーの PDF も同じ置き場に入った）
- 迷い犬・迷い猫の一覧（西讃）は 1 頭の始まりが p > strong「個体管理番号」から h3「個体管理番号2640168」に変わり、
  写真の置き場も /images/6281/ から移ったので、0 頭の根拠（empty_absent）が子のいる日に成り立った
- 中讃の一覧は、0 頭の根拠を効かなくしていた遺棄・虐待防止の画像（/images/374/ikigyakutai.png）の置き場が移り、
  0 頭の日の根拠が empty_text から empty_absent に替わった（子のいる日も 0 頭に見える穴）。0 頭の日は文が出るので、
  empty_absent を外して文（empty_text）だけで決める
fixture は 12/25 に取った移転先の実ページから script と style を落としたもの（12/24 に取ったページと同じ中身）。
名前に「合成」と書いた試験は、そこから作ったまだ実物の無い日（東讃の PDF がある日・中讃の子のいる日・西讃の 0 頭の日など）。
"""

from pathlib import Path
from urllib.parse import urljoin

import pytest
from bs4 import BeautifulSoup
from collector.fetch import FakeFetcher
from collector.recipe import Recipe, parse_sel
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}

H = "https://www.pref.kagawa.lg.jp"
NEW_URL = {
    "pref_kagawa_pdf-1": H + "/kenko/eisei/1022076/1004103/1004105.html",
    "pref_kagawa_pdf-2": H + "/kenko/eisei/1022076/1004148/1004151.html",
    "pref_kagawa_pdf-3": H + "/kenko/eisei/1022076/1004198/1004201.html",
    "pref_kagawa_pdf-4": H + "/kenko/hokenfukushi/1004225/1004239/1004240.html",
    "sanuki_kagawa": H + "/kenko/eisei/1022076/1004419/1004420/index.html",
    "pref_kagawa_html-2": H + "/kenko/eisei/1022076/1004148/1004150.html",
    "pref_kagawa_html-3": H + "/kenko/eisei/1022076/1004198/1004200.html",
}
OLD_PATHS = (
    "/tosanhoken/tosanhoken/animal/sjiaen191105113550.html",
    "/chusanhoken/chusanhoken/inu-neko/s058kw191105221746.html",
    "/seisanhoken/seisanhoken/doubutuaigo/sqvuo1191030100247.html",
    "/shozu/hoken/syuuyou_info.html",
    "/s-doubutuaigo/sanukidouaicenter/jyouto/s04u6e190311095146.html",
    "/chusanhoken/chusanhoken/inu-neko/maigo_info.html",
    "/seisanhoken/seisanhoken/doubutuaigo/maigo_info.html",
)
WITH_ADDRESS = ("pref_kagawa_html-2", "pref_kagawa_html-3")
RES = H + "/_res/projects/default_project/_page_/001/004/"


def _fx(slug: str) -> str:
    return (FIX / f"w006_{slug}_moved_20261225.html").read_text(encoding="utf-8")


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


def _collect(slug: str, html: str) -> Collected:
    return collect_one(SOURCES[slug], FakeFetcher({SOURCES[slug].url: html}))


def _pdf_links(slug: str, html: str) -> list[str]:
    """レシピの pdf_links を入口の文書に当て、エンジンと同じに移転先の URL を基準に絶対 URL にする。"""
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    (step,) = [s for s in recipe.steps if "pdf_links" in s]
    sel, attr = parse_sel(step["pdf_links"])
    soup = BeautifulSoup(html, "lxml")
    return [urljoin(NEW_URL[slug], el[attr].strip()) for el in soup.select(sel)]


# --- 台帳 ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("slug", list(NEW_URL))
def test_url_and_contacts_follow_the_301(slug: str) -> None:
    s = SOURCES[slug]
    assert s.url == NEW_URL[slug]
    assert s.verified_phone_url == NEW_URL[slug]   # 電話は移転先のページ自身に載っている（12/25 に確かめた）
    assert s.verified_address_url == (NEW_URL[slug] if slug in WITH_ADDRESS else None)
    assert s.verified_at == "2026-12-25"
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "ok")


def test_no_old_kagawa_url_left_in_the_url_fields() -> None:
    for s in SOURCES.values():
        for url in (s.url, s.verified_phone_url, s.verified_address_url):
            assert not any(old in (url or "") for old in OLD_PATHS), (s.slug, url)


# --- PDF の掲載元（入口ページの PDF リンク） ------------------------------------------------------------------------
@pytest.mark.parametrize(("slug", "want"), [
    ("pref_kagawa_pdf-2", [RES + "151/r8-12-22.pdf"]),   # 同じ置き場の SNS 運用ポリシー（account_policy）2 本は辿らない
    ("pref_kagawa_pdf-3", [RES + "201/20261221.pdf"]),
    ("sanuki_kagawa", [RES + "420/1222dog.pdf", RES + "420/1222cat.pdf", RES + "420/micro.pdf"]),   # micro.pdf は動物の無い案内（今までどおり）
])
def test_moved_page_pdf_links_are_found(slug: str, want: list[str]) -> None:
    assert _pdf_links(slug, _fx(slug)) == want


def test_tosan_pdf_in_its_page_folder_is_found_synthetic() -> None:
    """合成: 東讃は 12/24・12/25 に収容が無く PDF リンクが無い。ほかの所と同じくページ ID（1004105）の置き場に PDF が載る日を作る。"""
    link = '<ul class="objectlink"><li class="pdf"><a href="../../../../_res/projects/default_project/_page_/001/004/105/r8-12-25.pdf">収容動物情報 （PDF 800.0 KB）</a></li></ul>'
    html = _swap(_fx("pref_kagawa_pdf-1"), "<p>現在、収容動物情報はありません。</p>", link)
    assert _pdf_links("pref_kagawa_pdf-1", html) == [RES + "105/r8-12-25.pdf"]


@pytest.mark.parametrize("slug", ["pref_kagawa_pdf-1", "pref_kagawa_pdf-4"])
def test_moved_page_without_pdf_is_zero_by_the_sentence(slug: str) -> None:
    html = _fx(slug)
    assert "現在、収容動物情報はありません。" in html
    c = _collect(slug, html)
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


# --- 西讃 迷い犬・迷い猫の情報（pref_kagawa_html-3） ---------------------------------------------------------------
SEI = "pref_kagawa_html-3"
SEI_DOG = "<h3>個体管理番号2640168</h3>"


def test_seisan_moved_page_reads_the_dog() -> None:
    c = _collect(SEI, _fx(SEI))
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None
    (a,) = c.result.animals
    assert (a["management_no"], a["species"], a["shelter_date"], a["location"], a["breed"], a["sex"], a["size"], a["age"]) == (
        "2640168", "dog", "令和8年11月30日", "観音寺市大野原町大野原", "雑種", "メス", "中", "2~6歳")
    assert a["image_url"] == RES + "200/2640168-1.jpg"


def test_seisan_moved_page_with_unreadable_rows_is_not_zero() -> None:
    # test_w006_gaps2_a3_20261117.py の test_kagawa_structure_change_is_not_zero と同じ歯止めを移転先のページで:
    # 1 頭の始まりがまた変わって行が読めない日も、移転先の置き場の写真があれば 0 頭と決めない（failed で通知される）
    html = _swap(_fx(SEI), "個体管理番号", "管理番号")
    c = _collect(SEI, html)
    assert c.status == "failed", (c.status, c.error)


def test_seisan_moved_zero_day_is_zero_synthetic() -> None:
    """合成: 子のいない日。1 頭分（h3 から写真の p まで）を外すと、枠（一覧の h2）だけが残り 0 頭（empty_absent）。"""
    html = _fx(SEI)
    start = html.index(SEI_DOG)
    end = html.index("<h2>西讃保健所以外で保護されている迷い犬・迷い猫の情報</h2>")
    c = _collect(SEI, html[:start] + html[end:])
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_absent"


# --- 中讃 迷い犬・迷い猫の情報（pref_kagawa_html-2） ---------------------------------------------------------------
CHU = "pref_kagawa_html-2"
CHU_ZERO = "<h3>現在、情報はありません。</h3>"
CHU_DOG_HEAD = "<h3>個体管理番号2630400</h3>"
CHU_DOG_PHOTO = (
    "<figure class=\"imageleft\"><img alt=\"写真：迷い犬　個体管理番号2630400\" "
    "src=\"../../../../_res/projects/default_project/_page_/001/004/150/2630400-1.jpg\"/></figure>"
)
# 合成: 中讃の子のいる日の作りはまだ見ていない。西讃の移転先と同じ h3 → ul → 写真の作りで、項目名は中讃の旧ページ（h5 の版）のもの
CHU_DOG = (
    CHU_DOG_HEAD + "<ul><li>保健所収容日：令和8年12月20日</li><li>保護された場所：丸亀市土器町東</li>"
    "<li>動物の種類：犬</li><li>品種：雑種</li><li>毛色：茶</li><li>性別：オス</li><li>年齢：3歳くらい</li>"
    "<li>その他の特徴：赤い首輪</li></ul>" + CHU_DOG_PHOTO
)
CHU_DOG_UNREADABLE = CHU_DOG.replace(CHU_DOG_HEAD, "<p><strong>管理番号2630400</strong></p>")   # 1 頭の始まりが推定と違う日


def _without_poster(html: str) -> str:
    """合成: いつも出ている遺棄・虐待防止の画像（移転先 /_page_/001/004/150/ikigyakutai.png）がページから消えた日。"""
    soup = BeautifulSoup(html, "lxml")
    (img,) = soup.select("img[src$='/ikigyakutai.png']")
    img.decompose()
    return str(soup)


def test_chusan_moved_zero_day_is_zero_by_the_sentence_not_by_absence() -> None:
    # 0 頭の根拠は文（empty_text）だけ。empty_absent は外した（画像の有無で 0 頭を決めない）
    c = _collect(CHU, _fx(CHU))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


def test_chusan_moved_zero_day_without_the_poster_is_still_zero_by_the_sentence_synthetic() -> None:
    c = _collect(CHU, _without_poster(_fx(CHU)))
    assert c.status == "empty", (c.status, c.error)
    assert c.result is not None and c.result.empty_evidence == "empty_text"


def test_chusan_moved_day_with_a_dog_is_read_synthetic() -> None:
    c = _collect(CHU, _swap(_fx(CHU), CHU_ZERO, CHU_DOG))
    assert c.status == "ok", (c.status, c.error)
    assert c.result is not None
    (a,) = c.result.animals
    assert (a["management_no"], a["species"], a["breed"], a["color"], a["sex"], a["age"]) == ("2630400", "dog", "雑種", "茶", "オス", "3歳くらい")
    assert a["image_url"] == RES + "150/2630400-1.jpg"


def test_chusan_moved_day_with_an_unreadable_dog_is_not_zero_synthetic() -> None:
    # 子の作りが推定と違って行が読めない日も、0 頭にせず failed で通知される（子のいる日に 0 頭と出さない）
    c = _collect(CHU, _swap(_fx(CHU), CHU_ZERO, CHU_DOG_UNREADABLE))
    assert c.status == "failed", (c.status, c.error)


def test_chusan_page_without_the_poster_and_with_an_unreadable_dog_is_not_zero_synthetic() -> None:
    # 画像が消え、同じ日に子の作りも読めず、子の写真も置き場に無い日。画像の有無で 0 頭を決めていると、子がいるのに 0 頭と出る
    html = _without_poster(_swap(_fx(CHU), CHU_ZERO, CHU_DOG_UNREADABLE.replace(CHU_DOG_PHOTO, "")))
    assert "2630400" in html and "ikigyakutai" not in html
    c = _collect(CHU, html)
    assert c.status == "failed", (c.status, c.error)
