"""異常のある日だけ Discord に 1 通。平常時は何も送らない。

規則は 1 つ: 読めない slug（failed・ambiguous_empty）が 1 件でもある日は、顔ぶれが前日と同じでも毎日送る（POLICY.md 方針 25）。
新たに読めなくなった／読めるようになった／引き続き読めない（名前も一覧に出す）に分けて書く。
回線断の日は先頭に 1 行足す。state は読むだけで書かない。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from .run import DATA_DIR, outage
from .state import FAILING, GOOD, JST, STATE_DIR, load_state


class WebhookMissingError(RuntimeError):
    """送り先（DISCORD_WEBHOOK_URL）が設定されていない。"""


def decide(report: list[dict[str, Any]], state: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """読めない行を前日との関係で 3 つに分けて返す。state の prev_status が前日（update_sources が run の最後に書く）。
    new_failing: 今日読めず、前日は読めていた or 記録なし / recovered: 今日読めて、前日は読めなかった /
    still_failing: 前日も今日も読めない（名前も出す）。"""
    sources = state.get("sources", {})
    out: dict[str, list[dict[str, Any]]] = {"new_failing": [], "recovered": [], "still_failing": []}
    for r in report:
        prev = sources.get(r["slug"], {}).get("prev_status")
        if r["status"] in FAILING:
            out["still_failing" if prev in FAILING else "new_failing"].append(r)
        elif r["status"] in GOOD and prev in FAILING:
            out["recovered"].append(r)
    return out


def build_message(report: list[dict[str, Any]], state: dict[str, Any] | None = None) -> str | None:
    """通知する内容が無ければ None。state が None なら記録なしとして、読めない slug を全部新規扱いにする。"""
    ev = decide(report, state or {})
    held = outage(report)
    # AI 修復を隔離した（同じ失敗で 3 回試して直らない。T635）日は、1 回だけ知らせる
    quarantined = [r for r in report if r.get("quarantine_started")]
    # empty のまま本文が変わった（行の読み方が崩れて子がいるのに 0 頭と出ているかもしれない。T632）。誤報の率を測る最初の週は quiet=True で記録だけ
    changed = [r for r in report if r.get("empty_changed") and not r["empty_changed"].get("quiet")]
    # 0 頭に変わったのに、前に読めた子の番号（使えなければ写真のファイル名）が今夜のページに残っている（T669）。変わった晩に 1 回だけ
    listed = [r for r in report if r.get("still_listed")]
    if not ev["new_failing"] and not ev["recovered"] and not ev["still_failing"] and not held and not quarantined and not changed and not listed:
        return None
    lines = []
    if held:
        tr = sum(1 for r in report if (r.get("error_info") or {}).get("kind") in {"dns", "connect", "tls", "timeout"})
        lines.append(f"接続できなかったページが複数のサイトにまたがって多い（{tr} 件）。回線断などとみなし、"
                     "サイトは前日のまま。収集サーバーの回線を確かめて、直ったら手で収集し直す")
    if listed:   # 1 回しか出ないので、1900 字で切れない先頭に置く
        lines.append(f"0 頭に変わったが、前にいた子の番号か写真がページに残っている自治体 {len(listed)} 件（子がいるのに読めていない可能性。元のページを見て確かめる）")
        for r in listed:
            w = r["still_listed"]
            more = f" ほか {len(w['found']) - 3} 件" if len(w["found"]) > 3 else ""
            lines.append(f"- {r['name']}: 前に読めた {w['from']} は {w['count']} 頭、今日は 0 頭。残っているのは {'・'.join(w['found'][:3])}{more}")
    if ev["new_failing"]:
        lines.append(f"新たに読めなくなった自治体 {len(ev['new_failing'])} 件")
        for r in ev["new_failing"]:
            lines.append(f"- {r['name']}: {r['error']}" + (f"（{r['repair']}）" if r.get("repair") else ""))
    if ev["recovered"]:
        lines.append(f"読めるようになった自治体 {len(ev['recovered'])} 件")
        lines.extend(f"- {r['name']}（{r['count']} 頭）" for r in ev["recovered"])
    if quarantined:
        lines.append(f"AI 修復を隔離した自治体 {len(quarantined)} 件（同じ失敗で 3 回試して直らない。人が直す）")
        lines.extend(f"- {r['name']}: {r['error']}" for r in quarantined)
    if changed:
        lines.append(f"0 頭のまま本文が変わった自治体 {len(changed)} 件（子がいるのに読めていない可能性。元のページを見て確かめる）")
        for r in changed:
            before, after = r["empty_changed"].get("chars") or [None, None]
            lines.append(f"- {r['name']}: 本文 {before}→{after} 字（{r['empty_changed'].get('from')} の 0 頭の日と比べて）")
    if ev["still_failing"]:
        lines.append(f"引き続き読めない {len(ev['still_failing'])} 件")
        lines.extend(f"- {r['name']}: {r['error']}" + (f"（{r['repair']}）" if r.get("repair") else "") for r in ev["still_failing"])
    ok = sum(r["count"] for r in report if r["status"] == "ok")
    lines.append(f"（公開 {ok} 頭・成功 {sum(1 for r in report if r['status'] in GOOD)} ページ）")
    return "\n".join(lines)[:1900]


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
    msg = build_message(report, state)
    if msg is None:
        print(f"{path.name}: 通知するものなし。送らない")
        return 0
    print(msg)
    if dry_run:
        return 0
    try:
        send_discord(msg)
    except WebhookMissingError as e:
        print(e)
        return 1
    return 0
