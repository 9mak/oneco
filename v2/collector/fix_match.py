"""AI が直したレシピの読みと、AI が書き写した一覧を 1 頭ずつ突き合わせる（W006 T704）。

読みは、直したレシピを今夜のページに当てた結果（extract.Result）。一覧は night_ask の答えの animals（値はページの文字のまま）。
この 2 つが 1 頭ずつ合ったときだけ、読みを公開してよい。いちばん避けたいのは、違う子や、違う子の写真・場所を出すこと。

決まりは、今の正しいレシピの読みと AI の一覧を 317 掲載元・1,089 頭で比べて決めた（2026-12-30 実測。種類・毛色・大きさ・場所・日付の違いは 0、
ほかの子の値を読んだ例も 0。名前と年齢は、人が見出しごと読ませている掲載元があるので、元の指定のままなら知らせるだけにする）。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from typing import Any
from urllib.parse import unquote, urlsplit

from .extract import Result
from .night_ask import _IMAGE_FILE, _among
from .recipe import Row

FIELDS = {"management_no": "番号", "name": "名前", "sex": "性別", "age": "年齢", "breed": "種類", "color": "毛色", "size": "大きさ",
          "shelter_date": "日付", "location": "場所"}
_LOOSE = ("name", "age")                                   # 元の指定のままなら、違っても知らせるだけにする項目
_MUST = ("shelter_date", "management_no", "location")      # 読めていなければ使わない項目（写真も同じ）
_SWALLOWED = 6                                             # 一覧の値よりこの字数以上長ければ、ほかの文まで読んだとみなす
_SEX = {"オス": "m", "おす": "m", "雄": "m", "♂": "m", "男": "m", "メス": "f", "めす": "f", "雌": "f", "♀": "f", "女": "f"}
_SIZE_SUFFIX = re.compile(r"-\d+x\d+(?=\.\w+$)")            # WordPress の縮小版（a-300x246.jpg と a.jpg は同じ写真）


# --- 値をそろえて比べる -------------------------------------------------------------------------
def _nfkc(v: Any) -> str:
    return unicodedata.normalize("NFKC", str(v or ""))


def _text(v: Any) -> str:
    return re.sub(r"[\W_ー]", "", _nfkc(v)).lower()


def _ymd(v: Any) -> tuple[int | None, int, int] | None:
    s = _nfkc(v)
    if m := re.search(r"(?:令和|R)\s*(\d+|元)\s*[年./-]\s*(\d+)\s*[月./-]\s*(\d+)", s):
        return 2018 + (1 if m[1] == "元" else int(m[1])), int(m[2]), int(m[3])
    if m := re.search(r"(20\d\d)\s*[年./-]\s*(\d+)\s*[月./-]\s*(\d+)", s):
        return int(m[1]), int(m[2]), int(m[3])
    m = re.search(r"(\d+)\s*月\s*(\d+)\s*日", s) or re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", s)
    return (None, int(m[1]), int(m[2])) if m else None


def _sex(v: Any) -> str:
    return "".join(sorted({x for word, x in _SEX.items() if word in _nfkc(v)})) or _text(v)


def _species(v: Any) -> str:
    """一覧の「種類」を dog・cat・other に。決められない書き方（犬猫・不明）は空。"""
    s = str(v or "")
    dog, cat = (re.search(p, s, re.I) is not None for p in ("犬|イヌ|いぬ|dog", "猫|ネコ|ねこ|cat"))
    if dog or cat:
        return "" if dog and cat else "dog" if dog else "cat"
    return "" if not s or "不明" in s else "other"


def _photo(url: Any) -> str:
    p = urlsplit(str(url or ""))
    name = unquote(p.path.rstrip("/").rsplit("/", 1)[-1]).lower()
    return _SIZE_SUFFIX.sub("", name) if _IMAGE_FILE.search(name) else f"{name}?{p.query}"


def _page(url: Any) -> str:
    p = urlsplit(str(url or ""))
    return re.sub(r"^(?:\.{0,2}/)+", "", unquote(p.path)).rstrip("/").lower() + (f"?{p.query.lower()}" if p.query else "")


def _same_page(full: Any, raw: Any) -> bool:
    """raw はページに書いてあるままのリンク（相対のことがある）。"""
    a, b = _page(full), _page(raw)
    return bool(b) and (a == b or a.endswith("/" + b) or (b[0] == "?" and a.endswith(b)))


def _within(x: str, y: str) -> bool:
    """y の中に x があるか。「3歳」は「13歳」の中にあるとみなさない。"""
    return bool(x) and re.search((r"(?<!\d)" if x[0].isdigit() else "") + re.escape(x) + (r"(?!\d)" if x[-1].isdigit() else ""), y) is not None


def _same(field: str, a: Any, b: Any) -> bool:
    if field == "sex":
        return _sex(a) == _sex(b)
    if field == "management_no":   # 「R08-17」と「R8-17」、「No.260082」と「260082」は同じ番号
        a, b = (re.sub(r"(?<!\d)0+(?=\d)", "", _nfkc(x)) for x in (a, b))
        return _among(a, [b]) or _text(a) == _text(b)
    if field == "shelter_date" and (x := _ymd(a)) and (y := _ymd(b)):
        return x[1:] == y[1:] and (x[0] is None or y[0] is None or x[0] == y[0])
    s, t = _text(a), _text(b)
    return s == t or _within(s, t) or _within(t, s)


# --- 同じ子どうしを組にする ------------------------------------------------------------------------
def _score(x: dict[str, Any], a: dict[str, Any]) -> int:
    n = 6 if x["photo"] and a.get("photo") and _photo(x["photo"]) == _photo(a["photo"]) else 0
    n += 5 if x["management_no"] and a.get("management_no") and _same("management_no", x["management_no"], a["management_no"]) else 0
    n += 5 if _same_page(x["source_url"], a.get("url")) else 0
    n += 3 if x["name"] and _text(x["name"]) == _text(a.get("name")) else 0
    return n + sum(1 for f in ("sex", "breed", "color", "shelter_date", "location") if x[f] and a.get(f) and _same(f, x[f], a[f]))


def _pair(read: list[dict[str, Any]], listed: list[dict[str, Any]]) -> dict[int, int]:
    """読みの何番目が、一覧の何番目か。目印（写真・番号・ページ・名前）の合う順に組にし、残りは数が同じで、並びの順に 1 つでも合えば組にする。"""
    out: dict[int, int] = {}
    for s, j, k in sorted(((_score(x, a), -j, -k) for j, x in enumerate(read) for k, a in enumerate(listed)), reverse=True):
        if s >= 3 and -j not in out and -k not in out.values():
            out[-j] = -k
    rest = [j for j in range(len(read)) if j not in out], [k for k in range(len(listed)) if k not in out.values()]
    if len(rest[0]) == len(rest[1]) and all(_score(read[j], listed[k]) for j, k in zip(*rest, strict=True)):
        out.update(zip(*rest, strict=True))
    return out


# --- 違いを挙げる -----------------------------------------------------------------------------
def _who(a: dict[str, Any]) -> str:
    keys = {"management_no": "番号", "name": "名前", "sex": "性別", "shelter_date": "日付", "photo": "写真"}
    return "・".join(f"{label}={a[k]}" for k, label in keys.items() if a.get(k))


def _values(x: dict[str, Any], a: dict[str, Any], others: list[dict[str, Any]], kept: set[str], reads: set[str]) -> Iterator[tuple[bool, str]]:
    for f, label in FIELDS.items():
        v, w = x[f], a.get(f)
        same = bool(v and w and _same(f, v, w))
        if v and not same and f != "sex" and any(_text(v) == _text(o.get(f)) for o in others):
            yield True, f"{label}「{v}」は、一覧ではほかの子の値"
        elif v and w and (not same or (f != "shelter_date" and len(_text(v)) >= len(_text(w)) + _SWALLOWED)):
            yield f not in kept or not (same or f in _LOOSE), f"{label}が一覧と違う: 読み「{v}」 一覧「{w}」"
        elif v and not w:
            yield f not in kept, f"{label}「{v}」が、一覧には無い"
        elif w and not v and f in reads:
            yield f in _MUST, f"{label}が読めていない（一覧では「{w}」）"


def _same_row(row: Row | None, photo: str, others: list[dict[str, Any]]) -> bool:
    """一覧の写真が、読んだ行の中にあり、その行にほかの子の写真は無いか（1 頭に何枚もある掲載元の、別の 1 枚）。"""
    if row is None or row.el is None:
        return False
    files = {_photo(v) for el in row.el.find_all(["img", "a"]) for k in ("src", "data-src", "data-original", "href") if (v := el.get(k))}
    return _photo(photo) in files and not any(_photo(o["photo"]) in files for o in others if o.get("photo"))


def _signs(x: dict[str, Any], a: dict[str, Any], others: list[dict[str, Any]], row: Row | None, kept: set[str], reads: set[str]) -> Iterator[tuple[bool, str]]:
    """写真・個別ページ・動物の種類の違い。"""
    p, q = x["photo"], a.get("photo")
    if p and not (q and _photo(p) == _photo(q)) and any(o.get("photo") and _photo(o["photo"]) == _photo(p) for o in others):
        yield True, f"写真「{p}」は、一覧ではほかの子の値"
    elif p and q and _photo(p) != _photo(q):
        yield not _same_row(row, q, others), f"写真が一覧と違う: 読み「{p}」 一覧「{q}」"
    elif p and not q:
        yield True, f"写真「{p}」が、一覧には無い"
    elif q and not p and "photo" in reads and not x.get("photo_withheld"):
        yield True, f"写真が読めていない（一覧では「{q}」）"
    u, w = x["page"], a.get("url")
    if u and not _same_page(u, w):
        if any(_same_page(u, o.get("url")) for o in others):
            yield True, f"個別ページ「{u}」は、一覧ではほかの子の値"
        elif w:
            yield "detail" not in kept, f"個別ページが一覧と違う: 読み「{u}」 一覧「{w}」"
    s, t = x["species"], _species(a.get("species"))
    if t and s != t:
        yield (True, f"動物の種類が一覧と違う: 読み「{s}」 一覧「{a['species']}」") if s else (
            False, f"動物の種類が読めていない（一覧では「{a['species']}」）")


def compare(res: Result, listed: list[dict[str, Any]], *, kept: set[str], reads: set[str]) -> tuple[list[str], list[str]]:
    """(使わない理由, 知らせておく違い)。kept は今のレシピと同じ指定の項目（FIELDS の名前と、個別ページの detail）、
    reads は今のレシピが読んでいる項目（FIELDS の名前と、写真の photo）。"""
    rows = {a["id"]: row for row, animals, _ in res.traced for a in animals}
    read = [{**a, "photo": a["image_url"], "page": a["source_url"] if a["id"] in res.detail_ids else None} for a in res.animals]
    pairs = _pair(read, listed)
    bad = [f"一覧にいるのに、読めなかった子: {_who(a)}" for k, a in enumerate(listed) if k not in pairs.values()]
    bad += [f"一覧に無いのに、読んだ子: {_who(x)}" for j, x in enumerate(read) if j not in pairs]
    notes: list[str] = []
    for j, k in sorted(pairs.items()):
        x, a, others = read[j], listed[k], [o for i, o in enumerate(listed) if i != k]
        for wrong, said in (*_values(x, a, others, kept, reads), *_signs(x, a, others, rows.get(x["id"]), kept, reads)):
            (bad if wrong else notes).append(f"{j + 1}番目の子の{said}")
    return bad, notes
