"""行 → 動物。動物とみなす条件、種別、ID。"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from bs4 import Tag

from .members import parse_names, split_members
from .recipe import (
    Doc,
    Recipe,
    Row,
    extract_rows,
    field_value,
    image_url,
    looks_like_date,
    looks_like_mgmt,
    nearest_heading,
)
from .registry import Source

# location は見つかった・保護した場所、kept_at は今いる場所（保健所・センター・預かり先の名前。T690）
FIELD_NAMES = ["name", "sex", "age", "breed", "color", "size", "management_no", "shelter_date", "note", "location", "kept_at"]
_SPECIES_DEFAULT_MAP = {"犬": "dog", "いぬ": "dog", "イヌ": "dog", "猫": "cat", "ねこ": "cat", "ネコ": "cat", "仔猫": "cat", "子猫": "cat", "子犬": "dog", "仔犬": "dog"}

# species.infer: true のときだけ使う「品種・毛色の欄にあれば犬猫が確実に言える語」（部分一致）。
# 全国の掲載（2026-10-05 の 1,622 頭）で、反対の種別に一度も使われていない語だけを置く。
# 使わない語: 雑種・MIX・ミックス・不明（両方に使う）、茶トラ・サビ・トラ・虎（犬の例あり: 山梨「お尻の部分が茶トラ」・
# 高知「茶サビ」・甲斐犬の「虎毛」）、大きさ（小・中・大、小型・中型・大型は猫にも使う。周南 8-3-99 は猫で「小」）
_INFER_DOG = (
    "犬", "いぬ", "イヌ",
    "柴", "シバ", "秋田", "紀州", "狆", "チワワ", "チワプー", "ダックス", "プードル", "マルプー", "ポメ", "シーズー", "シー・ズー",
    "マルチーズ", "ヨークシャー", "ヨーキー", "パピヨン", "ビーグル", "コーギー", "ラブラド", "レトリ", "シェパード",
    "ハスキー", "コリー", "シェルティ", "シェットランド", "ポインター", "セッター", "テリア", "ハウンド", "ブルドッグ",
    "ブルドック", "パグ", "シュナウザー", "ドーベルマン", "ペキニーズ", "キャバリア", "スピッツ", "ピンシャー",
    "ピットブル", "ピット・ブル", "サモエド", "ピレニーズ", "バーナード",
)
_INFER_CAT = (
    "猫", "ねこ", "ネコ",
    "キジ", "サバトラ", "サバ白", "三毛", "ミケ", "ハチワレ", "はちわれ", "タビー",
    "スコティッシュ", "アメリカンショート", "アメショ", "ブリティッシュ", "ロシアンブルー", "シャム", "ペルシャ",
    "ヒマラヤン", "メインクーン", "ノルウェージャン", "ラグドール", "マンチカン", "ミヌエット", "ベンガル", "アビシニアン",
    "ソマリ", "エキゾチック", "キンカロー", "サイベリアン", "ラパーマ", "セルカーク", "バーマン", "トンキニーズ",
    "シンガプーラ", "スフィンクス", "オシキャット", "ターキッシュ",
)
_INFER_FIELDS = ("breed", "color")   # 保護場所（柴田町）や備考（「子犬 4 頭授乳中」）は見ない


# 個人の連絡先（携帯・IP 電話とメール）は公開しない（W006 T656 付随・2026-11-20）。個人・ボランティアの掲示（長崎犬猫ネット 一般譲渡）の
# 備考に「TEL:090-…」「メール:…@gmail.com」が載っていた。台帳の決まり（松本市は個人の連絡先を取り込まない・富山市 -2 はリンクのみ）に合わせ、
# 行から作る文字の項目で置き換える。固定電話・フリーダイヤル（自治体・保健所）は消さない。全角の数字・記号も同じに扱う。
CONTACT_REDACTED = "（連絡先は掲載元のページでご確認ください）"
_D = "[0-9０-９]"
_SEP = "[-‐‑–—−－ー\\s.．]?"
_MOBILE = re.compile(rf"(?<!{_D})[0０][5789５-９][0０]{_SEP}{_D}{{4}}{_SEP}{_D}{{4}}(?!{_D})")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+\s*(?:[@＠]|\(a\)|\[at\]|\(at\))\s*[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+", re.I)


def mask_contacts(text: str | None) -> tuple[str | None, int]:
    """文字列の中の携帯・IP 電話（070・080・090・050）とメールを CONTACT_REDACTED に置き換える。(置き換えた後の文字列, 件数)。"""
    if not text:
        return text, 0
    out, n1 = _MOBILE.subn(CONTACT_REDACTED, text)
    out, n2 = _EMAIL.subn(CONTACT_REDACTED, out)
    return out, n1 + n2


def page_text(text: str, limit: int = 120) -> str:
    """ページや AI の文を、通知や下書きに出す形にする。連絡先を伏せ、改行を除き、「@」は全角にし（@everyone で全員が呼ばれる）、
    押せるリンクにならないようにし、長ければ切る。"""
    t = " ".join((mask_contacts(text)[0] or "").split()).replace("@", "＠").replace("://", "：//").replace("](", "] (")
    return t if len(t) <= limit else f"{t[:limit]}…"


@dataclass
class Dropped:
    reason: str
    text: str


@dataclass
class Result:
    animals: list[dict[str, Any]] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)
    docs: int = 0
    rows: int = 0
    empty_confirmed: bool = False
    empty_evidence: str | None = None    # 0 頭を確定した根拠: empty_selector / empty_absent / empty_text / all_excluded+headings / all_excluded+container
    ambiguous_empty: bool = False        # 全行除外だが肯定的な証拠が無く、0 頭とも読み取り失敗とも言い切れない（W006 T605）
    ambiguous_reason: str | None = None
    contacts_masked: int = 0             # 個人の携帯・メールを置き換えた件数（mask_contacts。report に残す）
    traced: list[tuple[Row, list[dict[str, Any]], str]] = field(default_factory=list)   # 行ごとの結果（行・その行から載せた子・捨てた理由）。AI の直しが使う（T704）
    detail_ids: set[str] = field(default_factory=set)   # 個体ページ URL（detail か、辿った個体ページ〔_own_page〕）だけを根拠に動物とみなした行も含め、個体ページを持つ動物の id（採用条件 a が参照）


def resolve_species(source: Source, recipe: Recipe, row: Row, fields: dict[str, str | None]) -> str | None:
    """台帳の species → レシピの map → infer の順で決める。決まらなければ None（種別なし。サイトでは犬・猫の絞り込みに出ず「すべて」でだけ出る）。
    allow_other のレシピは決まらない行を other（犬猫以外）にする（build 側）。"""
    if source.species in ("dog", "cat"):
        return source.species
    spec = recipe.species or {}
    mapping = spec.get("map") or _SPECIES_DEFAULT_MAP
    src = spec.get("from", "text")
    text: str | None
    if src == "field":
        text = fields.get("species")
    elif src == "heading" and row.origin is not None:
        text = nearest_heading(row.origin, spec.get("selector", "h2, h3, h4"))   # まとめた行（row_until）は元の始まりの位置から
    elif src == "url":
        text = row.doc.url          # dog.pdf / cat.pdf のように文書の URL で決まるとき
    elif src == "parent_url":
        text = row.doc.parent_url   # 辿ってきた元の一覧の URL（?animal-type=cat）で決まるとき。サイト自身の絞り込みが種別の根拠（長崎犬猫ネット）
    elif src == "link_text":
        text = row.doc.link_text    # 辿ってきたリンクの文字（「収容した猫の公示情報を掲載しました」）で決まるとき（浜田保健所 pref_shimane-16。2026-12-06）
    else:
        text = row.text()
    if text:
        for k, v in mapping.items():
            if k in text:
                return v
    if spec.get("infer"):
        inferred = infer_species(fields)
        if inferred:
            return inferred
    return None


def infer_species(fields: dict[str, str | None]) -> str | None:
    """品種・毛色の欄に犬だけ・猫だけの語（柴・チワワ・キジトラ・三毛 等）があれば種別を返す。
    動物種の欄が無い表（山口県 周南）で使う。犬の語と猫の語が両方当たる、またはどちらも無いときは None（決めない）。"""
    text = " ".join(fields.get(k) or "" for k in _INFER_FIELDS)
    dog = any(w in text for w in _INFER_DOG)
    cat = any(w in text for w in _INFER_CAT)
    if dog and not cat:
        return "dog"
    if cat and not dog:
        return "cat"
    return None


# 掲載が終わったことを示す言い方（「返還期限」「〇〇で見つかりました」のような迷子の説明と、「見つかりますように」
# 「見つかり次第」「戻りたい」「譲渡済みの場合があります」のような願い・条件・注意書きには当たらないものだけ）
_CLOSED_LISTING = re.compile(
    r"返還(?:しました|済|することができました|されました|いたしました|となりました|になりました)"
    r"|飼い?主(?:さん|様)?(?:が見つかり(?!ます|ません|次第)|の(?:元|もと)(?:に|へ)戻り(?!たい)|に戻りました)"
    r"|(?:譲渡先?|飼い?主(?:さん|様)?|里親(?:さん|様)?|新しい(?:飼い?主(?:さん|様)?|家族))が(?:決まり|見つかり)(?!ます|ません|次第)"
    r"|譲渡済(?!みの場合)|譲渡(?:されました|しました|決定)")
_DESCRIPTIVE = ("breed", "color", "sex", "age", "size", "note")


def _place(f: dict[str, str | None]) -> str | None:
    """見つかった場所か、今いる場所。片方しか書かない掲載元があるので、下の判定と ID では、2 つで 1 つの場所として数える。"""
    return f.get("location") or f.get("kept_at")


def _described(f: dict[str, str | None]) -> int:
    """種類・毛色・性別・年齢・大きさ・備考・場所のうち、読めている数。"""
    return sum(bool(v) for v in (_place(f), *map(f.get, _DESCRIPTIVE)))


def _empty_or_closed(row: Row, f: dict[str, str | None], img_abs: str | None) -> bool:
    """種別が決まらない行のうち、捨てるもの（T518 再レビュー F-10）。

    種別が決まらない行は以前「犬か猫か分からない」で捨てていたので、動物でない行もそこで偶然落ちていた。種別なしで
    載せるようにしたので、掲載が終わった行（山形「飼い主さんが見つかり、返還することができました」）と、写真が無く
    項目も 2 つ未満の行（0 頭の雛形に番号だけ残ったもの。佐賀「保護動物（251118-1）現在保護中の動物はいません」）は捨てる。
    掲載が終わった言い方は、行の文と、行の直前の見出し（h2・h3・h4）の両方に当てる。
    """
    if _CLOSED_LISTING.search(row.text()):
        return True
    # 掲載が終わったことが行でなく見出しにだけ書かれている作り（二戸「譲渡先が決まりました。」の下の子。3 回目のゲート G-01）
    heading = nearest_heading(row.origin, "h2, h3, h4") if row.origin is not None else None
    if heading and _CLOSED_LISTING.search(heading):
        return True
    return not img_abs and _described(f) < 2


_PLAIN_NO = re.compile(r"\s*\d+(?:\s*[-‐‑−–—ー－]\s*\d+)*\s*")   # 「3」「9-3-5」。0 頭の雛形に残る「8-3-」「R4-」「c-1」「n--1」には当たらない


def _numbered(row: Row, f: dict[str, str | None]) -> bool:
    """番号が数字とハイフンだけの 1 桁（番号が 1 から始まる掲載元の「3」「9-3-5」）で、種類・毛色・性別などが 2 つ以上読めている行。
    番号だけが先に入った空の行と、掲載が終わった行は動物にしない。"""
    return bool(_PLAIN_NO.fullmatch(f.get("management_no") or "")) and not _empty_or_closed(row, f, None)


def _own_page(row: Row, f: dict[str, str | None]) -> bool:
    """follow・follow_all で辿った文書を丸ごと 1 行（rows: body。個体ページ 1 枚 = 1 頭）で読んだ行で、種類・毛色・性別などが
    2 つ以上読めている。その文書を個体ページ（detail）とみなす（熊本市 迷子猫 2026-12-16: 写真が無く保護日が「12月上旬」の子を
    「写真も管理番号も収容日も個体ページも無い」で捨てていた）。項目の読めない文書（お知らせ・メニューのページ）、入口の文書、
    文書の一部を行にしたもの（1 枚に何頭も並ぶ・まとめた行の複製）は個体ページにしない。"""
    d = row.doc
    return (d.parent_url is not None and d.soup is not None and row.el is not None and row.el is d.soup.body
            and _described(f) >= 2)


# 写真・管理番号・個体ページの無い子の ID が「名前＋収容日」でぶつかったときに足す項目（2026-12-13。豊中市のレビュー M1）
_WIDE_ID_FIELDS = ("breed", "color", "sex", "size", "age")


def wide_id(source: Source, f: dict[str, str | None]) -> str:
    """名前の無いページで同じ日に収容した別の子が「同じ ID」で消えないよう、ぶつかった行の ID を名前・収容日に
    場所・種類・毛色・性別・体格・年齢も足して作る。先に載った子の ID（make_id）は変えない。"""
    key = "|".join([source.slug, str(f.get("name")), str(f.get("shelter_date")), str(_place(f))] + [str(f.get(k)) for k in _WIDE_ID_FIELDS])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def make_id(source: Source, image_raw: str | None, f: dict[str, str | None], detail: str | None = None) -> str:
    """写真 → 管理番号 → 個体ページの URL → 名前＋収容日 の順で決める。同じ子は翌日も同じ ID になる。"""
    if image_raw:
        key = f"{source.slug}|{image_raw}"
    elif f.get("management_no"):
        key = f"{source.slug}|{f['management_no']}"
    elif detail:
        key = f"{source.slug}|{detail}"
    else:
        key = f"{source.slug}|{f.get('name')}|{f.get('shelter_date')}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


_CONTENT_TAGS = ("img", "a", "picture", "video", "audio", "iframe", "object", "embed", "input", "table", "ul", "ol", "dl")


def _is_blank(el: Tag) -> bool:
    """文字も中身（画像・リンク・表・リスト等）も無い。空白・&nbsp;・コメント・文字の無い p/span 等の入れ物だけなら空
    （広島市 迷子猫の 0 頭の日は dd が <p>&nbsp;</p> だけになる。W006 2026-11-07）。"""
    if el.find(_CONTENT_TAGS) is not None:
        return False
    return not el.get_text().replace("\xa0", "").strip()


def _absent_list(doc: Doc, spec: dict[str, str]) -> bool:
    """empty_absent: この文書に枠（page）があり、一覧の器や個体へのリンク（none）が 1 つも無ければ True。

    0 頭の日に一覧の器ごと消え、文言も出ないサイト用（静岡県 迷い犬情報一覧の ul.listlink）。枠が無い日（ブロック画面・
    作り替え）や、器の名前が変わってもリンクが残る日は False で、failed として通知される。
    """
    if doc.soup is None:
        return False
    return bool(doc.soup.select(spec["page"])) and not doc.soup.select(spec["none"])


def _live_rows(pool: list[Doc], spec: dict[str, str]) -> int:
    """empty_absent.live_row / live_until: 一覧の表に、掲載期限が今日以降（または読めない）の行がいくつあるか。
    個別記事が一覧に出る前でも、一覧の表に期限が先の行があれば保護中の子がいるので、0 頭と確定させない（岡山市 W006 T653）。
    live_row は表の行、live_until は行の中の期限のセル。読めない期限は保護中とみなす（fail-closed）。"""
    row_sel, until_sel = spec.get("live_row"), spec.get("live_until")
    if not row_sel or not until_sel:
        return 0
    today = _today()
    n = 0
    for d in pool:
        if d.soup is None:
            continue
        for row in d.soup.select(row_sel):
            cell = row.select_one(until_sel)
            until = _parse_jp_date(cell.get_text() if cell is not None else None)
            if until is None or until >= today:
                n += 1
    return n


def expected_labels(recipe: Recipe) -> set[str]:
    """レシピが項目名で引いている語（fields の label / header。join の中も含む）。見出しの照合に使う。"""
    return {lb for g in _label_groups(recipe) for lb in g}


def _label_groups(recipe: Recipe) -> list[list[str]]:
    """項目ごとの期待する見出し語の候補（label に候補の並びを書いた項目は 1 項目 = 1 グループ）。"""
    groups: list[list[str]] = []

    def walk(spec: Any) -> None:
        if not isinstance(spec, dict):
            return
        for sub in spec.get("join") or []:
            walk(sub)
        raw = spec.get("label", spec.get("header"))
        if raw is None:
            return
        names = [raw] if isinstance(raw, str) else list(raw)
        names = [_norm_label(str(n)) for n in names]
        names = [n for n in names if n]
        if names:
            groups.append(names)

    for spec in recipe.fields.values():
        walk(spec)
    return groups


def _norm_label(text: str) -> str:
    return re.sub(r"[\s:：]+", "", unicodedata.normalize("NFKC", text))


def _table_headings(el: Tag) -> set[str]:
    table = el if el.name == "table" else el.find_parent("table")
    if table is None:
        return set()
    # 見出しは th、無ければ最初の行の td。縦並びの表（左の列が項目名・右の列が値。福島県 相双支所）も読むため、
    # 各行の最初のセルのうち短いもの（値の長文を見出しと取り違えない）も見る
    cells = table.find_all("th")
    if not cells:
        tr = table.find("tr")
        cells = tr.find_all("td") if tr else []
    for tr in table.find_all("tr"):
        first = tr.find(["th", "td"])
        if first is not None:
            cells.append(first)
    texts = (_norm_label(c.get_text(" ", strip=True)) for c in cells)
    return {t for t in texts if t and len(t) <= 20}


def _split_parent(selector: str) -> str | None:
    """セレクタの最後の 1 段を除いたもの。括弧・引用符の中の空白や > は区切りにしない。単一段・カンマ列は None。"""
    depth, quote, last = 0, "", -1
    for i, ch in enumerate(selector):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif depth == 0 and ch == ",":
            return None
        elif depth == 0 and ch in " >+~":
            last = i
    if last < 0:
        return None
    parent = selector[:last].strip().rstrip(">+~ ").strip()
    return parent or None


def _all_excluded_evidence(recipe: Recipe, docs: list[Doc]) -> tuple[str | None, str]:
    """全行除外の 0 頭を確定する肯定的な証拠。(根拠, 無いときの理由)。"""
    html_docs = [d for d in docs if getattr(d, "soup", None) is not None]
    groups = _label_groups(recipe)
    seen_headings: set[str] = set()

    def known(heads: set[str]) -> bool:
        return sum(1 for g in groups if any(lb in h for lb in g for h in heads)) * 2 >= len(groups)

    def headed(table: list[list[str]]) -> bool:
        return any(known({_norm_label(c) for c in row if c}) for row in table[:5])   # 見出しの上に別の行が付く表もある（_pdf_rows と同じ範囲）

    if groups:
        for d in docs:
            for row in extract_rows(recipe, d):
                # PDF の表の行は、見出し名 → 値 を持っている（"0"・"1"… の列番号は見出しに数えない）
                heads = _table_headings(row.el) if row.el is not None else {_norm_label(k) for k in row.cells or {} if not k.isdigit()}
                seen_headings |= heads
                if known(heads):
                    if all(headed(t) for x in docs for t in x.pdf_tables or []):
                        return "all_excluded+headings", ""
                    return None, "全行除外だが、見出しの行が無い表がある（次のページへ続く表なら、1 行目の子が見出しとして消えている）"
    exp = "・".join(sorted(expected_labels(recipe))) or "なし"
    act = "・".join(sorted(seen_headings)) or "なし"
    reasons = [f"全行除外だが見出しの項目名が一致しない（期待 {exp}・実際 {act}）"]
    if seen_headings:
        # 見出しを読めたのに項目名が合わない＝表の作りが変わった証拠。コンテナが残っていても 0 頭にしない
        return None, reasons[0]
    sel = recipe.empty_container or _split_parent(recipe.rows)
    if sel:
        try:
            if any(d.soup.select_one(sel) is not None for d in html_docs):  # type: ignore[union-attr]
                return "all_excluded+container", ""
        except ValueError:
            pass   # 不正なセレクタは証拠なし扱い
        reasons.append(f"全行除外だがコンテナ {sel} が無い")
    else:
        reasons.append("コンテナの証拠も使えない（rows が単一段で empty_container 未指定）")
    return None, "。".join(reasons)


@dataclass
class EmptyHit:
    """0 頭の根拠が 1 つ成立したこと。build の 0 頭判定と ops/audit_empty.py（子のいる日に成立していないかの監査）が同じ関数を通る。"""
    kind: str            # empty_selector / empty_absent / empty_text / empty_text_all / empty_text_each / empty_text_entries
    detail: str          # 当たった文言（empty_text_all は " + " でつないだ全文）かセレクタ
    urls: list[str]      # 当たった文書の URL
    count: int           # 出現回数（要素なら該当要素の数）


def empty_hits(recipe: Recipe, pool: list[Doc], docs: list[Doc] | None = None) -> list[EmptyHit]:
    """レシピの 0 頭の根拠のうち、pool（rows を当てる文書 + 辿った文書）で成立しているものを build が試す順に全部返す。
    動物が 0 頭かどうかはここでは見ない（呼ぶ側の条件）。empty_container と全行除外の根拠は「行はあるが全部除外」の日の
    判定で、子が取れている日には成立しないのでここには含めない。
    docs: rows を当てる文書。empty_text_each は「その全部が自分の 0 頭の文を出す」ので docs が要る（渡さなければ成立扱いにしない）。"""
    hits: list[EmptyHit] = []
    for sel in recipe.empty_selector:
        # セレクタに合う要素がその文書にあり、合った要素がすべて空なら成立（豊橋市あいくる div.dog-cat-list、
        # 福岡県動物愛護センター div.animals-list ul）。器が無い日（構造が変わった日）は成立せず failed として通知される
        found_in = [(d, d.soup.select(sel)) for d in pool if d.soup is not None]
        blank_in = [(d, found) for d, found in found_in if found and all(_is_blank(el) for el in found)]
        if blank_in:
            hits.append(EmptyHit("empty_selector", sel, [d.url for d, _ in blank_in], sum(len(f) for _, f in blank_in)))
    if recipe.empty_absent and not _live_rows(pool, recipe.empty_absent):
        ok_docs = [d for d in pool if _absent_list(d, recipe.empty_absent)]
        if ok_docs:
            n = sum(len(d.soup.select(recipe.empty_absent["page"])) for d in ok_docs)  # type: ignore[union-attr]
            hits.append(EmptyHit("empty_absent", f"page={recipe.empty_absent['page']} none={recipe.empty_absent['none']}",
                                 [d.url for d in ok_docs], n))
    if recipe.empty_text or recipe.empty_text_all:
        texts = [d.text() for d in pool]
        # 0 頭のときだけ「現在、掲載する情報はありません」の画像を出すサイトがある（豊中市）ので img の alt も照合する
        alts = [" ".join(str(img.get("alt") or "") for img in d.soup.find_all("img")) if getattr(d, "soup", None) is not None else ""
                for d in pool]
        whole = f"{' '.join(texts)} {' '.join(alts)}"

        def where(phrase: str) -> list[str]:
            return [d.url for d, t, a in zip(pool, texts, alts, strict=True) if phrase in f"{t} {a}"]

        for t in recipe.empty_text:
            if t in whole:
                hits.append(EmptyHit("empty_text", t, where(t), whole.count(t)))
        if recipe.empty_text_all and all(t in whole for t in recipe.empty_text_all):
            urls = list(dict.fromkeys(u for t in recipe.empty_text_all for u in where(t)))
            hits.append(EmptyHit("empty_text_all", " + ".join(recipe.empty_text_all), urls,
                                 sum(whole.count(t) for t in recipe.empty_text_all)))
    if recipe.empty_text_entries:
        # 入口の文書（辿ってきた元が無い文書）の全部が、自分の 0 頭の文を出しているか。1 本でも子の一覧（文を出さない）なら成立しない
        entries = [d for d in pool if d.parent_url is None]
        if entries and all(d.soup is not None and any(t in d.text() for t in recipe.empty_text_entries) for d in entries):
            hits.append(EmptyHit("empty_text_entries", " | ".join(recipe.empty_text_entries), [d.url for d in entries], len(entries)))
    if recipe.empty_text_each and docs:
        # 文書ごとに、自分の 0 頭の文（本文か img の alt）を出しているか。1 文書でも出していなければ（子がいる・作りが変わった）成立しない
        def own(d: Doc) -> list[str]:
            alt = " ".join(str(i.get("alt") or "") for i in d.soup.find_all("img")) if d.soup is not None else ""
            return [t for t in recipe.empty_text_each if t in f"{d.text()} {alt}"]

        found = [own(d) for d in docs]
        if all(found):
            hits.append(EmptyHit("empty_text_each", " | ".join(dict.fromkeys(t for f in found for t in f)),
                                 [d.url for d in docs], sum(len(f) for f in found)))
    return hits


_JP_DATE = re.compile(r"(令和|平成|R|H)?\s*(\d{1,4})\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})")
_ERA_OFFSET = {"令和": 2018, "R": 2018, "平成": 1988, "H": 1988}


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Tokyo")).date()


def _parse_jp_date(s: str | None) -> date | None:
    """和暦・西暦の年月日。年のない日付や読めない値は None（row_filter.field_not_past が「期限が読めない行」として捨てる）。"""
    m = _JP_DATE.search(unicodedata.normalize("NFKC", s or ""))
    if not m:
        return None
    era, y, mo, d = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
    try:
        return date(y + _ERA_OFFSET[era] if era else y, mo, d)
    except (ValueError, KeyError):
        return None


def _traced(rows: list[Row], res: Result) -> Iterator[Row]:
    """行を順に渡し、その行が動物になったか、なぜ捨てられたかを res.traced に残す。"""
    for row in rows:
        animals, dropped = len(res.animals), len(res.dropped)
        yield row
        res.traced.append((row, res.animals[animals:], "・".join(d.reason for d in res.dropped[dropped:])))


def build(source: Source, recipe: Recipe, docs: list[Doc], visited: list[Doc] | None = None) -> Result:
    """docs: rows を適用する文書。visited: 入口から辿った全文書（empty_text の照合にも使う）。"""
    res = Result(docs=len(docs))
    seen_ids: set[str] = set()
    seen_mgmt: dict[str, str | None] = {}   # ID → その行の管理番号（ID の衝突が別の子かどうかの判定用）
    seen_wide: set[str] = set()   # 写真・管理番号・個体ページの無い子の wide_id（ID の衝突が別の子かどうかの判定用）
    seen_mgmt_nos: set[str] = set()   # 載せた行の管理番号（recipe.unique_management_no 用）
    # row_filter.field_lacks: {name: ["探しています"]} — 取った項目にこの語があれば捨てる（rows: body のように
    # 行の全文にサイトのメニュー文言が混ざるとき、text_lacks の代わりに使う）。これで全部捨てた日は「該当なし」とみなす
    field_lacks: dict[str, list[str]] = (recipe.row_filter or {}).get("field_lacks") or {}
    # row_filter.field_has_any: {name: ["探しています"]} — field_lacks の逆。取った項目にこの語が 1 つも無い行は捨てる
    # （同じ一覧から「探しています」だけを 4 区分目 lost の別 slug で拾う。旭川市あにまある）
    field_has_any: dict[str, list[str]] = (recipe.row_filter or {}).get("field_has_any") or {}
    # row_filter.field_required: {name: ["市", "町"]} — 取った項目にこの語が 1 つも無い行は動物にしない。field_has_any と違い
    # 「除外」に数えない: 全行がこれで捨てられた日は 0 頭と確定せず failed になる（項目の書き方が変わって読めなくなった日を 0 頭と読まない）
    field_required: dict[str, list[str]] = (recipe.row_filter or {}).get("field_required") or {}
    # row_filter.field_not_past: [name] — 取った項目（収容期限など）の日付が今日より前の行、日付が読めない行は捨てる。
    # 期限を過ぎた子は収容中ではない（返還・処分後も掲載が残るページ用。相模原市）。読めない行も載せない（fail-closed）
    not_past: list[str] = (recipe.row_filter or {}).get("field_not_past") or []
    today = _today() if not_past else None
    excluded = 0
    expired = 0   # 期限切れ・期限が読めない行（全行がこれだけの日は 0 頭の証拠にしない）
    for doc in docs:
        rows = extract_rows(recipe, doc)
        res.rows += len(rows)
        for row in _traced(rows, res):
            f: dict[str, str | None] = {}
            for name, spec in recipe.fields.items():
                f[name] = field_value(spec, row)
            hit = next((f"{k}: {w}" for k, ws in field_lacks.items() for w in ws if w in (f.get(k) or "")), None)
            if hit:
                res.dropped.append(Dropped(f"除外語（{hit}）", row.text()[:80]))
                excluded += 1
                continue
            miss = next((k for k, ws in field_has_any.items() if not any(w in (f.get(k) or "") for w in ws)), None)
            if miss:
                res.dropped.append(Dropped(f"対象語なし（{miss}）", row.text()[:80]))
                excluded += 1
                continue
            unread = next((k for k, ws in field_required.items() if not any(w in (f.get(k) or "") for w in ws)), None)
            if unread:
                res.dropped.append(Dropped(f"必須項目が読めない（{unread}）", row.text()[:80]))
                continue
            if today is not None:
                bad = next((k for k in not_past if (d := _parse_jp_date(f.get(k))) is None or d < today), None)
                if bad:
                    res.dropped.append(Dropped(f"期限切れか期限が読めない（{bad}: {f.get(bad)}）", row.text()[:80]))
                    excluded += 1
                    expired += 1
                    continue
            img_abs, img_raw = image_url(recipe, row, f)   # f: image.match_field（行の管理番号を含む写真を文書全体から探す）用
            # 写真を出す子を行の文で絞る（image_if_text）。出さない子も、ID・動物とみなす条件・種別の判定は写真を見つけたものとして進め
            # （ID は写真の URL から作る。出さなくなっても変わらない）、収集の結果に載せる image_url だけを落とす
            withheld = bool(img_abs and recipe.image_if_text and not any(w in row.text() for w in recipe.image_if_text))
            dv = f.pop("detail", None)   # 個体ページの URL（相対可）。写真の無い子でも個体ページがあれば動物とみなす
            if dv is None and _own_page(row, f):
                dv = doc.url
            has_key = looks_like_mgmt(f.get("management_no")) or looks_like_date(f.get("shelter_date")) or bool(dv) or _numbered(row, f)
            if not img_abs and not has_key:
                res.dropped.append(Dropped("写真も管理番号も収容日も個体ページも無い", row.text()[:80]))
                continue
            species = resolve_species(source, recipe, row, f)
            # 決まらない子は捨てずに種別なし（None）で載せる（T518。2026-10-05 おまえさん判断:「犬猫が判断できなければ
            # フィルターやデータに格納する必要はない」）。allow_other のレシピは「map に当たらない＝犬猫以外」と言い切れる一覧なので other
            if species is None and recipe.species.get("allow_other"):
                species = "other"
            if species is None and _empty_or_closed(row, f, img_abs):
                res.dropped.append(Dropped("種別が決まらず、掲載が終わった行か中身の無い行", row.text()[:80]))
                continue
            # 元ページのリンク。PDF は日次で差し替わってファイル名が変わる（香川 r8-9-28.pdf、茨城 inu0924.pdf）ので
            # 既定では入口ページを指す。レシピに source_url: doc があれば PDF そのもの
            source_url = doc.url
            if doc.is_pdf and recipe.source_url != "doc":
                source_url = recipe.url or source.url
            if dv:
                source_url = urljoin(recipe.base_url or doc.url, dv)
            aid = make_id(source, img_raw, f, detail=source_url if dv else None)
            mgmt = f.get("management_no")
            if img_raw and mgmt and any(mgmt.startswith(p) for p in recipe.id_by_management_no):
                aid = make_id(source, None, f, detail=source_url if dv else None)   # 写真を共有する子の ID を並び順に依らず固定する
            if row.split and f.get("name"):
                aid = make_id(source, None, f, detail=source_url if dv else None)   # 1 枚の写真を共有する子（箇条書きの 1 行 1 頭）は名前から。並び順・先頭の子が消えても ID が動かない
            if recipe.unique_management_no and mgmt and mgmt in seen_mgmt_nos:
                # 上が最新で、下に同じ番号の古い掲載が残るページ（鹿児島市 No.260039 の退院前の掲載）。写真の有無で ID が別になり下の行が別の子に見えていた
                res.dropped.append(Dropped("同じ管理番号の行が既にある", row.text()[:80]))
                continue
            members = split_members(f, row.text()) if recipe.split_names else None
            if members is not None:
                # 1 件に名前つきで並ぶ子（「(左)三郎、(右)二郎」「オス×2」）を 1 匹ずつに（POLICY.md 方針 24）。写真は全員に同じ 1 枚、
                # ID は子ごとの管理番号か、印と敬称を外した名前から（並び順・ほかの子が消えても動かない）。決まった子は載せない（方針 21）
                kept = {m.fields.get("name") for m in members}
                for shown in (parse_names(f.get("name")) or ([], [], False))[0]:
                    if shown not in kept:
                        res.dropped.append(Dropped(f"まとめた子のうち決まった子（{shown}）", row.text()[:80]))
                if not members:
                    excluded += 1
                    continue
                emits = [(m.fields, make_id(source, None, {"management_no": m.id_key} if m.by_management_no
                                           else {"name": m.id_key, "shelter_date": m.fields.get("shelter_date")})) for m in members]
            else:
                if aid in seen_ids and img_raw and f.get("management_no") and seen_mgmt.get(aid) not in (None, f["management_no"]):
                    # 写真が先に ID になるので、同じ写真を使う別の子（管理番号が違う）が「同じ ID」で捨てられていた
                    # （埼玉 南支所 南2026-C77・C78、岩手 奥州 R8-9-3。2026-11-07）。載っている子の ID は変えず、
                    # 衝突した行だけ管理番号から作る。管理番号が同じ（同じ子が 2 行）・管理番号が無い行は従来どおり捨てる
                    aid = make_id(source, None, f, detail=source_url if dv else None)
                elif aid in seen_ids and not img_raw and not f.get("management_no") and not dv:
                    # 写真・管理番号・個体ページの無い子は名前＋収容日から ID を作るので、名前の無いページでは同じ日に収容した
                    # 2 頭目が「同じ ID」で捨てられていた（豊中市 2026-12-13 のレビュー M1）。載っている子の ID は変えず、
                    # ぶつかった行だけ項目を足して作る。項目まで同じ行（同じ子が 2 行）は従来どおり捨てる
                    wid = wide_id(source, f)
                    if wid not in seen_wide:
                        aid = wid
                emits = [(f, aid)]
            for fields, eid in emits:
                if eid in seen_ids:
                    res.dropped.append(Dropped("同じ ID の行が既にある", row.text()[:80]))
                    continue
                seen_ids.add(eid)
                seen_mgmt[eid] = fields.get("management_no")
                if not img_raw and not fields.get("management_no") and not dv:
                    seen_wide.add(wide_id(source, fields))
                if mgmt:
                    seen_mgmt_nos.add(mgmt)
                if dv:
                    res.detail_ids.add(eid)
                animal = {
                    "id": eid,
                    "source": source.slug,
                    "municipality": source.municipality,
                    "prefecture": source.prefecture,
                    "phone": source.phone,
                    "address": source.address,
                    "contact_scope": source.contact_scope,
                    "kind": source.kind,
                    "species": species,
                    "image_url": None if withheld else img_abs,
                    "source_url": source_url,
                }
                if withheld:
                    animal["photo_withheld"] = True   # 掲載元には写真があるが、この子は出さない（サイトの枠は「写真は自治体のページでご確認ください」）
                for k in FIELD_NAMES:
                    animal[k], n = mask_contacts(fields.get(k))   # ID は上で決め済み（置き換えで ID が変わらない）
                    res.contacts_masked += n
                # レシピの phone 項目: 子ごとに収容先の電話が載る掲載元（熊本県動愛の各保健所）は、読めた子だけその電話を出す。
                # 読めなければ台帳の値のまま（T628: 電話は掲載元ページにあるものだけ。子の行の電話も掲載元ページの値）
                # 個人の携帯・メールが書いてある日も、読めなかったものとして台帳の値のままにする
                phone, n = mask_contacts(fields.get("phone"))
                res.contacts_masked += n
                if phone and not n:
                    animal["phone"] = phone
                res.animals.append(animal)
    pool = list(docs) + [d for d in (visited or []) if d not in docs]
    if not res.animals:
        hits = empty_hits(recipe, pool, docs)
        if hits:
            res.empty_confirmed = True
            res.empty_evidence = hits[0].kind
    if not res.animals and res.rows and excluded == res.rows and not res.empty_confirmed:
        # 載っている子が全部「除外語」の子（飼い主が探している告知だけ等）。ただし構造が変わって全行が除外語に
        # 当たる日と区別するため、見出しの項目名一致かコンテナ存在の肯定的な証拠が要る（W006 T605）
        evidence, reason = _all_excluded_evidence(recipe, docs)
        if expired:
            evidence, reason = None, "期限を過ぎた行・期限が読めない行しか無い（収容中の子がいないとは言い切れない）"
        if evidence:
            res.empty_confirmed = True
            res.empty_evidence = evidence
        else:
            res.ambiguous_empty = True
            res.ambiguous_reason = reason
    return res
