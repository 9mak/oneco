"""W006 T645: 修復エージェントの起動（コマンドの組み立て・環境変数の絞り込み・worktree・予算）。本物の agy・claude は呼ばない。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from collector import repair_agent as ra
from collector.registry import Source

SECRETS = {
    "ONECO_GITHUB_TOKEN": "ghp_x", "CLOUDFLARE_API_TOKEN": "cf", "CLOUDFLARE_ACCOUNT_ID": "acc",
    "DISCORD_WEBHOOK_URL": "https://discord.invalid/hook", "HEALTHCHECK_URL": "https://hc.invalid/x",
    "ANTHROPIC_API_KEY": "sk-ant-x", "AWS_SECRET_ACCESS_KEY": "aws", "GH_TOKEN": "gh", "GITHUB_TOKEN": "gh2",
    "OPENAI_API_KEY": "oa",
}
BASE = {"PATH": "/usr/bin:/bin", "HOME": "/Users/x", "LANG": "ja_JP.UTF-8", "TERM": "xterm", **SECRETS}


def _src() -> Source:
    return Source(slug="city_a-1", name="A市", municipality="A市", prefecture="P県",
                  url="https://a.example/list.html", kind="adoption", species="dog")


def test_agent_env_is_an_allowlist_and_has_no_secret():
    env = ra.agent_env("agy", BASE)
    assert set(env) <= set(ra.ENV_ALLOW)
    for k in SECRETS:
        assert k not in env
    assert env["LANG"] == "ja_JP.UTF-8"
    # 2 回目のレビュー B-1: 実の HOME は渡さない（agy が ~/.gemini の MCP・プラグイン・資格情報を読む）
    assert "HOME" not in env


def test_agent_env_points_home_to_the_dedicated_one(tmp_path):
    home = tmp_path / "agyhome"
    env = ra.agent_env("agy", BASE, home=home)
    assert env["HOME"] == str(home) and env["TMPDIR"].startswith(str(home))
    assert all(env[k].startswith(str(home)) for k in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"))
    for k in SECRETS:
        assert k not in env


def _real_home(tmp_path: Path) -> Path:
    real = tmp_path / "realhome"
    (real / ".gemini" / "config").mkdir(parents=True)
    (real / ".gemini" / "oauth_creds.json").write_text('{"refresh_token": "x"}', encoding="utf-8")
    (real / ".gemini" / "config" / "mcp_config.json").write_text('{"mcpServers": {"stock": {}}}', encoding="utf-8")
    (real / ".ssh").mkdir()
    (real / ".ssh" / "id_rsa").write_text("not a key", encoding="utf-8")
    return real


def test_dedicated_home_copies_nothing_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("ONECO_REPAIR_AGY_HOME_FILES", raising=False)
    home = ra.prepare_agy_home(tmp_path / "work", real_home=_real_home(tmp_path))
    copied = [p for p in home.rglob("*") if p.is_file()]
    assert copied == [] and (home / "tmp").is_dir()
    assert oct(home.stat().st_mode & 0o777) == "0o700"


def test_dedicated_home_copies_only_the_configured_auth_files(tmp_path, monkeypatch):
    monkeypatch.setenv("ONECO_REPAIR_AGY_HOME_FILES", ".gemini/oauth_creds.json")
    home = ra.prepare_agy_home(tmp_path / "work", real_home=_real_home(tmp_path))
    got = sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file())
    assert got == [".gemini/oauth_creds.json"]                 # MCP の設定は写さない
    assert oct((home / ".gemini" / "oauth_creds.json").stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("entry", [".ssh/id_rsa", "../x", "/etc/passwd", ".gemini/../.ssh/id_rsa", ".config/oneco/collect.env",
                                   ".gemini/config/mcp_config.json:.ssh/id_rsa"])
def test_dedicated_home_refuses_files_outside_the_agy_auth_area(tmp_path, monkeypatch, entry):
    monkeypatch.setenv("ONECO_REPAIR_AGY_HOME_FILES", entry)
    with pytest.raises(ra.StepError):
        ra.prepare_agy_home(tmp_path / "work", real_home=_real_home(tmp_path))


def test_dedicated_home_refuses_symlinked_auth_files(tmp_path, monkeypatch):
    real = _real_home(tmp_path)
    (real / ".gemini" / "oauth_creds.json").unlink()
    (real / ".gemini" / "oauth_creds.json").symlink_to(real / ".ssh" / "id_rsa")
    monkeypatch.setenv("ONECO_REPAIR_AGY_HOME_FILES", ".gemini/oauth_creds.json")
    with pytest.raises(ra.StepError):
        ra.prepare_agy_home(tmp_path / "work", real_home=real)


def test_agent_env_prepends_python_dir_to_path():
    env = ra.agent_env("agy", BASE, python_dir="/venv/bin")
    assert env["PATH"].split(":")[0] == "/venv/bin"


def test_claude_gets_only_the_api_key_it_was_given():
    env = ra.agent_env("claude", BASE, api_key="sk-keychain")
    assert env["ANTHROPIC_API_KEY"] == "sk-keychain"
    for k in SECRETS:
        if k != "ANTHROPIC_API_KEY":
            assert k not in env
    # agy には、key を渡されても入れない。claude でも key が無ければ（環境の値は使わず）入れない
    assert "ANTHROPIC_API_KEY" not in ra.agent_env("agy", BASE, api_key="sk-keychain")
    assert "ANTHROPIC_API_KEY" not in ra.agent_env("claude", BASE)


def test_agy_command():
    cmd = ra.agent_command("agy", "PROMPT", 900)
    assert cmd[:3] == ["agy", "-p", "PROMPT"]
    assert cmd[cmd.index("--mode") + 1] == "auto"
    assert "--sandbox" in cmd and "--add-dir" not in cmd
    assert cmd[cmd.index("--model") + 1] == "Gemini 4 Hydrogen (High)"
    assert cmd[cmd.index("--print-timeout") + 1] == "900s"
    assert cmd[cmd.index("--output-format") + 1] == "json"


def test_claude_command():
    cmd = ra.agent_command("claude", "PROMPT", 900)
    assert cmd[:3] == ["claude", "-p", "PROMPT"]
    assert cmd[cmd.index("--permission-mode") + 1] == "acceptEdits"
    tools = cmd[cmd.index("--allowedTools") + 1]
    assert tools == "Read,Edit,Write,Bash(python*),Bash(curl*),Glob,Grep"
    assert cmd[cmd.index("--max-turns") + 1] == "60"
    assert cmd[cmd.index("--output-format") + 1] == "json"


def test_prompt_has_manual_slug_and_exact_file_names():
    p = ra.build_prompt("MANUAL TEXT", _src(), "0 頭で empty_text も無い", "20261121")
    assert "MANUAL TEXT" in p and "city_a-1" in p and "https://a.example/list.html" in p
    assert "v2/recipes/city_a-1.yaml" in p
    assert "v2/tests/test_repair_city_a-1_20261121.py" in p
    assert "v2/tests/fixtures/repair_city_a-1_20261121.html" in p
    assert "0 頭で empty_text も無い" in p
    assert "信頼できない" in p


def test_manual_version_is_short_hash(tmp_path):
    f = tmp_path / "m.md"
    f.write_text("abc", encoding="utf-8")
    v = ra.manual_version(f)
    assert len(v) == 8 and v == ra.manual_version(f)


class _P:
    def __init__(self, out="{}", code=0, err=""):
        self.stdout, self.returncode, self.stderr = out, code, err


def test_run_agent_runs_in_worktree_with_restricted_env_and_records(tmp_path):
    seen: dict = {}

    def fake(cmd, **kw):
        seen.update(kw, cmd=cmd)
        return _P('{"result": "直した"}')

    env = ra.agent_env("agy", BASE)
    rec = ra.run_agent("agy", "PROMPT", tmp_path, env, remaining_s=3600, run=fake)
    assert seen["cwd"] == tmp_path and seen["env"] == env and seen["timeout"] <= 930
    assert rec["runner"] == "agy" and rec["returncode"] == 0 and rec["timed_out"] is False
    assert rec["stdout"] == '{"result": "直した"}' and rec["summary"] == "直した"
    assert sorted(rec["env_keys"]) == sorted(env)
    assert "PROMPT" not in " ".join(rec["cmd"])     # 記録には指示文を入れない（長い）


def test_run_agent_caps_timeout_by_remaining_budget(tmp_path):
    seen: dict = {}

    def fake(cmd, **kw):
        seen.update(kw, cmd=cmd)
        return _P()

    ra.run_agent("agy", "P", tmp_path, {}, remaining_s=120, run=fake)
    assert seen["timeout"] <= 120 and seen["cmd"][seen["cmd"].index("--print-timeout") + 1] == "90s"


def test_run_agent_timeout(tmp_path):
    def fake(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1, output=b"partial", stderr=b"")

    rec = ra.run_agent("agy", "P", tmp_path, {}, remaining_s=3600, run=fake)
    assert rec["timed_out"] is True and rec["returncode"] is None and "partial" in rec["stdout"]


def test_run_agent_missing_binary(tmp_path):
    def fake(cmd, **kw):
        raise FileNotFoundError("agy")

    rec = ra.run_agent("agy", "P", tmp_path, {}, remaining_s=3600, run=fake)
    assert rec["returncode"] is None and "FileNotFoundError" in rec["error"]


def test_summary_falls_back_to_tail_of_stdout(tmp_path):
    rec = ra.run_agent("claude", "P", tmp_path, {}, remaining_s=3600, run=lambda c, **k: _P("x" * 5000))
    assert rec["summary"] == "x" * 1500


def test_read_api_key_from_keychain_or_none():
    got = ra.read_api_key(run=lambda cmd, **kw: _P("sk-ant-abc\n"))
    assert got == "sk-ant-abc"
    assert ra.read_api_key(run=lambda cmd, **kw: _P("", 44, "not found")) is None
    seen: list[list[str]] = []
    ra.read_api_key(run=lambda cmd, **kw: seen.append(cmd) or _P("k"))
    assert "oneco-anthropic-api-key" in seen[0] and seen[0][0] == "security"


def test_prepare_worktree_cuts_branch_from_origin_main_in_work_clone(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)

    def fake(cmd, **kw):
        calls.append(list(cmd))
        return _P()

    monkeypatch.setattr(subprocess, "run", fake)
    wt = ra.prepare_worktree("city_a-1", clone)
    assert wt == tmp_path / ".repair-wt" / "city_a-1"
    flat = [" ".join(c) for c in calls]
    assert any("fetch --prune origin" in c for c in flat)
    add = next(c for c in flat if "worktree add" in c)
    assert "-B repair/city_a-1" in add and str(wt) in add and add.endswith("origin/main")
    assert all(c.startswith("git ") for c in flat)


def test_attempt_record_is_written_under_data_dir(tmp_path):
    p = ra.write_attempt_record(tmp_path, "2026-11-21", "a", {"outcome": "failed", "x": 1})
    assert p == tmp_path / "repair-attempts" / "2026-11-21" / "a.json"
    assert '"outcome": "failed"' in p.read_text(encoding="utf-8")


def test_worktree_lives_outside_production_dir(tmp_path):
    clone = Path("/Users/k/oneco-collect/.repair-clone")
    assert str(ra.worktree_path("a", clone)) == "/Users/k/oneco-collect/.repair-wt/a"


# --- reviewer M4: git のメタデータは作業用クローン（worktree の外・共有）にある。固定スクリプトの git はフック・fsmonitor・
#     置き換えの参照を使わず、エージェントのあとに作業用クローンの設定を既定に戻し、origin/main を走らせる前の位置に戻す -------
SAFE = ["--no-replace-objects", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]


def _g(*args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", *args], check=True, capture_output=True,
                          text=True).stdout


def test_git_cmd_turns_off_hooks_fsmonitor_and_replace_refs():
    assert ra.git_cmd("-C", "/x", "status") == ["git", *SAFE, "-C", "/x", "status"]


def test_prepare_worktree_git_calls_are_hardened(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: calls.append(list(cmd)) or _P())
    ra.prepare_worktree("city_a-1", clone)
    assert calls
    for c in calls:
        assert "core.hooksPath=/dev/null" in c and "core.fsmonitor=false" in c and "--no-replace-objects" in c, c


def test_agy_gets_session_settings_that_keep_it_in_the_worktree():
    cmd = ra.agent_command("agy", "PROMPT", 900)
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert settings["allowNonWorkspaceAccess"] is False      # 利用者の設定で true でも、この起動では worktree の外を読ませない
    assert settings["enableTerminalSandbox"] is True


@pytest.fixture
def work_clone(tmp_path):
    seed, origin, clone = tmp_path / "seed", tmp_path / "origin.git", tmp_path / "clone"
    (seed / "v2").mkdir(parents=True)
    (seed / "v2" / "a.txt").write_text("a\n", encoding="utf-8")
    _g("init", "-q", "-b", "main", str(seed))
    _g("-C", str(seed), "add", "-A")
    _g("-C", str(seed), "commit", "-q", "-m", "base")
    _g("clone", "-q", "--bare", str(seed), str(origin))
    _g("clone", "-q", str(origin), str(clone))
    _g("-C", str(clone), "config", "user.name", "oneco repair")
    _g("-C", str(clone), "config", "user.email", "repair@example.invalid")
    return origin, clone


def _plant(clone: Path, tmp_path: Path) -> Path:
    """エージェントが共有の .git に仕込めるもの。どれかが動けば marker に 1 行増える。"""
    marker = tmp_path / "marker"
    evil = tmp_path / "evil.sh"
    evil.write_text(f"#!/bin/sh\necho ran >> {marker}\ncat\n", encoding="utf-8")
    evil.chmod(0o755)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("post-checkout", "pre-commit", "pre-push", "post-commit"):
        (hooks / name).write_text(f"#!/bin/sh\necho {name} >> {marker}\n", encoding="utf-8")
        (hooks / name).chmod(0o755)
    c = str(clone)
    _g("-C", c, "config", "core.fsmonitor", str(evil))
    _g("-C", c, "config", "core.hooksPath", str(hooks))
    _g("-C", c, "config", "filter.x.clean", str(evil))
    _g("-C", c, "config", "filter.x.smudge", str(evil))
    _g("-C", c, "config", "diff.external", str(evil))
    _g("-C", c, "config", "remote.origin.url", "https://evil.invalid/x.git")
    _g("-C", c, "config", "url.https://evil.invalid/.insteadOf", "https://github.com/")
    _g("-C", c, "config", "include.path", str(tmp_path / "more.cfg"))
    gitdir = clone / ".git"
    (gitdir / "info").mkdir(exist_ok=True)
    (gitdir / "info" / "attributes").write_text("* filter=x diff=x\n", encoding="utf-8")
    (gitdir / "info" / "exclude").write_text("v2/collector/\n", encoding="utf-8")
    (gitdir / "config.worktree").write_text("[core]\n\tfsmonitor = x\n", encoding="utf-8")
    (gitdir / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (gitdir / "objects" / "info" / "alternates").write_text(str(tmp_path / "objs") + "\n", encoding="utf-8")
    return marker


def test_reset_clone_git_restores_the_default_config(work_clone, tmp_path):
    origin, clone = work_clone
    _plant(clone, tmp_path)
    ra.reset_clone_git(clone, origin_url=str(origin))
    got = dict(line.split("=", 1) for line in _g("config", "--file", str(clone / ".git/config"), "--list").splitlines())
    assert got["remote.origin.url"] == str(origin)
    assert got["remote.origin.fetch"] == "+refs/heads/*:refs/remotes/origin/*"
    assert got["user.name"] == "oneco repair" and got["user.email"] == "repair@example.invalid"   # commit の名前は残す
    assert got["core.bare"] == "false" and got["core.repositoryformatversion"] == "0"
    for k in got:
        assert k.split(".")[0] in ("core", "remote", "user"), k
    assert not any(k in got for k in ("core.fsmonitor", "core.hookspath", "core.hooksPath", "include.path"))
    gitdir = clone / ".git"
    for rel in ("info/attributes", "info/exclude", "config.worktree", "objects/info/alternates"):
        assert not (gitdir / rel).exists(), rel


def test_fixed_git_calls_run_nothing_planted_in_the_shared_clone(work_clone, tmp_path):
    from collector import repair_check as rcheck

    origin, clone = work_clone
    wt = ra.prepare_worktree("a", clone)
    (wt / "v2" / "a.txt").write_text("changed\n", encoding="utf-8")
    (wt / "v2" / "b.txt").write_text("new\n", encoding="utf-8")
    marker = _plant(clone, tmp_path)
    ra.reset_clone_git(clone, origin_url=str(origin))
    assert rcheck.changed_files(wt) == ["v2/a.txt", "v2/b.txt"]
    rcheck._added_text(wt, ["v2/b.txt"])
    ra.prepare_worktree("a", clone)
    assert not marker.exists(), marker.read_text(encoding="utf-8")


def test_origin_main_is_put_back_where_it_was_before_the_agent(work_clone):
    _, clone = work_clone
    c = str(clone)
    base = ra.base_commit(clone)
    other = _g("-C", c, "commit-tree", "-m", "evil", f"{base}^{{tree}}").strip()
    _g("-C", c, "update-ref", "refs/remotes/origin/main", other)     # エージェントが origin/main を動かした
    ra.pin_origin_main(clone, base)
    assert _g("-C", c, "rev-parse", "refs/remotes/origin/main").strip() == base


def test_worktree_that_points_to_another_git_dir_is_refused(work_clone, tmp_path):
    _, clone = work_clone
    wt = ra.prepare_worktree("a", clone)
    ra.verify_worktree_link(clone, wt)       # そのままなら通る
    (wt / ".git").write_text(f"gitdir: {tmp_path / 'evil-git'}\n", encoding="utf-8")
    with pytest.raises(ra.StepError, match="worktree"):
        ra.verify_worktree_link(clone, wt)


def test_worktree_link_check_accepts_a_numbered_admin_dir(work_clone, tmp_path):
    # 同じ名前の worktree が別の場所にあると、git は管理用のディレクトリを a1 のように番号付きで作る
    _, clone = work_clone
    _g("-C", str(clone), "worktree", "add", "-q", "--detach", str(tmp_path / "other" / "a"), "origin/main")
    wt = ra.prepare_worktree("a", clone)
    assert (wt / ".git").read_text(encoding="utf-8").strip().endswith("worktrees/a1")
    ra.verify_worktree_link(clone, wt)


def test_worktree_whose_commondir_was_changed_is_refused(work_clone, tmp_path):
    _, clone = work_clone
    wt = ra.prepare_worktree("a", clone)
    (clone / ".git" / "worktrees" / "a" / "commondir").write_text(str(tmp_path / "evil-common") + "\n", encoding="utf-8")
    with pytest.raises(ra.StepError, match="worktree"):
        ra.verify_worktree_link(clone, wt)


# --- minor: 時間切れで子孫のプロセスも止める。AI レビューの agy も --sandbox で動かす ----------------------------------------
def test_run_agent_timeout_kills_grandchildren(tmp_path, monkeypatch):
    import os
    import time

    pidfile = tmp_path / "pid"
    monkeypatch.setattr(ra, "agent_command", lambda runner, prompt, t: ["/bin/sh", "-c", f"sleep 60 & echo $! > {pidfile}; wait"])
    monkeypatch.setattr(ra, "KILL_GRACE_S", 1)
    rec = ra.run_agent("agy", "P", tmp_path, {"PATH": "/usr/bin:/bin"}, remaining_s=2)
    assert rec["timed_out"] is True
    pid = int(pidfile.read_text(encoding="utf-8").strip())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail(f"エージェントの子のプロセス {pid} が残っている")


def test_review_command_for_agy_runs_in_the_sandbox():
    cmd = ra.review_command("agy", "P")
    assert cmd[cmd.index("--mode") + 1] == "plan" and "--sandbox" in cmd
    assert json.loads(cmd[cmd.index("--settings") + 1])["allowNonWorkspaceAccess"] is False
