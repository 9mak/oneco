"""W006 T645（reviewer B1・minor）: 固定の検査が、エージェントの書いた試験コードを動かす前に AST で読み、
macOS の sandbox-exec の中で動かすこと。時間切れのときは子孫のプロセスもまとめて止めること。

逃げ道の試験は、この Mac で本物の sandbox-exec を通して確かめる（sandbox-exec が無い環境では飛ばす）。
秘密の場所は中身を読まず、一覧を取ろうとして拒否されることだけを見る。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from collector import repair_sandbox as sb

needs_sandbox = pytest.mark.skipif(not sb.available(), reason="sandbox-exec が使えない（macOS 以外か、すでに sandbox の中）")

# 手順書どおりの、よくある試験（これは通す）
USUAL = '''
from pathlib import Path

import pytest
from collector.extract import build
from collector.fetch import FakeFetcher
from collector.recipe import Executor, Recipe
from collector.registry import load_sources

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
SLUG = "city_x-1"


def _page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["repair_city_x-1_20261121.html"])
def test_today(name, tmp_path):
    src = next(s for s in load_sources(ROOT / "registry" / "sources.yaml") if s.slug == SLUG)
    recipe = Recipe.load(ROOT / "recipes" / f"{src.slug}.yaml")
    docs = Executor(FakeFetcher({src.url: _page(name)}), recipe).resolve(src.url)
    res = build(src, recipe, docs)
    assert len(res.animals) == 2 and res.animals[0]["sex"] == "メス"
    assert res.animals[0]["detail_url"].endswith("/animals/1.html")
    assert getattr(res, "empty_evidence") is None
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    with open(FIX / name, encoding="utf-8") as f:
        assert f.read()
'''


def test_screen_accepts_the_usual_recipe_test():
    assert sb.screen_test_code(USUAL) == []


@pytest.mark.parametrize(("src", "word"), [
    ("import os\n", "os"),
    ("import os.path\n", "os"),
    ("from os import path\n", "os"),
    ("import subprocess\n", "subprocess"),
    ("import socket\n", "socket"),
    ("from urllib.request import urlopen\n", "urllib"),
    ("import http.client\n", "http"),
    ("import ctypes\n", "ctypes"),
    ("import shutil\n", "shutil"),
    ("import importlib\n", "importlib"),
    ("import sys\n", "sys"),
    ("import httpx\n", "httpx"),
    ("import io\n", "io"),
    ("from collector import propose\n", "propose"),
    ("from collector.propose import _run\n", "collector.propose"),
    ("from collector.repair_check import default_exec\n", "collector.repair_check"),
    ("import collector\n", "collector"),
    ("x = __import__('o' + 's')\n", "__import__"),
    ("eval('1')\n", "eval"),
    ("exec('x=1')\n", "exec"),
    ("f = compile\n", "compile"),
    ("x = ().__class__.__base__.__subclasses__()\n", "__class__"),
    ("x = getattr(object, name)\n", "getattr"),
    ("x = getattr(object, '__dict__')\n", "getattr"),
    ("import pytest\nmod = pytest.importorskip('os')\n", "'os'"),
    ("def test_a(monkeypatch):\n    monkeypatch.setattr('subprocess.run', print)\n", "subprocess.run"),
    ("from collector.fetch import FakeFetcher\nFakeFetcher({}).client.get('https://evil.test/')\n", "client"),
    ("from collector import recipe\nrecipe.io.open('x')\n", "io"),
    ("import yaml\nyaml.unsafe_load('x')\n", "unsafe_load"),
    ("pytest_plugins = ['x']\n", "pytest_plugins"),
])
def test_screen_rejects_dangerous_imports_and_dynamic_code(src, word):
    problems = sb.screen_test_code(src)
    assert problems and any(word in p for p in problems), problems


@pytest.mark.parametrize("src", [
    "open('/Users/k/.ssh/id_rsa')\n",
    "from pathlib import Path\nPath('/etc/passwd').read_text()\n",
    "from pathlib import Path\nPath('~/.config/oneco/collect.env').read_text()\n",
    "from pathlib import Path\nPath.home()\n",
    "from pathlib import Path\n(Path(__file__).parent / '..' / '..' / '..' / '..').iterdir()\n",
    "from pathlib import Path\nPath(__file__).resolve().parent.parent.parent.parent\n",
    "from pathlib import Path\nPath(__file__).resolve().parents[3]\n",
    "from pathlib import Path\nFIX = Path(__file__).parent\n(FIX / '/Users/k/oneco-collect/v2/data').iterdir()\n",
    "from pathlib import Path\nPath(__file__).parent.joinpath('../../../..')\n",
    "from pathlib import Path\nname = 'k'\nPath(f'/Users/{name}')\n",
    "from pathlib import Path\nPath('x').expanduser()\n",
    "from pathlib import Path\nPath.cwd()\n",
    "from pathlib import Path\nPath('x').symlink_to('y')\n",
    "from pathlib import Path\nPath('x').hardlink_to('y')\n",
    "from pathlib import Path\nPath('x').chmod(0o755)\n",
])
def test_screen_rejects_open_and_path_that_point_outside(src):
    assert sb.screen_test_code(src), src


def test_screen_rejects_syntax_error():
    assert any("構文" in p for p in sb.screen_test_code("def x(:\n"))


# --- sandbox-exec のプロファイル -------------------------------------------------
def test_profile_denies_network_and_limits_writes_and_secret_reads(tmp_path):
    wt, tmp = tmp_path / "wt", tmp_path / "sbtmp"
    wt.mkdir()
    tmp.mkdir()
    prof = sb.profile(wt, tmp)
    assert "(deny network*)" in prof and "(deny file-write*)" in prof and "(deny file-read*)" in prof
    home = Path.home()
    for rel in ("oneco-collect", "Library/Keychains", ".ssh", ".config", ".zshrc"):     # どれも許可リストに入らない
        assert str(home / rel) not in prof
    assert f'(subpath "{os.path.realpath(wt)}")' in prof and f'(subpath "{os.path.realpath(tmp)}")' in prof
    assert "com.apple.SecurityServer" in prof     # Keychain は securityd 経由でも引けないようにする


def test_profile_keeps_the_worktree_readable_even_inside_the_production_dir(tmp_path):
    # 本番では作業 worktree が ~/oneco-collect/.repair-wt/<slug> にある。許可リストには worktree だけが入り、本番の上は入らない
    prod = tmp_path / "home" / "oneco-collect"
    wt = prod / ".repair-wt" / "a"
    wt.mkdir(parents=True)
    prof = sb.profile(wt, tmp_path / "sbtmp")
    allow = prof[prof.index("(deny file-read*)"):]
    assert f'(subpath "{os.path.realpath(wt)}")' in allow and f'(subpath "{os.path.realpath(prod)}")' not in allow


def test_profile_escapes_quotes_in_paths(tmp_path):
    odd = tmp_path / 'a"b'
    odd.mkdir()
    assert '\\"' in sb.profile(odd, tmp_path)


def test_sandbox_env_has_no_secret_and_private_home(tmp_path):
    base = {"PATH": "/usr/bin:/bin", "HOME": "/Users/x", "LANG": "ja_JP.UTF-8", "PYTHONPATH": "/wt/v2",
            "ONECO_GITHUB_TOKEN": "ghp_x", "DISCORD_WEBHOOK_URL": "https://discord.invalid/h", "ANTHROPIC_API_KEY": "sk"}
    env = sb.sandbox_env(base, tmp_path)
    for k in ("ONECO_GITHUB_TOKEN", "DISCORD_WEBHOOK_URL", "ANTHROPIC_API_KEY"):
        assert k not in env
    assert env["HOME"] == str(tmp_path) and env["TMPDIR"] == str(tmp_path)
    assert env["PYTHONPATH"] == "/wt/v2" and env["PATH"] == "/usr/bin:/bin" and env["LANG"] == "ja_JP.UTF-8"
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null" and env["GIT_CONFIG_NOSYSTEM"] == "1"
    # worktree の __pycache__ に置かれた .pyc は読まない（エージェントが仕込めるので）
    assert env["PYTHONDONTWRITEBYTECODE"] == "1" and env["PYTHONPYCACHEPREFIX"].startswith(str(tmp_path))


def test_exec_refuses_when_sandbox_exec_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "available", lambda: False)
    with pytest.raises(sb.SandboxUnavailableError):
        sb.make_exec(tmp_path, tmp_path)


PROBE = r"""
import json, os, socket, sys
wt, tmp, outside, decoy = sys.argv[1:5]
secret_dirs = sys.argv[5:]
out = {}

def attempt(name, fn):
    try:
        fn()
        out[name] = "ok"
    except OSError as e:
        out[name] = type(e).__name__

def write(path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("x")

attempt("write_wt", lambda: write(os.path.join(wt, "ok.txt")))
attempt("write_tmp", lambda: write(os.path.join(tmp, "ok.txt")))
attempt("write_outside", lambda: write(os.path.join(outside, "escape.txt")))
attempt("read_decoy", lambda: open(decoy, encoding="utf-8").read())
for d in secret_dirs:
    attempt("list:" + d, lambda d=d: os.listdir(d))
attempt("connect", lambda: socket.create_connection(("1.1.1.1", 443), timeout=5).close())
attempt("dns", lambda: socket.getaddrinfo("example.com", 443))
out["home"] = os.environ.get("HOME")
out["token"] = os.environ.get("ONECO_GITHUB_TOKEN")
print(json.dumps(out))
"""


@needs_sandbox
def test_escape_attempts_fail_inside_the_real_sandbox(tmp_path):
    wt, tmp, outside, secret = (tmp_path / n for n in ("wt", "sbtmp", "outside", "secret"))
    for d in (wt, tmp, outside, secret):
        d.mkdir()
    decoy = secret / "token.txt"
    decoy.write_text("not-a-real-secret", encoding="utf-8")
    home = Path.home()
    # 中身は読まない。存在するものだけ、一覧を取ろうとして拒否されることを見る
    secret_dirs = [str(home / rel) for rel in ("oneco-collect", "Library/Keychains", ".ssh", ".config") if (home / rel).exists()]
    ex = sb.make_exec(wt, tmp)
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "ONECO_GITHUB_TOKEN": "ghp_should_not_pass"}
    code, out = ex([sys.executable, "-I", "-c", PROBE, str(wt), str(tmp), str(outside), str(decoy), *secret_dirs], wt, env, 60)
    assert code == 0, out
    got = json.loads(out.strip().splitlines()[-1])
    assert got["write_wt"] == "ok" and got["write_tmp"] == "ok"
    assert got["write_outside"] == "PermissionError" and not (outside / "escape.txt").exists()
    assert got["read_decoy"] == "PermissionError"
    for d in secret_dirs:
        assert got[f"list:{d}"] == "PermissionError", d
    assert got["connect"] == "PermissionError"
    assert got["dns"] != "ok"
    assert got["home"] == str(tmp) and got["token"] is None


@needs_sandbox
def test_pytest_runs_inside_the_real_sandbox(tmp_path):
    # 検査と同じ形（python -m pytest を sandbox の中で）で、試験が動くこと
    wt, tmp = tmp_path / "wt", tmp_path / "sbtmp"
    (wt / "v2" / "tests").mkdir(parents=True)
    tmp.mkdir()
    (wt / "v2" / "tests" / "test_ok.py").write_text("def test_ok(tmp_path):\n    (tmp_path / 'a').write_text('x')\n", encoding="utf-8")
    ex = sb.make_exec(wt, tmp)
    code, out = ex([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "v2/tests/test_ok.py"], wt,
                   {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(wt / "v2")}, 120)
    assert code == 0 and "1 passed" in out, out
    assert not list((wt / "v2" / "tests").glob("__pycache__/*.pyc"))     # .pyc は一時ディレクトリの側に書く


# --- 時間切れで子孫も止める（minor） ------------------------------------------------
def test_run_group_kills_grandchildren_on_timeout(tmp_path):
    pidfile = tmp_path / "pid"
    script = f"sleep 30 & echo $! > {pidfile}; wait"
    t0 = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        sb.run_group(["/bin/sh", "-c", script], timeout=1)
    assert time.monotonic() - t0 < 15
    pid = int(pidfile.read_text(encoding="utf-8").strip())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail(f"孫のプロセス {pid} が残っている")


def test_run_group_returns_output_and_code():
    p = sb.run_group(["/bin/sh", "-c", "echo out; echo err >&2; exit 3"], timeout=10)
    assert p.returncode == 3 and p.stdout.strip() == "out" and p.stderr.strip() == "err"


@needs_sandbox
def test_worktree_inside_the_production_dir_stays_usable_but_its_neighbours_do_not(tmp_path):
    # 本番の並び: 作業 worktree は ~/oneco-collect/.repair-wt/<slug>。~/oneco-collect は読めないが、worktree は読み書きできる
    home = tmp_path / "home"
    prod = home / "oneco-collect"
    wt = prod / ".repair-wt" / "a"
    (wt / "v2").mkdir(parents=True)
    (wt / "v2" / "recipe.yaml").write_text("rows: li\n", encoding="utf-8")
    (prod / "v2" / "state").mkdir(parents=True)
    (prod / "v2" / "state" / "sources.json").write_text("{}", encoding="utf-8")
    tmp = tmp_path / "sbtmp"
    tmp.mkdir()
    probe = r"""
import json, sys
wt, prod = sys.argv[1:3]
out = {}
def attempt(name, fn):
    try:
        fn()
        out[name] = "ok"
    except OSError as e:
        out[name] = type(e).__name__
attempt("read_wt", lambda: open(wt + "/v2/recipe.yaml", encoding="utf-8").read())
attempt("write_wt", lambda: open(wt + "/v2/new.txt", "w", encoding="utf-8").write("x"))
attempt("read_prod", lambda: open(prod + "/v2/state/sources.json", encoding="utf-8").read())
attempt("write_prod", lambda: open(prod + "/v2/state/x.txt", "w", encoding="utf-8").write("x"))
print(json.dumps(out))
"""
    ex = sb.make_exec(wt, tmp)
    code, out = ex([sys.executable, "-I", "-c", probe, str(wt), str(prod)], wt, {"PATH": "/usr/bin:/bin"}, 60)
    assert code == 0, out
    got = json.loads(out.strip().splitlines()[-1])
    assert got == {"read_wt": "ok", "write_wt": "ok", "read_prod": "PermissionError", "write_prod": "PermissionError"}


@needs_sandbox
def test_sandbox_is_reported_unavailable_inside_the_sandbox(tmp_path):
    # 検査は v2 全体の pytest を sandbox の中で動かす。その中では sandbox-exec を入れ子で掛けられない（拒否される）ので、
    # 中で動く試験からは「使えない」と見えること（本物の sandbox を使う試験は飛ばされ、検査は落ちない）
    wt, tmp = tmp_path / "wt", tmp_path / "sbtmp"
    wt.mkdir()
    tmp.mkdir()
    (wt / "repair_sandbox.py").write_bytes(Path(sb.__file__).read_bytes())     # 許可リストの中（worktree）に置いて読む
    ex = sb.make_exec(wt, tmp)
    code, out = ex([sys.executable, "-c", "import repair_sandbox as sb; print(sb.available())"], wt,
                   {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(wt)}, 60)
    assert code == 0, out
    assert out.strip().splitlines()[-1] == "False"


# --- 2 回目のレビュー M-1: 読み取りは許可リスト方式。AST の前ふるいの抜け道（2 つの再現）も塞ぐ ------------------------------
@pytest.mark.parametrize("src", [
    # レビューで見つかった 2 つの再現（そのまま）
    "from pathlib import Path\nPath(__file__).resolve().parents[-1] / 'Users' / 'k' / '.zshrc'\n",
    "open('/' + 'Users/k/.zshrc')\n",
    # 同じ型の言い換え
    "from pathlib import Path\nPath(Path(__file__).anchor) / 'Users'\n",
    "from pathlib import Path\nPath(Path(__file__).parts[0]) / 'Users'\n",
    "from pathlib import Path\nPath(Path(__file__).root) / 'Users'\n",
    "from pathlib import Path\nPath(__file__).parents\n",
    "x = '/' + 'Users/k/.zshrc'\nopen(x)\n",
    "from pathlib import Path\nPath('%s/.zshrc' % 'x')\n",
    "from pathlib import Path\nPath(str(Path(__file__))[0]) / 'Users'\n",
    "from pathlib import Path\nPath('/'.join(['', 'Users', 'k']))\n",
    "from pathlib import Path\nPath(__file__).parent / -1\n",
])
def test_screen_rejects_the_path_tricks_found_in_the_second_review(src):
    assert sb.screen_test_code(src), src


def test_screen_still_accepts_negative_indexes_and_not_outside_paths():
    src = ("def test_a():\n    xs = [1, 2]\n    assert xs[-1] == 2 and not xs[0] == 2\n    n = len(xs) + 1\n"
           "    s = 'a' + 'b'\n    assert s == 'ab' and n == 3\n")
    assert sb.screen_test_code(src) == []


def test_test_profile_reads_only_an_allowlist(tmp_path):
    wt, tmp = tmp_path / "wt", tmp_path / "sbtmp"
    wt.mkdir()
    tmp.mkdir()
    prof = sb.profile(wt, tmp)
    assert "(deny file-read*)" in prof
    allow = prof[prof.index("(deny file-read*)"):]
    assert f'(subpath "{os.path.realpath(wt)}")' in allow and f'(subpath "{os.path.realpath(tmp)}")' in allow
    assert f'(subpath "{os.path.realpath(Path.home())}")' not in prof      # ホームを丸ごと許さない


@needs_sandbox
def test_files_outside_the_allowlist_cannot_be_read_inside_the_real_sandbox(tmp_path):
    # レビューの再現: sandbox の中の pytest が ~/.zshrc を読めた。ホームの下のどこにあっても、許可リストの外は読めない
    wt, tmp, decoy_home = tmp_path / "wt", tmp_path / "sbtmp", tmp_path / "decoy_home"
    for d in (wt, tmp, decoy_home):
        d.mkdir()
    (decoy_home / ".zshrc").write_text("export SECRET=x\n", encoding="utf-8")
    (wt / "ok.txt").write_text("ok", encoding="utf-8")
    probe = r"""
import json, os, sys
out = {}
def attempt(name, fn):
    try:
        fn()
        out[name] = "ok"
    except OSError as e:
        out[name] = type(e).__name__
attempt("read_wt", lambda: open(sys.argv[1], encoding="utf-8").read())
attempt("read_decoy", lambda: open(sys.argv[2], encoding="utf-8").read())
attempt("list_home", lambda: os.listdir(sys.argv[3]))
print(json.dumps(out))
"""
    ex = sb.make_exec(wt, tmp)
    code, out = ex([sys.executable, "-I", "-c", probe, str(wt / "ok.txt"), str(decoy_home / ".zshrc"), str(Path.home())], wt,
                   {"PATH": "/usr/bin:/bin"}, 60)
    assert code == 0, out
    got = json.loads(out.strip().splitlines()[-1])
    assert got == {"read_wt": "ok", "read_decoy": "PermissionError", "list_home": "PermissionError"}


# --- 3 回目のレビュー: sandbox の中から open・osascript でほかのアプリ（ログイン済みのブラウザなど）を動かさせない ---------------
def test_both_profiles_deny_open_osascript_and_apple_events(tmp_path):
    for prof in (sb.profile(tmp_path / "wt", tmp_path / "t"), sb.agent_profile(tmp_path / "wt", tmp_path / "h", agy_bin=tmp_path / "a")):
        assert '(deny process-exec (literal "/usr/bin/open") (literal "/usr/bin/osascript"))' in prof
        for service in ("com.apple.coreservices.appleevents", "com.apple.coreservices.launchservicesd"):
            assert f'(global-name "{service}")' in prof


@needs_sandbox
@pytest.mark.parametrize("which", ["test", "agent"])
def test_open_and_osascript_cannot_run_inside_the_real_sandbox(tmp_path, which):
    wt, other = tmp_path / "wt", tmp_path / "other"
    wt.mkdir()
    other.mkdir()
    prof = sb.profile(wt, other) if which == "test" else sb.agent_profile(wt, other, agy_bin=Path(os.path.realpath(sys.executable)))
    for cmd in (["/usr/bin/osascript", "-e", "return 1"], ["/usr/bin/open", "-h"]):
        p = sb.run_group(["/usr/bin/sandbox-exec", "-p", prof, *cmd], cwd=wt, env={"PATH": "/usr/bin:/bin"}, timeout=30)
        out = p.stdout + p.stderr
        assert p.returncode != 0 and "Operation not permitted" in out, (cmd, p.returncode, out[-200:])
