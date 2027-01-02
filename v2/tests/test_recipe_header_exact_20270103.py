"""fields の header: 見出しが丸ごと同じ列を先に読み、無ければ今までどおり、語を含む最初の列を読む（神奈川県の PDF 2027-01）。"""

from __future__ import annotations

import pytest
from collector.recipe import Doc, Row, field_value

CELLS = {"0": "12月23日", "保護/目撃日": "12月23日", "1": "目撃情報", "保護/目撃": "目撃情報", "2": "試験市", "保護（目撃）した場所": "試験市"}


@pytest.mark.parametrize(("header", "value"), [
    ("保護/目撃", "目撃情報"),      # 丸ごと同じ列。左の「保護/目撃日」にも含まれる
    ("保護/目撃日", "12月23日"),
    ("保護 / 目撃", "目撃情報"),    # レシピの側の空白は詰めて比べる（今までどおり）
    ("目撃", "12月23日"),           # 丸ごと同じ列が無ければ、語を含む最初の列
    ("場所", "試験市"),
    ("特徴", None),
])
def test_the_column_with_the_same_heading_comes_first(header: str, value: str | None) -> None:
    row = Row(doc=Doc(url="https://example.invalid/x.pdf"), cells=dict(CELLS))
    assert field_value({"header": header}, row) == value


def test_an_empty_cell_of_that_column_stays_empty() -> None:
    row = Row(doc=Doc(url="https://example.invalid/x.pdf"), cells={**CELLS, "保護/目撃": ""})
    assert not field_value({"header": "保護/目撃"}, row)   # 左の「保護/目撃日」の日付で埋めない
