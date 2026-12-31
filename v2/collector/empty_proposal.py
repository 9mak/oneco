"""AI の案から「0 頭の文」だけを取り出し、今のレシピに足せるかを確かめる（W006 T671）。

AI の案で読み直しても 0 頭の日は、案を丸ごと捨てていた。だが 0 頭の書き方が変わっただけの日は、その文を empty_text に足せば直る。
AI のレシピは使わず、次の 2 つを満たす文だけを今のレシピに足す（下書き PR の差分は足す文の行だけになる）:
  1. 今日のページ（今のレシピで辿った文書の本文と img の alt）に出ていて、足すと 0 頭と確定できる
  2. 子がいた直近の日に保存したページ（last_ok の全部の文書）には出ていない
「公開を一時的に停止しています」のようなお知らせも 2 つを満たす。コードでは見分けず、下書き PR で人が読む。
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from .extract import build, empty_hits, mask_contacts
from .fetch import Fetcher
from .last_ok import load_count, load_replay
from .recipe import Doc, Executor, Recipe, cpu_limit
from .registry import Source, load_sources

MARK = "# 0 頭の文: "  # 案の 2 行目。後ろに 1 行の JSON（足した文と根拠）。普通の案の 2 行目は「# 採用条件:」
# 日付や頭数の入った文は次の日に当たらない。数字で始まる文（「0 頭」）は「10 頭」の中にも当たる
_BAD_DIGITS = re.compile(r"^[0-9０-９]|[1-9１-９]")
_CONTEXT = 60  # PR に出す前後の文の長さ（片側）


class EmptyProposalError(Exception):
    """0 頭の文の案にしない理由。"""


def quoted(texts: list[str]) -> str:
    return "・".join(f"「{t}」" for t in texts)


def read_info(proposal_text: str) -> dict[str, Any] | None:
    """0 頭の文の案なら 2 行目の JSON。普通の案は None（AI の YAML のコメントに同じ印があっても、2 行目でなければ見ない）。"""
    lines = proposal_text.split("\n", 2)
    if len(lines) > 1 and lines[1].startswith(MARK):
        return json.loads(lines[1].removeprefix(MARK))
    return None


def insert_texts(recipe_text: str, texts: list[str]) -> str:
    """レシピの empty_text に、まだ無い文を足した文字列。ほかの行（人のコメントと並び）は変えない。
    読み直して「今の中身 + 足した文」にならなければ EmptyProposalError。"""
    raw = yaml.safe_load(recipe_text) or {}
    have = Recipe.from_dict(raw).empty_text
    texts = [t for t in texts if t not in have]
    if not texts:
        return recipe_text
    items = [json.dumps(t, ensure_ascii=False) for t in texts]
    node = next((v for k, v in yaml.compose(recipe_text).value if k.value == "empty_text"), None)
    if node is None:
        out = recipe_text.rstrip("\n") + "\nempty_text:\n" + "".join(f"  - {i}\n" for i in items)
    elif isinstance(node, yaml.SequenceNode) and node.value:
        end = node.value[-1].end_mark.index
        if node.flow_style:
            add = "".join(f", {i}" for i in items)
        else:  # 最後の項目の行の終わり（行末のコメントの後ろ）に足す
            end = recipe_text.find("\n", end) if "\n" in recipe_text[end:] else len(recipe_text)
            add = "".join(f"\n{' ' * node.start_mark.column}- {i}" for i in items)
        out = recipe_text[:end] + add + recipe_text[end:]
    else:
        raise EmptyProposalError("empty_text の書き方が想定と違う")
    if yaml.safe_load(out) != {**raw, "empty_text": [*have, *texts]}:
        raise EmptyProposalError("レシピに文を足せない")
    return out


def _context(phrase: str, docs: list[Doc]) -> str:
    """文の前後 _CONTEXT 字（empty_hits と同じく本文と img の alt から探す）。個人の連絡先は伏せる。"""
    for d in docs:
        alts = " ".join(str(i.get("alt") or "") for i in d.soup.find_all("img")) if d.soup is not None else ""
        text = f"{d.text()} {alts}"
        i = text.find(phrase)
        if i >= 0:
            cut = text[max(0, i - _CONTEXT) : i + len(phrase) + _CONTEXT]
            return " ".join((mask_contacts(cut)[0] or "").split())
    return ""


def saved_docs(root: Path, slug: str, recipe: Recipe) -> tuple[dict[str, Any], list[Doc]]:
    """子がいた直近の日に保存した文書の全部を、今のレシピの文字コードと PDF の読み方で読む。
    一度も保存が無ければ date が None で、文書は空。保存があるのに読めなければ EmptyProposalError（確かめたことにしない）。"""
    replay = load_replay(root, slug)
    if replay is None:
        if (root / slug).exists():
            raise EmptyProposalError(f"{slug} の保存ページを読めない")
        return {"slug": slug, "date": None}, []
    ex = Executor(replay, recipe)
    docs = [ex._get(url) for url in replay.pages]
    date = json.loads((root / slug / "index.json").read_text(encoding="utf-8")).get("date")
    return {"slug": slug, "date": date, "count": load_count(root, slug), "docs": len(docs)}, docs


def check(source: Source, original: str | None, new: Recipe, fetcher: Fetcher, last_ok_dir: Path) -> tuple[str, dict[str, Any]]:
    """new（AI のレシピ）が empty_text に足した文のうち、確かめられた文だけを今のレシピ（original）に足す。
    (足したレシピ, 足した文と根拠)。根拠は propose が PR の本文にする。
    残る文が無ければ EmptyProposalError（呼ぶ側は今までどおり案を捨てる）。"""
    if not original:
        raise EmptyProposalError("今のレシピが無い")
    old = Recipe.from_dict(yaml.safe_load(original) or {})
    if old.empty_text_all or old.empty_text_each or old.empty_text_entries:
        # empty_text は 1 つ当たれば 0 頭になる。節や一覧ごとに見ている掲載元に足すと、片方だけ 0 頭の日も 0 頭になる
        raise EmptyProposalError("節や一覧ごとに 0 頭の文を見る掲載元")
    added = [t for t in dict.fromkeys(str(s).strip() for s in new.empty_text or []) if t and t not in old.empty_text]
    if not added:
        raise EmptyProposalError("empty_text に足した文が無い")
    probe = replace(old, empty_text=added)  # 足した文だけを、build と同じ関数（empty_hits）で当てる
    ex = Executor(fetcher, probe)
    with cpu_limit():
        docs = ex.resolve(source.url)
    pool = list(docs) + [d for d in ex.visited if d not in docs]
    # empty_hits は全部の文書をつないで探す。urls が空なのは、2 つの文書の継ぎ目にだけある文なので使わない
    today = {h.detail: h for h in empty_hits(probe, pool) if h.kind == "empty_text" and h.urls}
    if not today:
        raise EmptyProposalError("足した文が今日のページに無い")
    # 1 つのレシピを使う掲載元が複数あれば、全部の保存ページを見る（足した文は全部に効く）
    peers = [s.slug for s in load_sources() if s.recipe_path == source.recipe_path and s.slug != source.slug]
    saved = [saved_docs(last_ok_dir, slug, old) for slug in (source.slug, *peers)]
    on_saved = {h.detail for _, ds in saved for h in empty_hits(probe, ds) if h.kind == "empty_text"}
    # 足す文は公開の PR とレシピに残るので、連絡先に見えるものが入った文も使わない
    texts = [t for t in today if t not in on_saved and not _BAD_DIGITS.search(t) and not mask_contacts(t)[1]]
    if not texts:
        raise EmptyProposalError("足した文が、子がいた日のページにも出ているか、連絡先か数字を含む")
    recipe_text = insert_texts(original, texts)
    with cpu_limit():
        res = build(source, Recipe.from_dict(yaml.safe_load(recipe_text)), docs, ex.visited)
    if res.animals or res.empty_evidence != "empty_text":
        raise EmptyProposalError("今のレシピに文を足しても 0 頭と確定できない")
    return recipe_text, {
        "texts": texts,
        "context": [_context(t, pool) for t in texts],
        "urls": list(dict.fromkeys(u for t in texts for u in today[t].urls)),
        "rows": res.rows,
        "saved": [meta for meta, _ in saved],
        "peers": peers,
    }
