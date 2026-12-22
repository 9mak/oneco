"""W006 2026-12-22 の通知の直し: 埼玉県（熊谷保健所 収容犬）pref_saitama_kumagaya が「0 頭で empty_text も無い（行 0・捨てた 0）」（ネットワークなし）。

12/21 の更新で、新着情報が「現在、収容犬はありません。」になった（実ページで 0 頭と確かめた。雛形の表は「令和　年　月　日」で、
text_lacks で落ちる）。この言い回しは、県の保健所の収容犬のページのレシピ 15 個のどれの empty_text にも無かった。
15 個は同じ作りのページで、0 頭の日の言い回しは保健所と時期でぶれる（レシピのコメント）ので、15 個とも同じ言い回しを足す。
fixture は 12/22 に取った実ページの #tmp_contents だけ。
"""

from pathlib import Path

import yaml
from collector.fetch import FakeFetcher
from collector.registry import load_sources
from collector.run import collect_one

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SOURCES = {s.slug: s for s in load_sources(ROOT / "registry" / "sources.yaml")}
NEW = "収容犬はありません"


def test_kumagaya_zero_day_of_1221_is_confirmed_empty():
    src = SOURCES["pref_saitama_kumagaya"]
    html = (FIX / "w006_saitama_kumagaya_zero_20261222.html").read_text(encoding="utf-8")
    c = collect_one(src, FakeFetcher({src.url: html}))
    assert c.status == "empty", c.error
    assert c.result is not None and c.result.animals == []


def test_every_health_center_dog_recipe_knows_the_new_phrase():
    lacking = []
    family = 0
    for p in sorted((ROOT / "recipes").glob("pref_saitama_*.yaml")):
        empty = yaml.safe_load(p.read_text(encoding="utf-8")).get("empty_text") or []
        if "収容犬はいません" in empty:
            family += 1
            if NEW not in empty:
                lacking.append(p.stem)
    assert family == 15
    assert lacking == []
