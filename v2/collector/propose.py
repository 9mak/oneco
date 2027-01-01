"""data/proposals/*.yaml（AI が書いたレシピ案）を draft PR にする（W006 T619）。

本番 clone には書かない。作業用 clone（ONECO_REPAIR_CLONE、既定 <v2>/../.repair-clone）で
origin/main から repair/<slug>（日付なし。同じ slug は常に同じブランチ）を切り、台帳がその掲載元に使うレシピへ案を置いて push → gh pr create --draft。
開いたままの PR があれば、main から作り直して新しい案に替える（W006 T704。人のコミットがあるブランチと、draft を外した PR には触らない）。
0 頭の文の案（W006 T671）はファイルを置き換えず、origin/main のレシピに文だけを足す（差分は足す文の行だけ）。
PR の merge はしない（差分を元のページと見比べた人が merge する。翌日の収集から本番に入る。採らないなら close）。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml

from . import claude_fallback
from .ai_repair import _SAFE_SLUG, PROPOSALS_DIR
from .empty_proposal import insert_texts, quoted, read_info
from .registry import ROOT, load_sources
from .repair_gate import text_hash

MAX_PR_PER_RUN = 5
DRAFT, ZERO_TEXT = "のレシピ案", "に 0 頭の文を足す案"   # PR の題名の終わり。開いている PR がどちらかも、これで見分ける
JST = timezone(timedelta(hours=9))


class StepError(Exception):
    pass


TOKEN_ENV = "ONECO_GITHUB_TOKEN"  # W006 T622: 自動 PR 専用の fine-grained PAT（oneco だけ・Contents と Pull requests の RW）
# git の credential helper。トークンは argv に出さず（ps で見える）、helper が環境変数から読む
_GIT_HELPER = f"!f() {{ printf 'username=x-access-token\\npassword=%s\\n' \"${TOKEN_ENV}\"; }}; f"
_NETWORK_GIT = frozenset({"clone", "fetch", "push", "pull", "ls-remote"})


def _token() -> str | None:
    return os.environ.get(TOKEN_ENV) or None


def _git(*args: str) -> list[str]:
    """git コマンド。トークンがあればネットワークに出る操作だけ専用 helper を使う（個人の osxkeychain・gh のログインは使わない）。"""
    cmd = ["git", *args]
    if _token() and any(a in _NETWORK_GIT for a in args):
        i = 1 + (2 if args[:1] == ("-C",) else 0)  # `git -C <dir>` の直後に -c を置く
        cmd[i:i] = ["-c", "credential.helper=", "-c", f"credential.helper={_GIT_HELPER}"]
    return cmd


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    env = None
    tok = _token()
    if tok and cmd[:1] in (["git"], ["gh"]):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        if cmd[0] == "gh":
            env["GH_TOKEN"] = tok  # gh は GH_TOKEN があればログイン情報より優先する
    p = subprocess.run(
        cmd, check=False, cwd=cwd, capture_output=True, text=True, timeout=300, env=env
    )
    if p.returncode != 0:
        raise StepError(
            f"{' '.join(cmd[:3])} が失敗 (exit {p.returncode}): {(p.stderr or p.stdout).strip()[:300]}"
        )
    return p.stdout


def clone_dir() -> Path:
    return Path(os.environ.get("ONECO_REPAIR_CLONE") or ROOT.parent / ".repair-clone")


def _ensure_clone(clone: Path) -> None:
    if (clone / ".git").exists():
        return
    origin = _run(["git", "-C", str(ROOT), "remote", "get-url", "origin"]).strip()
    _run(_git("clone", "--quiet", origin, str(clone)))


RECOVERED_STATUSES = frozenset({"ok", "empty"})


def _latest_row(slug: str, report_dir: Path) -> dict[str, Any]:
    """その slug の最新の report（data/report-YYYY-MM-DD.json のうち日付が最も新しいもの）の行。
    report が無い・読めない・slug が載っていないときは空（判断材料が無いので止めない）。"""
    reports = sorted(report_dir.glob("report-*.json")) if report_dir.is_dir() else []
    if not reports:
        return {}
    try:
        rows = json.loads(reports[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return next((r for r in rows if isinstance(r, dict) and r.get("slug") == slug), {}) if isinstance(rows, list) else {}


def latest_status(slug: str, report_dir: Path) -> str | None:
    """最新の report の status。AI が直したレシピで子を載せた晩（ai_fixed。T704）は、レシピの正本が直っていないので failed。無ければ None。"""
    row = _latest_row(slug, report_dir)
    status = "failed" if row.get("ai_fixed") else row.get("status")
    return status if isinstance(status, str) else None


def _differs(proposal: Path, recipe: Path) -> bool:
    """コメントを除いた YAML の中身が違うか。本番レシピが無ければ違う。"""
    if not recipe.exists():
        return True
    try:
        return yaml.safe_load(proposal.read_text(encoding="utf-8")) != yaml.safe_load(
            recipe.read_text(encoding="utf-8")
        )
    except yaml.YAMLError:
        return True


def _header_info(text: str) -> tuple[str, str, str]:
    """案の先頭コメントから (元の失敗理由, 頭数, AI の note) を取る。"""
    why = re.search(r"元の失敗理由 (.*?)・取れた頭数 (\d+)", text)
    note = re.search(r"^# (?:agy|claude) note: (.*)$", text, re.M)
    return (
        why.group(1) if why else "不明",
        why.group(2) if why else "?",
        note.group(1) if note else "",
    )


def _writer(text: str) -> str:
    """案を書いた AI。夜の修復は Claude API（ai_repair が # claude note: の行を書く）。agy は手で流した案だけ。"""
    model = re.search(r"^# claude model: (\S+)", text, re.M)
    if model:
        return f"Claude API（{model.group(1)}）"
    if re.search(r"^# claude note: ", text, re.M):
        return f"Claude API（{claude_fallback.MODEL}）"
    return "agy"


def _adoption_line(text: str) -> str:
    m = re.search(r"^# 採用条件: (.*)$", text, re.M)
    return m.group(1) if m else ""


def _pr_body(slug: str, name: str, why: str, count: str, note: str, adoption: str = "", writer: str = "agy", url: str = "", day: str = "") -> str:
    return (
        f"slug: {slug}\n自治体: {name}\n入口のページ: {url or '(不明)'}\n案を書いた晩: {day or '(不明)'}\n元の失敗理由: {why}\n新レシピで取れた頭数: {count}\n"
        f"採用条件: {adoption or '(不明)'}\n\n"
        "merge すれば翌日の収集から本番に入る。採らないなら close。\n"
        "（案の先頭の `# proposal:` コメントは手がかり。差分を見て判断する）\n\n"
        f"{writer} の note: {note or '(なし)'}\n"
    )


def _empty_pr_body(slug: str, name: str, why: str, info: dict[str, Any], writer: str) -> str:
    """0 頭の文の案の本文。ページの文は ``` の中に出す（@ の通知やリンクにしない）。"""
    found = "\n".join(f"「{t}」\n  前後: …{c}…" for t, c in zip(info["texts"], info["context"], strict=True)).replace("`", "'")
    saved = "\n".join(
        f"- {s['slug']}: {s['date']}（{s['count']} 頭・{s['docs']} 文書）には出ていない"
        if s["date"]
        else f"- {s['slug']}: **保存が無い。子がいた日のページでは確かめていない**（いつも出ている文でないかを、元のページで確かめる）"
        for s in info["saved"]
    )
    peers = f"同じレシピを使う掲載元（この文はここにも効く）: {'・'.join(info['peers'])}\n" if info["peers"] else ""
    return (
        f"slug: {slug}\n自治体: {name}\n元の失敗理由: {why}\n\n"
        f"{writer} は今日のページを 0 頭と読み、次の文を根拠にした。今のレシピにこの文だけを足す（AI が書いたほかの変更は入れていない）。\n\n"
        f"```text\n{found}\n```\n"
        f"出ていたページ: {' '.join(info['urls'])}\n"
        f"今のレシピが拾って捨てた行: {info['rows']}\n{peers}\n"
        "子がいた直近の日に保存したページ:\n"
        f"{saved}\n\n"
        "merge する前に、元のページを開いて人が確かめること:\n"
        "- 文が「この掲載元に子がいない」という意味か。休止・点検・移転のお知らせや、別の区分の文なら採らない\n"
        "- ページのほかの所に、読めていない子が載っていないか\n\n"
        "merge すれば翌日の収集から 0 頭になり、読めない通知が止まる。採らないなら close（同じ案は 2 度作らない）。\n"
    )


def _notify(msg: str) -> None:
    url = os.environ.get("DISCORD_WEBHOOK_URL")
    print(msg)
    if not url:
        return
    try:
        httpx.post(url, json={"content": msg}, timeout=15).raise_for_status()
    except httpx.HTTPError as e:
        print(f"-- Discord に送れなかった: {e}")


def _put_away(proposal: Path, where: str, day: str) -> None:
    """済んだ案を proposals/done/ へ、古くなった案を proposals/stale/ へ移す。同じ日の 2 つ目からは、後ろに番号を付ける。"""
    to = proposal.parent / where
    to.mkdir(parents=True, exist_ok=True)
    n = len(list(to.glob(f"{proposal.stem}-{day}*.yaml")))
    shutil.move(str(proposal), str(to / f"{proposal.stem}-{day}{f'-{n + 1}' if n else ''}.yaml"))


def _same_on(clone: Path, commit: str, rel: str, text: str) -> bool:
    """そのコミットのレシピが、コメントのほかは案と同じか。"""
    try:
        return bool(yaml.safe_load(_run(["git", "-C", str(clone), "show", f"{commit}:v2/{rel}"])) == yaml.safe_load(text))
    except (StepError, yaml.YAMLError):
        return False


def propose(
    dry_run: bool = False,
    proposals_dir: Path | None = None,
    today: str | None = None,
    report_dir: Path | None = None,
) -> int:
    """案を 1 件ずつ PR にする。作った PR の数ではなく、失敗が 1 件でもあれば 1 を返す。
    PR にする直前に、その slug の最新の status を見る（W006 T634 v8）。ok か empty に戻っていたら、案は古いので
    PR にせず proposals/stale/ へ移す（福山 #69: 案が出た時点で一覧が空に戻り、直す対象が無かった）。
    report_dir は report-*.json のある所（既定は案の置き場 data/proposals の親 = data/）。"""
    pdir = proposals_dir or PROPOSALS_DIR
    rdir = report_dir or pdir.parent
    day = today or datetime.now(JST).strftime("%Y%m%d")
    files = sorted(pdir.glob("*.yaml")) if pdir.exists() else []
    sources = load_sources()
    names = {s.slug: s.name for s in sources}
    recipes = {s.slug: s.recipe for s in sources}
    urls = {s.slug: s.url for s in sources}
    clone = clone_dir()
    made = 0
    failed = 0
    for f in files:
        slug = f.stem
        if not _SAFE_SLUG.fullmatch(slug):
            print(f"{slug}: slug が使えないので飛ばす")
            continue
        text = f.read_text(encoding="utf-8")
        try:
            empty = read_info(text)  # 0 頭の文の案なら、足す文と根拠
        except ValueError as e:
            print(f"{slug}: 案の 2 行目が読めないので飛ばす: {e}")
            failed += 1
            continue
        rel = recipes.get(slug) or f"recipes/{slug}.yaml"   # 台帳がその掲載元に使うレシピ（別の名前のこともある）
        if not _differs(f, ROOT / rel):
            print(f"{slug}: 本番レシピと同じ内容なので飛ばす")
            continue
        status = latest_status(slug, rdir)
        if status in RECOVERED_STATUSES:
            print(f"{slug}: 最新の status が {status} に戻っているので PR にしない（案は古い）")
            if not dry_run:
                _put_away(f, "stale", day)
            continue
        row = _latest_row(slug, rdir)
        if empty and (row.get("ai_fixed") or (row.get("ai_read") or {}).get("state") == "animals"):
            print(f"{slug}: AI が子を見つけたので、0 頭の文を足す PR にしない（案は古い）")
            if not dry_run:
                _put_away(f, "stale", day)
            continue
        if made >= MAX_PR_PER_RUN:
            print(f"{slug}: 1 回の PR は最大 {MAX_PR_PER_RUN} 件。残りは次回")
            continue
        branch = f"repair/{slug}"  # 日付を付けない: 同じ slug の open PR は 1 つだけ（reviewer F-01）。close 済みなら同名ブランチを上書きして作り直す
        name = names.get(slug, slug)
        why, count, note = _header_info(text)
        writer = _writer(text)
        base = re.search(r"^# base: (\S+)$", text, re.M)   # 案のもとにした、そのときのレシピ
        what = ZERO_TEXT if empty else DRAFT
        if dry_run:
            print(f"{slug}: PR を作る予定（{branch}・{count} 頭）")
            made += 1
            continue
        try:
            _ensure_clone(clone)
            # よその fork にも同じ名前のブランチを作れるので、このリポジトリから出した PR だけを見る
            query = ["--state", "open", "--json", "url,isDraft,title,isCrossRepository",
                     "-q", '.[] | select(.isCrossRepository | not) | "\\(.url)\\t\\(.isDraft)\\t\\(.title)"']
            url, _, seen = _run(["gh", "pr", "list", "--head", branch, *query], cwd=clone).partition("\n")[0].partition("\t")
            # 0 頭の文の案と普通の案は、互いに上書きしない。draft でなくなった PR は人が merge に進めたもので、替えると、見ていない案が入る
            if url and (empty or not (seen.startswith("true\t") and seen.endswith(DRAFT))):
                print(f"{slug}: open な PR が既にある。飛ばす")
                continue
            c = str(clone)
            # --prune: close した PR のブランチをリモートで消すと、手元の origin/repair/<slug> が古い情報として残り、
            # 次の --force-with-lease が stale info で失敗する（2026-11-06 pref_hiroshima-1）。消えた参照をここで掃除する
            _run(_git("-C", c, "fetch", "--prune", "origin"))
            theirs = _run(["git", "-C", c, "for-each-ref", "--format=%(objectname)", f"refs/remotes/origin/{branch}"]).strip()
            subjects = _run(["git", "-C", c, "log", "--format=%s", f"origin/main..{theirs}"]).splitlines() if theirs else []
            if any(not s.startswith(f"v2 repair: {slug} ") for s in subjects):
                if url:
                    print(f"{slug}: {branch} に人のコミットがあるので触らない")
                else:   # ブランチを消すまで、新しい案がずっと PR にならない
                    _notify(f"レシピ案を PR にできない: {branch} に人のコミットが残っている（{name}）。要らなければ、このブランチを消す")
                continue
            _run(["git", "-C", c, "checkout", "-B", branch, "origin/main"])
            dest = clone / "v2" / rel
            if empty:
                merged = insert_texts(dest.read_text(encoding="utf-8"), empty["texts"])
                if yaml.safe_load(merged) != yaml.safe_load(text):
                    print(f"{slug}: 案を確かめた後に main のレシピが変わったので PR にしない（案は古い）")
                    _put_away(f, "stale", day)
                    continue
                dest.write_text(merged, encoding="utf-8")
            elif base and not (dest.exists() and base.group(1) == text_hash(dest.read_text(encoding="utf-8"))):   # PR にすると、人の直しを消す差分になる
                print(f"{slug}: 案を書いた後に main のレシピが変わったので PR にしない（案は古い）")
                _put_away(f, "stale", day)
                continue
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dest)
            _run(["git", "-C", c, "add", f"v2/{rel}"])
            _run(
                ["git", "-C", c, "commit", "-m", f"v2 repair: {slug} {what}（{'agy' if writer == 'agy' else 'claude'}・{count} 頭）"]
            )
            if not (url and _same_on(clone, theirs, rel, text)):   # 開いている PR と同じ中身なら、自動試験をやり直させない
                lease = f"--force-with-lease={branch}:{theirs}" if theirs else "--force-with-lease"   # 確かめたコミットの上にだけ
                _run(_git("-C", c, "push", lease, "-u", "origin", branch))   # 前回（close 済み）の同名ブランチも上書き
            night = re.search(r"run の日付 (\S+?)・", text)
            body = _empty_pr_body(slug, name, why, empty, writer) if empty else _pr_body(
                slug, name, why, count, note, _adoption_line(text), writer, urls.get(slug, ""), night.group(1) if night else "")
            title = f"v2 repair: {name}（{slug}）{what}"
            renewed = bool(url)
            if url:   # gh pr edit は project の欄も読みに行き、専用のトークンでは断られる
                _run(["gh", "api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/pulls/{url.rsplit('/', 1)[-1]}", "-f", f"title={title}", "-f", f"body={body}"], cwd=clone)
            else:
                out = _run(["gh", "pr", "create", "--draft", "--title", title, "--body", body], cwd=clone).strip()
                url = out.splitlines()[-1] if out else "(URL 不明)"
        except Exception as e:  # main のレシピが壊れている日も含めて、1 件の失敗で後ろの案を止めない
            print(f"{slug}: PR を作れなかった。飛ばす: {e}")
            failed += 1
            continue
        made += 1
        _put_away(f, "done", day)
        _notify(f"0 頭の文を足す案 PR: {url}（{name}）{quoted(empty['texts'])}" if empty else f"レシピ案 PR{'（新しい案に替えた）' if renewed else ''}: {url}（{name}）")
    print(f"propose: PR {made} 件" + (f"・失敗 {failed} 件" if failed else ""))
    return 1 if failed else 0
