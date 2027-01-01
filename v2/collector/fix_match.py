"""AI が直したレシピの読みと、AI が書き写した一覧を 1 頭ずつ突き合わせる（W006 T704）。

読みは、直したレシピを今夜のページに当てた結果（extract.Result）。一覧は night_ask の答えの animals（値はページの文字のまま）。
この 2 つが 1 頭ずつ合ったときだけ、読みを公開してよい。いちばん避けたいのは、違う子や、違う子の写真・場所を出すこと。

出すのは、一覧で確かめられた値だけ。人が書いた指定のままでも、表の作りが変われば別の場所を読む（場所に犬種、番号に電話の一部）ので、
一覧に無い値は空にして載せる。AI が変えた指定が、一覧に無い値や、一覧の言葉の途中だけ（「黒白」の「白」）を読んだら、案ごと使わない（直させる）。

決まりは、今の正しいレシピの読みと AI の一覧を比べて決めた（2026-12-31 実測。288 掲載元・1,064 頭。違う値やほかの子の値を読んだ例は 0、
どれかの値を空にするのは約 40 掲載元で、子が消える掲載元は 0）。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterator
from typing import Any, NamedTuple
from urllib.parse import unquote, urlsplit

from .empty_watch import usable
from .errors import host_of
from .extract import Result
from .night_ask import _IMAGE_FILE, _among
from .recipe import Row

FIELDS = {"management_no": "番号", "name": "名前", "sex": "性別", "age": "年齢", "breed": "種類", "color": "毛色", "size": "大きさ",
          "shelter_date": "日付", "location": "場所"}
_ORDER = ("photo", "detail", "species", *FIELDS)           # 知らせる順。間違えると困るものから
_LOOSE = ("name", "age")                                   # 人が見出しごと読ませている掲載元があるので、元の指定のままなら、違っても案は使う項目
_EXACT = ("management_no", "shelter_date")                 # _same が含む関係を同じとみなさない項目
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


def _path(url: Any) -> str:
    """見比べる形にした URL。写真の ? の後ろは、同じ写真でも変わるので見ない（a.jpg?v=2）。"""
    p = urlsplit(str(url or ""))
    path = re.sub(r"^(?:\.{0,2}/)+", "", unquote(p.path)).rstrip("/").lower()
    return _SIZE_SUFFIX.sub("", path) if _IMAGE_FILE.search(path) else path + (f"?{p.query.lower()}" if p.query else "")


def _same_url(full: Any, raw: Any, hosts: Collection[str | None]) -> bool:
    """raw は、ページに書いてあるままの src か href。相対なら、hosts のサイトで道の終わりがそろえば同じとみなす。
    ファイル名だけでは比べない（どの子の写真も /<番号>/large_image.jpeg の掲載元がある）。"""
    a, b, to = _path(full), _path(raw), urlsplit(str(raw or "")).netloc.lower()
    return bool(b) and urlsplit(str(full or "")).netloc.lower() in ({to} if to else hosts) and (
        a == b or a.endswith("/" + b) or (b[0] == "?" and a.endswith(b)))


def _within(x: str, y: str) -> bool:
    """y の中に x があるか。「3歳」は「13歳」の中にあるとみなさない。"""
    return bool(x) and re.search((r"(?<!\d)" if x[0].isdigit() else "") + re.escape(x) + (r"(?!\d)" if x[-1].isdigit() else ""), y) is not None


def _whole(a: Any, b: Any) -> bool:
    """同じか、片方の言葉が全部もう片方にあるか。「ハナ」と「ハナ（仮）」はそう。「ハナ」と「ハナコ」、「白」と「黒白」は違う。"""
    v, w = ({x for x in re.split(r"[\W_]+", _nfkc(x).lower()) if x} for x in (a, b))
    return _text(a) == _text(b) or (bool(v and w) and (v <= w or w <= v))


def _same(field: str, a: Any, b: Any) -> bool:
    if field == "sex":
        return _sex(a) == _sex(b)
    if field == "management_no":   # 「R08-17」と「R8-17」、「No.260082」と「260082」は同じ番号
        a, b = (re.sub(r"(?<!\d)0+(?=\d)", "", _nfkc(x)) for x in (a, b))
        return _among(a, [b]) or _text(a) == _text(b)
    if field == "shelter_date" and (x := _ymd(a)) and (y := _ymd(b)):
        return x[1:] == y[1:] and (x[0] is None or y[0] is None or x[0] == y[0])
    if field == "name":
        return _whole(a, b)
    s, t = _text(a), _text(b)
    return s == t or _within(s, t) or _within(t, s)


def _swallowed(field: str, v: Any, w: Any) -> bool:
    """一覧の値 w よりずっと長く、ほかの文まで読んでいそうか。日付は書き方で長さが変わるので、数字と年月日のほかの字で比べる。"""
    n, m = (len(re.sub(r"\d|令和|平成|[年月日曜時分頃]", "", _text(x)) if field == "shelter_date" else _text(x)) for x in (v, w))
    return n >= m + _SWALLOWED


# --- 同じ子どうしを組にする ------------------------------------------------------------------------
def _score(x: dict[str, Any], a: dict[str, Any], hosts: Collection[str | None]) -> int:
    """同じ子らしさ。目印（写真・番号・ページ・名前）が両方にあるのに 1 つも合わなければ、性別や毛色が同じでも 0（違う子）。
    組にすると、もう見つかった子が、案の読み落とした子の代わりに載る。"""
    marks = []
    if x["photo"] and a.get("photo"):
        marks.append(6 * _same_url(x["photo"], a["photo"], hosts))
    if x["management_no"] and a.get("management_no"):
        marks.append(5 * _same("management_no", x["management_no"], a["management_no"]))
    if _same_url(x["source_url"], a.get("url"), hosts) or (x["page"] and a.get("url")):
        marks.append(5 * _same_url(x["source_url"], a["url"], hosts))
    if x["name"] and a.get("name"):
        marks.append(3 if _text(x["name"]) == _text(a["name"]) else int(_same("name", x["name"], a["name"])))
    if marks and not any(marks):
        return 0
    return sum(marks) + sum(1 for f in ("sex", "breed", "color", "shelter_date", "location") if x[f] and a.get(f) and _same(f, x[f], a[f]))


def _pair(read: list[dict[str, Any]], listed: list[dict[str, Any]], hosts: Collection[str | None]) -> dict[int, int]:
    """読みの何番目が、一覧の何番目か。よく合う順に組にする。同じくらい合うなら、並びの順。合う所が 1 つも無ければ組にしない。"""
    out: dict[int, int] = {}
    for s, j, k in sorted(((_score(x, a, hosts), -j, -k) for j, x in enumerate(read) for k, a in enumerate(listed)), reverse=True):
        if s and -j not in out and -k not in out.values():
            out[-j] = -k
    return out


def same_animal(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """違う掲載元の 2 頭（どちらもレシピの読み）が、同じ子か。番号は一覧ごとに 1 から振る市があるので、日付か場所まで見る。"""
    if a["image_url"] and a["image_url"] == b["image_url"]:
        return True
    both = [f for f in ("shelter_date", "location", "sex", "species") if a[f] and b[f]]
    return (usable(a["management_no"] or "") and a["management_no"] == b["management_no"] and host_of(a["source_url"]) == host_of(b["source_url"])
            and not {"shelter_date", "location"}.isdisjoint(both) and all(_same(f, a[f], b[f]) for f in both))


# --- 違いを挙げる -----------------------------------------------------------------------------
def who(a: dict[str, Any]) -> str:
    """どの子のことかが分かる 1 行。"""
    keys = {"management_no": "番号", "name": "名前", "sex": "性別", "shelter_date": "日付", "photo": "写真"}
    return "・".join(f"{label}={a[k]}" for k, label in keys.items() if a.get(k))


class _Said(NamedTuple):
    """1 つの違い。how は bad（案を使わない）・hide（その値を出さない）・note（知らせるだけ）。文は「{head}{tail}」。"""

    how: str
    key: str
    head: str
    tail: str = ""


def _values(x: dict[str, Any], a: dict[str, Any], others: list[dict[str, Any]], kept: set[str], reads: set[str]) -> Iterator[_Said]:
    for f, label in FIELDS.items():
        v, w, keep = x[f], a.get(f), f in kept
        same = bool(v and w and _same(f, v, w) and (keep or f in ("sex", *_EXACT) or _whole(v, w)))
        theirs = v and f != "sex" and not (same if f in _EXACT else _text(v) == _text(w)) and any(_text(v) == _text(o.get(f)) for o in others)
        if theirs and not (keep and (same or not w)):   # 「雑種」のように、たまたま同じだけの値もある
            yield _Said("bad", f, f"{label}「{v}」は、一覧ではほかの子の値")
        elif v and w and (not same or theirs or _swallowed(f, v, w)):
            yield _Said("hide" if keep and (same or f in _LOOSE) else "bad", f, f"{label}が一覧と違う", f": 読み「{v}」 一覧「{w}」")
        elif v and not w:
            yield _Said("hide" if keep else "bad", f, f"{label}「{v}」が、一覧には無い")
        elif w and not v and f in reads:
            yield _Said("bad" if f in _MUST else "note", f, f"{label}が読めていない", f"（一覧では「{w}」）")


def _same_row(row: Row | None, photo: str, others: list[dict[str, Any]]) -> bool:
    """一覧の写真が、読んだ行の中にあり、その行にほかの子の写真は無いか（1 頭に何枚もある子の別の 1 枚か、「募集中」などの印の画像を読んだ）。"""
    if row is None or row.el is None:
        return False
    files = {_path(v) for el in row.el.find_all(["img", "a"]) for k in ("src", "data-src", "data-original", "href") if (v := el.get(k))}
    return _path(photo) in files and not any(_path(o["photo"]) in files for o in others if o.get("photo"))


def _signs(x: dict[str, Any], a: dict[str, Any], others: list[dict[str, Any]], row: Row | None, kept: set[str], reads: set[str],
           hosts: Collection[str | None]) -> Iterator[_Said]:
    """写真・個別ページ・動物の種類の違い。"""
    p, q = x["photo"], a.get("photo")
    if p and not _same_url(p, q, hosts):
        how = "hide" if "photo" in kept or (q and _same_row(row, q, others)) else "bad"
        if any(_same_url(p, o.get("photo"), hosts) for o in others):
            yield _Said("bad", "photo", f"写真「{p}」は、一覧ではほかの子の値")
        elif q:
            yield _Said(how, "photo", "写真が一覧と違う", f": 読み「{p}」 一覧「{q}」")
        else:
            yield _Said(how, "photo", f"写真「{p}」が、一覧には無い")
    elif q and not p and "photo" in reads and not x.get("photo_withheld"):
        yield _Said("bad", "photo", "写真が読めていない", f"（一覧では「{q}」）")
    u, w = x["page"], a.get("url")
    if u and not _same_url(u, w, hosts):
        how = "note" if row is not None and u == row.doc.url else "hide" if "detail" in kept else "bad"   # note: その子を読んだページそのもの
        if any(_same_url(u, o.get("url"), hosts) for o in others):
            yield _Said("bad", "detail", f"個別ページ「{u}」は、一覧ではほかの子の値")
        elif w:
            yield _Said(how, "detail", "個別ページが一覧と違う", f": 読み「{u}」 一覧「{w}」")
        elif how != "note":
            yield _Said(how, "detail", f"個別ページ「{u}」が、一覧には無い")
    s, t = x["species"], _species(a.get("species"))
    if s and t and s != t:
        yield _Said("bad", "species", "動物の種類が一覧と違う", f": 読み「{s}」 一覧「{a['species']}」")
    elif s and not t and "species" in reads:
        yield _Said("hide" if "species" in kept else "bad", "species", f"動物の種類「{s}」が、一覧には無い")
    elif t and not s:
        yield _Said("note", "species", "動物の種類が読めていない", f"（一覧では「{a['species']}」）")


class Compared(NamedTuple):
    """突き合わせた結果。"""

    bad: list[str]     # 案を使わない理由
    notes: list[str]   # 使うときに、人に知らせること
    hide: list[tuple[dict[str, Any], dict[str, Any]]]   # 使うときに、出さない値（res の子, 書き換える値）


def compare(res: Result, listed: list[dict[str, Any]], *, kept: set[str], reads: set[str], hosts: Collection[str | None]) -> Compared:
    """kept は今のレシピと同じ指定の項目（FIELDS の名前と photo・detail・species）、reads は今のレシピがページから読んでいる項目（FIELDS の名前と
    photo・species）、hosts はこの掲載元のサイト。"""
    rows = {a["id"]: row for row, animals, _ in res.traced for a in animals}
    read = [{**a, "photo": a["image_url"], "page": a["source_url"] if a["id"] in res.detail_ids else None} for a in res.animals]
    pairs = _pair(read, listed, hosts)
    bad = [f"一覧にいるのに、読めなかった子: {who(a)}" for k, a in enumerate(listed) if k not in pairs.values()]
    bad += [f"一覧に無いのに、読んだ子: {who(x)}" for j, x in enumerate(read) if j not in pairs]
    told: dict[tuple[str, str], list[str]] = {}   # 同じことは、1 頭目の文と、ほかの頭数にまとめる
    hide: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for j, k in sorted(pairs.items()):
        x, a, row, others = read[j], listed[k], rows.get(read[j]["id"]), [o for i, o in enumerate(listed) if i != k]
        for how, key, head, tail in (*_values(x, a, others, kept, reads), *_signs(x, a, others, row, kept, reads, hosts)):
            if how == "bad":
                bad.append(f"{j + 1}番目の子の{head}{tail}")
                continue
            told.setdefault((key, how), []).append(f"{j + 1}番目の子の{head}{'ので出していない' if how == 'hide' else ''}{tail}")
            if how == "hide":
                hide.append((res.animals[j], {"image_url": None, "photo_withheld": True} if key == "photo" else
                             {"source_url": row.doc.url if row else None} if key == "detail" else {key: None}))
    notes = [said[0] + (f"（ほか {len(said) - 1} 頭も）" if len(said) > 1 else "") for _, said in sorted(told.items(), key=lambda t: _ORDER.index(t[0][0]))]
    return Compared(bad, notes, hide)
