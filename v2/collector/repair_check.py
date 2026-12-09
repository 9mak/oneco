"""エージェントの仕事を、PR にする前に固定の基準で検査する（W006 T645）。エージェントの自己申告は信じない。

作業用 worktree（repair/<slug>。origin/main から切ったもの）の状態を見る:
  1 差分が触ってよいパスだけ（レシピ・自分の試験・自分の fixture）。台帳・コード・ほかの slug・.github は落とす
  2 strict schema（recipe_schema）
  3 今日のページ（エージェントが保存した fixture）でその slug を読む: 1 頭以上（採用条件 a・b・c・v1・v2 つき）か、雛形でない 0 頭の根拠。
    0 頭のときは、保存したページだけに頼らず、入口を collector の取得の仕組みで 1 回取り直し、保存したページと中身が一致して、
    取り直したページでも根拠つきの 0 頭になることを確かめる
  4 過去の fixture（その slug のもの）で、直す前のレシピが読めていたものは頭数と ID が変わらない
  5 差分に個人の連絡先（携帯・メール）と秘密（トークン・秘密鍵など）が無い（修復の commit では pre-commit の走査が動かないので）
  6 追加した試験は直す前のレシピでは落ちる（Red）→ 直したレシピで通る（Green）→ v2 全体の pytest → ruff
1〜5 は安く、6 は遅い。1〜5 で落ちたら 6 は動かさない。
6 はエージェントの書いた試験コードを実行するので、先に AST で読んで危ない書き方を落とし（repair_sandbox.screen_test_code）、
macOS の sandbox-exec の中で動かす（通信なし・書き込みは worktree と専用の一時ディレクトリだけ・秘密の場所は読めない）。
sandbox-exec が無い環境では 6 を動かさず、検査を通さない。
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from bs4 import BeautifulSoup

from . import repair_sandbox as sandbox
from .ai_repair import (
    MAX_FIXTURE_SAMPLES,
    _fixture_name_pattern,
    _try_recipe,
    check_adoption,
    heading_in_values,
)
from .extract import Result
from .fetch import FakeFetcher, Fetcher, FetchError
from .recipe import Recipe
from .recipe_schema import validate_recipe_dict
from .registry import load_sources
from .repair_agent import GIT_SAFE, agent_env
from .repair_sandbox import ExecFn

TARGETED_TIMEOUT_S = 900
FULL_TIMEOUT_S = 1800
RUFF_TIMEOUT_S = 300
# 全体の試験から外すもの。手元に HTTP サーバー（127.0.0.1）を立てる試験で、sandbox は loopback も含めて通信を拒否するので動かない
# （loopback を許すと、試験コードから手元の agy・Claude Code などの待ち受けに届く）。PR の CI では動く
FULL_RUN_IGNORE = ("v2/tests/test_deadman_workflow.py",)
# 0 頭の修復で、取り直した入口ページと保存したページの本文の行が、これ以上の割合で一致するか、違う行がこれ以下であること
# （小さいページで更新日の 1 行が変わっただけで落とさない）
REFETCH_MIN_SIMILARITY = 0.8
REFETCH_MAX_DIFF_LINES = 4
# 0 頭の根拠として認める種類（extract.empty_hits の kind）。all_excluded は「全行を除外しただけ」で、雛形・案内文の行を落としているだけのことがある
REAL_EMPTY_EVIDENCE = frozenset({"empty_selector", "empty_absent", "empty_text", "empty_text_all", "empty_text_entries"})
_SAFE_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
# tests/test_fixtures_pii_guard.py と同じ判定（伏せ字 0X0-0000-0000 と、example.com 等・.example・mihon.jp・*.lg.jp・*.go.jp で
# 終わるドメインのメールは許す。ドメインは末尾で判定する（"example" を途中に含むだけのドメインは許さない））
_MOBILE = re.compile(r"(?<![0-9])0[5789]0[-‐‑–—−\s.]?[0-9]{4}[-‐‑–—−\s.]?[0-9]{4}(?![0-9])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]{2,}\s*(?:@|\(a\)|\[at\]|\(at\))\s*([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", re.I)
_OK_EMAIL_DOMAINS = ("example.com", "example.net", "example.org", "example.jp", "mihon.jp")   # これか、そのサブドメイン
_OK_EMAIL_SUFFIXES = (".example", ".lg.jp", ".go.jp")


# 秘密らしい文字列。私たちの秘密の形（GitHub・Anthropic/OpenAI・Google・AWS・Slack・Discord の webhook・秘密鍵）は、
# どのファイルでも落とす（今ある fixture・レシピ・試験には 1 件も当たらない）
_SECRET_PATTERNS = (
    ("GitHub のトークン", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("AWS のアクセスキー", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("秘密鍵", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")),
    ("API キー（sk-）", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("Google のトークン", re.compile(r"\bya29\.[0-9A-Za-z_-]{20,}|\b1//0[0-9A-Za-z_-]{30,}")),
    ("Slack のトークン", re.compile(r"\bxox[abposr]-[0-9A-Za-z-]{10,}")),
    ("Discord の webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}")),
)
# 長い 16 進・base64 は、fixture の HTML には URL や ID として普通に出るので、試験とレシピでだけ見る（乱雑さでふるう）
_LONG_HEX = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{40,}(?![0-9A-Za-z])")
_LONG_B64 = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_-]{32,}={0,2}(?![A-Za-z0-9+/=_-])")


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s))) if n else 0.0


def _random_like(s: str) -> bool:
    return bool(re.search(r"[a-z]", s) and re.search(r"[A-Z]", s) and re.search(r"[0-9]", s)) and _entropy(s) >= 4.3


def betterleaks_path() -> str | None:
    """既存の pre-commit（betterleaks）と同じ走査を使う。launchd の PATH に無くても Homebrew の置き場を見る。"""
    return shutil.which("betterleaks") or next(
        (p for p in ("/opt/homebrew/bin/betterleaks", "/usr/local/bin/betterleaks") if os.path.exists(p)), None)


def betterleaks_hits(text: str) -> list[str]:
    """betterleaks の stdin の走査（値は伏せて出す）。無ければ空。動かなければ、そのこと自体を当たりとして返す（通さない）。
    作業ディレクトリは一時ディレクトリにして、worktree に置かれた .betterleaks.toml・.gitleaksignore を読ませない。"""
    exe = betterleaks_path()
    if not exe:
        return []
    with tempfile.TemporaryDirectory(prefix="oneco-leaks-") as d:
        report = Path(d) / "report.json"
        try:
            p = subprocess.run([exe, "stdin", "--no-banner", "--redact", "-f", "json", "-r", str(report), "--exit-code", "3",
                                "-l", "error"], input=text, capture_output=True, text=True, timeout=180, check=False, cwd=d)
        except (OSError, subprocess.TimeoutExpired) as e:
            return [f"betterleaks が動かない（{type(e).__name__}）"]
        if p.returncode == 0:
            return []
        if p.returncode != 3:
            return [f"betterleaks が動かない（終了コード {p.returncode}）"]
        try:
            found = json.loads(report.read_text(encoding="utf-8") or "null") or []
        except (OSError, ValueError):
            return ["betterleaks の結果が読めない"]
        return sorted({f"betterleaks: {x.get('RuleID')}" for x in found if isinstance(x, dict)}) or ["betterleaks: 不明な当たり"]


def secret_hits(text: str, *, generic: bool = False, leaks: bool = True) -> list[str]:
    """秘密らしい文字列の種類（値は返さない）。generic は長い 16 進・base64 も見る（試験とレシピ用）。leaks は betterleaks も通す。"""
    hits = [name for name, pat in _SECRET_PATTERNS if pat.search(text)]
    if generic:
        if any(_entropy(m.group(0)) >= 3.0 for m in _LONG_HEX.finditer(text)):
            hits.append("長い 16 進")
        if any(_random_like(m.group(0)) for m in _LONG_B64.finditer(text)):
            hits.append("長い乱数風の文字列")
    if leaks:
        hits += betterleaks_hits(text)
    return sorted(set(hits))


def mask_secrets(text: str) -> str:
    for _name, pat in _SECRET_PATTERNS:
        text = pat.sub("[伏せた]", text)
    return text


def ok_email_domain(domain: str) -> bool:
    d = domain.lower().rstrip(".")
    return d == "example" or d.endswith(_OK_EMAIL_SUFFIXES) or any(d == k or d.endswith(f".{k}") for k in _OK_EMAIL_DOMAINS)


@dataclass
class CheckResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def _git(wt: Path, *args: str) -> str:
    """検査の git。フック・fsmonitor・置き換えの参照を使わず、diff は外部 diff と textconv を使わない（repair_agent.GIT_SAFE）。"""
    if args[:1] == ("diff",):
        args = ("diff", "--no-ext-diff", "--no-textconv", *args[1:])
    p = subprocess.run(["git", *GIT_SAFE, "-C", str(wt), *args], capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} が失敗: {(p.stderr or p.stdout).strip()[:200]}")
    return p.stdout


def changed_files(wt: Path) -> list[str]:
    """origin/main との差分のファイル（commit 済み・未 commit・未追跡のぜんぶ）。"""
    tracked = _git(wt, "diff", "--name-only", "origin/main").splitlines()
    untracked = _git(wt, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({f for f in tracked + untracked if f})


def file_problems(wt: Path, files: list[str]) -> list[str]:
    """変更したファイルのうち、通常のファイル（git のモード 100644）でないもの。symlink（120000）・実行権（100755）・
    ハードリンク（名前は許可パスでも中身は外のファイル）・途中のディレクトリが symlink のものを挙げる。消したファイルは見ない。"""
    out: list[str] = []
    root = os.path.realpath(wt)
    for f in files:
        p = wt / f
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            continue
        except OSError as e:
            out.append(f"{f}（読めない: {type(e).__name__}）")
            continue
        if stat.S_ISLNK(st.st_mode):
            why = "symlink"
        elif not stat.S_ISREG(st.st_mode):
            why = "通常のファイルでない"
        elif st.st_mode & 0o111:
            why = "実行権がある"
        elif st.st_nlink != 1:
            why = "ハードリンク"
        elif os.path.realpath(p) != os.path.join(root, f):
            why = "途中のディレクトリが symlink"
        else:
            continue
        out.append(f"{f}（{why}）")
    return out


def allowed_patterns(slug: str, ymd: str | None = None) -> list[re.Pattern[str]]:
    """触ってよいパス。ymd（YYYYMMDD）を渡すとその日の試験・fixture だけ（前の日の修復の fixture は変えさせない）。"""
    s = re.escape(slug)
    day = re.escape(ymd) if ymd else r"\d{8}"
    return [re.compile(p) for p in (
        rf"v2/recipes/{s}\.yaml",
        rf"v2/tests/test_repair_{s}_{day}\.py",
        rf"v2/tests/fixtures/repair_{s}_{day}[A-Za-z0-9_.-]*\.(?:html|json)",
    )]


def outside_allowed(slug: str, files: list[str], ymd: str | None = None) -> list[str]:
    pats = allowed_patterns(slug, ymd)
    return [f for f in files if not any(p.fullmatch(f) for p in pats)]


# エージェントが pytest・ruff を動かすと残る、git が無視するファイル（これ以外の無視されるファイルは置かせない）
_IGNORED_OK = re.compile(r"(?:.*/)?__pycache__/[^/]+\.pyc|(?:.*/)?\.pytest_cache/.*|(?:.*/)?\.ruff_cache/.*|(?:.*/)?\.DS_Store")


def ignored_files(wt: Path) -> list[str]:
    """git が無視するファイルのうち、キャッシュ以外のもの。差分にも未追跡にも出ないので、ここで見ないと
    v2/data/conftest.py のような、試験の実行で読まれるファイルを隠して置ける。"""
    out = _git(wt, "ls-files", "--others", "--ignored", "--exclude-standard").splitlines()
    return [f for f in out if f and not _IGNORED_OK.fullmatch(f)]


def blob_id(data: bytes) -> str:
    """git の blob の ID（git hash-object と同じ）。"""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def blob_ids(wt: Path, files: list[str]) -> dict[str, str | None]:
    """ファイルごとの中身の ID。消したファイルは None。"""
    out: dict[str, str | None] = {}
    for f in files:
        p = wt / f
        out[f] = blob_id(p.read_bytes()) if p.is_file() and not p.is_symlink() else None
    return out


def commit_problems(wt: Path, slug: str, checked: dict[str, str | None], ymd: str | None = None) -> list[str]:
    """push の前に、origin/main..HEAD が「origin/main の上の 1 commit で、検査したファイルだけを、検査した中身のまま、
    通常のファイル（100644）として」持っていることを確かめる。"""
    out: list[str] = []
    if _git(wt, "rev-list", "--count", "origin/main..HEAD").strip() != "1":
        out.append("origin/main の上の 1 commit になっていない")
    names = sorted(f for f in _git(wt, "diff", "--name-only", "-z", "origin/main..HEAD").split("\0") if f)
    if names != sorted(checked):
        out.append("commit の中身が検査したファイルと違う: " + "・".join(sorted(set(names) ^ set(checked))[:8]))
    bad = outside_allowed(slug, names, ymd)
    if bad:
        out.append("commit に触ってよいパス以外がある: " + "・".join(bad[:8]))
    raw = _git(wt, "diff", "--raw", "-z", "--no-renames", "origin/main..HEAD").split("\0")
    for meta, path in zip(raw[0::2], raw[1::2]):
        fields = meta.split()
        if len(fields) >= 2 and fields[1] not in ("100644", "000000"):
            out.append(f"commit のモードが 100644 でない: {path}（{fields[1]}）")
    tree: dict[str, str] = {}
    for entry in _git(wt, "ls-tree", "-r", "-z", "HEAD", "--", *sorted(checked)).split("\0"):
        meta, _, path = entry.partition("\t")
        if path and len(meta.split()) >= 3:
            tree[path] = meta.split()[2]
    for f, sha in checked.items():
        if tree.get(f) != sha:
            out.append(f"commit の {f} が検査した中身と違う")
    return out


def _origin_recipe(wt: Path, slug: str) -> str | None:
    try:
        return _git(wt, "show", f"origin/main:v2/recipes/{slug}.yaml")
    except RuntimeError:
        return None


def _added_text(wt: Path, files: list[str], only: list[str] | None = None) -> str:
    """差分で足された行（追跡中のファイルの + 行と、未追跡のファイルの全文）。only を渡すとそのファイルの差分だけ。"""
    if only is not None and not only:
        return ""
    diff = _git(wt, "diff", "-U0", "origin/main", *(["--", *only] if only is not None else []))
    lines = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    untracked = set(_git(wt, "ls-files", "--others", "--exclude-standard").splitlines())
    for f in files:
        if f in untracked:
            try:
                lines.append((wt / f).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    return "\n".join(lines)


def _placeholder_phone(s: str) -> bool:
    digits = re.sub(r"[^0-9]", "", s)
    return digits[3:] == "00000000" or digits == "0000000000"


def pii_hits(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKC", html.unescape(text))
    plain = re.sub(r"<[^>]+>", " ", plain)
    hits = []
    for m in _MOBILE.finditer(plain):
        if not _placeholder_phone(m.group(0)):
            hits.append("携帯・IP 電話の形")
    for m in _EMAIL.finditer(plain):
        if not ok_email_domain(m.group(1)):
            hits.append("私人のメールの形")
    return sorted(set(hits))


def mask_public(text: str) -> str:
    """公開される文（PR 本文・PR のコメント）と記録に出す前に、個人の連絡先と秘密らしい文字列を伏せる。"""
    return mask_secrets(mask_pii(text))


def mask_pii(text: str) -> str:
    """携帯・IP 電話と私人のメール（pii_hits と同じ判定）を伏せ字（090-0000-0000・masked@example.jp）にする。
    PR 本文に載せるエージェントの要約・AI レビュー・保存する出力に使う。当たらなければ元のまま返す
    （当たったときは、全角の数字なども拾うため NFKC にかけた文字で返す）。"""
    if not pii_hits(text):
        return text
    t = unicodedata.normalize("NFKC", html.unescape(text))
    t = _MOBILE.sub(lambda m: m.group(0) if _placeholder_phone(m.group(0)) else "090-0000-0000", t)
    return _EMAIL.sub(lambda m: m.group(0) if ok_email_domain(m.group(1)) else "masked@example.jp", t)


def _passed(out: str) -> int:
    m = re.search(r"(\d+) passed", out)
    return int(m.group(1)) if m else 0


def _ids(res: Result) -> list[str]:
    return sorted(str(a.get("id")) for a in res.animals)


def _today_fixture(wt: Path, slug: str, ymd: str | None = None) -> tuple[Path | None, str | None]:
    """エージェントが保存した今日の入口ページ repair_<slug>_<YYYYMMDD>.html（ymd が無ければ日付が最新のもの）。"""
    day = re.escape(ymd) if ymd else r"\d{8}"
    pat = re.compile(rf"repair_{re.escape(slug)}_({day})\.html")
    found = sorted(((m.group(1), p) for p in (wt / "v2/tests/fixtures").glob("*.html") if (m := pat.fullmatch(p.name))), key=lambda t: t[0])
    return (found[-1][1], found[-1][0]) if found else (None, None)


def _pages(wt: Path, slug: str, ymd: str, url: str, entry: Path) -> dict[str, str]:
    """今日の入口ページと、_pages.json に並べた辿る先のページ（{URL: fixtures のファイル名}）。
    エージェントが書いたファイルなので形を確かめる: URL は http(s)、ファイル名はその日のこの slug の repair_<slug>_<日付>_*.html だけ。
    形が違えば ValueError（検査の指摘にする）。"""
    pages = {url: entry.read_text(encoding="utf-8")}
    meta = wt / f"v2/tests/fixtures/repair_{slug}_{ymd}_pages.json"
    if meta.exists():
        data = json.loads(meta.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{{URL: ファイル名}} の形でない（{type(data).__name__}）")
        own = re.compile(rf"repair_{re.escape(slug)}_{re.escape(ymd)}_[A-Za-z0-9_.-]+\.html")
        for u, name in data.items():
            if not (isinstance(u, str) and u.startswith(("http://", "https://"))):
                raise ValueError(f"URL でないキー {str(u)[:80]!r}")
            if not (isinstance(name, str) and own.fullmatch(name)):
                raise ValueError(f"ファイル名が repair_{slug}_{ymd}_*.html でない: {str(name)[:80]!r}")
            pages[u] = (wt / "v2/tests/fixtures" / name).read_text(encoding="utf-8")
    return pages


def check(slug: str, wt: Path, exec_fn: ExecFn | None = None, run_full: bool = True, *, ymd: str | None = None,
          deadline: float | None = None, refetch: Callable[[str], str] | None = None) -> CheckResult:
    """exec_fn を渡さなければ、6 は sandbox-exec の中で動かす（試験では差し替える）。
    ymd（YYYYMMDD）を渡すと、触ってよい試験・fixture をその日のものに限る。
    deadline（time.monotonic の値）を渡すと、6 の試験・ruff の時間をそこまでに収める（1 晩の壁時計の上限）。
    refetch は 0 頭のときに入口を取り直す関数（URL → HTML。既定は refetch_entry。試験では差し替える）。
    通れば details["checked_blobs"] に検査したファイルの中身の ID を残す（PR はこの中身だけにする）。"""
    problems: list[str] = []
    d: dict[str, Any] = {"ymd": ymd}
    if not _SAFE_SLUG.fullmatch(slug) or (ymd is not None and not re.fullmatch(r"\d{8}", ymd)):
        return CheckResult(False, [f"slug か日付がファイル名に使えない: {slug!r} {ymd!r}"], d)

    # 1 触ってよいパス
    files = changed_files(wt)
    d["changed_files"] = files
    outside = outside_allowed(slug, files, ymd)
    if outside:
        problems.append("触ってよいパス以外を変えている: " + "・".join(outside[:8]))
    odd = file_problems(wt, files)
    if odd:
        problems.append("変更したファイルが通常のファイル（git のモード 100644）でない: " + "・".join(odd[:8]))
    hidden = ignored_files(wt)
    if hidden:
        problems.append("git が無視するファイルを置いている（差分に出ないが試験の実行で読まれうる）: " + "・".join(hidden[:8]))
    recipe_rel = f"v2/recipes/{slug}.yaml"
    new_tests = [f for f in files if allowed_patterns(slug, ymd)[1].fullmatch(f)]
    if recipe_rel not in files:
        problems.append("レシピが変わっていない")
    if not new_tests:
        problems.append(f"試験 v2/tests/test_repair_{slug}_<日付>.py が無い（直す前に落ちる試験を先に書く決まり）")

    sources = {s.slug: s for s in load_sources(wt / "v2/registry/sources.yaml")}
    source = sources.get(slug)
    if source is None:
        return CheckResult(False, problems + [f"台帳に無い slug: {slug}"], d)

    # 2 schema
    new_text = (wt / recipe_rel).read_text(encoding="utf-8") if (wt / recipe_rel).exists() else ""
    old_text = _origin_recipe(wt, slug)
    new_recipe: Recipe | None = None
    try:
        raw = yaml.safe_load(new_text)
    except yaml.YAMLError as e:
        raw = None
        problems.append(f"レシピが YAML として読めない: {e}")
    if isinstance(raw, dict):
        violations = validate_recipe_dict(raw, source.url)
        if violations:
            problems.append("レシピが schema 検査に通らない: " + " / ".join(violations))
        else:
            new_recipe = Recipe.from_dict(raw)
    elif raw is not None or not problems:
        problems.append("レシピが YAML のマッピングでない")

    # 3 今日のページ
    entry, day = _today_fixture(wt, slug, ymd)
    if entry is None or day is None:
        problems.append(f"今日のページの保存 v2/tests/fixtures/repair_{slug}_{ymd or '<日付>'}.html が無い")
    elif new_recipe is not None:
        _check_today(wt, slug, source, entry, day, new_recipe, old_text, problems, d, refetch or refetch_entry)

    # 4 過去の fixture
    if new_recipe is not None and old_text:
        _check_regression(wt, slug, source, new_recipe, old_text, set(files), problems, d)

    # 5 個人の連絡先と秘密（PR は公開されるので、draft の時点で外に出る）
    added = _added_text(wt, files)
    hits = pii_hits(added)
    if hits:
        problems.append("差分に個人の連絡先らしい文字列がある（" + "・".join(hits) + "。伏せ字 0X0-0000-0000・masked@example.jp にする）")
    code = [f for f in files if not f.startswith("v2/tests/fixtures/")]
    secrets = sorted(set(secret_hits(added) + secret_hits(_added_text(wt, code, only=code), generic=True, leaks=False)))
    if secrets:
        problems.append("差分に秘密らしい文字列がある・走査できない（" + "・".join(secrets) + "）。PR は公開されるので通さない")

    # 5b 追加した試験を、動かす前に読む（危ない import・動的な実行・worktree の外を指す open や Path を落とす）
    for t in new_tests:
        try:
            src = (wt / t).read_text(encoding="utf-8")
        except (OSError, ValueError) as e:
            problems.append(f"追加した試験 {t} が読めない: {type(e).__name__}")
            continue
        bad = sandbox.screen_test_code(src, t)
        if bad:
            problems.append(f"追加した試験 {t} に、動かす前の検査で落とす書き方がある: " + " / ".join(bad[:5]))

    if problems:
        return CheckResult(False, problems, d)

    # 6 Red → Green → 全体 → ruff（sandbox-exec の中で）
    if deadline is not None and deadline - time.monotonic() < 1:
        problems.append("1 晩の時間の上限に達したので、追加した試験を動かさない")
        return CheckResult(False, problems, d)
    checked = blob_ids(wt, files)
    if exec_fn is not None:
        _run_tests(wt, slug, recipe_rel, old_text, new_tests, _capped(exec_fn, deadline), run_full, problems, d)
    elif not sandbox.available():
        problems.append("sandbox-exec が無いので、追加した試験を閉じ込めて動かせない（この環境では検査を通さない）")
    else:
        with tempfile.TemporaryDirectory(prefix="oneco-repair-check-") as tmpd:
            _run_tests(wt, slug, recipe_rel, old_text, new_tests, _capped(sandbox.make_exec(wt, Path(tmpd)), deadline), run_full,
                       problems, d)

    # 7 数え直す（試験の実行中に、試験コードや残ったプロセスがファイルを変えていないか）
    after = changed_files(wt)
    moved = sorted(set(after) ^ set(files)) + sorted(f for f, sha in blob_ids(wt, after).items() if checked.get(f, "-") != sha)
    late = moved + [f"{f}（無視されるファイル）" for f in ignored_files(wt)]
    if late:
        problems.append("検査の間にファイルが変わった（検査した中身と違う）: " + "・".join(sorted(set(late))[:8]))
    if not problems:
        d["checked_blobs"] = checked
    return CheckResult(not problems, problems, d)


def _capped(exec_fn: ExecFn, deadline: float | None) -> ExecFn:
    """試験・ruff の時間を deadline までに収める。過ぎていたら動かさず時間切れ（124）にする。"""
    if deadline is None:
        return exec_fn

    def run(cmd: list[str], cwd: Path, env: dict[str, str] | None, timeout: int) -> tuple[int, str]:
        left = int(deadline - time.monotonic())
        if left < 1:
            return 124, "1 晩の時間の上限に達した"
        return exec_fn(cmd, cwd, env, min(timeout, left))

    return run


def _run_tests(wt: Path, slug: str, recipe_rel: str, old_text: str | None, new_tests: list[str],
               exec_fn: ExecFn, run_full: bool, problems: list[str], d: dict[str, Any]) -> None:
    """6: 追加した試験が直す前のレシピで落ちる（Red）→ 直したレシピで通る → この slug の既存の試験 → v2 全体 → ruff。"""
    env = {**agent_env("agy", os.environ, python_dir=str(Path(sys.executable).parent)), "PYTHONPATH": str(wt / "v2")}
    py = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if old_text is not None:
        recipe_path = wt / recipe_rel
        saved = recipe_path.read_bytes()      # バイト列のまま戻す（改行コードも変えない）
        recipe_path.write_text(old_text, encoding="utf-8")
        try:
            code, _out = exec_fn([*py, *new_tests], wt, env, TARGETED_TIMEOUT_S)
        finally:
            recipe_path.write_bytes(saved)
        # Red は「試験の失敗」（pytest の終了コード 1）だけ。収集の失敗（2）・使い方の誤り（4）・試験が無い（5）・時間切れは数えない
        if code == 0:
            problems.append("追加した試験は直す前のレシピでも通る（今の崩れを再現していない。終了コード 0）")
        elif code != 1:
            problems.append(f"追加した試験は直す前のレシピで、試験の失敗（終了コード 1）でなく終了コード {code} で終わる（収集の失敗・中断など）")
    # Green: 直したレシピで、追加した試験だけを動かし、1 件以上通ること（既存の試験と混ぜると 0 件でも通って見える）
    code, out = exec_fn([*py, *new_tests], wt, env, TARGETED_TIMEOUT_S)
    d["tests_added"] = _passed(out)
    passing = code == 0 and d["tests_added"] >= 1
    if not passing:
        problems.append(f"追加した試験が直したレシピで通らないか、通った試験が 1 件も無い: {out.strip()[-200:]}")
    mention = sorted(p.relative_to(wt).as_posix() for p in (wt / "v2/tests").glob("test_*.py")
                     if not p.name.startswith(f"test_repair_{slug}_") and slug in p.read_text(encoding="utf-8", errors="replace"))
    if passing and mention:
        code, out = exec_fn([*py, *new_tests, *mention], wt, env, TARGETED_TIMEOUT_S)
        passing = code == 0
        if not passing:
            problems.append(f"追加した試験・この slug の既存の試験が通らない: {out.strip()[-200:]}")
    if passing and run_full:
        code, out = exec_fn([*py, "v2", *(a for f in FULL_RUN_IGNORE for a in ("--ignore", f))], wt, env, FULL_TIMEOUT_S)
        d["tests_total"] = _passed(out)
        if code != 0:
            problems.append(f"v2 全体の pytest が通らない: {out.strip()[-200:]}")
    code, out = exec_fn([sys.executable, "-m", "ruff", "check", "--config", "ruff.toml", "v2"], wt, env, RUFF_TIMEOUT_S)
    d["ruff"] = "ok" if code == 0 else out.strip()[-200:]
    if code != 0:
        problems.append(f"ruff が通らない: {out.strip()[-200:]}")


def refetch_entry(url: str) -> str:
    """入口ページを collector の取得の仕組み（robots.txt・User-Agent・間隔・取り直し・中身の検証）で 1 回取り直す。"""
    f = Fetcher()
    try:
        page = f.get(url)
    finally:
        f.client.close()
    if page.html is None:
        raise FetchError(f"HTML でない: {url}")
    return page.html


def _text_lines(page: str) -> set[str]:
    """本文の行（script・style・head を除き、NFKC と空白の詰めをした、空でない行）。"""
    soup = BeautifulSoup(page, "lxml")
    for t in soup(["script", "style", "noscript", "template", "head"]):
        t.decompose()
    lines = (re.sub(r"\s+", " ", unicodedata.normalize("NFKC", ln)).strip() for ln in soup.get_text("\n").splitlines())
    return {ln for ln in lines if ln}


def page_similarity(saved: str, live: str) -> tuple[float, int]:
    """保存したページと取り直したページの本文の行の (一致の割合＝共通の行 ÷ 多い方の行の数, 片方にしか無い行の数)。"""
    a, b = _text_lines(saved), _text_lines(live)
    if not a and not b:
        return 1.0, 0
    return len(a & b) / max(len(a), len(b)), len(a ^ b)


def _confirm_zero_live(source: Any, new_recipe: Recipe, pages: dict[str, str], refetch: Callable[[str], str],
                       problems: list[str], d: dict[str, Any]) -> None:
    """0 頭の修復: 入口を 1 回取り直し、保存したページと中身が一致し、取り直したページでも新レシピが根拠つきの 0 頭になるか。"""
    try:
        live = refetch(source.url)
    except Exception as e:     # 取れなければ 0 頭を確かめられないので通さない
        problems.append(f"0 頭の確認のため入口を取り直せない（{type(e).__name__}: {str(e)[:120]}）")
        return
    sim, diff = page_similarity(pages[source.url], live)
    d["refetch"] = {"similarity": round(sim, 3), "diff_lines": diff}
    if sim < REFETCH_MIN_SIMILARITY and diff > REFETCH_MAX_DIFF_LINES:
        problems.append(f"取り直した入口ページの中身が、保存したページと違う（本文の行の一致 {sim:.0%}・違う行 {diff}）。"
                        "保存したページが今日の実ページでない可能性")
    try:
        live_res = _try_recipe(source, new_recipe, FakeFetcher({**pages, source.url: live}))
    except Exception as e:
        problems.append(f"取り直した入口ページで新レシピが動かない（{type(e).__name__}）")
        return
    d["refetch"].update(count=len(live_res.animals), empty_evidence=live_res.empty_evidence)
    if live_res.animals or not (live_res.empty_confirmed and live_res.empty_evidence in REAL_EMPTY_EVIDENCE):
        problems.append(f"取り直した入口ページでは、新レシピが根拠つきの 0 頭にならない（{len(live_res.animals)} 頭）")


def _check_today(wt: Path, slug: str, source: Any, entry: Path, ymd: str, new_recipe: Recipe, old_text: str | None,
                 problems: list[str], d: dict[str, Any], refetch: Callable[[str], str]) -> None:
    try:
        pages = _pages(wt, slug, ymd, source.url, entry)
    except (OSError, ValueError, TypeError, RecursionError) as e:
        problems.append(f"今日のページの保存（_pages.json）が読めない: {type(e).__name__}: {str(e)[:200]}")
        return
    d["before_count"] = None
    if old_text:
        try:
            old_raw = yaml.safe_load(old_text)
            d["before_count"] = len(_try_recipe(source, Recipe.from_dict(old_raw), FakeFetcher(pages)).animals)
        except Exception:
            d["before_count"] = 0
    try:
        res = _try_recipe(source, new_recipe, FakeFetcher(pages))
    except Exception as e:
        problems.append(f"今日のページで新レシピが動かない: {type(e).__name__}: {e}。辿る先のページがあるなら "
                        f"repair_{slug}_{ymd}_pages.json に URL とファイル名を並べる")
        return
    d["after_count"] = len(res.animals)
    d["empty_evidence"] = res.empty_evidence
    if res.animals:
        bad = check_adoption(res)
        if bad:
            problems.append("今日のページの結果が採用条件を満たさない: " + " / ".join(bad))
        d["headings"] = heading_in_values(res.animals)
    elif not (res.empty_confirmed and res.empty_evidence in REAL_EMPTY_EVIDENCE):
        problems.append("今日のページで 0 頭で、0 頭の根拠（empty_selector・empty_absent・empty_text）が無い"
                        "（雛形の行を除外しただけ・読めていないだけの可能性）")
    else:
        _confirm_zero_live(source, new_recipe, pages, refetch, problems, d)


def _check_regression(wt: Path, slug: str, source: Any, new_recipe: Recipe, old_text: str, changed: set[str],
                      problems: list[str], d: dict[str, Any]) -> None:
    try:
        old_recipe = Recipe.from_dict(yaml.safe_load(old_text))
    except (TypeError, ValueError, yaml.YAMLError):
        d["regression_compared"] = 0
        return
    pat = _fixture_name_pattern(slug)
    fx = wt / "v2/tests/fixtures"
    past = [p for p in sorted(fx.glob("*.html")) if pat.search(p.name) and f"v2/tests/fixtures/{p.name}" not in changed]
    compared = 0
    for p in past[:MAX_FIXTURE_SAMPLES]:
        text = p.read_text(encoding="utf-8", errors="replace")
        try:
            old_res = _try_recipe(source, old_recipe, FakeFetcher({source.url: text}))
        except Exception:
            continue    # 直す前のレシピが読めない保存ページは基準にならない
        if not old_res.animals or heading_in_values(old_res.animals):
            continue
        compared += 1
        try:
            new_res = _try_recipe(source, new_recipe, FakeFetcher({source.url: text}))
        except Exception as e:
            problems.append(f"退行: 過去の fixture {p.name} で新レシピが動かない（{type(e).__name__}）")
            continue
        if len(new_res.animals) != len(old_res.animals) or _ids(new_res) != _ids(old_res):
            problems.append(f"退行: 過去の fixture {p.name} で頭数 {len(old_res.animals)}→{len(new_res.animals)}"
                            + ("・ID が変わる" if _ids(new_res) != _ids(old_res) else ""))
    d["regression_compared"] = compared
