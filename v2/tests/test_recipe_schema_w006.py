"""W006 T617: AI が返したレシピ dict の strict 検査（collector/recipe_schema.py）。"""

from pathlib import Path

import pytest
import yaml
from collector.recipe_schema import validate_recipe_dict

SRC = "https://www.city.example.jp/animals/"
RECIPES = sorted((Path(__file__).resolve().parent.parent / "recipes").glob("*.yaml"))


def _ok(raw):
    return validate_recipe_dict(raw, SRC)


def _has(errors, word):
    return any(word in e for e in errors)


def test_minimal_recipe_passes():
    assert _ok({"rows": "table.list tr", "fields": {"sex": "td:nth-of-type(2)", "age": {"label": "年齢"}},
                "empty_text": ["現在いません"]}) == []


def test_unknown_keys_rejected_at_each_level():
    assert _has(_ok({"rows": "tr", "evil": 1}), "未知のキー 'evil'")
    assert _has(_ok({"rows": "tr", "row_filter": {"text_has_any": ["a"], "x": 1}}), "row_filter: 未知のキー 'x'")
    assert _has(_ok({"rows": "tr", "fields": {"sex": {"selector": "td", "exec": "rm"}}}), "未知のキー 'exec'")
    assert _has(_ok({"rows": "tr", "steps": [{"run": "x"}]}), "steps[0]: 未知のキー 'run'")
    assert _has(_ok({"rows": "tr", "image": {"selector": "img@src", "cmd": 1}}), "image: 未知のキー")
    assert _has(_ok({"rows": "tr", "species": {"from": "text", "zzz": 1}}), "species: 未知のキー")


def test_non_mapping_rejected():
    assert _ok([1, 2]) != []   # type: ignore[arg-type]


def test_regex_length_syntax_and_nesting():
    assert _has(_ok({"rows": "tr", "rows_regex": "a" * 201}), "201 文字")
    assert _has(_ok({"rows": "tr", "fields": {"n": {"regex": "(unclosed"}}}), "compile できない")
    for evil in ["(a+)+$", "(a*)*b", "(?:\\d+)+x", "([a-z]+)*", "(a+){2,}"]:
        assert _has(_ok({"rows": "tr", "fields": {"n": {"regex": evil}}}), "ネストした量指定子"), evil
    # 普通の regex は通る
    assert _ok({"rows": "tr", "fields": {"n": {"regex": r"No\.?\s*(\d+)"}, "d": {"regex": [r"(\d+)年"]}}}) == []


def test_regex_in_join_is_checked():
    raw = {"rows": "tr", "fields": {"n": {"join": [{"label": "x", "regex": "(a+)+"}]}}}
    assert _has(_ok(raw), "ネストした量指定子")


def test_slow_regex_is_rejected_by_probe():
    # 簡易検出（単一部品の入れ子）をすり抜ける 2 部品の入れ子。実行時間で落ちる
    errs = _ok({"rows": "tr", "rows_regex": r"(\s*[a-z]+)+$"})
    assert _has(errs, "遅い") or _has(errs, "終わらない")
    # 多項式的な遅さ（a* を並べて最後に失敗させる）
    errs = _ok({"rows": "tr", "rows_regex": "a*a*a*a*a*a*a*a*b"})
    assert _has(errs, "遅い") or _has(errs, "終わらない")


@pytest.mark.parametrize("evil", [
    r"(a|aa)+$",              # 選択肢の入れ子（簡易検出をすり抜ける指数的な遅さ）
    r"(\d+\s?)+$",            # 数字だけで指数的
    r"a*a*a*a*b",             # 3 乗以上の多項式的な遅さ
])
def test_catastrophic_regexes_are_rejected_by_probe(evil):
    errs = _ok({"rows": "tr", "fields": {"n": {"regex": evil}}})
    assert _has(errs, "遅い") or _has(errs, "終わらない"), evil


def test_probe_measures_cpu_time_not_wall_clock():
    # 壁時計だと、全件実行のように CPU が混むとき無害な正規表現（2 乗の伸びのもの）が誤って落ちる（T661）。
    # 負荷に左右されないよう、子プロセスは CPU 時間（process_time）で測り、1 回の search に CPU 時間の上限を付ける。
    from collector.recipe_schema import _PROBE_SCRIPT

    assert "perf_counter" not in _PROBE_SCRIPT and "time.time()" not in _PROBE_SCRIPT
    assert "process_time" in _PROBE_SCRIPT and "ITIMER_PROF" in _PROBE_SCRIPT


def test_benign_quadratic_and_delimited_repeat_regexes_pass():
    for ok in [r"((?:令和|平成)?\s*\d+年\d+月\d+日)", r"^(?!届出番号)(?:[^・、]+[・、])+([^・、]+)$", r"(\S*月生まれ)"]:
        assert _ok({"rows": "tr", "fields": {"n": {"regex": ok}}}) == [], ok


def test_selector_count_and_length():
    assert _has(_ok({"rows": "t" * 401}), "セレクタが 401 文字")
    assert _ok({"rows": ", ".join(["t" * 150] * 3)}) == []   # カンマ区切りは 1 本ずつ数える（各 150 文字）
    many = {f"f{i}": f"td.c{i}" for i in range(45)}
    raw = {"rows": "tr", "fields": many, "empty_selector": [f"div.e{i}" for i in range(10)]}
    assert _has(_ok(raw), "セレクタが 56 本 > 50")


def test_urls_host_and_scheme():
    assert _ok({"rows": "tr", "url": "https://city.example.jp/other/"}) == []       # www. の差は許す
    assert _has(_ok({"rows": "tr", "url": "https://evil.test/"}), "別のホスト")
    assert _has(_ok({"rows": "tr", "url": "javascript:alert(1)"}), "許さないスキーム")
    assert _has(_ok({"rows": "tr", "source_url": "file:///etc/passwd"}), "許さないスキーム")
    assert _has(_ok({"rows": "tr", "url": "data:text/html,x"}), "許さないスキーム")
    assert _ok({"rows": "tr", "source_url": "doc"}) == []
    assert _has(_ok({"rows": "tr", "steps": [{"follow": "https://evil.test/x"}]}), "別のホスト")
    assert _has(_ok({"rows": "tr", "steps": [{"follow_all": "javascript:void(0)"}]}), "許さないスキーム")
    assert _ok({"rows": "tr", "steps": [{"follow_all": "a.detail@href"}, {"paginate": "div.next a@href"}]}) == []
    assert _has(_ok({"rows": "tr", "steps": [{"render_json": {"match": "x", "path": "a", "follow": "https://evil.test/?{value}"}}]}),
                "別のホスト")


def test_string_lists_capped_at_50():
    assert _ok({"rows": "tr", "empty_text": [f"w{i}" for i in range(50)]}) == []
    assert _has(_ok({"rows": "tr", "empty_text": [f"w{i}" for i in range(51)]}), "51 個 > 50")
    assert _has(_ok({"rows": "tr", "row_filter": {"text_lacks": [f"w{i}" for i in range(51)]}}), "51 個")
    assert _has(_ok({"rows": "tr", "empty_text": [1, 2]}), "文字列でない")


def _urls_by_recipe():
    from collector.registry import load_sources

    out: dict[Path, list[str]] = {}
    for src in load_sources():
        out.setdefault(src.recipe_path, []).append(src.url)
    return out


URLS = _urls_by_recipe()

# 既存レシピのうち schema に通らないもの（W006 T617 の報告事項。schema を緩めず、人が判断するまで現状を固定する）
KNOWN_VIOLATIONS: dict[str, str] = {}   # 2026-10-10 に 8 件を直して全レシピ合格（石川の台帳 url・松本のセレクタ上限・富山/大分の所有量指定子）


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.stem)
def test_every_existing_recipe_passes(path):
    """既存の全レシピが、それを使う台帳エントリ全部の URL に対して合格する（通らないなら schema でなくレシピ側を疑う）。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    urls = URLS.get(path)
    if not urls:
        pytest.skip("台帳から参照されていないレシピ")
    for url in urls:
        errors = validate_recipe_dict(raw, url)
        known = KNOWN_VIOLATIONS.get(path.stem)
        if known:
            # 現状の違反は報告済みの 2 件だけ。別の違反が増えたら落とす
            assert errors and all(known in e for e in errors), f"{path.name}: {errors}"
        else:
            assert errors == [], f"{path.name} @ {url}"
