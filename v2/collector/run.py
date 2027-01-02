"""全ページ収集 → 日次 JSON と report。"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

import yaml

from . import claude_fallback, empty_watch, night_ask, night_fix, repair_gate
from .errors import TRANSPORT_KINDS, ErrorInfo, error_to_dict, host_of
from .extract import Result, build, empty_hits, page_text
from .fetch import Fetcher, FetchError, Page, page_gone
from .last_ok import RecordingFetcher, cleanup_last_ok, save_last_ok
from .night_ask import AI_TIME_UP
from .publish import build_manifest, publish
from .recipe import Executor, Recipe, RecipeError, cpu_limit
from .registry import ROOT, Source
from .repair_attempts import rotate_attempts, write_attempt
from .state import FAILING, JST, STATE_DIR, RunLock, load_state, save_state, update_sources

log = logging.getLogger("collector")
DATA_DIR = ROOT / "data"
LOG_DIR = Path(os.environ.get("ONECO_LOG_DIR") or ROOT / "logs")

# 回線断の判定（T603）: 接続系エラー（dns/connect/tls/timeout）の failed が、異なるホスト 3 つ以上かつ試行数の 10% 以上。
# 2026-10-04 の回線断は 119/229 ページ・多数のホスト。平常日の接続系 failed は 0〜2 件・1〜2 ホスト（サイト側の一時障害）。
# parser / content / http の失敗は何件あっても回線断にしない（レシピ破損やサイト改修は回線の問題ではない）。
OUTAGE_MIN_HOSTS = 3
OUTAGE_MIN_RATIO = 0.10
# 同一ホストで接続系エラーか 5xx が連続この件数に達したら、その run の残りの同ホストを取りに行かない（T603）。
# 落ちているサイトに 1 ホスト数十件のリクエストを送り続けて遅くなる・迷惑をかけるのを避ける。
BREAKER_TRIP = 3
# report の行のうち、通知と state のための内部の印。公開する latest.json・animals-*.json の sources には入れない
INTERNAL_ROW_KEYS = frozenset({"quarantine_started", "empty_fp", "empty_changed", "contacts_masked", "still_listed", "ai_read", "ai_zero", "ai_saw",
                               "ai_fixed", "zero_draft"})
# 夜の AI（問いと修復）に使う時間は、1 晩でこの秒数まで（T704）。残りが 1 回の上限（問い 10 分・修復 15 分）より短ければ始めない。
# 公開はこの後なので、AI が遅い晩も朝までに出る
AI_NIGHT_S = 30 * 60


def outage(report: list[dict[str, Any]]) -> bool:
    """回線断か（link_only・disabled は分母に入れない）。"""
    tried = [r for r in report if r["status"] in ("ok", "empty", "failed", "ambiguous_empty")]
    transport = [r for r in tried if r["status"] == "failed" and (r.get("error_info") or {}).get("kind") in TRANSPORT_KINDS]
    hosts = {(r["error_info"] or {}).get("host") for r in transport} - {None}
    return bool(tried) and len(hosts) >= OUTAGE_MIN_HOSTS and len(transport) >= OUTAGE_MIN_RATIO * len(tried)


@dataclass
class Collected:
    """collect_one の結果。status: ok | empty | failed | link_only | disabled。
    error は表示用の文字列、error_info は判定用（kind / status / host / phase）。"""

    status: str
    result: Result | None = None
    error: str | None = None
    trace: list[str] = field(default_factory=list)
    error_info: dict[str, Any] | None = None
    recorder: RecordingFetcher | None = None   # 取得した文書。ok のときは last_ok に保存し（T618）、ほかの日は AI に見せる（T704）
    complete: bool = False   # 読めなかった日に、辿るページを最後まで開けていたか（途中で止まった日は、AI が「いない」と読んでも 0 頭にしない。T704）
    empty_fp: dict[str, Any] | None = None   # empty のとき、0 頭の根拠が成立した文書の本文の指紋（T632。empty_watch.fingerprint）
    pages: list[Any] | None = None   # empty のとき、今夜読んだ文書（前に読めた子がまだあるかを見る。T669）

    def __iter__(self):
        return iter((self.status, self.result, self.error, self.trace))


def _as_collected(c: Any) -> Collected:
    """テストが collect_one を (status, result, error, trace) のタプルで差し替えても扱えるようにする。"""
    if isinstance(c, Collected):
        return c
    status, res, err, trace = c
    return Collected(status, res, err, list(trace), ErrorInfo("other").to_dict() if status == "failed" else None)


def collect_one(source: Source, fetcher: Fetcher) -> Collected:
    if not source.enabled:
        return Collected("disabled")
    if source.mode == "link_only":
        return Collected("link_only")
    if not source.recipe_path.exists():
        return Collected("failed", error=f"レシピが無い: {source.recipe_path.name}", error_info=ErrorInfo("recipe", phase="parse").to_dict())
    ex: Executor | None = None
    rec = RecordingFetcher(fetcher)
    complete = False
    try:
        recipe = Recipe.load(source.recipe_path)
        ex = Executor(rec, recipe)
        with cpu_limit():
            docs = ex.resolve(source.url)
            complete = True
            res = build(source, recipe, docs, getattr(ex, "visited", None))
    except (FetchError, RecipeError) as e:
        if isinstance(e, FetchError) and ex is not None and _all_children_gone(ex.trace, e):
            # 辿った子が全部 404（掲載期限切れで市が個別ページだけ消す日）。レシピの問題ではないと分かるよう kind=http・404 にし、
            # 印を付ける（recipe.py は子の失敗の ErrorInfo を渡さず other になっていた）。url は入れない（入口の 404 と区別する）
            info = ErrorInfo("http", status=404, host=host_of(source.url), phase="fetch").to_dict()
            return Collected("failed", error=str(e), trace=ex.trace, error_info={**info, "children_gone": True}, recorder=rec)
        return Collected("failed", error=str(e), error_info=error_to_dict(e), recorder=rec, complete=complete)
    except Exception as e:
        log.exception("%s", source.slug)
        return Collected("failed", error=f"{type(e).__name__}: {e}", error_info=ErrorInfo("other", phase="parse").to_dict(),
                         recorder=rec, complete=complete)
    if res.animals:
        return Collected("ok", res, trace=ex.trace, recorder=rec)
    if res.empty_confirmed:
        visited = getattr(ex, "visited", None) or []
        return Collected("empty", res, trace=ex.trace, recorder=rec, complete=True, empty_fp=_empty_fp(recipe, docs, visited, source.slug),
                         pages=list(docs) + [d for d in visited if d not in docs])
    host = host_of(source.url)
    msg = f"0 頭で empty_text も無い（行 {res.rows}・捨てた {len(res.dropped)}）"
    if getattr(res, "ambiguous_empty", False):   # 0 頭に見えるが肯定的な証拠が無い（extract 側が判定）
        reason = getattr(res, "ambiguous_reason", None)
        return Collected("ambiguous_empty", res, f"{msg}。{reason}" if reason else msg, ex.trace,
                         ErrorInfo("ambiguous_empty", phase="parse", host=host).to_dict(), recorder=rec, complete=True)
    return Collected("failed", res, msg, ex.trace, ErrorInfo("parser", phase="parse", host=host).to_dict(), recorder=rec, complete=True)


def _empty_fp(recipe: Recipe, docs: list[Any], visited: list[Any] | None, slug: str) -> dict[str, Any] | None:
    """0 頭と確定した日の本文の指紋（empty の見張り。T632）。build と同じ照合範囲（rows を当てる文書 + 辿った文書）で
    0 頭の根拠が成立した文書を対象にし、全行除外の根拠（成立する文書が無い）の日は rows を当てた文書を対象にする。
    見張りの失敗で収集は止めない。"""
    try:
        pool = list(docs) + [d for d in (visited or []) if d not in docs]
        urls = list(dict.fromkeys(u for h in empty_hits(recipe, pool) for u in h.urls)) or [d.url for d in docs]
        return empty_watch.fingerprint(pool, urls)
    except Exception:
        log.exception("%s: empty の指紋を作れない", slug)
        return None


def _turned_to_zero(pages: list[Any], out_dir: Path, slug: str, date: str) -> dict[str, Any] | None:
    """0 頭に変わった晩なら、前に読めた子が今夜のページにまだあるか（T669）。{"from": 前に読めた日, "count": その日の頭数, "found": 目印}。
    0 頭が続く日は None。見張りの失敗で収集は止めない。"""
    try:
        last = empty_watch.last_children(out_dir, slug, date)
        return {"from": last[0], "count": len(last[1]), "found": empty_watch.still_listed(pages, last[1])} if last else None
    except Exception:
        log.exception("%s: 前に読めた子が残っているかを見られない", slug)
        return None


_CHILDREN = re.compile(r"(?:follow_all|pdf_links) → (\d+) 件")


def _is_gone(e: FetchError) -> bool:
    """失敗の本体が HTTP 404・410 か（page_gone）。全部失敗の例外（recipe.py の _raise_if_all_failed）は最初に失敗した子の
    ErrorInfo を持つので、メッセージを正規表現で読む必要は無い。"""
    return page_gone(e)


def _all_children_gone(trace: list[str], error: FetchError) -> bool:
    """follow_all / pdf_links で辿ろうとした子の数と、skip_errors で捨てた（404・410）子の数が同じ = 全部無かった。
    ただし落ちた原因そのものも 404・410 のときだけ（trace が揃っていても、503・接続失敗で落ちた日は「消えた」ではない）。
    trace は Executor が書く「follow_all → N 件」「skip URL: 理由」の行。形は test_repair_gate_t635 で固定している。"""
    if not _is_gone(error):
        return False
    tried = sum(int(m.group(1)) for line in trace if (m := _CHILDREN.match(line)))
    return tried > 0 and sum(1 for line in trace if line.startswith("skip ")) >= tried


def ai_repair_enabled() -> bool:
    """環境変数 ONECO_AI_REPAIR=1 のときだけ、夜の AI（子がいるかの問いと、レシピの直し。Claude API）を動かす。レシピの正本（recipes/）は PR の merge でだけ変わる。"""
    return os.environ.get("ONECO_AI_REPAIR", "") == "1"


def _is_trip_failure(info: dict[str, Any] | None) -> bool:
    """ホスト breaker の数え対象: 接続系エラーか 5xx。"""
    if not info:
        return False
    return info.get("kind") in TRANSPORT_KINDS or (info.get("kind") == "http" and (info.get("status") or 0) >= 500)


def _entry_sha(fetcher: Fetcher, url: str) -> str | None:
    """入口ページ本文の sha256（失敗の指紋）。収集で取った分は fetcher のキャッシュから返る。取れなければ None。"""
    try:
        return hashlib.sha256(fetcher.get(url).content).hexdigest()
    except FetchError:
        return None


# AI が子を見つけた掲載元: (report の何番目か, 台帳の行, 今夜取得した文書, AI が書き写した一覧)
Found = tuple[int, Source, RecordingFetcher, list[dict[str, Any]]]


def _ask_phase(asked: list[tuple[int, Source, Collected]], report: list[dict[str, Any]], events: list[dict[str, Any]],
               state: dict[str, Any], out_dir: Path, date: str, run_id: str, until: float) -> list[Found]:
    """読めなかった slug と、0 頭の見張りに当たった slug に、いま載せるべき子がいるかを AI に聞く（T704。night_ask.py）。
    読みは report の ai_read に入れる。読めなかった slug で「いない」と確かめられた行には ai_zero を付ける（行は失敗のまま。公開の
    JSON を作るときだけ 0 頭にする）。その根拠の文は、レシピに足す下書きにする（作れなかった理由は zero_draft）。0 頭と読めた slug で AI が子を見つけた行には ai_saw を付け、いないと確かめられるまで毎晩聞く。
    子を見つけ、その一覧を直したレシピの物差しに使える slug を返す（レシピを直させる）。"""
    found: list[Found] = []
    question = night_ask.default_question()
    if question is None:
        return found
    for idx, s, c in asked:
        row, ev, rec, watched = report[idx], events[idx], c.recorder, c.status == "empty"
        info = row["error_info"] or {}
        if rec is None:
            continue
        attempts = out_dir / "repair_attempts"
        save_last_ok(attempts / date / "pages", s.slug, date, rec)   # 聞いた晩のページ。後から同じ晩を試し直せる
        skip = None if watched else repair_gate.skip_reason(state, s.slug, host_of(s.url), date, info, s.url, info.get("kind"), info.get("status"), None, "")
        if skip and not (skip == "host_suspect" and night_fix.has_draft(out_dir, s)):
            continue   # 入口か子のページが消えた日・同じサイトの複数の掲載元が一度に読めなくなった日。聞いても決められない。使えている案がある掲載元だけは、子を載せ続けるために聞く
        if time.monotonic() + night_ask.TIMEOUT_S > until:
            row["ai_read"] = night_ask.not_asked(s, AI_TIME_UP)
            if watched:
                _remember_saw(state, row, date)
            continue
        st = state["sources"].get(s.slug, {})   # 0 頭と読めた slug は、同じ日の前の回も 0 頭なら「もう載せている」とは言わない
        read_today = date == st.get("ai_fixed") or (date == st.get("last_ok") and (not watched or bool(st.get("last_ok_count"))))
        opened = len(rec.pages)
        r = night_ask.read(s, rec, complete=c.complete, read_today=read_today, data_dir=out_dir, date=date, question=question, watched=watched,
                           more=partial(night_fix.Pages, s, rec, hosts=set(), until=until))
        if len(rec.pages) > opened:
            save_last_ok(attempts / date / "pages", s.slug, date, rec)   # AI の求めで開いたページも残す
        if skip and r["state"] == "none":
            r["zero"] = False
            r["why_not"].append("同じサイトの複数の掲載元が一度に読めなくなった（ホスト障害の疑い）")
        row["ai_read"] = night_ask.summary(s, r)
        ev["ai_state"] = r["state"]
        if watched:
            _remember_saw(state, row, date)
        if r["zero"]:
            row["ai_zero"] = ev["ai_zero"] = True
            if why := night_fix.leave_zero_text(s, rec, r, error=row["error"], data_dir=out_dir, date=date):
                row["zero_draft"] = why
        if r["state"] == "animals" and not r["why_not"]:
            found.append((idx, s, rec, r["answer"]["animals"]))
        log.info("%-28s AI の読み: %s%s %s", s.slug, r["state"], "（0 頭にする）" if r["zero"] else "", "・".join(r["why_not"]) or r["reason"])
        try:
            write_attempt(attempts, date, s.slug, f"ask-{run_id}", {"slug": s.slug, "run_id": run_id, "date": date, "collect_error": row["error"], **r})
        except (OSError, yaml.YAMLError) as e:
            log.warning("%s: AI の読みの記録を書けない: %s", s.slug, e)
    return found


FIX_STOPPED = "3 晩直せなかったので、レシピかコードが変わるまで AI に直させない"


def _fix_phase(found: list[Found], report: list[dict[str, Any]], events: list[dict[str, Any]], state: dict[str, Any],
               animals: list[dict[str, Any]], others: list[dict[str, Any]], out_dir: Path, date: str, run_id: str, until: float) -> None:
    """AI が子を見つけた slug のレシピを AI に直させ、読めた子を今夜の公開データに足す（T704。night_fix.py）。
    others は、同じ子を 2 か所に出さないように見比べる、今夜読めた子（直した分は、値を空にする前の写し）。
    足した行には ai_fixed を付ける。status は元のまま（レシピの正本は直っていない）で、公開の JSON を作るときだけ、読めた日と同じ形にする。
    足せなかった行は、理由を repair に入れる（下書きだけの AI 修復は、続けて呼ばない）。"""
    fixer, question = night_fix.default_fix() if night_fix.AI_FIX else None, night_ask.default_question()
    if fixer is None or question is None:
        return
    code = repair_gate.context_hash()
    for idx, s, rec, listed in found:
        row, ev, st = report[idx], events[idx], state["sources"].setdefault(s.slug, {})
        ctx = f"{code}-{repair_gate.recipe_hash(s.recipe_path)}"
        # 失敗の指紋に本文を入れない（"-"）。毎晩変わるページでも、3 晩直せなければ AI に払うのをやめる
        skip = repair_gate.skip_reason(state, s.slug, host_of(s.url), date, row["error_info"] or {}, s.url, "fix", None, "-", ctx, slot="fix")
        opened = len(rec.pages)
        look = partial(night_ask.read, s, rec, complete=True, read_today=True, data_dir=out_dir, date=date, question=question, watched=row["status"] == "empty")
        r = night_fix.fix(s, rec, listed, error=row["error"] or empty_watch.SAW, ask=None if skip else fixer, look=look, until=until, data_dir=out_dir,
                          date=date, last_ok_count=st.get("last_ok_count"), others=others)
        cost = claude_fallback.total([row["ai_read"]["note"], r["cost"]])   # 問いの分も足す
        attempts = out_dir / "repair_attempts"
        if len(rec.pages) > opened:
            save_last_ok(attempts / date / "pages", s.slug, date, rec)   # 案が新しく開いたページも残す
        if r["animals"]:
            animals.extend(r["animals"])
            others.extend(r["as_read"])
            row["ai_fixed"] = {"count": len(r["animals"]), "who": [w for a in r["animals"] if (w := a["management_no"] or a["name"])][:3],
                               "day": r["day"], "notes": r["notes"], "cost": cost, "url": s.url}
            ev["ai_fixed"] = len(r["animals"])
            if r["contacts_masked"]:
                row["contacts_masked"] = r["contacts_masked"]
            save_last_ok(out_dir / "last_fix", s.slug, date, rec, count=len(r["animals"]))   # 次に「いない」と読んだ晩に見比べる、子がいた日のページ
            st.pop("fix", None)   # 使えた晩から数え直す
        else:
            note = FIX_STOPPED if skip == "quarantined" else repair_gate.skip_note(skip) if skip else "AI は直せなかった"
            row["repair"] = "。".join(x for x in (f"{note}: {page_text(r['why'], 300)}" if r["why"] else note, cost) if x)   # 長い理由で、額が通知から切れないように
        if r["asked"] and repair_gate.record_attempt(state, s.slug, date, "fix", None, "-", ctx, r["counted"], slot="fix"):
            row["quarantine_started"] = True
            row["repair"] = f"{row['repair']}。{FIX_STOPPED}"
        log.info("%-28s %s", s.slug, f"直したレシピで {len(r['animals'])} 頭を載せる" if r["animals"] else row["repair"])
        try:
            write_attempt(attempts, date, s.slug, f"fix-{run_id}",
                          {"slug": s.slug, "run_id": run_id, "date": date, "collect_error": row["error"], "skip_reason": skip, "listed": listed, **r})
        except (OSError, yaml.YAMLError) as e:
            log.warning("%s: 直した記録を書けない: %s", s.slug, e)


def _save_zero_days(rows: list[tuple[int, Source, Collected]], report: list[dict[str, Any]], out_dir: Path, date: str) -> None:
    """子がいないと分かっている晩のページを残す（直したレシピが、子のいない日に子でないものを読まないかを確かめる。night_fix.py）。
    AI も「いない」と読んで、確かめられた晩だけ。レシピだけが 0 頭と読んだ晩は、子を見落としていても誰も気づいていない。"""
    for idx, s, c in rows:
        if _sure_none(report[idx].get("ai_read")) and c.recorder is not None:
            save_last_ok(out_dir / "last_zero", s.slug, date, c.recorder, count=0)


def _sure_none(read: dict[str, Any] | None) -> bool:
    """AI が「いない」と読み、確かめも通ったか。"""
    return bool(read and read["state"] == "none" and not read["why_not"])


def _watched(slug: str, row: dict[str, Any], state: dict[str, Any], turned: set[str]) -> bool:
    """0 頭と読めた slug のうち、AI にも聞くもの: 0 頭に変わった晩・0 頭のまま本文が変わった晩・AI が前に子を見つけたままの晩。"""
    return slug in turned or "empty_changed" in row or "ai_saw" in state["sources"].get(slug, {})


def _remember_saw(state: dict[str, Any], row: dict[str, Any], date: str) -> None:
    """レシピは 0 頭と読んだのに AI が子を見つけた日を、state に覚える。いないと確かめられるか、レシピで子を読めるまで消さない
    （0 頭が続くと見張りには当たらなくなり、間違った 0 頭に誰も気づかなくなる）。消す晩も、最後に 1 回だけ知らせる。"""
    st, read = state["sources"].setdefault(row["slug"], {}), row["ai_read"]
    if read["state"] == "animals":
        st["ai_saw"] = date
    if "ai_saw" in st:
        row["ai_saw"] = st["ai_saw"]
    if _sure_none(read):
        st.pop("ai_saw", None)


class _Until:
    """until を過ぎたら新しいページを開かない。前からの修復が案を試す間も、AI に使う時間の上限を守る。"""

    def __init__(self, fetcher: Fetcher, until: float) -> None:
        self.fetcher, self.until = fetcher, until

    def _call(self, open_page: Callable[..., Page], url: str, *args: Any, **kw: Any) -> Page:
        if time.monotonic() > self.until:
            raise FetchError(f"{AI_TIME_UP}: {url}", ErrorInfo("recipe", host=host_of(url), url=url))
        return open_page(url, *args, **kw)

    def get(self, url: str, *args: Any, **kw: Any) -> Page:
        return self._call(self.fetcher.get, url, *args, **kw)

    def post(self, url: str, *args: Any, **kw: Any) -> Page:
        return self._call(self.fetcher.post, url, *args, **kw)

    def render(self, url: str, *args: Any, **kw: Any) -> Page:
        return self._call(self.fetcher.render, url, *args, **kw)


def _repair_phase(report: list[dict[str, Any]], events: list[dict[str, Any]],
                  candidates: list[tuple[int, Source, str | None, dict[str, Any] | None]], state: dict[str, Any],
                  fetcher: Fetcher, out_dir: Path, date: str, run_id: str, until: float) -> None:
    """読めなかった slug のうち、直す対象のある slug にだけ AI 修復（下書きの案だけ）を呼ぶ（T635。理由は repair_gate.py）。
    AI に聞けた晩は「いる」と読み、_fix_phase で直していない slug だけ（T704）。report の repair 欄と events に結果を書き戻す。"""
    from .ai_repair import repair
    from .empty_proposal import quoted

    claude_ask = claude_fallback.default_ask()   # 夜の AI 修復は Claude API だけ（2026-12-13。agy は呼ばない）
    code = repair_gate.context_hash()
    for idx, s, err, info in candidates:
        row, ev = report[idx], events[idx]
        read = row.get("ai_read")
        if read and read["state"] != "animals":
            continue   # いない・休止・決められない・聞けなかった。レシピを直しても出てくる子がいない（読みは通知に出る）
        if "ai_fixed" in row or row["repair"]:
            continue   # _fix_phase で直した・直せなかった
        if time.monotonic() + claude_fallback.TIMEOUT_S > until:
            row["repair"] = f"AI 修復はしない（{AI_TIME_UP}）"
            ev["repair_skip"] = "time_up"
            continue
        kind, http_status = (info or {}).get("kind"), (info or {}).get("status")
        host = host_of(s.url)
        ctx = f"{code}-{repair_gate.recipe_hash(s.recipe_path)}"

        def reason_for(sha: str | None, s: Source = s, host: str | None = host, info: dict[str, Any] | None = info,
                       kind: str | None = kind, http_status: int | None = http_status, ctx: str = ctx) -> str | None:
            return repair_gate.skip_reason(state, s.slug, host, date, info, s.url, kind, http_status, sha, ctx)

        reason = reason_for(None)
        sha = None
        if reason is None:   # 入口を取り直すのは、入口 404・子 404・ホスト障害の疑いのどれでもないときだけ
            sha = _entry_sha(fetcher, s.url)
            reason = reason_for(sha)
        if reason:
            row["repair"] = repair_gate.skip_note(reason, http_status)
            ev["repair_skip"] = reason
            _record_skip(out_dir, date, run_id, s.slug, reason, err, sha)
            log.info("%-28s %s", s.slug, row["repair"])
            continue
        st, ask, effort = state["sources"].get(s.slug, {}), claude_ask, claude_fallback.EFFORT
        if claude_ask and st.get("repair", {}).get("tries"):   # 前の晩に直せなかった（読めた晩に state から消える）。毎晩変わるページがあるので、同じ失敗かは見ない
            effort = claude_fallback.EFFORT_AGAIN
            ask = partial(claude_ask, effort=effort)
        attempt: dict[str, Any] = {"effort": effort}
        r = repair(s, fetcher=_Until(fetcher, until), error=err, last_ok_dir=out_dir / "last_ok",  # type: ignore[arg-type]
                   last_ok_count=st.get("last_ok_count"), attempt=attempt, claude_ask=ask, zero_ok=read is None)
        _record_attempt(out_dir, date, run_id, s.slug, r, err, attempt)
        ev["repair_called"] = True
        if r.status == "ok" and r.empty_texts:
            row["repair"] = f"AI が 0 頭の文の案を書いた（{quoted(r.empty_texts)}を足す。下書き PR で確かめる）{_llm_suffix(r)}"
        elif r.status == "ok":
            row["repair"] = f"AI がレシピ案を書いた（{r.count} 頭・{getattr(r, 'proposal_path', None)}）{_llm_suffix(r)}"
        elif r.status == "no_key":
            row["repair"] = "AI 修復: 未設定"
        else:
            row["repair"] = f"AI 修復に失敗: {r.error}{_llm_suffix(r)}"
        log.info("%-28s %s", s.slug, row["repair"])
        if r.status == "no_key":
            return   # 以降のページでも同じなので試さない
        if sha is not None:
            # 案を書けた日・AI が答えなかった日（鍵が無い・クレジット切れ・通信の失敗など）は「同じ失敗で直らなかった」試行に数えない
            counted = r.status != "ok" and attempt.get("reached") in ("answered", "ran")
            if repair_gate.record_attempt(state, s.slug, date, kind, http_status, sha, ctx, counted,
                                          proposed=r.status == "ok"):
                row["quarantine_started"] = True
                row["repair"] = f"{row['repair']}。{repair_gate.QUARANTINE_NOTE}"


def _llm_suffix(r: Any) -> str:
    """Claude API が書いた日は、通知の行の後ろにモデルと額の 1 行を付ける（agy で手で流した日は付けない）。"""
    note = getattr(r, "llm_note", "") if getattr(r, "llm", "agy") == "claude" else ""
    return f"。{note}" if note else ""


def _watch_empty(state: dict[str, Any], report: list[dict[str, Any]], events: list[dict[str, Any]], date: str) -> None:
    """empty が続いているのに本文が変わった slug に印を付ける（T632）。印は report の empty_changed と events に残り、通知は
    report を読む。state の更新（基準の書き換え）は run の最後の update_sources。見張りを入れて QUIET_DAYS 日の間は quiet=True で、
    通知しない（誤報の率を events で測る期間）。"""
    quiet = empty_watch.quiet(state, date)
    for row, ev in zip(report, events, strict=True):
        changed = empty_watch.judge(state["sources"].get(row["slug"], {}), row, date)
        if changed:
            row["empty_changed"] = {**changed, "quiet": quiet}
            ev["empty_changed"] = True
            log.info("%-28s empty のまま本文が変わった（%s）%s", row["slug"], changed, "［記録のみ］" if quiet else "")


def _record_skip(out_dir: Path, date: str, run_id: str, slug: str, reason: str, error: str | None, sha: str | None) -> None:
    """呼ばなかった日の記録（呼んだ日と並べて、呼ぶ回数の減り方を後から測る）。"""
    record = {"slug": slug, "run_id": run_id, "date": date, "called": False, "skip_reason": reason, "collect_error": error,
              "entry": {"sha256": sha}}
    try:
        write_attempt(out_dir / "repair_attempts", date, slug, run_id, record)
    except (OSError, yaml.YAMLError) as e:
        log.warning("%s: 試行の記録を書けない: %s", slug, e)


def _record_attempt(out_dir: Path, date: str, run_id: str, slug: str, r: Any, error: str | None,
                    attempt: dict[str, Any]) -> None:
    """AI 修復の試行を data/repair_attempts/ に残す（T633）。記録の失敗で収集は止めない。"""
    content = attempt.pop("_entry_content", None)
    record = {"slug": slug, "run_id": run_id, "date": date, "called": True, "status": r.status, "error": r.error,
              "count": r.count, "collect_error": error, "proposal_path": str(r.proposal_path) if r.proposal_path else None,
              **attempt}
    try:
        write_attempt(out_dir / "repair_attempts", date, slug, run_id, record, content,
                      "html" if attempt.get("entry", {}).get("is_html", True) else "pdf")
    except (OSError, yaml.YAMLError) as e:
        log.warning("%s: 試行の記録を書けない: %s", slug, e)


def _public_row(row: dict[str, Any]) -> dict[str, Any]:
    """公開する JSON の行。内部の印を除く。AI が「いない」と読んで確かめも通った行（ai_zero）と、AI が直したレシピで子を載せた行（ai_fixed）は、
    レシピで読めた日と同じ形にする（T704）。report・state・events は元のまま残す: レシピは直っていないので、次の晩も聞き、通知にも出す。"""
    out = {k: v for k, v in row.items() if k not in INTERNAL_ROW_KEYS}
    if row.get("ai_zero"):
        return {**out, "status": "empty", "error": None, "error_info": None}
    if fixed := row.get("ai_fixed"):
        return {**out, "status": "ok", "count": fixed["count"], "error": None, "error_info": None}
    return out


def _events(log_dir: Path, date: str, rows: list[dict[str, Any]]) -> None:
    """slug ごと 1 行の構造化ログ（T615）。落ちても収集は止めない。"""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / f"events-{date}.jsonl").open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    except OSError as e:
        log.warning("events ログを書けない: %s", e)


def run(sources: list[Source], date: str, out_dir: Path = DATA_DIR, fetcher: Fetcher | None = None,
        enabled: bool | None = None, state_dir: Path | None = None, log_dir: Path | None = None,
        now: datetime | None = None) -> dict[str, Any]:
    """全ページ収集。enabled は AI 修復の有無（None なら環境変数 ONECO_AI_REPAIR=1 で判定）。
    state_dir / log_dir の既定は本番の v2/state・v2/logs。out_dir を差し替えたときは out_dir の下に置く（テストが本番を汚さない）。
    別の収集が動いていれば AlreadyRunningError。"""
    default_out = out_dir == DATA_DIR
    state_dir = state_dir or (STATE_DIR if default_out else out_dir / "state")
    log_dir = log_dir or (LOG_DIR if default_out else out_dir / "logs")
    with RunLock(state_dir):
        return _run_locked(sources, date, out_dir, fetcher, enabled, state_dir, log_dir, now or datetime.now(JST))


def _run_locked(sources: list[Source], date: str, out_dir: Path, fetcher: Fetcher | None, enabled: bool | None,
                state_dir: Path, log_dir: Path, now: datetime) -> dict[str, Any]:
    if enabled is None:
        enabled = ai_repair_enabled()
    fetcher = fetcher or Fetcher()
    run_id = f"{date}T{now.strftime('%H%M%S')}"
    for kept in ("last_ok", "last_zero", "last_fix"):
        cleanup_last_ok(out_dir / kept)
    rotate_attempts(out_dir / "repair_attempts", date)
    state = load_state(state_dir)
    breaker: dict[str, Any] = state["breaker"]
    probing = set(breaker)        # 前日までに開いていて、今日まだ試していないホスト
    streak: dict[str, int] = {}   # ホストごとの連続失敗（接続系・5xx）
    tripped: dict[str, dict[str, Any]] = {}   # 今日の残りを取りに行かないホスト → 直前の失敗の error_info
    animals: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    candidates: list[tuple[int, Source, str | None, dict[str, Any] | None]] = []
    unread: list[tuple[int, Source, Collected]] = []   # 読めなかったうち、AI に見せるページがあるもの（T704）
    zeros: list[tuple[int, Source, Collected]] = []    # 0 頭と読めたうち、AI に見せるページがあるもの
    turned: set[str] = set()                           # 0 頭に変わった slug（前に読めた日は子がいた）
    t0 = time.monotonic()
    for s in sources:
        t = time.monotonic()
        host = host_of(s.url)
        counted = bool(host) and s.enabled and s.mode == "recipe"
        skipped_by_breaker = counted and host in tripped
        if skipped_by_breaker:
            last = tripped[host]
            c = Collected("failed", error=f"ホスト遮断中（{host}・{streak.get(host, BREAKER_TRIP)} 件連続失敗）",
                          error_info={**last, "breaker": True})
        else:
            c = _as_collected(collect_one(s, fetcher))
        status, res, err, trace = c
        info = dict(c.error_info) if (c.error_info and status in FAILING) else None
        if info is not None and not info.get("host"):
            info["host"] = host
        if counted and not skipped_by_breaker:
            failed_trip = status == "failed" and _is_trip_failure(info)
            if host in probing:   # 翌日以降の probe: 接続系・5xx 以外なら「サイトは生きている」ので閉じる（reviewer M3）
                probing.discard(host)
                if not failed_trip:
                    breaker.pop(host, None)
                else:
                    streak[host] = BREAKER_TRIP
                    tripped[host] = info or {}
                    breaker[host] = {"opened": breaker[host].get("opened", date), "failures": BREAKER_TRIP}
            elif failed_trip:
                streak[host] = streak.get(host, 0) + 1
                if streak[host] >= BREAKER_TRIP:
                    tripped[host] = info or {}
                    breaker[host] = {"opened": breaker.get(host, {}).get("opened", date), "failures": streak[host]}
            else:
                streak[host] = 0
        askable = c.recorder is not None and bool(c.recorder.pages) and not c.recorder.rendered   # 描画したページは控えが無いので AI に聞かない
        # 接続系・遮断中・保守ページ（content）は読めない原因がサイト側なので、AI には聞かず、レシピの AI 修復もしない。
        # どちらも全 slug を読み終えてから（同じホストの同じ日の失敗を見てから）決める
        if status in FAILING and s.enabled and s.mode == "recipe" and not _is_trip_failure(info) \
                and not skipped_by_breaker and (info or {}).get("kind") != "content":
            if status == "failed":
                candidates.append((len(report), s, err, info))
            if askable:
                unread.append((len(report), s, c))
        if status == "ok" and c.recorder is not None:
            save_last_ok(out_dir / "last_ok", s.slug, date, c.recorder, count=len(res.animals) if res else None)
        n = len(res.animals) if (res and status != "ambiguous_empty") else 0
        secs = round(time.monotonic() - t, 1)
        row = {"slug": s.slug, "name": s.name, "status": status, "count": n, "error": err,
               "error_info": info, "run_id": run_id,
               "dropped": len(res.dropped) if res else 0, "seconds": secs,
               "repair": None,
               # skip_errors で捨てた子（「URL: 理由」）。通知には出さないが、黙って頭数が減ったのを後から追える
               "skipped": [t.removeprefix("skip ") for t in trace if t.startswith("skip ")]}
        if status == "empty" and c.empty_fp:
            row["empty_fp"] = c.empty_fp
        if c.pages and (before := _turned_to_zero(c.pages, out_dir, s.slug, date)):
            turned.add(s.slug)
            if before["found"]:
                row["still_listed"] = before
        if status == "empty" and askable:   # 解析した文書（pages）は大きいので持ち越さず、取得した文書だけを残す
            zeros.append((len(report), s, Collected("empty", recorder=c.recorder, complete=True)))
        if res and getattr(res, "contacts_masked", 0):
            row["contacts_masked"] = res.contacts_masked   # 個人の携帯・メールを置き換えた件数（W006 T656）
        report.append(row)
        events.append({"run_id": run_id, "slug": s.slug, "host": (info or {}).get("host") or host, "status": status,
                       "kind": (info or {}).get("kind"), "http_status": (info or {}).get("status"), "seconds": secs,
                       "attempt": (info or {}).get("attempt"), "count": n, "dropped": row["dropped"],
                       "rows": res.rows if res else 0, "breaker": bool(skipped_by_breaker),
                       **({"empty_fp": c.empty_fp["fp"]} if status == "empty" and c.empty_fp else {})})
        log.info("%-28s %-9s %4d %s", s.slug, status, n, err or "")
        if res and status != "ambiguous_empty":
            animals.extend(res.animals)
    _watch_empty(state, report, events, date)
    watch = [z for z in zeros if _watched(z[1].slug, report[z[0]], state, turned)]   # 聞く前に決める（「いない」と確かめると ai_saw が消える）
    if enabled:
        until = time.monotonic() + AI_NIGHT_S
        repair_gate.refresh_hosts(
            state, [{"slug": s.slug, "host": host_of(s.url), "status": r["status"]} for s, r in zip(sources, report, strict=True)], date)
        others = list(animals)
        _fix_phase(_ask_phase(unread, report, events, state, out_dir, date, run_id, until), report, events, state, animals, others, out_dir, date, run_id, until)
        _repair_phase(report, events, candidates, state, fetcher, out_dir, date, run_id, until)
        if night_ask.AI_WATCH:
            _fix_phase(_ask_phase(watch, report, events, state, out_dir, date, run_id, until), report, events, state, animals, others, out_dir, date, run_id, until)
        _save_zero_days([*watch, *unread], report, out_dir, date)
    if night_ask.AI_WATCH:
        for s, r in zip(sources, report, strict=True):
            if r["status"] == "empty" and "ai_read" not in r and "ai_saw" in state["sources"].get(s.slug, {}):
                r["ai_read"] = night_ask.not_asked(s, "今夜は聞いていない")   # AI を動かさない晩も、前に見つけたことを黙って消さない
                _remember_saw(state, r, date)
    held = outage(report)
    public = {r["slug"]: _public_row(r) for r in report}
    out = {"run_id": run_id, "date": date, "generated_seconds": round(time.monotonic() - t0), "animals": animals,
           "held": held,
           "sources": [{**{k: v for k, v in asdict(s).items() if k != "legacy"}, **public[s.slug]} for s in sources]}
    if held:
        log.warning("接続系の失敗が複数ホストに広がったので回線断とみなし、latest.json を書き換えない（サイトは前日のまま）")
    manifest = build_manifest(run_id, date, list(public.values()), len(animals), held)
    files: dict[str, Any] = {f"animals-{date}.json": out, f"report-{date}.json": report, f"manifest-{date}.json": manifest}
    if not held:
        files["latest.json"] = out
        files["manifest-latest.json"] = manifest
    publish(out_dir, run_id, date, files)
    _events(log_dir, date, events)
    update_sources(state, report, date)
    save_state(state, state_dir)
    return out
