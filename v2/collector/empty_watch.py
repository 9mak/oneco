"""empty の見張り（W006 T632）。

empty（0 頭と確定した日）は ok と同じ扱いで、通知も AI 修復も止まる。行の読み方が崩れて子がいるのに empty が続いても、
サイトには「本日は 0 頭」と出るだけで誰も気づかない。そこで、0 頭と確定した日のページ本文の指紋を slug ごとに state に持ち、
empty が続いているのに本文が変わった日を通知する（「0 頭のままか見直して」という合図。AI 修復は起動しない・公開データは変えない）。

指紋にするのは「0 頭の根拠が成立した文書」の本文のうち、ナビ・ヘッダ・フッタ・script・style を除いたところ。
日付や件数の数字は 0 に揃え（NFKC で全角も半角へ）、毎日変わる「更新日」「アクセス数」では変わらないようにする。

もう 1 つの見張り（T669）: 指紋は「0 頭が続く日」どうしを比べるので、子がいた日から 0 頭に変わった晩は見ない。その晩は、前に
読めた日の子の管理番号（使えなければ写真のファイル名）が今夜のページにまだあるかを見て、あれば通知に出す（still_listed）。
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date as date_cls
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from bs4 import BeautifulSoup

if TYPE_CHECKING:
    from .recipe import Doc

# 本文の外にある部分。サイト共通のメニュー・お知らせ欄・検索フォームは、子がいてもいなくても変わらない or 毎日変わるので除く
_CHROME = (
    "script",
    "style",
    "noscript",
    "template",
    "head",
    "header",
    "footer",
    "nav",
    "aside",
    "select",
    "iframe",
    "svg",
)
# 本文の入れ物の候補。見つからなければ body 全体
_MAIN = (
    "main",
    "[role=main]",
    "#main",
    "#contents",
    "#content",
    "#main_body",
    "#mainContents",
    "article",
)

# 最初のこの日数は記録だけ（events に出す）で通知しない。指紋が毎日変わるサイトが多いと分かったときに誤報で埋まらないよう、
# 見張りを入れた最初の週は実データで誤報の率を測る（PR 本文に測った値を書く）
QUIET_DAYS = 7


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\d+", "0", text)
    return re.sub(r"\s+", " ", text).strip()


def doc_text(doc: Doc) -> str:
    """文書 1 枚の指紋の素。PDF は本文そのもの、HTML は入れ物の本文（上の除外後）。"""
    if doc.is_pdf:
        return _norm(doc.pdf_text or "")
    if doc.soup is None:
        return ""
    soup = BeautifulSoup(str(doc.soup), "lxml")  # 元の soup は他の判定でも使うので触らない
    for el in soup.select(",".join(_CHROME)):
        el.decompose()
    for sel in _MAIN:
        el = soup.select_one(sel)
        if el is not None and len(el.get_text(strip=True)) > 20:
            return _norm(el.get_text(" ", strip=True))
    return _norm(soup.get_text(" ", strip=True))


def fingerprint(pool: list[Doc], urls: list[str]) -> dict[str, Any] | None:
    """0 頭の根拠が成立した文書（urls）の指紋。{"fp": 16 桁, "chars": 文字数, "docs": 文書数}。文書が無ければ None。"""
    docs = [d for d in pool if d.url in set(urls)]
    if not docs:
        return None
    text = "\n".join(doc_text(d) for d in docs)
    return {
        "fp": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        "chars": len(text),
        "docs": len(docs),
    }


def _days(a: str, b: str) -> int | None:
    try:
        return (date_cls.fromisoformat(a) - date_cls.fromisoformat(b)).days
    except ValueError:
        return None


def judge(st: dict[str, Any], row: dict[str, Any], date: str) -> dict[str, Any] | None:
    """今日の row（status=empty で row["empty_fp"] がある）を、前回までの state（slug の st["empty_watch"]）と比べる。
    本文が変わっていれば {"from": 前回の日付, "chars": [前, 今]} を返す。基準が無い・同じ・前回が empty でなかった日は None。
    前回が empty でなかった（failed・ok を挟んだ）日は基準を取り直すだけで知らせない（その日は読めた・読めなかったの通知が出ている）。"""
    cur = row.get("empty_fp")
    ew = st.get("empty_watch")
    if row.get("status") != "empty" or not cur or not isinstance(ew, dict):
        return None
    # 同じ日の再実行では、その日の最初の基準（ref）と比べる。今日書いた値と比べると変化が消える
    base = (
        ew.get("ref")
        if ew.get("date") == date
        else {"fp": ew.get("fp"), "chars": ew.get("chars"), "date": ew.get("date")}
    )
    if not base or not base.get("fp") or base["fp"] == cur["fp"]:
        return None
    prev_status = st.get("prev_status") if st.get("last_date") == date else st.get("last_status")
    if prev_status != "empty":
        return None
    return {"from": base.get("date"), "chars": [base.get("chars"), cur.get("chars")]}


def update(st: dict[str, Any], row: dict[str, Any], date: str) -> None:
    """state の slug 欄に基準を書く。empty の日は今日の指紋、ok の日は忘れる（子がいたなら次の empty は新しい基準から）。
    failed・ambiguous_empty の日は触らない。"""
    status = row.get("status")
    if status == "ok":
        st.pop("empty_watch", None)
        return
    cur = row.get("empty_fp")
    if status != "empty" or not cur:
        return
    old = st.get("empty_watch") if isinstance(st.get("empty_watch"), dict) else None
    new = {"fp": cur["fp"], "chars": cur["chars"], "date": date}
    if old and old.get("date") == date:
        new["ref"] = old.get("ref")  # 同じ日の再実行: 最初の基準を持ち越す
    elif old and old.get("fp"):
        new["ref"] = {"fp": old["fp"], "chars": old.get("chars"), "date": old.get("date")}
    st["empty_watch"] = new


def quiet(state: dict[str, Any], date: str) -> bool:
    """見張りを入れてから QUIET_DAYS 日以内か（その間は記録だけで通知しない）。state["empty_watch_since"] に最初の日を持つ。"""
    since = state.get("empty_watch_since")
    if not since:
        return True  # まだ何も記録していない最初の日
    d = _days(date, str(since))
    return d is not None and d < QUIET_DAYS  # 日付が読めないときは黙らない側に倒す


# --- 0 頭に変わった晩: 前に読めた子が今夜のページにまだあるか（T669）---------------------------------
_DASH = str.maketrans(dict.fromkeys("‐‑‒–—―−ー", "-"))  # 番号のハイフンの字の違い（全角の－は NFKC で - になる）
_URL_ATTRS = ("src", "data-src", "data-original", "href")


def fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_DASH)


def usable(sign: str) -> bool:
    """目印に使えるか。数字が無いもの（「の」・la.jpg）と 1〜2 桁の数字だけのもの（「1」「62」・01.jpg）は、関係の無い所に当たるので使わない。"""
    s = re.sub(r"\s+", "", fold(sign))
    return re.search(r"\d", s) is not None and re.fullmatch(r"\d{1,2}", s) is None


def number_re(no: str) -> re.Pattern[str]:
    """番号の前後に英数字が続くとき（26-0123 の中の 26-012、2026-11-05 の中の 2026-11）は別の番号とみなす。
    数字と記号の間の空白（タグの境目。「26- 0123」）は許す。"""
    body = r"\s*".join(re.escape(p) for p in re.split(r"\s+|(?<=\D)|(?=\D)", fold(no)) if p)
    return re.compile(r"(?<![0-9A-Za-z])" + body + r"(?!-?[0-9A-Za-z])", re.I)


def file_name(url: str) -> str:
    return unquote(re.split(r"[?#]", url, maxsplit=1)[0]).rsplit("/", 1)[-1].lower()


SAW = "0 頭と読んだが、AI が子を見つけた"   # レシピは 0 頭と読めた晩に、AI の読みと食い違ったとき（T704）の、失敗の理由の代わり


def shown(row: dict[str, Any]) -> int | None:
    """report の行の晩に、レシピで読んで公開した頭数。AI が直したレシピで読んだ晩（ai_fixed。T704）も数える。
    読めなかった晩は None（AI の読みだけで 0 頭と出した晩も。前にいた子を、次の晩も探せるように）。"""
    if fixed := row.get("ai_fixed"):
        return int(fixed["count"])
    return int(row["count"]) if row["status"] in ("ok", "empty") else None


def last_children(data_dir: Path, slug: str, date: str) -> tuple[str, list[dict[str, Any]]] | None:
    """date より前で slug を最後に読めた日と、その日の子。その日がもう 0 頭だった・記録が無いときは None。
    読めなかった日・収集が飛んだ日・slug が report に無い日（run --only）は飛ばしてさかのぼる。"""
    for p in sorted(data_dir.glob("report-*.json"), reverse=True):
        day = p.stem.removeprefix("report-")
        if day >= date:   # 同じ日の再実行で、今日の 0 頭を前の晩と取り違えない
            continue
        n = next((shown(r) for r in json.loads(p.read_text(encoding="utf-8")) if r["slug"] == slug), None)
        if n == 0:
            return None
        if n is not None:
            animals = json.loads((data_dir / f"animals-{day}.json").read_text(encoding="utf-8"))["animals"]
            return day, [a for a in animals if a["source"] == slug]
    return None


def signs_on(pool: list[Doc]) -> tuple[list[str], set[str]]:
    """文書（pool）にある目印の素。番号を当てる文字（本文・PDF の本文・img の alt）と、写真のファイル名（img と a の URL）。"""
    texts: list[str] = []
    files: set[str] = set()
    for d in pool:
        texts.append(fold(d.text()))
        for el in d.soup.find_all(["img", "a"]) if d.soup is not None else []:
            texts.append(fold(str(el.get("alt") or "")))
            files.update(file_name(str(el[k])) for k in _URL_ATTRS if el.get(k))
    return texts, files


def still_listed(pool: list[Doc], children: list[dict[str, Any]]) -> list[str]:
    """children（前に読めた日の子）の目印のうち、今夜読んだ文書（pool）にまだあるもの。目印は管理番号、使えない子は写真の
    ファイル名（置き場所が変わっても残る）。"""
    texts, files = signs_on(pool)
    found = []
    for a in children:
        no, photo = str(a.get("management_no") or ""), file_name(str(a.get("image_url") or ""))
        if usable(no):
            number = number_re(no)
            if any(number.search(t) for t in texts):   # 1 つずつ見る（つなぐと、別の文書の端どうしが 1 つの番号に見える）
                found.append(no)
        elif usable(photo.rsplit(".", 1)[0]) and photo in files:
            found.append(photo)
    return list(dict.fromkeys(found))
