"""W006 T655（2026-12-22 に届いた和歌山県 生活衛生課の返事）を台帳に入れる。

11/24 のお伺い（県の 8 ページ。橋本・岩出・海南・湯浅・御坊・田辺・新宮・新宮串本支所の保護犬猫）への返事:
示した表示方法（県のサーバーの画像をそのまま参照する、各ページに出典として県のページへのリンクを付ける）なら掲載してよい。
あわせて、県のページで公開を終えた（公示期間が満了した）動物の写真も取り下げてほしい
→ 8 行を photo ok（POLICY.md 方針 1）。毎日の収集で掲載元に無い子は翌日の公開から消え、掲載元を読めない日もその掲載元の前日分は出さない
（サイト全体を前日のまま据え置くのは回線断の日と収集が走らなかった日だけで、再開した日に外れる）ので、
条件はそのまま満たす（愛知県の 10/23 の返事と同じ扱い）。リンク集の pref_wakayama と和歌山市（city_wakayama・-2）は今のまま。
2026-12-25: 新宮（pref_wakayama_shingu）は収容一覧の URL が子の有無で替わるので、入口を案内ページ（d00203413.html）にした。
了承を受けた当時の一覧の URL（d00000000.html）は PAGES に履歴として残し、今の入口（ENTRY）とは分ける。新宮の写真は、
いったん pending にしたあと、了承は同じ収容一覧を子のいる日に出す URL（d00157479.html）にも及ぶとみなして、同じ日に ok に戻した。
2027-01-03: 串本支所（pref_wakayama_shingu_kushimoto）も同じ作りなので、入口を串本支所の案内ページ（d00156924.html）にした。写真は新宮と同じ考えで ok のまま。
公開リポジトリなので、note に担当者の名前やメールの原文は書かない（要旨だけ）。
"""

import re
from pathlib import Path

import yaml
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = {d["slug"]: d for d in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]}
DATE = "2026-12-22"
BASE = "https://www.pref.wakayama.lg.jp/prefg"
# 12/22 の返事の対象の 8 ページ（了承を受けた当時の URL）。新宮は当時の一覧の URL で、今の台帳の入口ではない（ENTRY）
PAGES = {
    "pref_wakayama_hashimoto": f"{BASE}/130300/hukushi/eisei/d00156889.html",
    "pref_wakayama_iwade": f"{BASE}/130200/hukushi/eisei/d00156916.html",
    "pref_wakayama_kainan": f"{BASE}/130100/kenkou/d00207280.html",
    "pref_wakayama_yuasa": f"{BASE}/130400/kenkou/d00208267.html",
    "pref_wakayama_gobo": f"{BASE}/130500/kenkou/kenkou/eisei/sheltered.html",
    "pref_wakayama_tanabe": f"{BASE}/130600/hukushi/eisei/syuuyoudoubutu.html",
    "pref_wakayama_shingu": f"{BASE}/130700/kenkou/hukushi/eisei/d00000000.html",
    "pref_wakayama_shingu_kushimoto": f"{BASE}/130700/kenkou/hukushi/eisei/d00156928.html",
}
# 今の台帳の入口。新宮は 2026-12-25、串本支所は 2027-01-03 に案内ページへ替えた（収容一覧の URL が子の有無で替わるため）
ENTRY = {**PAGES, "pref_wakayama_shingu": f"{BASE}/130700/kenkou/kenkou/d00203413.html",
         "pref_wakayama_shingu_kushimoto": f"{BASE}/130700/kenkou/kenkou/d00156924.html"}
# 写真。8 行とも出す（新宮は 2026-12-25 に入口が替わったときにいったん pending にし、同じ日に ok に戻した）
PHOTO = dict.fromkeys(PAGES, "ok")


def test_photo_follows_the_reply() -> None:
    for slug in PAGES:
        assert SOURCES[slug].photo == PHOTO[slug], slug


def test_the_eight_rows_read_their_entry_pages() -> None:
    for slug, url in ENTRY.items():
        s = SOURCES[slug]
        assert s.mode == "recipe" and s.enabled and s.url == url, slug


def test_shingu_note_keeps_the_approved_list_and_the_photo_decision() -> None:
    """新宮の note に、了承を受けた当時の一覧の URL（d00000000.html）と、写真をいったん pending にしたこと、
    了承は子のいる日の一覧（d00157479.html）にも及ぶとみなして ok に戻したことを、この順で残す。"""
    n = RAW["pref_wakayama_shingu"]["note"]
    assert "d00000000.html" in n and "pending" in n
    last = n[n.rindex("2026-12-25"):]   # 最後の文
    assert "d00157479.html" in last and "photo を ok に戻した" in last and re.search(r"方針 1(?![0-9])", last)
    assert n.index("pending") < n.rindex("2026-12-25")


def test_note_has_the_basis_and_the_condition() -> None:
    for slug in PAGES:
        n = RAW[slug]["note"]
        assert n.startswith("ハブ pref_wakayama から分割（2026-09-29）"), slug   # 前からの文は残す
        assert DATE in n and "T655" in n and re.search(r"方針 1(?![0-9])", n), slug
        assert "公示期間" in n and "翌日" in n, slug   # 条件と、それを満たす理由
        assert "@" not in n and "様" not in n and "さん" not in n, slug


def test_hub_and_wakayama_city_are_untouched() -> None:
    assert SOURCES["pref_wakayama"].mode == "link_only" and SOURCES["pref_wakayama"].photo == "pending"
    assert DATE not in (RAW["pref_wakayama"].get("note") or "")
    for slug in ("city_wakayama", "city_wakayama-2"):
        assert SOURCES[slug].photo == "no", slug
        assert DATE not in (RAW[slug].get("note") or ""), slug
