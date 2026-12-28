"""台帳（registry/sources.yaml）の読み込み。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "registry" / "sources.yaml"


@dataclass
class Source:
    slug: str
    name: str
    municipality: str
    prefecture: str
    url: str
    kind: str                  # adoption（里親募集）| sheltered（保護中）| stray（迷子＝飼い主不明のまま保護）| lost（探してます＝飼い主が探している迷子。2026-10-02 追加）
    species: str = "mixed"     # dog | cat | mixed
    phone: str | None = None
    address: str | None = None
    verified_at: str | None = None   # 電話・所在地が元ページに載っていると確認した日（YYYY-MM-DD。ops/verify_registry.py が書く。施設との対応までは見ていない）
    verified_phone_url: str | None = None    # 電話が載っていたページ
    verified_address_url: str | None = None  # 所在地が載っていたページ（台帳に address が無い entry は None）
    contact_scope: str = "facility"  # facility（phone / address は収容先そのもの）| operator（県のまとめページ等。掲載元の運営元の連絡先で、収容先は別のことがある。個体ページでは「問い合わせ先」と出す）
    mode: str = "recipe"       # recipe | link_only
    recipe: str | None = None
    enabled: bool = True
    # ok（規約で二次利用可か、自治体の可の返事がある。根拠を note に書く）| pending（確認が取れていない。お伺いの前も返事待ちも。写真を出さない）
    # | no（不可の返事・こちらの決まり）。T630。既定は pending（2026-11-22 POLICY.md 方針 1・2: 確認の取れていない写真は出さない）
    photo: str = "pending"
    # 自治体が広告を断った掲載元は true（引用符なし）。その掲載元の子のページに「迎える準備」枠を出さない（奈良県。2026-12-28 POLICY.md 方針 10）
    no_ads: bool = False
    # 写真に付ける利用許諾（T660。例: cc-by-4.0）と出典に出す名前（例: 仙台市）。photo: ok の掲載元だけに書く。
    # 値は site/build.py の LICENSES にあるものだけ。書いていない掲載元は表示を変えない
    license: str | None = None
    attribution: str | None = None
    # 情報源の一覧のリンクの語。書いていない掲載元は「自治体のページ」（例: 宮城県の 9 ページは「宮城県公式ホームページへ」）
    link_label: str | None = None
    # リンク先のサイトの持ち主の名前（例: 千葉県公式ホームページ）。動物のページのリンクの文（写真の枠のボタン・里親募集の一文・迷子情報のボタン）と、
    # link_label が無い掲載元の情報源の一覧のリンク（「（名前）へ」）に入る。全部の掲載元が持つ（同じホストは同じ名前）。2026-12-08
    link_site: str | None = None
    legacy: dict[str, Any] = field(default_factory=dict)

    @property
    def recipe_path(self) -> Path:
        return ROOT / (self.recipe or f"recipes/{self.slug}.yaml")


def load_sources(path: Path = REGISTRY_PATH) -> list[Source]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for raw in data["sources"]:
        known = {k: v for k, v in raw.items() if k in Source.__dataclass_fields__}
        if known.get("verified_at") is not None:
            known["verified_at"] = str(known["verified_at"])  # 引用なしの日付は YAML が date にする
        out.append(Source(**known))
    return out


def select(sources: list[Source], prefix: str | None) -> list[Source]:
    if not prefix:
        return sources
    return [s for s in sources if s.slug == prefix or s.slug.startswith(prefix)]
