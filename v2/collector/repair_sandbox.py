"""エージェントが書いた試験コードを動かす前の検査と、動かす場所（W006 T645）。

固定の検査（repair_check の手順 6: pytest・ruff）は、エージェントが書いた試験ファイルを実行する。そのまま動かすと、
試験の中から秘密の読み取り・外への送信・worktree の外への書き込みができてしまう。そこで:
  1 動かす前に、追加した試験ファイルを AST で読み、危ない import（os・subprocess・socket など）・動的な実行（eval・__import__ など）・
    worktree の外を指しうる open・Path を落とす（安い前ふるい。すり抜けたものは 2 が止める）
  2 macOS の sandbox-exec のプロファイルの中で動かす。通信は全部拒否、書き込みは worktree と専用の一時ディレクトリだけ、
    読み取りは許可リスト方式（worktree・一時ディレクトリ・python と venv・システムの領域だけ。ホームの下の ~/.zshrc・
    ~/oneco-collect・Keychain などは読めない）。stat などの属性の読み取りは、パスをたどるのに要るので許す
sandbox-exec が無い環境（Linux の VPS など）では動かさない（呼び出し側が検査を通さない）。
時間切れのときは、子孫のプロセスもまとめて止める（start_new_session と killpg）。
"""

from __future__ import annotations

import ast
import functools
import os
import re
import signal
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

SANDBOX_EXEC = Path("/usr/bin/sandbox-exec")
KILL_WAIT_S = 5
# 読み取りを許すシステムの領域（ここにホームの下は入れない）。/bin/sh は /private/var/select を、時刻帯は /private/var/db/timezone を読む
SYSTEM_READ = ("/usr", "/bin", "/sbin", "/System", "/Library", "/private/etc", "/private/var/db/timezone", "/private/var/select",
               "/opt/homebrew", "/dev")
# Keychain はファイルを読まなくても securityd に頼めば引けるので、その窓口も塞ぐ
KEYCHAIN_SERVICES = ("com.apple.SecurityServer", "com.apple.securityd.xpc")
# ほかのアプリ（ログイン済みのブラウザなど）を動かす入口。open と osascript は起動させず、写した実行ファイルからでも
# Apple Events と LaunchServices に届かないように窓口も塞ぐ
APP_CONTROL_EXEC = ("/usr/bin/open", "/usr/bin/osascript")
APP_CONTROL_SERVICES = ("com.apple.coreservices.appleevents", "com.apple.coreservices.launchservicesd", "com.apple.lsd.mapdb",
                        "com.apple.lsd.modifydb")
# sandbox の中へ持ち込む環境変数（それ以外は捨てる）
ENV_KEEP = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "USER", "LOGNAME", "TERM", "PYTHONPATH")

# 検査が試験・ruff を動かす関数（cmd, cwd, env, timeout → (終了コード, 出力)）
ExecFn = Callable[[list[str], Path, dict[str, str] | None, int], tuple[int, str]]


class SandboxUnavailableError(RuntimeError):
    """sandbox-exec が使えない（macOS 以外など）。"""


@functools.cache
def _can_apply() -> bool:
    """sandbox-exec で本当に閉じ込められるか（すでに sandbox の中だと、入れ子は sandbox_apply で拒否される）。"""
    try:
        p = subprocess.run([str(SANDBOX_EXEC), "-p", "(version 1)(allow default)", "/usr/bin/true"], capture_output=True,
                           timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def available() -> bool:
    """macOS で sandbox-exec があり、実際に閉じ込められるか。検査の sandbox の中で動く試験からは False に見える。"""
    return sys.platform == "darwin" and SANDBOX_EXEC.exists() and _can_apply()


# --- 時間切れで子孫も止める ------------------------------------------------------
def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def run_group(cmd: list[str], *, cwd: Path | str | None = None, env: Mapping[str, str] | None = None,
              timeout: float | None = None, text: bool = True, **_: Any) -> subprocess.CompletedProcess[Any]:
    """subprocess.run(capture_output=True, check=False) と同じ形で動かす。子は新しいセッション（プロセスグループ）で起こし、
    時間切れのときはグループごと SIGKILL してから TimeoutExpired（ここまでの出力つき）を上げる。"""
    p = subprocess.Popen(cmd, cwd=cwd, env=dict(env) if env is not None else None, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=text, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(p.pid)
        try:
            out, err = p.communicate(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:   # グループから抜けた子孫が出力を握っている
            p.kill()
            out, err = ("", "") if text else (b"", b"")
        raise subprocess.TimeoutExpired(cmd, timeout or 0, output=out, stderr=err) from None
    finally:
        if p.poll() is None:
            _kill_group(p.pid)
            p.wait()
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


# --- sandbox-exec のプロファイル ---------------------------------------------------
def _q(path: Path | str) -> str:
    """SBPL の文字列。パスは symlink を解いた実体で書く（sandbox は実体のパスで照らす）。"""
    s = os.path.realpath(path)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _is_ancestor_or_same(a: Path, b: Path) -> bool:
    ra, rb = Path(os.path.realpath(a)), Path(os.path.realpath(b))
    return ra == rb or ra in rb.parents


def read_allowlist(*extra: Path) -> list[Path]:
    """読み取りを許す場所: extra（worktree・一時ディレクトリなど）・システムの領域・python（venv と本体）。
    ホーム（とその上）を丸ごと含む場所は、python の置き場であっても許さない（本番の venv は ~/oneco-collect/.venv なので通る）。"""
    home = Path.home()
    system = [Path(p) for p in SYSTEM_READ if os.path.exists(p)]
    python = [Path(p) for p in sorted({sys.prefix, sys.exec_prefix, sys.base_prefix})]
    return list(extra) + [p for p in system + python if not _is_ancestor_or_same(p, home)]


# Go の名前解決が読む（エージェント用。通信を許すときだけ）
RESOLV_CONF = Path("/private/var/run/resolv.conf")
# 名前解決（getaddrinfo）が話す unix socket。手元への通信を止めても、これだけは残す
MDNS_SOCKET = "/private/var/run/mDNSResponder"
# エージェントの sandbox で、手元（loopback）への通信を 1 つだけ許すポート（agy が自分の language server につなぐ必要が
# あったとき用。既定は無し）
LOOPBACK_PORT_ENV = "ONECO_REPAIR_AGY_LOOPBACK_PORT"


def _rules(*, read: list[Path], write: list[Path], network: bool, read_literals: list[Path] | None = None) -> list[str]:
    literals = "".join(f" (literal {_q(p)})" for p in read_literals or [])
    return [
        "(version 1)",
        "(allow default)",
        *([] if network else ["(deny network*)"]),
        "(deny file-write*)",
        "(allow file-write* " + " ".join(f"(subpath {_q(p)})" for p in write)
        + ' (literal "/dev/null") (literal "/dev/dtracehelper"))',
        "(deny file-read*)",
        "(allow file-read-metadata)",     # stat・readlink（パスをたどる）。中身とディレクトリの一覧は許可リストだけ
        # / そのもの（一番上の一覧）は、プロセスの起動で読まれる
        '(allow file-read* (literal "/")' + literals + " " + " ".join(f"(subpath {_q(p)})" for p in read) + ")",
        "(deny mach-lookup " + " ".join(f'(global-name "{s}")' for s in KEYCHAIN_SERVICES) + ")",
        "(deny process-exec " + " ".join(f'(literal "{p}")' for p in APP_CONTROL_EXEC) + ")",
        "(deny mach-lookup " + " ".join(f'(global-name "{s}")' for s in APP_CONTROL_SERVICES) + ")",
    ]


def profile(wt: Path, tmp: Path) -> str:
    """検査の pytest・ruff を閉じ込めるプロファイル（通信なし）。後に書いた規則が先の規則に勝つ。"""
    return "\n".join(_rules(read=read_allowlist(wt, tmp), write=[wt, tmp], network=False)) + "\n"


def loopback_port() -> int | None:
    """ONECO_REPAIR_AGY_LOOPBACK_PORT（1〜65535 の数）。無い・読めないときは None（どのポートも許さない）。"""
    try:
        port = int(os.environ.get(LOOPBACK_PORT_ENV, "").strip())
    except ValueError:
        return None
    return port if 0 < port < 65536 else None


def agent_profile(wt: Path, home: Path, *, agy_bin: Path, git_dir: Path | None = None) -> str:
    """修復エージェント（agy 本体と、agy が動かすコマンド）を閉じ込めるプロファイル。実ページの取得に要るので外への通信は許す。
    手元（loopback）と unix socket への通信は拒否する（ログイン済みのブラウザを操作する 127.0.0.1:9222 などに届かせない）。
    名前解決の unix socket だけは残し、loopback は ONECO_REPAIR_AGY_LOOPBACK_PORT のポートを 1 つだけ許せる（既定は無し）。
    読み取りは許可リスト（worktree・専用 HOME・作業用クローンの .git・python と venv・システムの領域・agy の実行ファイル）、
    書き込みは worktree と専用 HOME だけ（共有の .git は読むだけで書き換えさせない）。Keychain の securityd は拒否する。"""
    read = read_allowlist(wt, home, *([git_dir] if git_dir is not None else []))
    port = loopback_port()
    rules = _rules(read=read, write=[wt, home], network=True, read_literals=[agy_bin, RESOLV_CONF]) + [
        '(deny network* (remote ip "localhost:*"))',
        *([f'(allow network-outbound (remote ip "localhost:{port}"))'] if port else []),
        "(deny network* (remote unix-socket))",
        f'(allow network* (remote unix-socket (path-literal "{MDNS_SOCKET}")))',
    ]
    return "\n".join(rules) + "\n"


def sandbox_env(base: Mapping[str, str], tmp: Path) -> dict[str, str]:
    """sandbox の中の環境変数。秘密は持ち込まず、HOME と一時ディレクトリは専用の場所にする。
    .pyc は一時ディレクトリの側だけで読み書きする（worktree の __pycache__ にエージェントが仕込んだ .pyc を読まない）。"""
    env = {k: base[k] for k in ENV_KEEP if k in base}
    t = str(tmp)
    env.update(HOME=t, TMPDIR=t, XDG_CONFIG_HOME=f"{t}/.config", XDG_CACHE_HOME=f"{t}/.cache",
               GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
               PYTHONDONTWRITEBYTECODE="1", PYTHONPYCACHEPREFIX=f"{t}/pycache", PYTHONNOUSERSITE="1",
               RUFF_CACHE_DIR=f"{t}/ruff-cache")
    return env


def make_exec(wt: Path, tmp: Path) -> ExecFn:
    """repair_check の ExecFn（cmd, cwd, env, timeout → (終了コード, 出力)）を sandbox-exec の中で動かすものを返す。"""
    if not available():
        raise SandboxUnavailableError(f"{SANDBOX_EXEC} が無い")
    prof = profile(wt, tmp)

    def run(cmd: list[str], cwd: Path, env: dict[str, str] | None, timeout: int) -> tuple[int, str]:
        try:
            p = run_group([str(SANDBOX_EXEC), "-p", prof, *cmd], cwd=cwd, env=sandbox_env(env or {}, tmp), timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"時間切れ（{timeout} 秒）"
        except OSError as e:
            return 127, f"{type(e).__name__}: {e}"
        return p.returncode, (p.stdout or "") + (p.stderr or "")

    return run


# --- 動かす前の AST の検査 ---------------------------------------------------------
# import させないモジュール（最上位の名前）。実行・通信・ファイル操作・動的な読み込みの入口
DENY_MODULES = frozenset({
    "os", "sys", "subprocess", "socket", "ssl", "select", "selectors", "socketserver", "asyncio", "urllib", "urllib3", "http",
    "httpx", "requests", "aiohttp", "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc", "webbrowser",
    "ctypes", "cffi", "shutil", "importlib", "builtins", "io", "codecs", "pickle", "marshal", "shelve", "dbm",
    "multiprocessing", "concurrent", "threading", "_thread", "signal", "pty", "tty", "termios", "fcntl", "resource",
    "mmap", "posix", "pwd", "grp", "runpy", "code", "codeop", "inspect", "gc", "types", "tempfile", "glob", "fileinput",
    "zipfile", "tarfile", "zipimport", "pkgutil", "site", "sysconfig", "platform", "playwright", "keyring", "getpass",
    "lxml", "pexpect", "sh", "plumbum", "pydoc", "venv", "ensurepip", "pip", "setuptools", "distutils",
})
# collector のうち試験から使ってよいもの（読むだけの部品）。`from collector.<名前> import …` の形でだけ使わせる。
# propose・repair_*・notify・run などは外へ出る・書くので使わせない
ALLOWED_COLLECTOR = frozenset({"recipe", "extract", "fetch", "registry", "errors", "recipe_schema"})
# 属性として触らせない名前（モジュールが import 済みの os などを属性で辿る・Fetcher の httpx の client で外へ出る・
# 外へ出る collector のモジュールを辿る・ホームやカレントを指す・リンクや実行権を作る）
DENY_ATTRS = frozenset({
    "os", "sys", "subprocess", "socket", "shutil", "ctypes", "httpx", "requests", "urllib", "urllib3", "http", "io",
    "importlib", "builtins", "pickle", "marshal", "multiprocessing", "asyncio", "pty", "signal", "ssl", "client",
    "unsafe_load", "unsafe_load_all", "full_load", "full_load_all", "UnsafeLoader", "FullLoader",
    "propose", "ai_repair", "last_ok", "discover", "discover_pages", "empty_watch", "repair_agent", "repair_attempts",
    "repair_check", "repair_flow", "repair_gate", "repair_plan", "repair_sandbox",
    "home", "expanduser", "cwd", "symlink_to", "hardlink_to", "link_to", "chmod", "lchmod",
    "parents", "anchor", "root", "parts", "drive",      # パスの根（/）に届く
})
DENY_NAMES = frozenset({"__import__", "eval", "exec", "compile", "globals", "locals", "vars", "breakpoint", "input",
                        "__builtins__", "__loader__", "__spec__", "pytest_plugins"})
ALLOWED_DUNDER_NAMES = frozenset({"__file__", "__name__"})
# 文字列で書かれたモジュールの名前（importorskip・monkeypatch.setattr("os.system", …) など）
_MODULE_STRING = re.compile(
    r"(?:os|sys|subprocess|socket|shutil|ctypes|importlib|builtins|pickle|marshal)"
    r"|(?:os|sys|subprocess|socket|shutil|ctypes|importlib|builtins|pickle|marshal|http|urllib|urllib3|httpx|requests|io"
    r"|codecs|multiprocessing|asyncio|pty|signal|ssl|tempfile|zipfile|tarfile|webbrowser|collector)"
    r"(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
# パスを受け取る呼び出し（関数名か属性名）。この引数の文字列は、絶対パス・~・.. を許さない
PATH_CALLS = frozenset({"open", "Path", "PurePath", "PosixPath", "PurePosixPath", "joinpath", "with_name", "with_stem",
                        "glob", "rglob", "load", "load_sources"})
MAX_PARENT_DEPTH = 3   # v2/tests/<試験>.py から .parent を 3 回で worktree の根。4 回目は外
# パスを受け取る呼び出しの引数と / の左右に使ってよい呼び出し（Path(...)・.resolve() など）。それ以外の計算（文字列の連結・
# % の書式・添字・単項演算・str() や join）はパスの中に書かせない
_PATH_OK_CALLS = frozenset({"Path", "PurePath", "PosixPath", "PurePosixPath", "resolve", "absolute", "with_name",
                            "with_suffix", "with_stem", "joinpath"})
# ファイルシステムの絶対パスに見える文字列の始まり（URL のパス /animals/1.html などは当てない）
_FS_ROOTS = ("/Users", "/home", "/private", "/etc", "/var", "/tmp", "/Volumes", "/opt", "/System", "/Library", "/root",
             "/usr", "/bin", "/sbin", "/dev", "/Applications", "/cores", "/Network")


def _dotdot(s: str) -> bool:
    return ".." in PurePosixPath(s.replace("\\", "/")).parts


def _fs_path_like(s: str) -> bool:
    """ファイル全体のどこに書いてあっても落とす文字列: ~ 始まりか、システム・ホームの根（/Users など）で始まる絶対パス。
    / だけ・.. を含むものは URL の組み立てにも出るので、パスの引数の中（_outside）でだけ見る。"""
    return s.startswith("~") or any(s == r or s.startswith(r + "/") for r in _FS_ROOTS)


def _const_add(node: ast.AST) -> str | None:
    """文字列の定数だけを + でつないだ式なら、つないだ結果（それ以外は None）。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const_add(node.left), _const_add(node.right)
        return left + right if left is not None and right is not None else None
    return None


def _odd_path_part(node: ast.AST) -> str | None:
    """パスの引数・/ の左右に、計算で作ったパスが入っていれば、その種類。"""
    if isinstance(node, ast.UnaryOp):
        return "単項演算"
    if isinstance(node, ast.Subscript):
        return "添字"
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, ast.Div):
            return f"{type(node.op).__name__} の演算"
        return _odd_path_part(node.left) or _odd_path_part(node.right)
    if isinstance(node, ast.Call):
        name = _call_name(node)
        if name not in _PATH_OK_CALLS:
            return f"{name or '式'}() の結果"
        inner = node.func.value if isinstance(node.func, ast.Attribute) else None
        return next(filter(None, [_odd_path_part(a) for a in node.args] + ([_odd_path_part(inner)] if inner is not None else [])),
                    None)
    return None


def _outside(node: ast.AST) -> bool:
    """文字列の定数か f-string が、絶対パス・~ 始まり・.. を含むパスか（worktree の外を指しうる）。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.startswith(("/", "~", "\\")) or _dotdot(node.value)
    if isinstance(node, ast.JoinedStr):
        first = node.values[0] if node.values else None
        if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith(("/", "~", "\\")):
            return True
        return any(isinstance(v, ast.Constant) and isinstance(v.value, str) and _dotdot(v.value) for v in node.values)
    return False


def _parent_depth(node: ast.AST) -> int:
    """属性と呼び出しの鎖にある .parent の数（Path(__file__).resolve().parent の resolve() なども越えて数える）。"""
    n = 0
    while isinstance(node, (ast.Attribute, ast.Call)):
        if isinstance(node, ast.Attribute):
            n += node.attr == "parent"
            node = node.value
        else:
            node = node.func
    return n


def _call_name(node: ast.Call) -> str | None:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def screen_test_code(source: str, filename: str = "<試験>") -> list[str]:
    """追加された試験ファイルの中身を AST で読み、動かす前に落とす書き方の一覧を返す（空なら通す）。"""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as e:
        return [f"構文が読めない（{e.msg}・{e.lineno} 行）"]
    bad: list[str] = []

    def add(node: ast.AST, msg: str) -> None:
        bad.append(f"{getattr(node, 'lineno', '?')} 行: {msg}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top in DENY_MODULES:
                    add(node, f"import {a.name}（{top} は使わせない）")
                elif top == "collector":   # パッケージの名前を束ねると、ほかで import 済みの collector.propose などを辿れる
                    add(node, f"import {a.name}（collector は from collector.<{'・'.join(sorted(ALLOWED_COLLECTOR))}> import … の形で使う）")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            top = mod.split(".")[0]
            if node.level:
                add(node, "相対 import")
            elif top in DENY_MODULES:
                add(node, f"from {mod} import …（{top} は使わせない）")
            elif mod == "collector":
                for a in node.names:
                    if a.name not in ALLOWED_COLLECTOR:
                        add(node, f"from collector import {a.name}（{a.name} は使わせない）")
            elif top == "collector" and mod.split(".")[1] not in ALLOWED_COLLECTOR:
                add(node, f"from {mod} import …（{mod} は使わせない）")
            elif top == "yaml" and any(a.name in DENY_ATTRS or a.name in ("load", "load_all", "Loader") for a in node.names):
                add(node, "from yaml import load など（任意のオブジェクトを作れる読み込み）")
        elif isinstance(node, ast.Name):
            if node.id in DENY_NAMES:
                add(node, f"{node.id} を使っている")
            elif node.id.startswith("__") and node.id.endswith("__") and node.id not in ALLOWED_DUNDER_NAMES:
                add(node, f"{node.id} を使っている")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                add(node, f"属性 {node.attr}（内部の属性を辿る書き方）")
            elif node.attr in DENY_ATTRS:
                add(node, f"属性 {node.attr} を使っている")
            elif node.attr == "parent" and _parent_depth(node) > MAX_PARENT_DEPTH:
                add(node, f".parent を {MAX_PARENT_DEPTH + 1} 回以上（worktree の外を指しうる）")
            elif (node.attr in ("load", "load_all") and isinstance(node.value, ast.Name) and node.value.id == "yaml"):
                add(node, f"yaml.{node.attr}（任意のオブジェクトを作れる読み込み。safe_load を使う）")
        elif isinstance(node, ast.Subscript):
            v = node.value
            if (isinstance(v, ast.Attribute) and v.attr == "parents" and isinstance(node.slice, ast.Constant)
                    and isinstance(node.slice.value, int) and node.slice.value >= MAX_PARENT_DEPTH):
                add(node, f".parents[{node.slice.value}]（worktree の外を指しうる）")
        elif isinstance(node, ast.Call):
            name = _call_name(node)
            if name in ("getattr", "setattr", "delattr", "hasattr") and isinstance(node.func, ast.Name):
                key = node.args[1] if len(node.args) > 1 else None
                if not (isinstance(key, ast.Constant) and isinstance(key.value, str) and not key.value.startswith("__")):
                    add(node, f"{name} の名前が文字列の定数でない・内部の属性")
            if name in PATH_CALLS:
                args = [*node.args, *(k.value for k in node.keywords if k.arg in (None, "file", "path", "pattern"))]
                if any(_outside(arg) for arg in args):
                    add(node, f"{name}() に worktree の外を指しうるパス（絶対パス・~・..）")
                odd = next(filter(None, (_odd_path_part(a) for a in args)), None)
                if odd:
                    add(node, f"{name}() のパスを計算で作っている（{odd}）")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if _outside(node.left) or _outside(node.right):
                add(node, "パスの / に worktree の外を指しうる文字列（絶対パス・~・..）")
            odd = _odd_path_part(node.left) or _odd_path_part(node.right)
            if odd:
                add(node, f"パスの / を計算で作っている（{odd}）")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            joined = _const_add(node) if isinstance(node.op, ast.Add) else None
            head = node.left.value if isinstance(node.left, ast.Constant) and isinstance(node.left.value, str) else None
            if (joined is not None and _fs_path_like(joined)) or (head is not None and _fs_path_like(head)):
                add(node, "文字列をつないで、ファイルシステムの外を指すパスを作っている")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _MODULE_STRING.fullmatch(node.value):
                add(node, f"文字列 {node.value!r}（モジュールを文字列で指している）")
            elif _fs_path_like(node.value):
                add(node, f"文字列 {node.value[:40]!r}（ファイルシステムの外を指すパスに見える）")
    return sorted(set(bad), key=lambda s: (int(s.split(" ", 1)[0]) if s.split(" ", 1)[0].isdigit() else 0, s))
