"""台帳の掲載元の名前（name）と掲載元名（municipality）の決まり（W006 T674。2026-12-28 の運営者の決定。ネットワークなし）。

動物のページの題名と「掲載元」の欄に、どこの自治体の施設かが出るように、名前の形をそろえる。
台帳に行を足したときに形が外れたら、ここで落ちる。
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest
from collector.registry import Source, load_sources

V2 = Path(__file__).resolve().parents[1]
ROWS = load_sources(V2 / "registry" / "sources.yaml")

NAME = re.compile(r"[^（）]+（[^（）]+）")
CITY = re.compile(r"[^\s（）・]+[市区町村]")
DOG = re.compile(r"犬|いぬ|イヌ")
CAT = re.compile(r"猫|ねこ|ネコ")
OTHER = re.compile(r"その他|以外|等|など|ほか")
PREF_SPACE = re.compile(r"(?!北海道)[^\s]{2,3}[都府県]\s")
# 施設の呼び名だけではどこの施設か分からないので、運営者の名前を前に足した。県名を続けて書くと「さぬき市」の施設に見えるため、間を空ける
SPACE_OK = {"香川県 さぬき動物愛護センター"}
KANA_OK = {"ながさき犬猫ネット"}   # 長崎県のサイトの正式な名前。県名がひらがな


def _head(name: str) -> str:
    return name.split("（", 1)[0]


def _inner(name: str) -> str:
    return name.split("（", 1)[1].removesuffix("）") if "（" in name else ""


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _shape(s: Source) -> bool:
    """「県名と施設名（中身）」の形。かっこは 1 組で、終わりに付く。"""
    return NAME.fullmatch(s.name) is not None


def _same_spacing(s: Source) -> bool:
    """名前のかっこの前と掲載元名が、空白だけの違いで食い違わない。"""
    return _head(s.name) == s.municipality or _squeeze(_head(s.name)) != _squeeze(s.municipality)


def _has_place(s: Source) -> bool:
    """掲載元名に、県名（都・府・県の字は無くてもよい）か市区町村名が入る。北海道の振興局の行は、振興局の名前も入る。"""
    bureau = re.search(r"\S+振興局", _head(s.name))
    if bureau is not None and bureau[0] not in s.municipality:
        return False
    short = s.prefecture if s.prefecture == "北海道" else s.prefecture[:-1]
    return short in s.municipality or s.municipality in KANA_OK or CITY.search(s.municipality) is not None


def _species_matches(s: Source) -> bool:
    """かっこの中が犬だけ・猫だけなら、台帳の種別も同じ。"""
    dog, cat = DOG.search(_inner(s.name)) is not None, CAT.search(_inner(s.name)) is not None
    if dog == cat or OTHER.search(_inner(s.name)):
        return True
    return s.species == ("dog" if dog else "cat")


def _no_space_after_pref(s: Source) -> bool:
    """県名のすぐ後に空白を置かない。北海道は、振興局と保健所の 2 段の名前を空白で分けているので除く。"""
    return all(PREF_SPACE.match(v) is None or v in SPACE_OK for v in (_head(s.name), s.municipality))


@pytest.mark.parametrize("rule", [_shape, _same_spacing, _has_place, _species_matches, _no_space_after_pref], ids=lambda f: f.__name__.strip("_"))
def test_names_follow_the_rule(rule: Callable[[Source], bool]) -> None:
    assert [f"{s.slug}: {s.name} | {s.municipality} | {s.species}" for s in ROWS if not rule(s)] == []


def test_no_two_rows_share_a_name() -> None:
    assert [n for n, c in Counter(_squeeze(s.name) for s in ROWS).items() if c > 1] == []


@pytest.mark.parametrize(
    ("slug", "name", "municipality"),
    [
        ("pref_saitama_nanbu", "埼玉県南部保健所（収容犬）", "埼玉県南部保健所"),
        ("pref_saitama_joto_inu_minami", "埼玉県動物指導センター南支所（譲渡用成犬）", "埼玉県動物指導センター南支所"),
        ("pref_iwate_miyako", "岩手県宮古保健所（保護犬猫）", "岩手県宮古保健所"),
        ("sanuki_kagawa", "香川県 さぬき動物愛護センター（譲渡犬猫）", "香川県 さぬき動物愛護センター"),
        ("pref_shimane-9", "島根県出雲保健所（迷子動物・負傷動物情報）", "島根県出雲保健所"),
        ("hama_aikyou", "浜松市動物愛護教育センター（保護犬）", "浜松市動物愛護教育センター"),
        ("pref_chiba-8", "千葉県動物愛護センター東葛飾支所（飼い主募集中・成猫その他）", "千葉県動物愛護センター東葛飾支所"),
        ("animal_net_nagasaki-3", "ながさき犬猫ネット（迷子）", "ながさき犬猫ネット"),
    ],
)
def test_decided_names(slug: str, name: str, municipality: str) -> None:
    """2026-12-28 に決めた 6 項目から、1 つずつの例。"""
    s = next(r for r in ROWS if r.slug == slug)
    assert (s.name, s.municipality) == (name, municipality)
