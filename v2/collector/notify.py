"""異常のある日だけ Discord に送る（長い日は何通かに分ける）。平常時は何も送らない。

規則は 1 つ: 読めない slug（failed・ambiguous_empty）が 1 件でもある日は、顔ぶれが前日と同じでも毎日送る（POLICY.md 方針 25）。
新たに読めなくなった／読めるようになった／引き続き読めない（名前も一覧に出す）に分けて書く。
AI が「いない」と読んで 0 頭にした slug（ai_zero。T704）は別の一覧にして、根拠の文つきで毎晩出す。
AI が直したレシピで子を載せた slug（ai_fixed。T704）も別の一覧にして、載せた子の番号つきで毎晩出す。
0 頭の見張りに当たった slug は、AI も「いない」と読んで確かめられた晩だけ知らせない。AI が子を見つけたら、直るまで毎晩知らせる（ai_saw）。
回線断の日は先頭に 1 行足す。state は読むだけで書かない。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from .empty_watch import SAW, shown
from .extract import page_text
from .run import DATA_DIR, outage
from .state import FAILING, GOOD, JST, STATE_DIR, load_state

LIMIT = 1900     # 1 通の字数（Discord は 2,000 字まで）
MAX_POSTS = 5    # 1 晩に送る通数（Discord は続けて送りすぎると断る）。超えた分は report に残っている


class WebhookMissingError(RuntimeError):
    """送り先（DISCORD_WEBHOOK_URL）が設定されていない。"""


def decide(report: list[dict[str, Any]], state: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """読めない行を前日との関係で 3 つに分けて返す。state の prev_status が前日（update_sources が run の最後に書く）。
    new_failing: 今日読めず、前日は読めていた or 記録なし or AI が直したレシピで子を載せていた（prev_fixed） /
    recovered: 今日読めて、前日は読めなかった / still_failing: 前日も今日も読めない（名前も出す）。
    AI が 0 頭にした行（ai_zero）と、AI が直したレシピで子を載せた行（ai_fixed）は、どれにも入れない（別の一覧に出す）。"""
    sources = state.get("sources", {})
    out: dict[str, list[dict[str, Any]]] = {"new_failing": [], "recovered": [], "still_failing": []}
    for r in report:
        st = sources.get(r["slug"], {})
        prev = st.get("prev_status")
        if r.get("ai_zero") or r.get("ai_fixed"):
            continue
        if r["status"] in FAILING:
            out["still_failing" if prev in FAILING and not st.get("prev_fixed") else "new_failing"].append(r)
        elif r["status"] in GOOD and prev in FAILING and not r.get("ai_saw"):   # 0 頭と読んだのに AI が子を見つけた行は、まだ読めていない
            out["recovered"].append(r)
    return out


def _quote(read: dict[str, Any]) -> str:
    """AI が「いない」の根拠にした文。文が無い日は、終わったと確かめた子の文。"""
    return f"「{page_text(read['quote'] or '・'.join(read['closed']))}」"


def _calm(r: dict[str, Any]) -> bool:
    """0 頭の見張りに当たったが、AI も「いない」と読み、確かめも通った行。"""
    read = r.get("ai_read") or {}
    return read.get("state") == "none" and not read["why_not"]


def _found(r: dict[str, Any]) -> str:
    """レシピは 0 頭と読んだのに AI が見つけた子。今夜は見つけられなかった・聞けなかった晩は、前に見つけた日。"""
    read = r["ai_read"]
    if _calm(r):
        return f"{r['ai_saw']} に見つけた子は、今夜は見つからない（AI の読み: いない{_quote(read)}。続けては知らせない）"
    if read["state"] != "animals":
        return f"{r['ai_saw']} に見つけた{_why(r)}"
    return f"{read['count']} 件" + (f"（{page_text('・'.join(read['who']))}）" if read["who"] else "") + (f"（{why}）" if (why := _part(read)) else "") + _repair(r)


def _fixed(r: dict[str, Any]) -> str:
    """AI が直したレシピで載せた子と、見比べるときに気をつける所。"""
    f = r["ai_fixed"]
    who = f"（{page_text('・'.join(f['who']))}）" if f["who"] else ""
    how = "今夜 AI が直した" if r["run_id"].startswith(f["day"]) else f"{f['day']} に直した案で読んだ"
    notes = f"気をつける所: {page_text('・'.join(f['notes']), 300)}" if f["notes"] else ""
    return "。".join(x for x in (f"{f['count']} 頭{who}", how, f["cost"], notes) if x)


def _part(read: dict[str, Any]) -> str:
    """AI が子を見つけたが、その一覧を使えない理由。"""
    return f"この一覧では確かめられないので載せない: {page_text('・'.join(read['why_not']), 200)}" if read["why_not"] else ""


def _repair(r: dict[str, Any]) -> str:
    """AI 修復の結果。AI が書いた文とページの文も入る。"""
    return f"（{page_text(r['repair'], 500)}）" if r.get("repair") else ""


def _why(r: dict[str, Any]) -> str:
    """読めない行と 0 頭の見張りの行の後ろに付ける、AI の読み（T704）と AI 修復の結果。"""
    read, out = r.get("ai_read"), ""
    if read:
        reason = page_text(read["reason"])
        out = {"animals": f"（AI の読み: {read['count']} 件いる{'。' if _part(read) else ''}{_part(read)}）", "notice": f"（AI の読み: 休止などのお知らせ。{reason}）",
               "unclear": f"（AI の読み: 決められない。{reason}）", "failed": f"（AI に聞けなかった: {reason}）",
               "none": f"（AI の読み: いない{_quote(read)}。{'0 頭にしなかった' if r['status'] in FAILING else '知らせを止めなかった'}理由: {page_text('・'.join(read['why_not']), 200)}）"}[read["state"]]
    return out + _repair(r)


def build_message(report: list[dict[str, Any]], state: dict[str, Any] | None = None) -> str | None:
    """1 通に収めた通知（LIMIT 字で切る）。送るときは切らずに分ける（notify）。"""
    msg = full_message(report, state)
    return msg[:LIMIT] if msg else None


def full_message(report: list[dict[str, Any]], state: dict[str, Any] | None = None) -> str | None:
    """通知する内容が無ければ None。state が None なら記録なしとして、読めない slug を全部新規扱いにする。"""
    ev = decide(report, state or {})
    held = outage(report)
    # AI 修復を隔離した（同じ失敗で 3 回試して直らない。T635）日は、1 回だけ知らせる
    quarantined = [r for r in report if r.get("quarantine_started")]
    # empty のまま本文が変わった（行の読み方が崩れて子がいるのに 0 頭と出ているかもしれない。T632）。誤報の率を測る最初の週は quiet=True で記録だけ
    saw = [r for r in report if r.get("ai_saw") and not r.get("ai_fixed")]
    watched = [r for r in report if not r.get("ai_saw") and not _calm(r)]
    changed = [r for r in watched if r.get("empty_changed") and not r["empty_changed"].get("quiet")]
    # 0 頭に変わったのに、前に読めた子の番号（使えなければ写真のファイル名）が今夜のページに残っている（T669）。変わった晩に 1 回だけ
    listed = [r for r in watched if r.get("still_listed")]
    ai_zero, fixed = [r for r in report if r.get("ai_zero")], [r for r in report if r.get("ai_fixed")]
    if not any([*ev.values(), held, quarantined, changed, listed, saw, ai_zero, fixed]):
        return None
    lines = []
    if held:
        tr = sum(1 for r in report if (r.get("error_info") or {}).get("kind") in {"dns", "connect", "tls", "timeout"})
        lines.append(f"接続できなかったページが複数のサイトにまたがって多い（{tr} 件）。回線断などとみなし、"
                     "サイトは前日のまま。収集サーバーの回線を確かめて、直ったら手で収集し直す")
    if fixed:
        lines.append(f"AI が直した自治体 {len(fixed)} 件（まだサイトに出ていない）" if held else f"AI が直して公開データに入れた自治体 {len(fixed)} 件（元のページと見比べて確かめる）")
        lines.extend(f"- {r['name']}: {_fixed(r)} <{r['ai_fixed']['url']}>" for r in fixed)
    if saw:
        lines.append(f"{SAW}自治体 {len(saw)} 件（行の読み方が崩れた可能性が高い。元のページを見て確かめる）")
        for r in saw:
            shown_before = (state or {}).get("sources", {}).get(r["slug"], {}).get("prev_fixed")   # 前の晩は、AI が直した案で子を載せた
            lines.append(f"- {r['name']}: {'前の晩まで載せていた子が、今夜は載っていない。' if shown_before else ''}{_found(r)} <{r['ai_read']['url']}>")
    if listed:   # 1 回しか出ないので、1900 字で切れない先頭に置く
        lines.append(f"0 頭に変わったが、前にいた子の番号か写真がページに残っている自治体 {len(listed)} 件（子がいるのに読めていない可能性。元のページを見て確かめる）")
        for r in listed:
            w = r["still_listed"]
            more = f" ほか {len(w['found']) - 3} 件" if len(w["found"]) > 3 else ""
            lines.append(f"- {r['name']}: 前に読めた {w['from']} は {w['count']} 頭、今日は 0 頭。残っているのは {'・'.join(w['found'][:3])}{more}{_why(r)}")
    if ai_zero:
        lines.append(f"AI が「いない」と読んで 0 頭にした自治体 {len(ai_zero)} 件（元のページを見て確かめる）")
        for r in ai_zero:
            why = f"（レシピにこの文を足す下書きは作れなかった: {page_text(r['zero_draft'], 200)}）" if r.get("zero_draft") else ""
            lines.append(f"- {r['name']}: {_quote(r['ai_read'])}{why} <{r['ai_read']['url']}>")
    if ev["new_failing"]:
        lines.append(f"新たに読めなくなった自治体 {len(ev['new_failing'])} 件")
        lines.extend(f"- {r['name']}: {r['error']}{_why(r)}" for r in ev["new_failing"])
    if ev["recovered"]:
        lines.append(f"読めるようになった自治体 {len(ev['recovered'])} 件")
        lines.extend(f"- {r['name']}（{r['count']} 頭）" for r in ev["recovered"])
    if quarantined:
        lines.append(f"AI 修復を隔離した自治体 {len(quarantined)} 件（同じ失敗で 3 回試して直らない。人が直す）")
        lines.extend(f"- {r['name']}: {r['error'] or SAW}" for r in quarantined)
    if changed:
        lines.append(f"0 頭のまま本文が変わった自治体 {len(changed)} 件（子がいるのに読めていない可能性。元のページを見て確かめる）")
        for r in changed:
            before, after = r["empty_changed"].get("chars") or [None, None]
            lines.append(f"- {r['name']}: 本文 {before}→{after} 字（{r['empty_changed'].get('from')} の 0 頭の日と比べて）{_why(r)}")
    if ev["still_failing"]:
        lines.append(f"引き続き読めない {len(ev['still_failing'])} 件")
        lines.extend(f"- {r['name']}: {r['error']}{_why(r)}" for r in ev["still_failing"])
    counts = [n for r in report if (n := shown(r)) is not None]
    lines.append(f"（公開 {sum(counts)} 頭・成功 {len(counts)} ページ）")
    return "\n".join(lines)


def _posts(msg: str) -> list[str]:
    """1 通 LIMIT 字までに、行の切れ目で分ける。1 行が長すぎるときだけ、その行の途中で分ける。MAX_POSTS 通で打ち切り、残りの通数を書く。"""
    out = [""]
    for line in msg.split("\n"):
        for i in range(0, max(len(line), 1), LIMIT):
            chunk = line[i:i + LIMIT]
            if out[-1] and len(out[-1]) + 1 + len(chunk) > LIMIT:
                out.append(chunk)
            else:
                out[-1] += ("\n" if out[-1] else "") + chunk
    if len(out) > MAX_POSTS:
        note = f"\n（長いのでここまで。残り {len(out) - MAX_POSTS} 通分は report を見る）"
        out[MAX_POSTS - 1:] = [out[MAX_POSTS - 1][:LIMIT - len(note)] + note]
    return out


def send_discord(msg: str) -> None:
    """Discord に 1 通送る（送り先は環境変数 DISCORD_WEBHOOK_URL）。無ければ RuntimeError、送れなければ httpx.HTTPError。
    notify・ops/audit_empty.py が共通で使う。"""
    url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not url:
        raise WebhookMissingError("DISCORD_WEBHOOK_URL が無いので送らない")
    httpx.post(url, json={"content": msg}, timeout=15).raise_for_status()


def _today_jst() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d")


def notify(dry_run: bool = False, data_dir: Path = DATA_DIR, state_dir: Path = STATE_DIR, date: str | None = None) -> int:
    """date（既定は JST の今日）の report を読んで送る。その日の report が無いとき（収集が途中で止まった日）は、前日の内容を
    送り直さず、何も送らずに理由を表示して 1 で終わる。run の失敗は collect.sh が末尾で 1 通送り、公開サイトの日付が古いままなら
    v2-deadman.yml も送るので、ここで送ると同じ日に 3 通になる（W006 T656）。"""
    date = date or _today_jst()
    path = data_dir / f"report-{date}.json"
    if not path.exists():
        print(f"本日（{date}）の report がありません（収集が途中で止まった可能性）。前日までの内容は送らない")
        return 1
    report = json.loads(path.read_text(encoding="utf-8"))
    state = load_state(state_dir)
    msg = full_message(report, state)
    if msg is None:
        print(f"{path.name}: 通知するものなし。送らない")
        return 0
    print(msg)
    if dry_run:
        return 0
    try:
        for post in _posts(msg):
            send_discord(post)
    except WebhookMissingError as e:
        print(e)
        return 1
    return 0
