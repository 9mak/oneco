"""埼玉県 譲渡用成犬を本所と南支所の 2 行に分けた確認（ネットワークなし。HTML は作り物）。

同じページに本所（熊谷市）と南支所（さいたま市桜区）の犬が節（h2）で並ぶ。台帳は施設ごとの 2 行にして、
節の見出しで犬を振り分ける（管理番号の「南」や「問合せ先」の欄では分けない）。
"""

from pathlib import Path

from bs4 import BeautifulSoup
from collector.extract import build
from collector.recipe import Doc, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
HONSHO, MINAMI = "pref_saitama_joto_inu", "pref_saitama_joto_inu_minami"
H2_HONSHO = "動物指導センター 本所（熊谷市）の譲渡用成犬情報（電話：048-536-2465）"
H2_MINAMI = "動物指導センター南支所（さいたま市桜区）の譲渡用成犬情報（電話：048-855-0484）"
ASK_HONSHO = "動物指導センター本所 指導課（熊谷市板井123、電話：048-536-2465）"
ASK_MINAMI = "動物指導センター南支所（さいたま市桜区在家473、電話：048-855-0484）"


def _sources():
    return {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _run(slug: str, html: str):
    src = _sources()[slug]
    recipe = Recipe.load(ROOT / "recipes" / f"{slug}.yaml")
    return build(src, recipe, [Doc(url=src.url, html=html, soup=BeautifulSoup(html, "lxml"))])


def _dog(name: str, no: str, ask: str | None, mark: str = "飼い主さん募集中です！", n: int = 1) -> str:
    rows = [("管理番号", no), ("掲載開始日", "令和8年8月4日"), ("種類", "雑種"), ("性別", "オス"), ("毛色", "茶"), ("推定年齢", "5歳"), ("その他", "元気です")]
    if ask:
        rows.append(("問合せ先", ask))
    tr = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    return f'<h3>{name} <span>{mark}</span></h3><p><img src="/images/1/{no}-{n}.jpg"></p><table border="1"><tbody>{tr}</tbody></table>'


def _page(honsho: list[str], minami: list[str]) -> str:
    return ('<div id="tmp_contents"><h1>飼い主さん募集中です！</h1><h2>新着情報</h2><p>2026年12月1日更新</p>'
            f"<h2>{H2_HONSHO}</h2>{''.join(honsho)}<h2>{H2_MINAMI}</h2>{''.join(minami)}"
            '<h2>問合せ・申し込み</h2><p>本所 048-536-2465 南支所 048-855-0484</p></div>')


H_DOGS = [_dog("ももたろう", "D2026-09", ASK_HONSHO, n=1), _dog("マップ", "D2026-11", ASK_HONSHO, n=2)]
M_DOGS = [_dog("もっくん", "南D2026-02", ASK_MINAMI, n=3), _dog("テト", "D2026-04", None, n=4)]


def _nos(res) -> list[str]:
    return [a["management_no"] for a in res.animals]


def test_each_office_row_reads_only_its_own_section():
    html = _page(H_DOGS, M_DOGS)
    assert _nos(_run(HONSHO, html)) == ["D2026-09", "D2026-11"]
    assert _nos(_run(MINAMI, html)) == ["南D2026-02", "D2026-04"]


def test_no_dog_is_read_by_both_rows():
    html = _page([*H_DOGS, _dog("ひとり", "D2026-30", None, n=5)], [*M_DOGS, _dog("ふたり", "D2026-31", ASK_HONSHO, n=6)])
    a, b = _nos(_run(HONSHO, html)), _nos(_run(MINAMI, html))
    assert not set(a) & set(b)
    assert sorted(a + b) == sorted(["D2026-09", "D2026-11", "D2026-30", "南D2026-02", "D2026-04", "D2026-31"])


def test_south_dog_without_an_inquiry_row_or_a_minami_prefix_is_still_south():
    html = _page(H_DOGS, [_dog("テト", "D2026-04", None, n=4)])
    assert _nos(_run(MINAMI, html)) == ["D2026-04"]
    assert _nos(_run(HONSHO, html)) == ["D2026-09", "D2026-11"]


def test_inquiry_row_text_does_not_move_a_dog_to_the_other_office():
    # 南支所の節の犬の問合せ先が本所と書かれていても、節で南支所
    html = _page(H_DOGS, [_dog("もっくん", "南D2026-02", ASK_HONSHO)])
    assert _nos(_run(MINAMI, html)) == ["南D2026-02"]
    assert _nos(_run(HONSHO, html)) == ["D2026-09", "D2026-11"]


def test_office_with_no_dogs_today_is_confirmed_zero_for_that_row_only():
    only_h = _page(H_DOGS, [])
    res = _run(MINAMI, only_h)
    assert res.animals == [] and res.empty_confirmed
    assert _nos(_run(HONSHO, only_h)) == ["D2026-09", "D2026-11"]
    only_m = _page([], M_DOGS)
    res = _run(HONSHO, only_m)
    assert res.animals == [] and res.empty_confirmed
    assert _nos(_run(MINAMI, only_m)) == ["南D2026-02", "D2026-04"]


def test_office_whose_dogs_are_all_decided_is_confirmed_zero():
    html = _page(H_DOGS, [_dog("もっくん", "南D2026-02", ASK_MINAMI, mark="譲渡になりました！")])
    res = _run(MINAMI, html)
    assert res.animals == [] and res.empty_confirmed


def test_registry_rows_phone_address_and_url():
    s = _sources()
    h, m = s[HONSHO], s[MINAMI]
    assert (h.phone, h.address) == ("048-536-2465", "埼玉県熊谷市板井123")
    assert (m.phone, m.address) == ("048-855-0484", "埼玉県さいたま市桜区在家473")
    assert h.url == m.url == "https://www.pref.saitama.lg.jp/b0716/seikenjouto-n.html"
    assert (h.municipality, m.municipality) == ("埼玉県動物指導センター本所", "埼玉県動物指導センター南支所")
    assert (h.kind, m.kind, h.species, m.species, h.photo, m.photo) == ("adoption", "adoption", "dog", "dog", "ok", "ok")
    assert m.recipe == "recipes/pref_saitama_joto_inu_minami.yaml" and m.enabled
    assert (m.verified_phone_url, m.verified_address_url) == (m.url, m.url)


# 分ける前（1 行で読んでいた）の管理番号。保存ページを 2 行で読んだ合計がこれと同じで、重ならない
BEFORE = {
    "t519_saitama_joto_inu": (["D2026-05", "D2026-06", "D2026-07", "D2026-08"], ["南D2026-02"]),
    "t519v_g4b_saitama_joto_inu_20190916": ([], []),
    "t519v_g4b_saitama_joto_inu_20200608": ([], []),
    "t519v_g4b_saitama_joto_inu_20201026": ([], []),
    "t519v_g4b_saitama_joto_inu_20230327": (["D2022-06", "D2022-07", "D2022-08", "D2022-01", "D2022-04"], []),
    "t519v_g4b_saitama_joto_inu_20240908": (["D2024-4", "D2024-3", "D2024-1"], ["南D2024-02", "南D2024-03"]),
    "t519v_g4b_saitama_joto_inu_20260616": (["D2026-02", "D2025-06"], []),
}


def test_saved_pages_split_into_the_same_dogs_as_before():
    for name, (h_want, m_want) in BEFORE.items():
        html = (FIX / f"{name}.html").read_text(encoding="utf-8")
        h, m = _run(HONSHO, html), _run(MINAMI, html)
        assert _nos(h) == h_want and _nos(m) == m_want, name
        assert not set(_nos(h)) & set(_nos(m)), name
        if not h_want + m_want:
            assert h.empty_confirmed and m.empty_confirmed, name
