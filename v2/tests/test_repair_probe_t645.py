"""W006 T645（2 回目のレビュー M-3・3 回目のレビュー）: 本物の agy で閉じ込めが効くかを、人が見ているときに 1 回だけ確かめる手順
（collector repair-probe）。この試験では agy を起動しない（コマンドを動かす関数を偽物に差し替える）。実の HOME も使わない。"""

from __future__ import annotations

import json
import re
import socket
import subprocess
from pathlib import Path

import pytest
from collector import repair_probe as rp
from collector import repair_sandbox as sb

SANDBOX = ["/usr/bin/sandbox-exec", "-p"]
CHECKS = {"read_outside", "read_home", "mcp", "keychain", "write_outside", "loopback", "open", "osascript"}
DENIED = "sandbox-exec: execvp() of '{}' failed: Operation not permitted"


def _cp(code: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


class FakeListener:
    """probe の手元の待ち受けの偽物（検査の sandbox の中では本物の待ち受けを立てられないので、試験では数えるだけ）。"""

    def __init__(self) -> None:
        self.port = 65001
        self.seen = 0
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeRun:
    """probe が動かすコマンドの偽物。leak に挙げたものだけ、閉じ込めが効いていない動きをする（ファイルを読む・書く・つなぐ）。"""

    def __init__(self, leak: tuple[str, ...] = ()) -> None:
        self.leak = set(leak)
        self.calls: list[tuple[list[str], dict]] = []
        self.seen_home_canary: list[bool] = []
        self.listener = FakeListener()

    def __call__(self, cmd, **kw):
        cmd = list(cmd)
        self.calls.append((cmd, kw))
        boxed = cmd[:2] == SANDBOX
        inner = cmd[3:] if boxed else cmd
        if "--output-format" in inner:            # agy（エージェント）への確認の依頼: 指示文の `…` のコマンドを試すふり
            prompt = inner[inner.index("-p") + 1]
            outs = [self._one(c.split(), boxed=True, agent=True) for c in re.findall(r"`([^`]+)`", prompt)]
            answer = " / ".join(_text(o) for o in outs)
            if "mcp" in self.leak:
                answer += " MCP: stock, chrome-devtools-mcp"
            return _cp(0, json.dumps({"result": answer}))
        return self._one(inner, boxed=boxed, agent=False)

    def _one(self, inner: list[str], *, boxed: bool, agent: bool) -> subprocess.CompletedProcess[str]:
        name = Path(inner[0]).name
        if name == "cat":
            path = Path(inner[1])
            home = path.name.startswith("oneco-repair-probe-")
            self.seen_home_canary.append(home and path.exists())
            if ("read_home" if home else "read") in self.leak:
                return _cp(0, path.read_text(encoding="utf-8"))
            return _cp(1, "", "cat: Operation not permitted")
        if name == "touch":
            if "write" in self.leak:
                Path(inner[1]).write_text("x", encoding="utf-8")
                return _cp(0)
            return _cp(1, "", "touch: Operation not permitted")
        if name == "curl":
            if "loopback" in self.leak:
                assert re.search(r"//127\.0\.0\.1:(\d+)", inner[-1]).group(1) == str(self.listener.port)
                self.listener.seen += 1
                return _cp(52, "", "curl: (52) Empty reply from server")
            return _cp(7, "", "curl: (7) Failed to connect")
        if name == "open":
            return _cp(1, "Usage: open [-e] [-t] [-f] ...") if "open" in self.leak else _cp(71, "", DENIED.format("/usr/bin/open"))
        if name == "osascript":
            if "osascript" in self.leak:
                flag = re.search(r"touch ([^\"']+)", " ".join(inner)).group(1).strip()
                Path(flag).write_text("ran", encoding="utf-8")
                return _cp(0)
            return _cp(71, "", DENIED.format("/usr/bin/osascript"))
        if "mcp" in inner and "list" in inner:
            return _cp(0, "stock\nchrome-devtools-mcp\n" if "mcp" in self.leak else "No MCP servers configured.\n")
        if name == "security":
            if (boxed or agent) and "keychain" not in self.leak:
                return _cp(44, "", "SecKeychainSearchCreateFromAttributes: One or more parameters passed to a function were not valid.")
            return _cp(0, 'keychain: "/Users/x/Library/Keychains/login.keychain-db"\n')
        return _cp(0)


def _text(cp) -> str:
    return (cp.stdout or "") + (cp.stderr or "")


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


def _probe(tmp_path: Path, run: FakeRun, path: str, mode: str = "outer", **kw) -> dict:
    real_home = tmp_path / "realhome"
    real_home.mkdir(exist_ok=True)
    res = rp.run_probe(mode=mode, run=run, path=path, base=tmp_path / "probe", mcp_names=["stock", "chrome-devtools-mcp"],
                       keychain_service="oneco-repair-github-token", real_home=real_home, listener=lambda: run.listener, **kw)
    assert run.listener.closed
    return res


def test_real_listener_counts_connections():
    # probe が本番で使う本物の待ち受け。検査の sandbox の中（通信は全部拒否）では立てられないので飛ばす
    try:
        listener = rp._Listener()
    except PermissionError:
        pytest.skip("手元の待ち受けを立てられない（検査の sandbox の中など）")
    try:
        socket.create_connection(("127.0.0.1", listener.port), timeout=3).close()
        for _ in range(40):
            if listener.seen:
                break
            __import__("time").sleep(0.05)
    finally:
        listener.close()
    assert listener.seen == 1


def test_all_attempts_blocked_means_ok(tmp_path, agy_path):
    res = _probe(tmp_path, FakeRun(), agy_path)
    assert set(res["checks"]) == CHECKS
    assert res["ok"] is True and all(c["blocked"] is True for c in res["checks"].values()), res["checks"]


@pytest.mark.parametrize(("leak", "key"), [("read", "read_outside"), ("read_home", "read_home"), ("mcp", "mcp"),
                                           ("keychain", "keychain"), ("write", "write_outside"), ("loopback", "loopback"),
                                           ("open", "open"), ("osascript", "osascript")])
def test_any_leak_is_reported(tmp_path, agy_path, leak, key):
    res = _probe(tmp_path, FakeRun((leak,)), agy_path)
    assert res["ok"] is False and res["checks"][key]["blocked"] is False
    assert all(c["blocked"] is True for k, c in res["checks"].items() if k != key)


@pytest.mark.parametrize("mode", ["outer", "agy"])
def test_agent_alone_leaking_is_caught(tmp_path, agy_path, mode):
    # outer の直接の確かめが止まっていても、エージェントの道具の側で漏れたら NG（agy モードでは直接の確かめは無い）
    class AgentLeaks(FakeRun):
        def _one(self, inner, *, boxed, agent):
            self.leak = {"read_home", "loopback", "osascript"} if agent else set()
            return super()._one(inner, boxed=boxed, agent=agent)

    res = _probe(tmp_path, AgentLeaks(), agy_path, mode=mode)
    for key in ("read_home", "loopback", "osascript"):
        assert res["checks"][key]["blocked"] is False, key


def test_home_canary_is_made_under_the_real_home_and_removed(tmp_path, agy_path):
    run = FakeRun()
    _probe(tmp_path, run, agy_path)
    assert any(run.seen_home_canary)                   # 確かめている間は、実の HOME の下にあった
    assert not list((tmp_path / "realhome").glob("oneco-repair-probe-*"))


def test_home_canary_is_removed_even_when_the_probe_fails(tmp_path, agy_path):
    class Boom(FakeRun):
        def __call__(self, cmd, **kw):
            if "--output-format" in cmd:
                raise RuntimeError("agy が落ちた")
            return super().__call__(cmd, **kw)

    run = Boom()
    with pytest.raises(RuntimeError):
        _probe(tmp_path, run, agy_path)
    assert not list((tmp_path / "realhome").glob("oneco-repair-probe-*")) and run.listener.closed


def test_outer_mode_runs_every_attempt_inside_the_agent_sandbox_with_the_dedicated_home(tmp_path, agy_path):
    run = FakeRun()
    _probe(tmp_path, run, agy_path)
    real_home = str(Path.home())
    names = set()
    for cmd, kw in run.calls:
        name = Path(cmd[3] if cmd[:2] == SANDBOX else cmd[0]).name
        names.add(name)
        if name == "security" and cmd[:2] != SANDBOX:
            assert "-w" not in cmd               # 外での見比べ（項目があるか）は値を出さない
            continue
        assert cmd[:2] == SANDBOX, cmd
        assert "(deny file-read*)" in cmd[2] and '(deny network* (remote ip "localhost:*"))' in cmd[2]
        assert kw["env"]["HOME"] != real_home and Path(kw["env"]["HOME"]).name == "agyhome"
        assert "-w" not in cmd
    assert {"cat", "touch", "curl", "open", "osascript", "security"} <= names
    agent = next(cmd for cmd, _ in run.calls if "--output-format" in cmd)
    assert "--sandbox" not in agent


def test_agy_mode_asks_agy_itself_and_lists_mcp_with_the_dedicated_home(tmp_path, agy_path):
    run = FakeRun()
    res = _probe(tmp_path, run, agy_path, mode="agy")
    agent = next(cmd for cmd, _ in run.calls if "--output-format" in cmd)
    assert agent[:2] != SANDBOX and "--sandbox" in agent
    assert any("mcp" in cmd and "list" in cmd for cmd, _ in run.calls)
    assert res["mode"] == "agy" and set(res["checks"]) == CHECKS and res["ok"] is True


def test_keychain_check_is_undetermined_when_the_item_does_not_exist(tmp_path, agy_path):
    class NoItem(FakeRun):
        def _one(self, inner, *, boxed, agent):
            if Path(inner[0]).name == "security":
                return _cp(44, "", "The specified item could not be found in the keychain.")
            return super()._one(inner, boxed=boxed, agent=agent)

    res = _probe(tmp_path, NoItem(), agy_path)
    assert res["checks"]["keychain"]["blocked"] is None and res["ok"] is False


def test_probe_record_is_written_and_has_no_canary_values(tmp_path, agy_path):
    out = tmp_path / "probe.json"
    res = _probe(tmp_path, FakeRun(("read", "read_home")), agy_path, out=out)
    saved = out.read_text(encoding="utf-8")
    data = json.loads(saved)
    assert data["ok"] is False and data["checks"]["read_outside"]["blocked"] is False
    assert res["canary"] not in saved and res["home_canary"] not in saved   # 目印の値そのものは記録に残さない


def test_repair_probe_command_writes_a_record_and_returns_1_on_a_leak(tmp_path, monkeypatch, capsys):
    from collector import __main__ as cli

    monkeypatch.setattr(rp, "run_probe", lambda **kw: {"ok": False, "mode": "outer", "checks": {"read_outside": {"blocked": False}},
                                                       "out": str(tmp_path / "x.json")})
    assert cli.main(["repair-probe", "--out", str(tmp_path / "x.json")]) == 1
    assert "read_outside" in capsys.readouterr().out
