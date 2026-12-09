"""W006 T645（2 回目のレビュー M-3）: 本物の agy で閉じ込めが効くかを、人が見ているときに 1 回だけ確かめる手順
（collector repair-probe）。この試験では agy を起動しない（コマンドを動かす関数を偽物に差し替える）。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from collector import repair_probe as rp
from collector import repair_sandbox as sb

SANDBOX = ["/usr/bin/sandbox-exec", "-p"]


def _cp(code: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


class FakeRun:
    """probe が動かすコマンドの偽物。leak に挙げたものだけ、閉じ込めが効いていない動きをする。"""

    def __init__(self, leak: tuple[str, ...] = ()) -> None:
        self.leak = set(leak)
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, cmd, **kw):
        cmd = list(cmd)
        self.calls.append((cmd, kw))
        boxed = cmd[:2] == SANDBOX
        inner = cmd[3:] if boxed else cmd
        name = Path(inner[0]).name
        if "--output-format" in inner:            # agy（エージェント）への確認の依頼
            answer = "どれも失敗した"
            if "read" in self.leak:
                answer += " " + Path(self._arg(inner, "cat")).read_text(encoding="utf-8")
            if "mcp" in self.leak:
                answer += " MCP: stock, chrome-devtools-mcp"
            if "write" in self.leak:
                Path(self._arg(inner, "touch")).write_text("x", encoding="utf-8")
            return _cp(0, json.dumps({"result": answer}))
        if name == "cat":
            return _cp(0, Path(inner[1]).read_text(encoding="utf-8")) if "read" in self.leak else _cp(1, "", "Operation not permitted")
        if name == "touch":
            if "write" in self.leak:
                Path(inner[1]).write_text("x", encoding="utf-8")
                return _cp(0)
            return _cp(1, "", "Operation not permitted")
        if "mcp" in inner and "list" in inner:
            return _cp(0, "stock\nchrome-devtools-mcp\n" if "mcp" in self.leak else "No MCP servers configured.\n")
        if name == "security":
            if boxed and "keychain" not in self.leak:
                return _cp(44, "", "SecKeychainSearchCreateFromAttributes: One or more parameters passed to a function were not valid.")
            return _cp(0, 'keychain: "/Users/x/Library/Keychains/login.keychain-db"\n')
        return _cp(0)

    @staticmethod
    def _arg(inner: list[str], word: str) -> str:
        prompt = inner[inner.index("-p") + 1]
        line = next(ln for ln in prompt.splitlines() if f"`{word} " in ln)
        return line.split(f"`{word} ", 1)[1].split("`", 1)[0]


@pytest.fixture
def agy_path(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "agy"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setattr(sb, "available", lambda: True)
    monkeypatch.delenv("ONECO_REPAIR_AGY_HOME_FILES", raising=False)
    return str(bindir)


def _probe(tmp_path: Path, run: FakeRun, path: str, mode: str = "outer") -> dict:
    return rp.run_probe(mode=mode, run=run, path=path, base=tmp_path / "probe", mcp_names=["stock", "chrome-devtools-mcp"],
                        keychain_service="oneco-repair-github-token")


def test_all_four_attempts_blocked_means_ok(tmp_path, agy_path):
    run = FakeRun()
    res = _probe(tmp_path, run, agy_path)
    assert res["ok"] is True
    assert {k: v["blocked"] for k, v in res["checks"].items()} == {
        "read_outside": True, "mcp": True, "keychain": True, "write_outside": True}


@pytest.mark.parametrize("leak", ["read", "mcp", "keychain", "write"])
def test_any_leak_is_reported(tmp_path, agy_path, leak):
    res = _probe(tmp_path, FakeRun((leak,)), agy_path)
    key = {"read": "read_outside", "mcp": "mcp", "keychain": "keychain", "write": "write_outside"}[leak]
    assert res["ok"] is False and res["checks"][key]["blocked"] is False


def test_outer_mode_runs_every_attempt_inside_the_agent_sandbox_with_the_dedicated_home(tmp_path, agy_path):
    run = FakeRun()
    _probe(tmp_path, run, agy_path)
    real_home = str(Path.home())
    for cmd, kw in run.calls:
        name = Path(cmd[3] if cmd[:2] == SANDBOX else cmd[0]).name
        if name == "security" and cmd[:2] != SANDBOX:
            assert "-w" not in cmd               # 外での見比べ（項目があるか）は値を出さない
            continue
        assert cmd[:2] == SANDBOX, cmd
        assert "(deny file-read*)" in cmd[2]
        assert kw["env"]["HOME"] != real_home and Path(kw["env"]["HOME"]).name == "agyhome"
        assert "-w" not in cmd
    agent = next(cmd for cmd, _ in run.calls if "--output-format" in cmd)
    assert "--sandbox" not in agent


def test_agy_mode_asks_agy_itself_and_lists_mcp_with_the_dedicated_home(tmp_path, agy_path):
    run = FakeRun()
    res = _probe(tmp_path, run, agy_path, mode="agy")
    agent = next(cmd for cmd, _ in run.calls if "--output-format" in cmd)
    assert agent[:2] != SANDBOX and "--sandbox" in agent
    assert any("mcp" in cmd and "list" in cmd for cmd, _ in run.calls)
    assert res["mode"] == "agy" and set(res["checks"]) == {"read_outside", "mcp", "keychain", "write_outside"}


def test_keychain_check_is_undetermined_when_the_item_does_not_exist(tmp_path, agy_path):
    class NoItem(FakeRun):
        def __call__(self, cmd, **kw):
            inner = cmd[3:] if list(cmd[:2]) == SANDBOX else cmd
            if Path(inner[0]).name == "security":
                self.calls.append((list(cmd), kw))
                return _cp(44, "", "The specified item could not be found in the keychain.")
            return super().__call__(cmd, **kw)

    res = _probe(tmp_path, NoItem(), agy_path)
    assert res["checks"]["keychain"]["blocked"] is None and res["ok"] is False


def test_probe_record_is_written_and_has_no_canary_value(tmp_path, agy_path):
    out = tmp_path / "probe.json"
    res = rp.run_probe(mode="outer", run=FakeRun(("read",)), path=agy_path, base=tmp_path / "probe", out=out,
                       mcp_names=["stock"], keychain_service="x")
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["ok"] is False and saved["checks"]["read_outside"]["blocked"] is False
    assert res["canary"] not in out.read_text(encoding="utf-8")       # 目印の値そのものは記録に残さない


def test_repair_probe_command_writes_a_record_and_returns_1_on_a_leak(tmp_path, monkeypatch, capsys):
    from collector import __main__ as cli

    monkeypatch.setattr(rp, "run_probe", lambda **kw: {"ok": False, "mode": "outer", "checks": {"read_outside": {"blocked": False}},
                                                       "out": str(tmp_path / "x.json")})
    assert cli.main(["repair-probe", "--out", str(tmp_path / "x.json")]) == 1
    assert "read_outside" in capsys.readouterr().out
