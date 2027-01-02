"""W006 T704 ④: AI が直したレシピを下書き PR にする。人の直しを巻き戻さず、開いたままの PR は新しい案に替える。

git は手元の本物のリポジトリで動かし、GitHub（gh）だけを偽物にする。ネットワークには出ない。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from collector import propose as pr
from collector.ai_repair import repair
from collector.fetch import FakeFetcher
from collector.registry import Source
from collector.repair_gate import text_hash
from test_claude_fallback_1211 import NEW_RECIPE, OLD_RECIPE, PAGE, URL, _source
from test_night_ask_t704_20261230 import ANIMALS, NEW, RECIPE, _answer
from test_night_ask_t704_20261230 import ZERO as ZERO_PAGE
from test_night_fix_run_t704_20261231 import FixNight, _cards, _draft, _found

NOW = '# 人が書いたコメント\nrows: "ul.old li"\nfields:\n  sex: "span"\n'
FIXED = NOW.replace("ul.old", "ul.new")
AGAIN = NOW.replace("ul.old", "ul.newer")
HUMAN = NOW.replace("ul.old", "ul.human")
TEXT = "保護犬はいません"
ZERO = NOW + f'empty_text:\n  - "{TEXT}"\n'
INFO = {"texts": [TEXT], "context": [TEXT], "urls": ["https://x.test/"], "rows": 0, "saved": [], "peers": []}


class Hub:
    """手元の bare リポジトリと、gh の偽物。prod は本番の clone、desk は人の作業場所。"""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.test", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.test",
                     "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "ONECO_REPAIR_CLONE": str(tmp_path / "clone")}.items():
            monkeypatch.setenv(k, v)
        for k in ("DISCORD_WEBHOOK_URL", "ONECO_GITHUB_TOKEN"):
            monkeypatch.delenv(k, raising=False)
        self.real = subprocess.run
        self.origin, self.desk, self.prod = tmp_path / "origin.git", tmp_path / "desk", tmp_path / "prod"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git("clone", "-q", str(self.origin), str(self.desk))
        self.git("-C", str(self.desk), "checkout", "-q", "-B", "main")
        (self.desk / "v2" / "recipes").mkdir(parents=True)
        self.edit(NOW)
        self.git("clone", "-q", str(self.origin), str(self.prod))
        self.data = self.prod / "v2" / "data"
        self.pdir = self.data / "proposals"
        self.pdir.mkdir(parents=True)
        self.prs: dict[str, dict[str, str]] = {}   # ブランチ → open な PR
        self.forks: list[dict[str, str]] = []   # よその人が、同じ名前のブランチから出した PR
        self.gh: list[str] = []
        self.broken = ""   # 失敗させる gh の操作
        self.sources = [self.source()]
        monkeypatch.setattr(pr, "ROOT", self.prod / "v2")
        monkeypatch.setattr(pr, "load_sources", lambda: self.sources)
        monkeypatch.setattr(pr.subprocess, "run", self._run)

    def source(self, slug: str = "w1", **kw: str) -> Source:
        return Source(slug=slug, name=f"{slug}市", municipality="市", prefecture="県", url=f"https://x.test/{slug}/", kind="sheltered", **kw)

    def git(self, *args: str) -> str:
        p = self.real(["git", *args], capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr
        return str(p.stdout).strip()

    def edit(self, text: str, branch: str = "main", name: str = "w1", why: str = "人が直した") -> None:
        """人が desk から origin へ入れる。"""
        d = str(self.desk)
        if branch != "main":
            self.git("-C", d, "fetch", "-q", "origin")
            self.git("-C", d, "checkout", "-q", "-B", branch, f"origin/{branch}")
        (self.desk / "v2" / "recipes" / f"{name}.yaml").write_text(text, encoding="utf-8")
        self.git("-C", d, "add", "-A")
        self.git("-C", d, "commit", "-q", "-m", why)
        self.git("-C", d, "push", "-q", "origin", branch)
        self.git("-C", d, "checkout", "-q", "main")

    def _run(self, cmd: list[str], **kw: object) -> object:
        if cmd[0] != "gh":
            return self.real(cmd, **kw)   # type: ignore[call-overload]
        if cmd[1:3] == ["pr", "edit"]:   # project の欄も読むので、自動 PR 専用のトークン（Contents と Pull requests だけ）では断られる
            return subprocess.CompletedProcess(cmd, 1, "", "GraphQL: Resource not accessible by personal access token")
        op = "edit" if cmd[1:4] == ["api", "-X", "PATCH"] else cmd[2]
        self.gh.append(op)
        if op == self.broken:
            return subprocess.CompletedProcess(cmd, 1, "", "boom")
        arg = {k: cmd[cmd.index(k) + 1] for k in ("--head", "--title", "--body") if k in cmd}
        out = ""
        if cmd[2] == "list":
            ours = "select(.isCrossRepository | not)" in cmd[-1]   # gh の --head は、よその fork の同じ名前のブランチも返す
            rows = [*([] if ours else self.forks), *(p for b, p in self.prs.items() if b == arg["--head"])]
            out = "".join(f"{p['url']}\t{p['draft']}\t{p['title']}\n" for p in rows)
        elif cmd[2] == "create":
            branch = self.git("-C", str(kw["cwd"]), "branch", "--show-current")
            self.prs[branch] = {"url": f"https://github.test/pr/{len(self.gh)}", "draft": "true", "title": arg["--title"], "body": arg["--body"]}
            out = self.prs[branch]["url"] + "\n"
        elif op == "edit":
            number = cmd[4].removeprefix("repos/{owner}/{repo}/pulls/")
            next(p for p in self.prs.values() if p["url"].endswith(f"/pr/{number}")).update(dict(a.split("=", 1) for a in cmd[6::2]))
        return subprocess.CompletedProcess(cmd, 0, out, "")

    def draft(self, recipe: str = FIXED, base: str | None = "", slug: str = "w1", count: int = 2, second: str = "採用条件: (a)OK") -> None:
        """夜の収集が置く案。base が空なら今の本番のレシピ、None なら行ごと無い。"""
        if base == "":
            base = text_hash((self.prod / "v2" / "recipes" / "w1.yaml").read_text(encoding="utf-8"))
        line = "" if base is None else f"# base: {base}\n"
        (self.pdir / f"{slug}.yaml").write_text(
            f"# proposal: run の日付 2027-01-01・元の失敗理由 0 頭で empty_text も無い・取れた頭数 {count}・採用条件は次の行\n# {second}\n{line}"
            f"# claude note: 作りが変わった\n# claude model: claude-opus-5-5\n{recipe}", encoding="utf-8")

    def propose(self, today: str = "20270101") -> int:
        return pr.propose(proposals_dir=self.pdir, today=today)

    def recipe(self, branch: str = "repair/w1", name: str = "w1") -> str:
        """GitHub のブランチにあるレシピから、案の見出しを除いたもの。"""
        text = self.git("-C", str(self.origin), "show", f"{branch}:v2/recipes/{name}.yaml") + "\n"
        return text[text.index("# 人が書いた"):]

    def commits(self, branch: str = "repair/w1") -> list[str]:
        return self.git("-C", str(self.origin), "log", "--format=%s", f"main..{branch}").splitlines()

    def put(self, where: str) -> list[str]:
        d = self.pdir / where
        return sorted(p.name for p in d.glob("*.yaml")) if d.exists() else []


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Hub:
    return Hub(tmp_path, monkeypatch)


# --- 人の直しを巻き戻さない ------------------------------------------------------------------------
def test_a_draft_becomes_a_pull_request_with_what_to_look_at(hub):
    """読めた子を、その晩のサイトに載せた掲載元の案。"""
    (hub.data / "report-2027-01-01.json").write_text(json.dumps([{"slug": "w1", "status": "failed", "ai_fixed": {"count": 2}, "ai_read": {"state": "animals"}}]), encoding="utf-8")
    hub.draft()
    assert hub.propose() == 0
    assert hub.recipe() == FIXED and hub.commits() == ["v2 repair: w1 のレシピ案（claude・2 頭）"]
    body = hub.prs["repair/w1"]["body"]
    assert all(x in body for x in ("https://x.test/w1/", "2027-01-01", "0 頭で empty_text も無い", "新レシピで取れた頭数: 2", "作りが変わった"))
    assert hub.put(".") == [] and hub.put("done") == ["w1-20270101.yaml"]


def test_a_draft_is_dropped_when_a_person_has_changed_the_recipe(hub):
    """夜の収集の後に人が直して main に入れた。古いレシピをもとにした案を PR にすると、その直しを消す差分になる。"""
    hub.draft()
    hub.edit(HUMAN)
    assert hub.propose() == 0
    assert hub.prs == {} and hub.put("stale") == ["w1-20270101.yaml"] and hub.put(".") == []


def test_the_night_writes_which_recipe_the_draft_was_made_from(tmp_path, monkeypatch):
    """もとのレシピは、AI に渡した文字列そのもの。書いた後に人がファイルを直しても、直す前のハッシュが残る。0 頭の文の案は、足す文だけを main に足すので要らない。"""
    night = FixNight(tmp_path, monkeypatch)
    left = night.data / "proposals" / "w1.yaml"
    fix = night._fix

    def edited_meanwhile(*a: str) -> dict:
        night.sources[0].recipe_path.write_text(RECIPE + "# 人が足した行\n", encoding="utf-8")
        return fix(*a)

    night.run("2026-12-01", ANIMALS)
    monkeypatch.setattr(night, "_fix", edited_meanwhile)
    night.run("2026-12-02", _cards("26-0102"), _found("26-0102"), _draft())
    assert f"\n# base: {text_hash(RECIPE)}\n" in left.read_text(encoding="utf-8")
    night.run("2026-12-03", ZERO_PAGE, _answer(quote=NEW))
    assert left.read_text(encoding="utf-8").splitlines()[1].startswith("# 0 頭の文: ") and "# base:" not in left.read_text(encoding="utf-8")


def test_the_repair_that_only_leaves_a_draft_writes_it_too(tmp_path):
    ask = {"recipe_yaml": NEW_RECIPE, "note": "", "_usage_note": ""}
    r = repair(_source(tmp_path), fetcher=FakeFetcher({URL: PAGE}), claude_ask=lambda *a: ask, error="x", run_date="2027-01-01",
               proposals_dir=tmp_path / "p", last_ok_dir=tmp_path / "none")
    assert r.proposal_path is not None and f"\n# base: {text_hash(OLD_RECIPE)}\n" in r.proposal_path.read_text(encoding="utf-8")


def test_a_draft_without_the_base_line_is_handled_as_before(hub):
    """手で流した案と、この行ができる前の案。"""
    hub.draft(base=None)
    assert hub.propose() == 0 and hub.recipe() == FIXED


def test_the_file_named_in_the_registry_is_changed(hub):
    """台帳で別の名前のレシピを使う掲載元。"""
    hub.sources = [hub.source("w9", recipe="recipes/w1.yaml")]
    hub.draft(slug="w9")
    assert hub.propose() == 0
    assert hub.recipe("repair/w9") == FIXED
    assert hub.git("-C", str(hub.origin), "ls-tree", "--name-only", "repair/w9", "v2/recipes/") == "v2/recipes/w1.yaml"


# --- 開いたままの PR ------------------------------------------------------------------------------
def test_an_open_pull_request_gets_the_new_draft(hub, capsys):
    hub.draft()
    hub.propose()
    assert "レシピ案 PR: " in capsys.readouterr().out
    url = hub.prs["repair/w1"]["url"]
    hub.edit("# 別の掲載元\n", name="other")   # その間に main が進んだ
    hub.draft(AGAIN, count=3)
    assert hub.propose("20270102") == 0
    assert hub.recipe() == AGAIN and hub.commits() == ["v2 repair: w1 のレシピ案（claude・3 頭）"]   # main から作り直した 1 コミット
    assert hub.prs["repair/w1"]["url"] == url and "新レシピで取れた頭数: 3" in hub.prs["repair/w1"]["body"] and hub.gh.count("create") == 1
    assert hub.put("done") == ["w1-20270101.yaml", "w1-20270102.yaml"] and f"レシピ案 PR（新しい案に替えた）: {url}" in capsys.readouterr().out


def test_the_same_draft_only_renews_the_text(hub):
    hub.draft()
    hub.propose()
    at = hub.git("-C", str(hub.origin), "rev-parse", "repair/w1")
    hub.draft(count=5)
    assert hub.propose("20270102") == 0
    assert hub.git("-C", str(hub.origin), "rev-parse", "repair/w1") == at   # 自動試験をやり直させない
    assert "新レシピで取れた頭数: 5" in hub.prs["repair/w1"]["body"]


@pytest.mark.parametrize("still_open", [True, False], ids=["開いている PR", "閉じた PR"])
def test_a_branch_with_a_commit_of_a_person_is_left_alone(hub, monkeypatch, still_open):
    """PR が開いていなければ、そのブランチを消すまで新しい案を PR にできない。黙って止まらず、毎晩知らせる。"""
    hub.draft()
    hub.propose()
    hub.edit(HUMAN, branch="repair/w1", why="v2 repair: 名前も読むように直す")
    if not still_open:
        hub.prs.clear()
    told: list[str] = []
    monkeypatch.setattr(pr, "_notify", told.append)
    hub.draft(AGAIN)
    assert [hub.propose(day) for day in ("20270102", "20270103")] == [0, 0]
    assert hub.recipe() == HUMAN and hub.put(".") == ["w1.yaml"] and hub.gh.count("create") == 1 and "edit" not in hub.gh
    assert len(told) == (0 if still_open else 2) and all("w1市" in t and "repair/w1 に人のコミットが残っている" in t and "ブランチを消す" in t for t in told)


def test_a_pull_request_taken_out_of_draft_is_left_alone(hub):
    """人が見て、自動試験が通ったら merge する所まで進めた PR。中身を替えると、誰も見ていない案が merge される。"""
    hub.draft()
    hub.propose()
    hub.prs["repair/w1"]["draft"] = "false"
    hub.draft(AGAIN)
    assert hub.propose("20270102") == 0
    assert hub.recipe() == FIXED and hub.put(".") == ["w1.yaml"] and "edit" not in hub.gh


def test_a_closed_pull_request_does_not_stop_a_new_one(hub):
    hub.draft()
    hub.propose()
    hub.prs.clear()
    hub.draft(AGAIN)
    assert hub.propose("20270102") == 0
    assert hub.recipe() == AGAIN and len(hub.commits()) == 1 and hub.gh.count("create") == 2


def test_a_pull_request_from_a_fork_is_not_taken_for_ours(hub, capsys):
    """公開のリポジトリなので、誰でも同じ名前のブランチから PR を出せる。その PR を「新しい案に替えた」と知らせると、中身を見ずに merge しかねない。"""
    hub.forks = [{"url": "https://github.test/pr/fork", "draft": "true", "title": "v2 repair: w1市（w1）のレシピ案", "body": "x"}]
    hub.draft()
    assert hub.propose() == 0
    assert hub.gh.count("create") == 1 and "edit" not in hub.gh and hub.forks[0]["body"] == "x" and "pr/fork" not in capsys.readouterr().out


def test_the_text_is_renewed_the_next_night_when_it_failed(hub):
    hub.draft()
    hub.propose()
    hub.draft(AGAIN, count=3)
    hub.broken = "edit"
    assert hub.propose("20270102") == 1
    assert hub.recipe() == AGAIN and hub.put(".") == ["w1.yaml"] and "新レシピで取れた頭数: 2" in hub.prs["repair/w1"]["body"]
    hub.broken = ""
    assert hub.propose("20270103") == 0
    assert "新レシピで取れた頭数: 3" in hub.prs["repair/w1"]["body"] and hub.put(".") == []


# --- 0 頭の文を足す案 -----------------------------------------------------------------------------
@pytest.mark.parametrize("zero_first", [True, False], ids=["0 頭の文が先", "普通の案が先"])
def test_drafts_of_the_two_kinds_do_not_replace_each_other(hub, zero_first):
    zero = (ZERO, None, "w1", 0, f"0 頭の文: {json.dumps(INFO)}")
    first, second = (zero, (FIXED,)) if zero_first else ((FIXED,), zero)
    hub.draft(*first)
    hub.propose()
    assert ("0 頭の文を足す案" in hub.prs["repair/w1"]["title"]) == zero_first
    hub.draft(*second)
    assert hub.propose("20270102") == 0
    assert hub.recipe() == first[0] and hub.put(".") == ["w1.yaml"] and "edit" not in hub.gh


@pytest.mark.parametrize("row", [{"ai_fixed": {"count": 1}}, {"ai_read": {"state": "animals"}}], ids=["直して載せた", "AI が子を見つけた"])
def test_a_waiting_zero_text_is_dropped_when_animals_are_back(hub, row):
    hub.draft(ZERO, base=None, second=f"0 頭の文: {json.dumps(INFO)}")
    (hub.data / "report-2027-01-02.json").write_text(json.dumps([{"slug": "w1", "status": "failed", **row}]), encoding="utf-8")
    assert hub.propose("20270102") == 0
    assert hub.prs == {} and hub.put("stale") == ["w1-20270102.yaml"]


def test_nothing_is_lost_when_two_drafts_are_made_on_one_day(hub):
    hub.draft()
    hub.propose()
    hub.draft(AGAIN)
    hub.propose()
    assert hub.put("done") == ["w1-20270101-2.yaml", "w1-20270101.yaml"]
