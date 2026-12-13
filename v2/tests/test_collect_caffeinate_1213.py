"""収集の間だけ Mac のスリープを止める（2026-12-13）。

蓋を閉じた夜は、launchd が短い DarkWake の中で ops/collect.sh を起こす。スリープを止めるものが無いと、収集の途中で
スリープに戻り、蓋を開けるまでほとんど進まない（12/07 は 6:57、12/13 は 10:10 に公開。ふだんは 0:25 ごろ）。
collect.sh は、動いている間だけ caffeinate でスリープを止め、終われば解く。caffeinate の無い環境（VPS）では何もしない。

本物の caffeinate と収集は動かさない。PATH に記録だけする偽の caffeinate を置き、ONECO_PY に何もしない偽の python を
渡して、collect.sh を最後まで走らせる。
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

V2 = Path(__file__).resolve().parent.parent
COLLECT = V2 / "ops" / "collect.sh"
TOOLS = ("dirname", "date", "mkdir", "tee", "find")  # collect.sh が PATH から呼ぶ道具（curl と npx は設定のある日だけ）


def _script(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _run_collect(tmp_path: Path, *, with_caffeinate: bool) -> tuple[int, int, str, Path]:
    """collect.sh を偽の道具で走らせる。(pid, 終了コード, 出力, 偽の caffeinate が引数を書くファイル) を返す。"""
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash が無い")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in TOOLS:
        real = shutil.which(tool)
        if real is None:
            pytest.skip(f"{tool} が無い")
        (bin_dir / tool).symlink_to(real)
    record = tmp_path / "caffeinate.args"
    if with_caffeinate:
        _script(bin_dir / "caffeinate", f'printf "%s\\n" "$*" >> "{record}"\n')
    fake_python = _script(tmp_path / "python", "exit 0\n")
    env = {
        "PATH": str(bin_dir),  # 本物の caffeinate（macOS の /usr/bin）を見せない
        "HOME": str(tmp_path),
        "ONECO_V2_DIR": str(tmp_path / "v2"),
        "ONECO_PY": str(fake_python),
        "ONECO_LOG_DIR": str(tmp_path / "logs"),
    }
    proc = subprocess.Popen(
        [bash, str(COLLECT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    out, _ = proc.communicate(timeout=120)
    return proc.pid, proc.returncode, out, record


def _body(out: str) -> str:
    """先頭の「#### oneco v2 collect …」の行を除いた出力。この行には tmp のパス（試験名や --basetemp を含む）が出る。"""
    return "\n".join(line for line in out.splitlines() if not line.startswith("#### oneco v2 collect"))


def _wait_for(path: Path, seconds: float = 10.0) -> str:
    """裏で起こした偽の caffeinate が書き終えるのを待つ（collect.sh は待たずに先へ進む）。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="utf-8").strip():
            return path.read_text(encoding="utf-8")
        time.sleep(0.1)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_collect_sh_holds_a_sleep_assertion_while_it_runs(tmp_path: Path) -> None:
    pid, code, out, record = _run_collect(tmp_path, with_caffeinate=True)
    assert code == 0 and "#### 完了: 全部成功" in out
    lines = _wait_for(record).splitlines()
    assert len(lines) == 1, f"caffeinate は 1 回だけ起こす: {lines}"
    args = lines[0].split()
    assert "-s" in args  # AC 電源のとき、蓋を閉じた DarkWake でもスリープに戻さないための指定
    assert "-i" in args  # 蓋を開けたバッテリー駆動のアイドルスリープも止める
    assert args[args.index("-w") + 1] == str(pid)  # collect.sh 自身が終われば解ける
    assert "caffeinate" not in _body(out)  # 起こしたことも失敗もログに出さない


def test_collect_sh_runs_without_caffeinate(tmp_path: Path) -> None:
    """VPS（Linux）には caffeinate が無い。無くても最後まで走り、ログにも何も出さない。"""
    _, code, out, record = _run_collect(tmp_path, with_caffeinate=False)
    assert code == 0 and "#### 完了: 全部成功" in out
    assert "caffeinate" not in _body(out) and "not found" not in _body(out)
    assert not record.exists()


def test_collect_sh_takes_the_assertion_before_the_first_step() -> None:
    sh = COLLECT.read_text(encoding="utf-8")
    call = sh.index("caffeinate -i -s -w $$")
    guard = sh.rindex("\nif ", 0, call)
    assert "command -v caffeinate" in sh[guard:call]  # 無い環境では呼ばない
    assert call < sh.index("exec > >(tee")  # ログのパイプをつかませない
    assert call < sh.index("step run ")  # 収集の前に止める
