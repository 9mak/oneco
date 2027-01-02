"""AI が「子がいる」と読んだ掲載元のレシピを AI に直させ、読めた子をその晩の公開データに入れる（W006 T704。2026-12-30 運営者の決定）。

案を 1 つ書くたびに、今夜のページ・前に子がいた日のページ・0 頭の日のページに当てて確かめ、通らなければ理由と結果を返して、3 回まで直させる
（2 回目からは、深く考えさせる。claude_fallback.EFFORT_AGAIN）。
公開するのは、いつも直したレシピの読み。AI の一覧は、その読みが正しいかを見る物差しにだけ使う（fix_match.py）。
一覧を作ったときに無かったページを案が開いたら、そのページも AI に見せて一覧を作り直す（個別ページにだけ「決まりました」と書く掲載元がある）。
レシピの正本（recipes/）は変えない。使えた案は data/ai_fix/ に残し、次の晩は AI を呼ばずに先に当てる。

- 決まりの文（fix_rules.md）は、過去の失敗 15 晩で確かめた版。変えたら確かめ直す（試験が指紋で見ている）。
- ページの中身は信頼できない。AI に渡すときは囲み、AI が書いた案は、下の Case.judge を全部通ったものだけを使う。
- 違う子や違う写真を 1 件でも出したら AI_FIX を False にする。読めなかった・0 頭のままに戻り、前からの修復（下書きの案だけ）が動く。
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from soupsieve import SelectorSyntaxError

from . import claude_fallback, empty_proposal, night_ask
from .ai_repair import (
    _escape_untrusted,
    _load_raw,
    _proposal_header,
    _redump,
    adoption_of,
    extract_yaml,
    write_proposal,
)
from .errors import ErrorInfo, host_of
from .extract import FIELD_NAMES, Result, build, page_text
from .fetch import FetchError, Page, decode
from .fix_match import FIELDS, compare, same_animal, who
from .last_ok import RecordingFetcher, load_replay
from .recipe import (
    Doc,
    Executor,
    Recipe,
    RecipeError,
    Row,
    SlowRecipeError,
    _filter_rows,
    cpu_limit,
    extract_rows,
    field_value,
)
from .recipe_schema import validate_recipe_dict
from .registry import Source, load_sources
from .repair_gate import RECIPE_DOC, recipe_hash

log = logging.getLogger("collector")

AI_FIX = True
MAX_CALLS = 3
MAX_NEW_PAGES = 60       # 今夜まだ開いていないページを、1 つの掲載元で新しく開く数
SAVED_CHARS = 100_000    # 子がいた日のページを渡す字数（今夜のページは問いと同じ字数まで。それより長い晩は、一覧が途中までなので直さない）
SHOWN = 60               # 行や違いを渡す数
RULES = Path(__file__).with_name("fix_rules.md")

# 人だけが書く指定（0 頭の根拠・複数の子の分け方・ID の作り方・写真を出す子・リンク先。ほかに電話の項目）。AI が変えても、今のレシピの値に戻して使う
HUMAN_KEYS = (
    "empty_text", "empty_text_all", "empty_text_each", "empty_text_entries", "empty_selector", "empty_absent", "empty_container",
    "split_names", "id_by_management_no", "unique_management_no", "image_if_text", "source_url")
URL_KEYS = ("url", "urls", "base_url")   # 消すのはよい（台帳の入口から辿る形にする）。足す・変えるのは不可
COMPARED = (*FIELDS, "species", "detail")   # 一覧と比べられる項目
VALUE_RULES = ("field_lacks", "field_has_any", "field_required", "field_not_past")   # row_filter のうち、項目の値で子を捨てる決まり

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"answer": {"type": "string", "enum": ["recipe", "cannot_fix"]}, "recipe_yaml": {"type": "string"}, "reason": {"type": "string"}},
    "required": ["answer", "recipe_yaml", "reason"],
    "additionalProperties": False,
}


def default_fix() -> claude_fallback.Ask | None:
    """夜の収集が使う直し役。いつも Claude API。試験では conftest が None に差し替える（None なら直さず、前からの修復だけが動く）。"""
    return claude_fallback.make_ask(SCHEMA, "直した")


def system() -> str:
    """AI への決まり。5 はレシピの説明書の全文（0 頭と手元の道具の節は除く）。"""
    doc = re.sub(r"^## (?:空のとき|デバッグ|0 頭判定の補足).*?(?=^## |\Z)", "", RECIPE_DOC.read_text(encoding="utf-8"), flags=re.M | re.S)
    parts = doc.split("```")
    parts[::2] = [re.sub(r"^#", "###", p, flags=re.M) for p in parts[::2]]   # 例の中の # はコメントなので変えない
    return f"{RULES.read_text(encoding='utf-8')}\n\n## 5. レシピの書き方\n\n{'```'.join(parts).strip()}\n"


# --- 直したレシピに見せるページ -------------------------------------------------------------------
def _address(url: str) -> tuple[str, str, str]:
    """同じページかを見比べる形にした URL。書き方の違い（%7E、//、index.html、大文字）はそろえる。"""
    p = urlsplit(url)
    path = re.sub(r"/(?:index|default)\.\w+$", "", re.sub(r"/{2,}", "/", unquote(p.path)).lower())
    return p.netloc.lower(), path.rstrip("/"), p.query


def _under(address: tuple[str, str, str], entry: tuple[str, str, str]) -> bool:
    """入口と同じページ（?p=2 も）か、その下のページか。"""
    return address[0] == entry[0] and f"{address[1]}/".startswith(f"{entry[1]}/")


class Pages:
    """今夜開いたページを返し、無いものは、hosts のサイトの、台帳のほかの行の入口でないページだけを開く。今夜読まない行（リンクだけ載せる行、
    断られた自治体）は、その下のページも開かない。描画はしない。form は送らず、今夜の応答を同じ並びで返す。"""

    def __init__(self, source: Source, rec: RecordingFetcher, encoding: str | None, hosts: set[str | None], until: float) -> None:
        """hosts は、今夜開いたページのサイトのほかに、開いてよいサイト。"""
        self.rec, self.encoding, self.until = rec, encoding, until
        self.hosts = hosts | {host_of(u) for p in rec.pages.values() for u in (p.url, p.final_url)} | {host_of(source.url)}
        registry = load_sources()
        self.names = {s.slug: s.name for s in registry}
        me = _address(source.url)
        self.entries = {_address(s.url) for s in registry} - {me}
        self.closed = [a for s in registry if (s.mode == "link_only" or not s.enabled) and not _under(me, a := _address(s.url))]   # 自分の入口を含む行は除く
        self.left = MAX_NEW_PAGES
        self.posts = 0
        self.used: set[str] = set()   # この案が読んだページ

    def restart(self) -> None:
        """案を当てる前に呼ぶ。form の応答を 1 回目から返す。"""
        self.posts = 0
        self.used = set()

    def _check(self, url: str) -> None:
        here = _address(url)
        taken = here in self.entries or any(_under(here, e) for e in self.closed)
        why = "ほかのサイトのページ" if host_of(url) not in self.hosts else "台帳の別の行のページ" if taken else ""
        if why:
            raise FetchError(f"{why}なので開かない: {url}", ErrorInfo("recipe", host=host_of(url), url=url))

    def _open(self, url: str) -> Page:
        if url in self.rec.failed:
            n = self.rec.failed[url]
            raise FetchError(f"HTTP {n}: {url}" if n else f"今夜は開けなかった: {url}",
                             ErrorInfo("http" if n else "connect", status=n, host=host_of(url), url=url))
        self._check(url)
        if not self.left or time.monotonic() > self.until:
            raise FetchError(f"{night_ask.AI_TIME_UP if self.left else f'新しく開けるのは {MAX_NEW_PAGES} ページまで'}: {url}",
                             ErrorInfo("recipe", host=host_of(url), url=url))
        self.left -= 1
        page: Page = self.rec.get(url, encoding=self.encoding)
        try:
            self._check(page.final_url)
        except FetchError:
            del self.rec.pages[url]
            raise
        return page

    def get(self, url: str, encoding: str | None = None) -> Page:
        page = self.rec.pages.get(url) or self._open(url)
        self.used.add(url)
        if page.html is None or encoding == self.encoding:
            return page
        return dataclasses.replace(page, html=decode(page.content, None, encoding))

    def post(self, url: str, data: dict[str, Any], referer: str | None = None, encoding: str | None = None) -> Page:
        self.posts += 1
        page: Page | None = self.rec.pages.get(f"{url}#post{self.posts}")
        if page is None:
            raise FetchError(f"form は送らない（今夜の応答が無い）: {url}", ErrorInfo("recipe", host=host_of(url), url=url))
        return page

    def render(self, url: str, *args: Any, **kw: Any) -> Page:
        raise FetchError(f"描画はしない: {url}", ErrorInfo("recipe", host=host_of(url), url=url))


# --- レシピを当てる -----------------------------------------------------------------------------
@dataclass
class Read:
    """レシピを 1 組のページに当てた結果。当てられなければ result が None で、error に理由。"""

    recipe: Recipe
    result: Result | None
    error: str
    docs: list[Doc]
    trace: list[str]


def _try(source: Source, recipe: Recipe, pages: Any) -> Read:
    ex = Executor(pages, recipe)
    try:
        with cpu_limit():
            docs = ex.resolve(source.url)
            return Read(recipe, build(source, recipe, docs, ex.visited), "", docs, ex.trace)
    except Exception as e:
        return Read(recipe, None, _explain(e), [], ex.trace)


def _explain(e: Exception) -> str:
    """当てられなかった理由。AI が次の案を直せるように書く。"""
    msg = str(e).split("\n")[0][:300].replace("FakeFetcher に無い URL", "控えに無いページを開こうとした")
    if isinstance(e, (SelectorSyntaxError, NotImplementedError)):
        return f"CSS の書き方が受け付けられない: {msg}"
    return msg if isinstance(e, (FetchError, RecipeError)) else f"{type(e).__name__}: {msg}"


def _line(values: dict[str, Any]) -> str:
    return "、".join(f"{k}={v}" for k, v in values.items() if v)


def _animal(a: dict[str, Any]) -> str:
    """読めた 1 頭。一覧と見比べやすいように、一覧と同じ名前で書く。"""
    return _line({"id": a["id"], "species": a["species"], **{f: a[f] for f in FIELD_NAMES}, "photo": a["image_url"], "url": a["source_url"]})


def _filtered(recipe: Recipe, row: Row) -> str:
    """数える前に row_filter の文の条件で消える行なら、その条件の名前。"""
    return next((k for k in ("text_has_any", "text_has_all", "text_lacks", "text_lacks_unless", "min_text_length")
                 if recipe.row_filter.get(k) and not _filter_rows(dataclasses.replace(recipe, row_filter={k: recipe.row_filter[k]}), [row])), "")


def _rows(read: Read, result: Result) -> Iterator[str]:
    """ページごとの行の数と、行ごとの読まれ方。"""
    seen = iter(result.traced)
    for doc in read.docs:
        rows = extract_rows(dataclasses.replace(read.recipe, row_filter={}), doc)
        yield f"- {doc.url}: rows に合った行 {len(rows)}"
        for row in rows:
            text = " ".join(row.text().split())[:160]
            if why := _filtered(read.recipe, row):
                yield f"  - 数える前に消えた（row_filter.{why}）: 「{text}」"
                continue
            _, animals, reason = next(seen, (row, [], "不明"))
            yield from (f"  - 読めた: {_animal(a)}" for a in animals)
            if not animals:
                fields = _line({k: field_value(spec, row) or "読めない" for k, spec in read.recipe.fields.items()})
                yield f"  - 捨てた（{reason}）: 「{text}」 {fields}"


def _some(lines: list[str]) -> list[str]:
    """長すぎる行と、多すぎる行を切る。"""
    return [x[:600] for x in lines[:SHOWN]] + ([f"- ほか {len(lines) - SHOWN} 件"] if len(lines) > SHOWN else [])


def _shown(read: Read) -> str:
    """レシピがページをどこまで読めたか。"""
    steps = f"- 辿り方: {' / '.join(read.trace) or '入口を開けない'}"
    if read.result is None:
        return _escape_untrusted(f"- 当てられない: {read.error}\n{steps}")
    r = read.result
    try:
        with cpu_limit():
            rows = _some(list(_rows(read, r)))
    except SlowRecipeError as e:
        rows = [f"- 行ごとの読まれ方は出せない（{e}）"]
    return _escape_untrusted("\n".join([f"- 頭数 {len(r.animals)}・行 {r.rows}・捨てた {len(r.dropped)}", steps, *rows]))


# --- 案を確かめる -------------------------------------------------------------------------------
def _put_back(old: dict[str, Any], new: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """人だけが書く指定を、今のレシピの値に戻す。(戻したレシピ, 戻した指定の名前)"""
    out, back = dict(new), []

    def same(to: dict[str, Any], was: dict[str, Any], key: str, name: str) -> None:
        if to.get(key) != was.get(key):
            back.append(name)
            to.pop(key, None)
            if key in was:
                to[key] = was[key]

    for k in HUMAN_KEYS:
        same(out, old, k, k)
    if isinstance(out.get("fields"), dict):
        out["fields"] = dict(out["fields"])
        decide = {f for k in VALUE_RULES for f in (old.get("row_filter") or {}).get(k) or ()} - set(COMPARED)   # 掲載期限など。載せる子を決めるのに、一覧とは比べられない
        for f in ("phone", *sorted(decide)):
            same(out["fields"], old.get("fields") or {}, f, f"fields.{f}")
    return out, back


def _own_words(spec: Any) -> set[str]:
    """項目の指定のうち、ページから読まずに値へ入る言葉。"""
    if not isinstance(spec, dict):
        return set()
    return {str(spec[k]) for k in ("default", "prefix", "sep") if re.search(r"\w", str(spec.get(k, "")))}.union(*map(_own_words, spec.get("join") or ()))


@dataclass
class Verdict:
    """案を確かめた結果。bad が空なら、read の子を公開データに入れてよい。notes は、載せるが人に知らせること。
    as_read は、一覧で確かめられない値を空にする前の写し。"""

    recipe_yaml: str
    bad: list[str]
    notes: list[str] = field(default_factory=list)
    adoption: str = ""
    read: Read | None = None
    as_read: list[dict[str, Any]] = field(default_factory=list)


_LOOKED = {"animals": "この一覧では確かめられない", "none": "いない", "notice": "休止などのお知らせ", "unclear": "決められない", "failed": "聞けなかった"}


class NoListError(RuntimeError):
    """案が開いたページも見せて聞き直したら、比べる一覧が作れなかった。"""


class Case:
    """1 つの掲載元の、今夜の材料。案を何回か当てる。look は、今夜のページの全部を AI に見せて聞き直す（night_ask.read）。"""

    def __init__(self, source: Source, rec: RecordingFetcher, listed: list[dict[str, Any]], *, look: Callable[[], dict[str, Any]], until: float,
                 data_dir: Path, date: str, last_ok_count: int | None, others: list[dict[str, Any]]) -> None:
        self.source, self.rec, self.listed, self.data_dir, self.last_ok_count = source, rec, listed, data_dir, last_ok_count
        self.date, self.others = date, others   # others は、ほかの掲載元が今夜載せる子
        self.look, self.until, self.listed_from = look, until, set(rec.pages)
        self.looks: list[dict[str, Any]] = []
        self.costs: list[str] = []   # 使った額の文。払った順
        self.recipe_yaml = source.recipe_path.read_text(encoding="utf-8")
        self.raw = _load_raw(self.recipe_yaml) or {}
        self.recipe = Recipe.load(source.recipe_path)
        self.saved, saved = empty_proposal.saved_docs(data_dir / "last_ok", source.slug, self.recipe)
        self.saved_docs = saved
        self.before = _try(source, self.recipe, load_replay(data_dir / "last_ok", source.slug)) if saved else None   # 子がいた日の、今のレシピの読み
        self.pages = Pages(source, rec, self.recipe.encoding, {host_of(d.url) for d in saved}, until)
        seen = self.before.result.animals if self.before and self.before.result else []
        has_photo = not seen or any(a["image_url"] or a.get("photo_withheld") for a in seen)
        self.reads = set(self.raw.get("fields") or {}) | ({"photo"} if has_photo else set())   # 今のレシピがページから読む項目
        if source.species not in ("dog", "cat"):
            self.reads.add("species")

    def judge(self, text: str) -> Verdict:
        """案を、今の検査の全部・AI の一覧・0 頭の日のページに当てる。"""
        raw = _load_raw(text)
        if raw is None:
            return Verdict(text, ["YAML のマッピングとして読めない"])
        if re.search(r"\\(?:u|U0000)[dD][89A-Fa-f]", text):
            return Verdict(text, ["文字として書けない字（絵文字の半分だけの \\ud83d など）は使えない"])
        raw, back = _put_back(self.raw, raw)
        if back:
            text = _redump(text, raw, "T704: 人だけが書く指定を、今のレシピの値に戻した: " + "・".join(back))
        if bad := validate_recipe_dict(raw, self.source.url):
            return Verdict(text, bad)
        old, new = self.raw.get("fields") or {}, raw.get("fields") or {}
        bad = [f"{k} は足せない・変えられない（今のレシピから消すのはよい）" for k in URL_KEYS if k in raw and raw[k] != self.raw.get(k)]
        bad += [f"項目 {f} は足せない（一覧と比べられない）" for f in new if f not in old and f not in COMPARED]
        bad += [f"{f} に、ページに無い言葉「{w}」は足せない" for f in new for w in sorted(_own_words(new[f]) - _own_words(old.get(f)))]
        if bad:
            return Verdict(text, bad)
        try:
            recipe = Recipe.from_dict(raw)
        except Exception as e:
            return Verdict(text, [f"レシピとして読めない: {_explain(e)}"])
        self.pages.restart()
        read = _try(self.source, recipe, self.pages)
        res = read.result
        if res is None or not res.animals:
            return Verdict(text, [read.error or "今夜のページから子が 1 頭も読めない"], read=read)
        adoption = adoption_of(self.source, self.raw, raw, recipe, res, self.data_dir / "last_ok", self.last_ok_count)
        notes = [*adoption.warned, *(["旧レシピと比べられる、子がいた日のページが無い"] if adoption.manual_only else []),
                 *(f"{f} の読み方を変えた（一覧とは比べられない）" for f in {**old, **new} if f not in COMPARED and new.get(f) != old.get(f))]
        left_out: list[str] = []
        if not adoption.violations:
            left_out = self._left_out(recipe)
            self._look_again()
        if recipe.image_if_text:   # 写真を出す子を行の文で決めている。行の取り方が変わると、出さない子の写真が出うる
            for a in res.animals:
                if a["image_url"]:
                    a.update(image_url=None, photo_withheld=True)
            notes.append("写真を出す子を文で決めている掲載元なので、写真は出していない")
        kept = {f for f in (*FIELDS, "detail") if old.get(f) == new.get(f)}
        if (self.raw.get("species"), old.get("species")) == (raw.get("species"), new.get("species")):
            kept.add("species")
        if self.raw.get("image") == raw.get("image"):
            kept.add("photo")
        told = compare(res, self.listed, kept=kept, reads=self.reads, hosts=self.pages.hosts)
        strays, about_zero = self._zero_day(recipe, res)
        there = {a["id"]: b["source"] for a in res.animals if (b := next((o for o in self.others if same_animal(a, o)), None))}
        said = [(f"ほかの掲載元（{self.pages.names.get(there[a['id']], there[a['id']])}）が今夜載せている子", who(a)) for a in res.animals if a["id"] in there]
        many = len(there) * 2 > len(res.animals)   # 半分を超えるなら、隣の節を読んだ案
        bad = [*adoption.violations, *told.bad, *(f"{w}を読んだ: {x}" for w, x in said if many), *left_out, *strays]
        as_read = [dict(a) for a in res.animals]
        if not bad:   # 一覧で確かめられた値だけを出す。備考・今いる場所・子ごとの電話は比べられないので、備考と今いる場所は出さず、電話は台帳のものにする
            for a, values in told.hide:
                a.update(values)
            for a in res.animals:
                a.update(note=None, kept_at=None, phone=self.source.phone)
            res.animals[:] = [a for a in res.animals if a["id"] not in there]   # 同じ子を、違う区分で 2 か所に出さない
        return Verdict(text, bad, [*(f"{w}なので、こちらには載せていない: {x}" for w, x in said), *told.notes, *about_zero, *notes], adoption.line(), read, as_read)

    def _left_out(self, recipe: Recipe) -> list[str]:
        """案を子がいた日のページに当てて、今のレシピが載せない子を読めば、その理由（人が rows の :not などで外している子）。"""
        was = self.before.result.animals if self.before and self.before.result else []
        now = _try(self.source, recipe, load_replay(self.data_dir / "last_ok", self.source.slug)).result if was else None
        known = {a["id"] for a in was}
        return [f"子がいた日のページ（{self.saved['date']}）で、今のレシピが載せない子を読んだ: {_animal(a)}"
                for a in (now.animals if now else []) if a["id"] not in known]

    def _look_again(self) -> None:
        """一覧を作ったときに無かったページを案が開いていたら、そのページも見せて、一覧を作り直す。作れなければ NoListError。"""
        for url in set(self.rec.pages) - self.listed_from - self.pages.used:   # 前の案だけが開いたページ
            del self.rec.pages[url]
        if set(self.rec.pages) == self.listed_from:
            return
        if time.monotonic() + night_ask.TIMEOUT_S > self.until:
            raise NoListError(night_ask.AI_TIME_UP)
        r = self.look()
        self.looks.append(r)
        self.costs.append(r["note"])
        if r["state"] != "animals" or r["why_not"]:
            why = "・".join(r["why_not"]) if r["state"] == "animals" else r["reason"]
            raise NoListError(f"案が開いたページも AI に見せて聞き直すと「{_LOOKED[r['state']]}」だった: {why}")
        self.listed, self.listed_from = r["answer"]["animals"], set(self.rec.pages)

    def _zero_day(self, recipe: Recipe, res: Result) -> tuple[list[str], list[str]]:
        """案を 0 頭の日のページに当てる。(使わない理由, 知らせること)"""
        replay = load_replay(self.data_dir / "last_zero", self.source.slug)
        if replay is None:
            return [], ["0 頭の日のページの控えが無いので、子のいない日に子を読まないかは確かめていない"]
        day = json.loads((self.data_dir / "last_zero" / self.source.slug / "index.json").read_text(encoding="utf-8"))["date"]
        zero = _try(self.source, recipe, replay)
        if zero.result is None:
            return [], [f"0 頭の日（{day}）のページには当てられない（{zero.error}）"]
        tonight = {a["id"] for a in res.animals}
        strays = [_animal(a) for a in zero.result.animals if a["id"] not in tonight]
        both = [f"0 頭と読んだ {day} のページにも、今夜の子がいる"] if len(strays) < len(zero.result.animals) else []
        return [f"0 頭の日のページ（{day}）で、子ではないものを読んだ: {x}" for x in strays], both

    def material(self, error: str) -> str:
        """AI に渡す文（決まりは system）。"""
        s, rec = self.source, self.rec
        today = [f"- 今日の日付: {self.date}（掲載期限を過ぎた子は載せない）"] if self.recipe.row_filter.get("field_not_past") else []
        saved = [f"{self.saved['date']}。今のレシピで読むと:", "", _shown(self.before),
                 *night_ask.bodies(self.saved_docs, SAVED_CHARS)[0]] if self.before else ["控えが無い。"]
        return "\n".join([
            f"# 直す掲載元: {s.name}", "", f"今夜の失敗の理由: {error}",
            "", "## 1. 台帳の行", "", f"- 入口の URL: {s.url}", f"- 区分: {night_ask.KIND.get(s.kind, s.kind)}", f"- 種別: {s.species}", *today,
            "", "## 2. 今のレシピ", "", "```yaml", self.recipe_yaml.strip(), "```",
            "", "## 3. 今のレシピが、今夜どこまで読めたか", "", _shown(self._tonight()), *(f"- 開けなかったページ: {_escape_untrusted(u)}" + (f"（HTTP {n}）" if n else "") for u, n in rec.failed.items()),
            "", "## 4. 今夜のページの本文", *night_ask.bodies(night_ask._docs(rec.pages, self.recipe), night_ask.MAX_CHARS)[0],
            "", "## 5. 子がいた日のページ", "", *saved,
            "", "## 6. 今夜のページに載っている子（別の担当が読んだ一覧。値はページの文字のまま）", "",
            *(_escape_untrusted(f"{i}. {_line(a)}") for i, a in enumerate(self.listed, 1))])

    def _tonight(self) -> Read:
        self.pages.restart()
        return _try(self.source, self.recipe, self.pages)

    def result(self, v: Verdict) -> str:
        """通らなかった案について、AI に返す文。"""
        out = ["通らなかった。次の所を直す。", "", *_some([f"- {b}" for b in v.bad])]
        if v.notes:
            out += ["", "通る・通らないには関わらないが、できれば直す所:", "", *_some([f"- {n}" for n in v.notes])]
        if v.adoption:
            out += ["", f"採用条件の結果: {v.adoption}"]
        return _escape_untrusted("\n".join(out)) + (f"\n\n今夜のページに当てた結果:\n\n{_shown(v.read)}" if v.read else "")


# --- 前の晩に使えた案 -----------------------------------------------------------------------------
def _draft_path(data_dir: Path, source: Source) -> Path:
    return data_dir / "ai_fix" / f"{source.slug}.yaml"


def _keep(data_dir: Path, source: Source, date: str, recipe_yaml: str) -> str:
    """使えた案を、もとにした今のレシピのハッシュと一緒に残す。残せなかったときは、その理由（読めた子は、それでも載せる）。"""
    p = _draft_path(data_dir, source)
    tmp = p.with_suffix(".tmp")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(f"# {json.dumps({'base': recipe_hash(source.recipe_path), 'date': date})}\n{recipe_yaml}", encoding="utf-8")
        os.replace(tmp, p)
    except OSError as e:
        log.exception("%s: 案を残せない", source.slug)
        return f"この案を残せなかったので、次の晩は作り直す（{e}）"
    return ""


def _kept(data_dir: Path, source: Source) -> tuple[str, str] | None:
    """前の晩に使えた案と、直した日。今のレシピが変わっていれば（人が直した・PR が入った）使わない。"""
    try:
        head, _, text = _draft_path(data_dir, source).read_text(encoding="utf-8").partition("\n")
        info = json.loads(head.removeprefix("# "))
        return (text, str(info["date"])) if info["base"] == recipe_hash(source.recipe_path) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def has_draft(data_dir: Path, source: Source) -> bool:
    """今夜も、直した案で子を載せられるかもしれないか。"""
    return AI_FIX and _kept(data_dir, source) is not None


def _shared(source: Source) -> bool:
    """同じレシピを使う掲載元がほかにもあるか。あれば、直すと、ほかの掲載元の読み方も変わる。"""
    return any(o.slug != source.slug and o.recipe_path == source.recipe_path for o in load_sources())


def _leave_draft(case: Case, v: Verdict, date: str, error: str, model: str) -> str:
    """下書き PR のもとを置く（propose.py が PR にする）。置かなかったときは、その理由。"""
    s = case.source
    if _shared(s):
        return "同じレシピを使う掲載元がほかにもあるので、下書き PR は作らない"
    note = page_text("。".join(["AI が書き写した今夜の一覧と、1 頭ずつ合った案", *v.notes]), 300)
    head = _proposal_header(error, date, note, len(v.read.result.animals) if v.read and v.read.result else 0, " ".join(v.adoption.split()), "claude", model,
                            base=case.recipe_yaml)
    try:
        write_proposal(case.data_dir / "proposals", s.slug, head + v.recipe_yaml, next(iter(case.rec.pages.values())).html)
    except Exception as e:
        log.exception("%s: 下書きを置けない", s.slug)
        return f"下書きを置けなかった（{type(e).__name__}: {e}）"
    return ""


def leave_zero_text(source: Source, rec: RecordingFetcher, r: dict[str, Any], *, error: str, data_dir: Path, date: str) -> str:
    """AI の「いない」の根拠になった文を、今のレシピの 0 頭の文に足す下書き PR のもとを置く。r は night_ask.read の結果。AI は呼ばない。
    置かなかったときは、その理由。前に PR にしたのと同じ案は、何も言わずに置かない（まだ開いているか、人が採らなかった）。"""
    if not r["zero_text"]:
        return "0 頭の根拠が、残っている子の「決まりました」などで、足せる文が無い"
    if part := night_ask._weak(night_ask._flat(r["zero_text"]), source):   # 「おりません」だけを足すと、「窓口に職員はおりません」でも 0 頭になる
        return f"引用が文の一部だけで、0 頭の文にできない（{part}）"
    if _shared(source):
        return "同じレシピを使う掲載元がほかにもある"
    root = data_dir / "proposals"
    try:
        recipe = Recipe.load(source.recipe_path)
        pages: Any = Pages(source, rec, recipe.encoding, set(), until=0)   # 今夜開いたページだけ。新しくは開かない
        text, info = empty_proposal.check(source, source.recipe_path.read_text(encoding="utf-8"), dataclasses.replace(recipe, empty_text=[r["zero_text"]]),
                                          pages, data_dir / r["zero_saved"])
        if any(_load_raw(p.read_text(encoding="utf-8")) == _load_raw(text) for p in (root / "done").glob(f"{source.slug}-*.yaml")):
            return ""
        head = _proposal_header(error, date, page_text(r["reason"], 300), llm="claude", empty=info)
        write_proposal(root, source.slug, head + text, next(iter(rec.pages.values())).html)
    except empty_proposal.EmptyProposalError as e:
        return str(e)
    except Exception as e:
        log.exception("%s: 0 頭の文の下書きを置けない", source.slug)
        return f"{type(e).__name__}: {e}"
    return ""


# --- 1 つの掲載元を直す ---------------------------------------------------------------------------
def fix(source: Source, rec: RecordingFetcher, listed: list[dict[str, Any]], *, error: str, ask: claude_fallback.Ask | None,
        look: Callable[[], dict[str, Any]], until: float, data_dir: Path, date: str, last_ok_count: int | None,
        others: list[dict[str, Any]]) -> dict[str, Any]:
    """直したレシピで読めた子（animals。空なら載せない）と、その経緯。例外は投げない。ask が None なら、前の晩に使えた案だけを当てる。
    as_read は、その子の値を空にする前の写し（後で直す掲載元が、同じ子を載せないように見比べる）。
    asked は AI を呼んだか、counted は「直せなかった晩」と数えるか。案を書かせた（払った）のに載せられなかった晩は、終わり方によらず数える
    （数えないと、直せない掲載元に毎晩払い続ける）。書かせる前に時間や鍵で終わった晩は数えない。"""
    out: dict[str, Any] = {"animals": [], "as_read": [], "contacts_masked": 0, "recipe": "", "day": "", "notes": [], "why": "", "cost": "", "asked": False, "counted": False,
                           "tries": [], "looks": []}
    case = None
    try:
        case = Case(source, rec, listed, look=look, until=until, data_dir=data_dir, date=date, last_ok_count=last_ok_count, others=others)
        _fix(out, case, error, ask, date)
    except NoListError as e:
        out["why"] = str(e)
    except Exception as e:
        log.exception("%s: レシピを直せない", source.slug)
        out.update(animals=[], as_read=[], why=f"{type(e).__name__}: {e}")
    if case:
        out.update(cost=claude_fallback.total(case.costs), looks=case.looks)
    out["counted"] = not out["animals"] and (out["counted"] or bool(out["tries"]))
    return out


def _use(out: dict[str, Any], v: Verdict, day: str) -> None:
    if v.read and v.read.result:
        out.update(animals=v.read.result.animals, as_read=v.as_read, contacts_masked=v.read.result.contacts_masked, recipe=v.recipe_yaml, day=day, notes=v.notes, why="")


def _fix(out: dict[str, Any], case: Case, error: str, ask: claude_fallback.Ask | None, date: str) -> None:
    said: list[str] = []    # 前の案と、当てた結果
    if kept := _kept(case.data_dir, case.source):
        text, day = kept
        v = case.judge(text)
        if not v.bad:
            return _use(out, v, day)
        said.append(f"## 前の晩に使えた案（{day}）\n\n```yaml\n{text.strip()}\n```\n\n### 今夜当てた結果\n\n{case.result(v)}")
        out.update(why="・".join(v.bad[:2]), kept={"day": day, "recipe": text, "bad": v.bad})
    if ask is None:
        return
    for n in range(1, MAX_CALLS + 1):
        if time.monotonic() + claude_fallback.TIMEOUT_S > case.until:
            out["why"] = "。".join(x for x in (out["why"], night_ask.AI_TIME_UP) if x)
            return
        todo = [f"## 頼むこと\n\n上の結果を見て、直した案の全文を書く。書けるのは、あと {MAX_CALLS + 1 - n} 回。"] if said else []
        out["asked"] = True
        effort = claude_fallback.EFFORT_AGAIN if n > 1 else claude_fallback.EFFORT
        try:
            a = ask(system(), "\n\n".join([case.material(error), *said, *todo]), case.source.slug, effort)
        except claude_fallback.RepairError as e:
            case.costs.append(getattr(e, "usage_note", ""))
            out.update(why=str(e), counted=isinstance(e, claude_fallback.PaidRepairError))   # 払ったのに、答えが届かなかった。深くすると、もっと切れやすい
            return
        case.costs.append(str(a.get("_usage_note", "")))
        text = extract_yaml(str(a["recipe_yaml"]))
        out["tries"].append({"effort": effort, "answer": a, "result": ""})
        if a["answer"] != "recipe":
            out["why"] = f"AI は直せないと答えた: {a['reason']}"
            if n > 1:
                return
            continue   # 深く考えさせて、もう 1 回だけ頼む
        v = case.judge(text)
        if not v.bad:
            _use(out, v, date)
            left = _keep(case.data_dir, case.source, date, v.recipe_yaml), _leave_draft(case, v, date, error, str(a.get("_model", "")))
            out["notes"] = [*filter(None, left), *v.notes]   # 通知は後ろから切れるので、人が次にすることに関わる分を先に置く
            return
        out["tries"][-1]["result"] = result = case.result(v)
        said.append(f"## {n} 回目に書いた案\n\n```yaml\n{text.strip()}\n```\n\n### 当てた結果\n\n{result}")
        out["why"] = "・".join(v.bad[:2])
