"""W006 T630・T655（写真の表示のお伺いへの返事 2026-11-25〜27）を台帳に入れる。

可（写真を出す）:
  静岡県（11/25）・福島県 11 ページ（11/25。リンクも手続きなし）・岡山県（11/26）・鹿児島市 2 ページ（11/26）・
  秋田県動物愛護センター（11/26。ワンニャピアあきたの 2 ページと、センターが当面の情報紹介に使うよう指定した県のサイトの
  代わりの 2 ページ）。
条件つきの可（11/25）:
  仙台市 3 ページ（CC BY に基づいて掲載する条件。当初は表示が無いので pending にしたが、11/30 に表示を入れ、12/1 の市の返事で
  ok・CC BY 4.0 にした。test_registry_sendai_cc_by_20261130.py）。
写真だけ不可（写真を外し、文字とリンクは残す。POLICY.md 方針 10）:
  鳥取市 3 掲載元（11/25）・さいたま市 4 ページ（11/25）・岐阜県（11/26）・東大阪市 3 ページ（11/27）。
リンクのみ（写真も文字も載せない。レシピは許諾が変わったときのために残す）:
  秋田市 4 ページ（11/26）・長野県動物愛護センター 2 ページ（11/26）・岩手県の保健所 14 掲載元（11/26。県内の保健所に共通）。
  千葉市 9 ページ（11/26）: 市のホームページの「リンク・著作権・免責事項」に沿ってと返事。その著作権の節は文章も写真も
  無断の複製・転用を認めていないので、文字も含むか分からない返事として安全側に寄せる（POLICY.md 方針 11）。
すでにリンクのみで、返事で確定したもの（台帳の扱いは変えず note に足すだけ）:
  越谷市の個人保護（11/25）・久留米市 2 ページ（11/26）。
"""

from pathlib import Path

import pytest
import yaml
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "sources.yaml"
SOURCES = {s.slug: s for s in load_sources(REGISTRY)}
RAW = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["sources"]
NOTES = {d["slug"]: d.get("note") or "" for d in RAW}

SENDAI = ["city_sendai-1", "city_sendai-2", "city_sendai-3"]

OK = {
    "pref_shizuoka": "2026-11-25",
    **{f"pref_fukushima-{i}": "2026-11-25" for i in range(1, 12)},
    "pref_okayama": "2026-11-26",
    "city_kagoshima-1": "2026-11-26",
    "city_kagoshima-2": "2026-11-26",
    "spec_wannyapia_akita-1": "2026-11-26",
    "spec_wannyapia_akita-2": "2026-11-26",
    "pref_akita-2": "2026-11-26",
    "pref_akita-3": "2026-11-26",
}

PHOTO_NO = {
    "city_tottori-1": "2026-11-25",
    "city_tottori-2": "2026-11-25",
    "city_tottori-3": "2026-11-25",
    "city_saitama-1": "2026-11-25",
    "city_saitama-2": "2026-11-25",
    "city_saitama-3": "2026-11-25",
    "city_saitama-4": "2026-11-25",
    "spec_pref_gifu": "2026-11-26",
    "city_higashiosaka": "2026-11-27",
    "city_higashiosaka-2": "2026-11-27",
    "city_higashiosaka-3": "2026-11-27",
}

IWATE = [
    "pref_iwate_kennan",
    "pref_iwate_kennan-2",
    "pref_iwate_chubu",
    "pref_iwate_chubu-2",
    "pref_iwate_oshu",
    "pref_iwate_ichinoseki",
    "pref_iwate_ichinoseki-2",
    "pref_iwate_ofunato",
    "pref_iwate_ofunato-2",
    "pref_iwate_kamaishi",
    "pref_iwate_miyako",
    "pref_iwate_miyako-2",
    "pref_iwate_kuji",
    "pref_iwate_ninohe",
]

LINK_ONLY = {
    **{f"city_akita-{i}": "2026-11-26" for i in range(1, 5)},
    "nagano_hello_animal-1": "2026-11-26",
    "nagano_hello_animal-2": "2026-11-26",
    **dict.fromkeys(IWATE, "2026-11-26"),
    # 千葉市 9 ページは 11/30 の返事（単なる事実の情報とリンクなら可）で recipe に戻した。test_registry_w006_chiba_facts_1130.py
}

ALREADY_LINK_ONLY = {
    "city_koshigaya_kojin": "2026-11-25",
    "city_kurume-1": "2026-11-26",
    "city_kurume-2": "2026-11-26",
}

TOUCHED = set(OK) | set(PHOTO_NO) | set(LINK_ONLY) | set(ALREADY_LINK_ONLY) | set(SENDAI)


class _NoFetch:
    def get(self, *a, **k):  # 読みに行ったら失敗にする
        raise AssertionError("link_only のページを取得しようとした")


def test_every_slug_in_this_change_exists() -> None:
    assert TOUCHED <= set(SOURCES), sorted(TOUCHED - set(SOURCES))


@pytest.mark.parametrize("slug", list(OK))
def test_pages_with_a_yes_show_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.photo) == ("recipe", "ok")
    # 秋田県は、ワンニャピアあきたが止まっている間だけ県のサイトのページ（pref_akita-2・3）に入れ替える（test_registry_w006_akita_reopen_1215）。
    # 写真の可はどちらのときもそのまま
    assert s.enabled or slug in ("pref_akita-2", "pref_akita-3", "spec_wannyapia_akita-1", "spec_wannyapia_akita-2")
    assert OK[slug] in NOTES[slug]


@pytest.mark.parametrize("slug", list(PHOTO_NO))
def test_photo_refusal_keeps_text_and_link(slug: str) -> None:
    # 方針 10: 写真が不可なら写真だけ外し、文字とリンクは残す
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("recipe", True, "no")
    assert PHOTO_NO[slug] in NOTES[slug]


@pytest.mark.parametrize("slug", list(LINK_ONLY))
def test_link_only_answers_drop_text_and_photos(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert LINK_ONLY[slug] in NOTES[slug]
    assert s.recipe_path.exists()  # 許諾が変わったときのために残す


@pytest.mark.parametrize("slug", list(LINK_ONLY))
def test_link_only_pages_are_not_fetched(slug: str) -> None:
    assert collect_one(SOURCES[slug], _NoFetch()).status == "link_only"


@pytest.mark.parametrize("slug", list(ALREADY_LINK_ONLY))
def test_already_link_only_pages_record_the_confirmation(slug: str) -> None:
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo) == ("link_only", True, "no")
    assert ALREADY_LINK_ONLY[slug] in NOTES[slug]


def test_iwate_hub_and_other_akita_pref_page_are_untouched() -> None:
    # 岩手県のハブ（もとからリンクのみ）と、返事の範囲に入らない秋田県の収容犬情報は変えない
    assert SOURCES["pref_iwate"].mode == "link_only"
    assert SOURCES["pref_akita-1"].photo == "pending"


@pytest.mark.parametrize("slug", SENDAI)
def test_sendai_photo_ok_with_cc_by_after_the_credit_is_shown(slug: str) -> None:
    # 条件つきの可（CC BY に基づいて掲載）。11/30 に子のページと情報源の一覧に出典と CC BY 4.0 の表示を入れ（T660）、
    # 12/1 に市から、仙台市 HP の明記と該当ページのリンクがあれば表示は求めないと返事が来たので ok にした
    s = SOURCES[slug]
    assert (s.mode, s.enabled, s.photo, s.license) == ("recipe", True, "ok", "cc-by-4.0")
    note = NOTES[slug]
    assert "2026-11-25" in note and "CC BY" in note and "2026-11-30" in note and "pending" not in note


@pytest.mark.parametrize("slug", ["pref_akita-2", "pref_akita-3"])
def test_akita_pref_note_starts_with_the_center_reply(slug: str) -> None:
    # 根拠（センターの可と、このページを当面の情報紹介に使うようにという指定）を note の頭に 1 つにまとめ、
    # 足したときの「photo: pending」の文は残さない
    note = NOTES[slug]
    assert note.startswith("2026-11-26 秋田県動物愛護センターから")
    assert "代わりのページ" in note and "指定" in note
    assert "photo: pending" not in note
