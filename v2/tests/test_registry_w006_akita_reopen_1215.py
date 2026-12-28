"""ワンニャピアあきたが再開したので、代わりに足した県のサイトの 2 ページ（pref_akita-2・3）を止める（2026-12-15）。

2026-11-27 に、ワンニャピアあきた（spec_wannyapia_akita-1・2）の公開停止の間だけ、県のサイト（美の国あきたネット）の
譲渡犬・譲渡猫の 2 ページを足した。そのとき、再開したら同じ子が二重に載らないよう県の 2 ページを enabled: false にすると決めてある。
12/15 0:05 の収集でワンニャピアあきたが読めるようになり（譲渡犬 1 頭・譲渡猫 9 頭）、同じ子（デンチ・ドラミ・パンジー・紅はるか・
せいれーん・ライナ）が両方から載った。ワンニャピアあきたのトップページに公開停止のお知らせは無く、一覧は 12/15 の日中も更新されている。
エントリは消さず enabled: false にする（ワンニャピアあきたがまた止まったときに戻せるよう、URL と読み方を残す）。ネットワークなし。

2026-12-29: 年末年始（12/28 18:00〜1/4 8:00）にまた止まったので、その間だけ県の 2 ページを読み、ワンニャピアあきたの 2 ページを止めた。
止まるたびに入れ替えるので、この試験は今どちらかを決めず、「読むのはどちらか片方だけ（両方読むと同じ子が二重に載り、両方止めると子が消える）」
「日付と理由を note に残す」「止めている間は取りに行かない」を見る。
"""

from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
RAW = {d["slug"]: d for d in yaml.safe_load((ROOT / "registry" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
SUBSTITUTES = {
    "pref_akita-2": "https://www.pref.akita.lg.jp/pages/archive/100841",
    "pref_akita-3": "https://www.pref.akita.lg.jp/pages/archive/100815",
}
WANNYAPIA = ["spec_wannyapia_akita-1", "spec_wannyapia_akita-2"]


class _NoFetch:
    """止めた掲載元は取りに行かない。取りに行けば落ちる。"""

    def get(self, *args: object, **kwargs: object) -> None:
        raise AssertionError("止めた掲載元を取りに行った")


def test_exactly_one_of_the_two_sites_is_read() -> None:
    own, substitutes = ([SOURCES[slug].enabled for slug in slugs] for slugs in (WANNYAPIA, SUBSTITUTES))
    assert len(set(own)) == 1 and len(set(substitutes)) == 1
    assert own[0] != substitutes[0]


@pytest.mark.parametrize("slug", list(SUBSTITUTES))
def test_substitute_pages_are_kept(slug: str) -> None:
    s = SOURCES[slug]
    # 消さずに残す: また止まったときに enabled を戻すだけで読めるよう、URL・読み方・写真の扱いはそのまま
    assert (s.mode, s.kind, s.photo, s.url) == ("recipe", "adoption", "ok", SUBSTITUTES[slug])
    assert (ROOT / s.recipe).exists()


@pytest.mark.parametrize("slug", list(SUBSTITUTES))
def test_note_says_when_and_why_they_were_stopped(slug: str) -> None:
    note = RAW[slug]["note"]
    assert "2026-12-15" in note and "再開" in note and "二重" in note
    assert "enabled: false" in note


@pytest.mark.parametrize("slug", [*SUBSTITUTES, *WANNYAPIA])
def test_note_says_until_when_they_are_switched(slug: str) -> None:
    # 年末年始の公開停止。再開の日と戻し方を、入れ替えた 4 つの全部に書いておく
    note = RAW[slug]["note"].split("2026-12-29", 1)[1]
    assert "2027-01-04" in note and "1/4 に再開したら、4 つを同じ変更で元に戻す" in note


@pytest.mark.parametrize("slug", WANNYAPIA)
def test_wannyapia_entries_are_kept(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.kind, s.photo) == ("recipe", "adoption", "ok")
    assert s.url.startswith("https://wannyapia.akita.jp/pages/protective-")


@pytest.mark.parametrize("slug", [*SUBSTITUTES, *WANNYAPIA])
def test_collect_skips_the_stopped_pages(slug: str) -> None:
    assert collect_one(replace(SOURCES[slug], enabled=False), _NoFetch()).status == "disabled"  # type: ignore[arg-type]
