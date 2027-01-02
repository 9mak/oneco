#!/usr/bin/env bash
# oneco v2 日次収集。Mac の launchd（ops/macos、毎日 JST 0:05）か VPS の systemd（oneco-collect.timer、0:00）から呼ばれる。
#
#   run（全ページ収集）→ notify（異常があれば Discord）→ propose（AI のレシピ案を draft PR に。ONECO_AI_REPAIR=1 のみ）→ build（静的サイト）→ Cloudflare Workers（静的アセット）へ deploy
#   →（月曜だけ）discover（環境省リンク集と台帳の差分。確認済み一覧に無い差分があれば Discord）
#   →（毎月最初の月曜＝JST の 1〜7 日の月曜だけ）discover --pages（台帳のページから 1 段たどった掲載漏れ・台帳のリンク切れ。あれば Discord）
#   → 全部成功したら HEALTHCHECK_URL へ ping。discover・discover --pages の成否は「全部成功」に数えない。
#
# 収集の二重起動は run 自身が state/collect.lock（flock）で防ぐ。取れなければ run が exit 3 で終わり、ここでは run の失敗として扱う。
# どこかで失敗しても途中で止めず最後まで進み、最後に 0（全部成功）か 1（どれかが失敗）を返す。
# 収集が失敗しても build/deploy は「前回の data/latest.json」で走るので、サイトは昨日のまま出続ける。
#
# 環境変数（Mac は ~/.config/oneco/collect.env、VPS は /etc/oneco/collect.env に置く）:
#   ONECO_V2_DIR            v2 ディレクトリ（既定: このスクリプトの 1 つ上）
#   ONECO_PY                venv の python（既定: $ONECO_V2_DIR/../.venv/bin/python）
#   ONECO_LOG_DIR           ログ置き場（既定: $ONECO_V2_DIR/logs）
#   DISCORD_WEBHOOK_URL     notify の送り先（無ければ表示だけ）
#   ONECO_AI_REPAIR         1 で夜の AI（読めなかったページへの問いと、レシピの修復）を有効化（AI は Claude API。claude-opus-5-5・effort high、直せなかったあとだけ max。月の上限は置かず Max プランのクレジットの中で使う。agy は呼ばない。
#                           鍵は Keychain の oneco-anthropic-api-key。無ければ「鍵が無い」と出て修復しない。docs/OPERATIONS.md 1-5）
#   ONECO_REPAIR_CLONE      propose が PR を作る作業用 clone（既定: $ONECO_V2_DIR/../.repair-clone）
#   CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID / ONECO_PAGES_PROJECT   deploy（ONECO_PAGES_PROJECT = Worker 名。無ければ deploy を飛ばす。Mac は wrangler login の OAuth でトークン不要）
#   HEALTHCHECK_URL         healthchecks.io などの ping URL（無ければ飛ばす）
#   WRANGLER                wrangler の呼び方（既定: "npx --yes wrangler"）
set -u

# Mac が蓋を閉じて寝ている夜は、launchd が短い DarkWake の中でこのスクリプトを起こす。スリープを止めるものが無いと、
# 収集の途中でスリープに戻り、蓋を開けるまでほとんど進まない（2026-12-07 は 6:57、12-13 は 10:10 に公開。ふだんは 0:25 ごろ）。
# このスクリプトが動いている間だけスリープを止める。-s は AC 電源のときだけ効く（蓋を閉じた DarkWake を保つための指定。
# 収集の終わりまで保てるかは、入れた後の蓋を閉じた夜のログで確かめる）。
# -i は蓋を開けたバッテリー駆動のアイドルスリープを止める。-w $$ で、このスクリプトが終われば解ける。
# caffeinate の無い環境（VPS）では何もしない。下の exec のログのパイプをつかませないよう、その前に起こして出力は捨てる
if command -v caffeinate >/dev/null 2>&1; then
  caffeinate -i -s -w $$ >/dev/null 2>&1 &
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
V2_DIR="${ONECO_V2_DIR:-$(dirname "$SCRIPT_DIR")}"
PY="${ONECO_PY:-$V2_DIR/../.venv/bin/python}"
LOG_DIR="${ONECO_LOG_DIR:-$V2_DIR/logs}"
WRANGLER="${WRANGLER:-npx --yes wrangler}"
DATE="$(TZ=Asia/Tokyo date +%Y-%m-%d)"
LOG="$LOG_DIR/collect-$DATE.log"

mkdir -p "$LOG_DIR"
# 以降の標準出力・標準エラーはログにも残す（journalctl でも見える）
exec > >(tee -a "$LOG") 2>&1

export PYTHONPATH="$V2_DIR"   # `python -m collector` を cd 無しで動かす
export PYTHONUNBUFFERED=1

rc=0
failed_steps=""

# step <名前> <コマンド...>: 失敗しても止めない。失敗を記録するだけ
step() {
  local name="$1"
  shift
  echo "== [$(date '+%H:%M:%S')] $name"
  if "$@"; then
    echo "-- $name: ok"
  else
    local code=$?
    echo "-- $name: 失敗 (exit $code)"
    rc=1
    failed_steps="$failed_steps $name"
  fi
}

echo "#### oneco v2 collect $DATE (v2=$V2_DIR python=$PY)"

if [ ! -x "$PY" ]; then
  echo "python が無い: $PY"
  rc=1
fi

# 1. 収集（--date を渡さなければ collector 側が JST の今日を使う）
step run "$PY" -m collector run

# 2. 通知（直近の report を見て、異常があるときだけ Discord に送る。長い日は最大 5 通）
step notify "$PY" -m collector notify

# 2b. AI が書いたレシピ案（data/proposals）を draft PR にする。merge はしない（ONECO_AI_REPAIR=1 のときだけ）
if [ "${ONECO_AI_REPAIR:-}" = "1" ]; then
  step propose "$PY" -m collector propose
fi

# 3. 静的サイト生成（data/latest.json → site/dist）
#    `python -m site.build` は標準ライブラリの site モジュールに阻まれて動かないので、ファイルを直接実行する
step build "$PY" "$V2_DIR/site/build.py" --data "$V2_DIR/data/latest.json" --out "$V2_DIR/site/dist" --registry "$V2_DIR/registry/sources.yaml"

# 4. Cloudflare Workers（静的アセット）へ deploy
#    認証は CLOUDFLARE_API_TOKEN（VPS 向け）か、`wrangler login` で保存した OAuth（手元の Mac 向け）のどちらか。
#    どちらも無ければ wrangler が失敗して deploy が「失敗」に数えられ、通知に載る
if [ -n "${ONECO_PAGES_PROJECT:-}" ]; then
  if [ -d "$V2_DIR/site/dist" ]; then
    # Pages の新規プロジェクトは Workers（static assets）に統合されたので `wrangler deploy` を使う（設定は ops/wrangler.jsonc）。
    # ONECO_PAGES_PROJECT は Worker 名（wrangler.jsonc の name を上書き）
    # shellcheck disable=SC2086  # WRANGLER は "npx --yes wrangler" のように単語分割させたい
    step deploy $WRANGLER deploy --config "$V2_DIR/ops/wrangler.jsonc" --name "$ONECO_PAGES_PROJECT"
  else
    echo "== deploy: site/dist が無いので飛ばす"
    rc=1
    failed_steps="$failed_steps deploy"
  fi
else
  echo "== deploy: ONECO_PAGES_PROJECT が無いので飛ばす"
fi

# 5. 週 1 回（JST の月曜）: 環境省リンク集と台帳の差分（collector discover --notify）
#    registry/discover_known.yaml に無い差分（新しく増えた・消えた自治体）があるときだけ Discord に 1 通。
#    リンク集が読めない・形が変わったときも 1 通送るが、日次収集の失敗には数えない（step を使わず rc を変えない。
#    healthcheck の /fail や「失敗した工程」通知にもならない）
if [ "$(TZ=Asia/Tokyo date +%u)" = "1" ]; then
  echo "== [$(date '+%H:%M:%S')] discover（週 1 回）"
  if "$PY" -m collector discover --notify; then
    echo "-- discover: ok"
  else
    discover_code=$?
    echo "-- discover: 失敗 (exit ${discover_code}) 日次収集の失敗には数えない"
  fi
else
  echo "== discover: 月曜だけ（今日は飛ばす）"
fi

# 5-2. 毎月最初の月曜（JST の月曜かつ 1〜7 日）: 同じ自治体の別ページの掲載漏れとリンク切れ（collector discover --pages --notify。W006 T641）
#    起点約 740 ページ＋候補を開くので数十分かかる（ホストごと 1.5 秒間隔）。registry/discover_known.yaml の pages: に無い候補かリンク切れがあるときだけ
#    Discord に 1 通。discover と同じく失敗しても日次収集の失敗に数えない（step を使わず rc を変えない）
if [ "$(TZ=Asia/Tokyo date +%u)" = "1" ] && [ "$(TZ=Asia/Tokyo date +%d)" -le 7 ]; then
  echo "== [$(date '+%H:%M:%S')] discover --pages（月 1 回）"
  if "$PY" -m collector discover --pages --notify; then
    echo "-- discover_pages: ok"
  else
    discover_pages_code=$?
    echo "-- discover_pages: 失敗 (exit ${discover_pages_code}) 日次収集の失敗には数えない"
  fi
else
  echo "== discover --pages: 毎月最初の月曜だけ（今日は飛ばす）"
fi

# 5a. 0 頭の根拠が「子のいた日の保存ページ」にも当たるレシピの監査（W006 T631）。当たる slug の集合が前回と変わった日と、
#     同じ顔ぶれが続く間の月曜（JST）に Discord へ 1 通。discover と同じく、失敗しても日次収集の失敗に数えない（step を使わず rc を変えない）
if "$PY" "$V2_DIR/ops/audit_empty.py" --data "$V2_DIR/data" --notify; then
  echo "-- audit_empty: ok"
else
  echo "-- audit_empty: 失敗 (exit $?) 日次収集の失敗には数えない"
fi

# 5b. 古いログの削除（30 日より前の collect-*.log と events-*.jsonl。find の対象は $LOG_DIR 直下に固定）
find "$LOG_DIR" -maxdepth 1 -type f \( -name 'collect-*.log' -o -name 'events-*.jsonl' \) -mtime +30 -delete \
  || echo "-- 古いログの削除に失敗（続行）"

# 6. 死活監視への ping（全部成功したときだけ本体 URL。失敗時は /fail を叩いて「失敗した」と知らせる）
if [ -n "${HEALTHCHECK_URL:-}" ]; then
  if [ "$rc" -eq 0 ]; then
    step healthcheck curl -fsS -m 10 --retry 3 -o /dev/null "$HEALTHCHECK_URL"
  else
    echo "== healthcheck: 失敗があるので ${HEALTHCHECK_URL}/fail へ"
    curl -fsS -m 10 --retry 3 -o /dev/null "${HEALTHCHECK_URL}/fail" || echo "-- healthcheck(/fail): 送れなかった"
  fi
else
  echo "== healthcheck: HEALTHCHECK_URL が無いので飛ばす"
fi

if [ "$rc" -eq 0 ]; then
  echo "#### 完了: 全部成功"
else
  echo "#### 完了: 失敗あり ->$failed_steps"
  # notify 工程は report（ページ単位の異常）しか見ないので、run の落ち・build・deploy の失敗はここで Discord に送る
  if [ -n "${DISCORD_WEBHOOK_URL:-}" ]; then
    msg="oneco v2 ${DATE}: 失敗した工程 ->${failed_steps}（ログ: ${LOG}）"   # 全角の直前は ${} 必須（install.sh の注記）
    payload="$("$PY" -c 'import json,sys; print(json.dumps({"content": sys.argv[1]}))' "$msg" 2>/dev/null \
      || printf '{"content": "oneco v2 %s: 失敗した工程 ->%s"}' "$DATE" "$failed_steps")"
    curl -fsS -m 15 --retry 2 -H 'Content-Type: application/json' -o /dev/null --data "$payload" "$DISCORD_WEBHOOK_URL" \
      || echo "-- Discord に送れなかった"
  fi
fi
exit "$rc"
