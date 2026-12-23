"""掲載元のページを取りに行く HTTP の証明書の確かめを、OS の証明書ストア（truststore）にする（2026-12-22）。

秋田県（pref_akita-1）のサーバーは中間証明書を返さず、certifi の束では「unable to get local issuer certificate」で
読めなくなった。OS のストア（macOS は Security.framework）は中間証明書を補って確かめる。

truststore 0.10.4 の SSLContext は、1 つを複数のスレッドで同時に使うと、確かめの設定（check_hostname・verify_mode）を
緩めたまま戻さないことがある（握手のあいだだけ緩めて戻す作りで、戻す順番がスレッドどうしで入れ違う）。
だから context は Client ごとに作り、1 つの Client を複数のスレッドで使わない。
"""

from __future__ import annotations

import os
import re
import ssl
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import collector.fetch as fetch_mod
import httpx
import pytest
import truststore
from collector.fetch import Fetcher

V2 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(V2 / "ops"))

import check_links  # noqa: E402
import verify_registry as vr  # noqa: E402


class _Resp:
    status_code = 200
    headers = {"content-type": "text/html; charset=utf-8"}
    content = b"<html><body>ok</body></html>"
    charset_encoding = "utf-8"
    text = "<html><body>ok</body></html>"


def _strict(ctx: Any) -> bool:
    return isinstance(ctx, truststore.SSLContext) and ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_fetcher_checks_certificates_with_the_os_store(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[dict[str, Any]] = []

    def spy(*args: Any, **kwargs: Any) -> object:
        made.append(kwargs)
        return object()

    monkeypatch.setattr(fetch_mod.httpx, "Client", spy)
    Fetcher()
    Fetcher()
    ctxs = [k.get("verify") for k in made]
    assert len(ctxs) == 2 and all(_strict(c) for c in ctxs), ctxs
    assert ctxs[0] is not ctxs[1], "Fetcher ごとに別の context を持つ（スレッドをまたいで共有しない）"


def test_verify_registry_gives_each_thread_its_own_client(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Any] = []

    class Spy:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.verify = kwargs.get("verify")
            made.append(self)

        def get(self, url: str) -> _Resp:
            return _Resp()

    monkeypatch.setattr(httpx, "Client", Spy)
    monkeypatch.setattr(vr, "HOST_INTERVAL", 0)
    fetch = vr.make_http_fetch()
    barrier = threading.Barrier(2)
    out: list[Any] = []

    def work(host: str) -> None:
        barrier.wait()
        out.append(fetch(f"https://{host}/"))
        out.append(fetch(f"https://{host}/2"))

    threads = [threading.Thread(target=work, args=(h,)) for h in ("a.example", "b.example")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [o.error for o in out] == [None] * 4
    assert len(made) == 2, "スレッドごとに 1 つ（同じスレッドの 2 回目は作り直さない）"
    assert all(_strict(m.verify) for m in made)
    assert made[0].verify is not made[1].verify


def test_check_links_checks_certificates_with_the_os_store(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    class Spy:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen.append(kwargs.get("verify"))

        def __enter__(self) -> Spy:
            return self

        def __exit__(self, *exc: object) -> bool:
            return False

        def get(self, url: str) -> _Resp:
            return _Resp()

    monkeypatch.setattr(check_links.httpx, "Client", Spy)
    assert check_links.status("https://a.example/") == ("https://a.example/", 200)
    assert check_links.status("https://b.example/") == ("https://b.example/", 200)
    assert len(seen) == 2 and all(_strict(c) for c in seen)
    assert seen[0] is not seen[1]


@pytest.mark.parametrize("script", ["ops/check_links.py", "ops/verify_registry.py"])
def test_ops_scripts_still_run_directly(script: str) -> None:
    """ops の 2 つは `python ops/<名前>.py` で動かす。collector を読むようにしても、PYTHONPATH なしで起動できる。"""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, script, "--help"], cwd=V2, env=env, capture_output=True, text=True, timeout=120,
                       check=False)
    assert r.returncode == 0, r.stderr[-800:]


def test_truststore_is_pinned_for_production_and_ci() -> None:
    req = (V2 / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(r"^truststore==\d", req, re.M), "本番（install.sh の pip install -r）で入る版を決める"
    ci = (V2.parent / ".github" / "workflows" / "v2-ci.yml").read_text(encoding="utf-8")
    line = next(ln for ln in ci.splitlines() if "pip install -c v2/requirements.txt" in ln)
    assert "truststore" in line.split(), "CI は名指しで入れる（-c は版の固定だけで、入れる物は増えない）"


def test_backup_workflow_installs_truststore() -> None:
    """GitHub Actions 版の予備（ops/github-daily.yml）も、写して動かしたときに import で落ちないようにする。"""
    yml = (V2 / "ops" / "github-daily.yml").read_text(encoding="utf-8")
    line = next(ln for ln in yml.splitlines() if "pip install" in ln)
    assert "truststore" in line.split()


def test_no_http_client_without_the_os_store() -> None:
    """掲載元へつなぐ素の httpx.Client を増やさない。増やすなら verify=ssl_context() を渡す（Client ごとに作る）。"""
    bad = []
    for d in ("collector", "ops", "site"):
        for p in sorted((V2 / d).glob("*.py")):
            src = p.read_text(encoding="utf-8")
            for m in re.finditer(r"httpx\.Client\(", src):
                depth, i = 1, m.end()
                while depth and i < len(src):
                    depth += {"(": 1, ")": -1}.get(src[i], 0)
                    i += 1
                if "verify=ssl_context()" not in src[m.end():i]:
                    bad.append(f"{d}/{p.name}:{src.count(chr(10), 0, m.start()) + 1}")
    assert bad == []
