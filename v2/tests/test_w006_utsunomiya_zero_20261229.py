"""宇都宮市の譲渡犬・譲渡猫のページで、募集中の子がいない日を 0 頭と読む（city_utsunomiya-2。W006 T691。ネットワークなし）。

この日の版を 2026-12-29 0:05 の収集で初めて見た。見出しが「譲渡猫（現在譲渡対象の猫はいません）」「譲渡犬（現在譲渡対象の犬はいません）」になり、
中身の無い雛形が残る。
"""

from pathlib import Path

import pytest
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import Collected, collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}


def _fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _swap(html: str, old: str, new: str) -> str:
    assert old in html, old
    return html.replace(old, new)


def _animals(c: Collected) -> list[dict[str, object]]:
    assert c.result is not None
    return c.result.animals


UTSU = SOURCES["city_utsunomiya-2"]
UTSU_ZERO = _fx("w006_city_utsunomiya-2_zero_20261229.html")
NO_CAT, NO_DOG = "譲渡猫（現在譲渡対象の猫はいません）", "譲渡犬（現在譲渡対象の犬はいません）"


def _utsunomiya(html: str) -> Collected:
    return collect_one(UTSU, FakeFetcher({UTSU.url: html}))


def test_utsunomiya_day_without_animals_is_zero() -> None:
    assert NO_CAT in UTSU_ZERO and NO_DOG in UTSU_ZERO
    c = _utsunomiya(UTSU_ZERO)
    assert (c.status, c.error) == ("empty", None)


@pytest.mark.parametrize(("sentence", "heading"), [(NO_CAT, "譲渡猫"), (NO_DOG, "譲渡犬")])
def test_utsunomiya_is_not_zero_when_only_one_kind_says_none(sentence: str, heading: str) -> None:
    # 猫がいない日の文は、犬がいる日にも出る。読めなかった犬がいる日を 0 頭にしない
    assert _utsunomiya(_swap(UTSU_ZERO, sentence, heading)).status == "failed"


def test_utsunomiya_dog_is_read_on_a_day_without_cats() -> None:
    day = _fx("w006_city_utsunomiya-2_20261117.html")
    cat = day.index("<h3>譲渡猫")
    html = day[:cat] + f"<h3>{NO_CAT}</h3><p>愛称　</p><p>種類 <br/>性別 <br/>年齢 <br/>体格 <br/>性格等 </p>" + day[day.index("<h3>譲渡犬"):]
    c = _utsunomiya(html)
    assert c.status == "ok", c.error
    assert [(a["species"], a["name"]) for a in _animals(c)] == [("dog", "じゃがりこ")]
