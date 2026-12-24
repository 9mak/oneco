"""recipe の join（複数の値を sep でつなぐ）: 前の値がすでに sep で終わっていれば、sep を重ねない（2026-12-02）。

熊本市の譲渡（city_kumamoto-6・-7）で、備考「…避妊手術が必要です。」に「。」で次の項目をつなぎ、「必要です。。」と出ていた（T643 の reviewer minor）。
12/2 の公開データでは city_kumamoto-4（2026-12-24 に台帳から外した）の 1 頭も同じ作りで重なっていた。
"""

from bs4 import BeautifulSoup
from collector.recipe import Doc, Row, field_value


def _row(html: str) -> Row:
    soup = BeautifulSoup(html, "lxml")
    return Row(doc=Doc(url="https://example.invalid/", html=html, soup=soup), el=soup.body)


def test_join_does_not_double_the_separator():
    spec = {"join": [{"selector": "p.a"}, {"selector": "p.b"}, {"selector": "p.c"}], "sep": "。"}
    row = _row("<p class='a'>トライアル中です。</p><p class='b'>避妊手術が必要です。</p><p class='c'>人懐っこい</p>")
    assert field_value(spec, row) == "トライアル中です。避妊手術が必要です。人懐っこい"


def test_join_still_adds_the_separator_between_plain_values():
    spec = {"join": [{"selector": "p.a"}, {"selector": "p.b"}], "sep": "。"}
    assert field_value(spec, _row("<p class='a'>猫エイズ陰性</p><p class='b'>人懐っこい</p>")) == "猫エイズ陰性。人懐っこい"
    # 既定の sep（空白）と空の sep（名前のつなぎ）は今までどおり
    assert field_value({"join": [{"selector": "p.a"}, {"selector": "p.b"}]}, _row("<p class='a'>白</p><p class='b'>茶</p>")) == "白 茶"
    assert field_value({"join": [{"selector": "p.a"}, {"selector": "p.b"}], "sep": ""},
                       _row("<p class='a'>草助</p><p class='b'>そうすけ</p>")) == "草助そうすけ"
    # 取れなかった値と、前と同じ値は飛ばす（今までどおり）
    assert field_value(spec, _row("<p class='b'>人懐っこい</p>")) == "人懐っこい"
    assert field_value(spec, _row("<p class='a'>人懐っこい</p><p class='b'>人懐っこい</p>")) == "人懐っこい"
