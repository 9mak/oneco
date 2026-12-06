"""エンジン: 種別をたどってきたリンクの文字で決める（species.from: link_text。2026-12-06 #194 reviewer m1）。

浜田保健所の収容動物情報（pref_shimane-16）は、一覧のリンクの文字が「【浜田保健所】収容した猫の公示情報を掲載しました。」
「【浜田保健所】迷子犬の収容動物情報を更新しました。」のように犬猫を書き、辿った先の公示のページには犬猫の別が無い（詳細 PDF にだけある）。
follow / follow_all で a 要素から辿った文書は、そのリンクの文字（link_text）を持ち、species.from: link_text で種別の根拠にできる。
リンクの文字に map の語が無い子は今までどおり種別なし。a でない要素（iframe など）から辿った文書と入口の文書は link_text を持たない。
"""

from collector.extract import build
from collector.fetch import FakeFetcher
from collector.recipe import Executor, Recipe
from collector.recipe_schema import validate_recipe_dict
from collector.registry import Source

LIST = "https://example.lg.jp/koji/"
SPECIES = {"from": "link_text", "map": {"犬": "dog", "猫": "cat"}}
FIELDS = {
    "management_no": {"label": "管理番号", "header_row": True},
    "location": {"label": "保護地", "header_row": True},
    "size": {"label": "大きさ", "header_row": True},
}


def _notice(no: str) -> str:
    # 種別なしの子も載るよう、写真の無い子に要る記述の項目を 2 つ（保護地・大きさ）持たせる（extract._empty_or_closed）
    return (
        "<html><body><table><caption>収容動物</caption>"
        "<tr><th>管理番号</th><th>保護日</th><th>保護地</th><th>大きさ</th></tr>"
        f"<tr><td>{no}</td><td>令和8年12月1日</td><td>浜田市殿町</td><td>中</td></tr></table></body></html>"
    )


def _source() -> Source:
    return Source(
        slug="test_link_text",
        name="試験",
        municipality="試験",
        prefecture="島根県",
        url=LIST,
        kind="sheltered",
        species="mixed",
    )


def _run(raw: dict[str, object], pages: dict[str, str]) -> dict[str, object]:
    recipe = Recipe.from_dict(raw)
    docs = Executor(FakeFetcher(pages), recipe).resolve(LIST)
    res = build(_source(), recipe, docs)
    return {str(a["management_no"]): a["species"] for a in res.animals}


def test_follow_all_takes_the_species_from_the_link_text() -> None:
    lst = (
        '<html><body><ul class="page_list">'
        '<li><a href="/koji/syuyou.html">【浜田保健所】迷子犬の収容動物情報を更新しました。（10月22日）</a></li>'
        '<li><a href="/koji/syuyou2.html">【浜田保健所】収容した猫の公示情報を掲載しました。 （12月 2日）</a></li>'
        '<li><a href="/koji/syuyou3.html">【浜田保健所】収容動物情報を掲載しました。</a></li>'
        "</ul></body></html>"
    )
    raw = {
        "steps": [{"follow_all": "ul.page_list a@href"}],
        "rows": "table",
        "fields": FIELDS,
        "species": SPECIES,
    }
    got = _run(
        raw,
        {
            LIST: lst,
            "https://example.lg.jp/koji/syuyou.html": _notice("26-001"),
            "https://example.lg.jp/koji/syuyou2.html": _notice("26-002"),
            "https://example.lg.jp/koji/syuyou3.html": _notice("26-003"),
        },
    )
    assert got == {"26-001": "dog", "26-002": "cat", "26-003": None}


def test_follow_takes_the_link_text_of_an_a_element_only() -> None:
    raw = {
        "steps": [{"follow": "a.go@href"}],
        "rows": "table",
        "fields": FIELDS,
        "species": SPECIES,
    }
    lst = '<html><body><a class="go" href="/koji/a.html">収容した猫の公示</a></body></html>'
    assert _run(raw, {LIST: lst, "https://example.lg.jp/koji/a.html": _notice("26-010")}) == {
        "26-010": "cat"
    }
    # iframe から辿った文書はリンクの文字を持たない（iframe の title などを種別の根拠にしない）
    raw_iframe = {**raw, "steps": [{"follow": "iframe@src"}]}
    lst2 = '<html><body><iframe src="/koji/b.html" title="猫"></iframe></body></html>'
    assert _run(
        raw_iframe, {LIST: lst2, "https://example.lg.jp/koji/b.html": _notice("26-011")}
    ) == {"26-011": None}


def test_entry_document_has_no_link_text() -> None:
    raw = {
        "rows": "table",
        "fields": FIELDS,
        "species": SPECIES,
    }
    assert _run(raw, {LIST: _notice("26-020").replace("収容動物", "収容した猫")}) == {
        "26-020": None
    }


def test_link_text_passes_the_recipe_schema() -> None:
    raw = {"rows": "table", "steps": [{"follow_all": "a@href"}], "species": SPECIES}
    assert validate_recipe_dict(raw, LIST) == []
