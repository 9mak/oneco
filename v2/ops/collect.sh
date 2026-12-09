#!/usr/bin/env bash
# oneco v2 日次収集。Mac の launchd（ops/macos、毎日 JST 0:05）か VPS の systemd（oneco-collect.timer、0:00）から呼ばれる。
#
#   run（全ページ収集）→ notify（異常があれば Discord）→ propose（AI のレシピ案を draft PR に。ONECO_AI_REPAIR=1 のみ）
#   → build（静的サイト）→ Cloudflare Workers（静的アセット）へ deploy
#   →（月曜だけ）discover（環境省リンク集と台帳の差分。確認済み一覧に無い差分があれば Discord）
#   →（毎月最初の月曜＝JST の 1〜7 日の月曜だけ）discover --pages（台帳のページから 1 段たどった掲載漏れ・台帳のリンク切れ。あれば Discord）
#   → 全部成功したら HEALTHCHECK_URL へ ping。discover・discover --pages の成否は「全部成功」に数えない。
#   →（ONECO_REPAIR_AGENT=1 のときは propose の代わりに）repair-night: 修復エージェントが実ページを見て直し、検査を通ったものを draft PR に
#     （W006 T645）。時間がかかるので、公開・ping・失敗の通知のあとの最後に回す。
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
#   ONECO_AI_REPAIR         1 で AI 修復を有効化（AI は agy。PATH に agy があり Antigravity にログイン済みであること。無ければ修復しない）
#   ONECO_REPAIR_AGENT      1 で夜間の修復をエージェント方式にする（旧 ai_repair の 1 発生成と propose は動かさない。shadow 段階: PR は draft のまま）
#   ONECO_REPAIR_CLAUDE     （止めている）claude -p の予備。検査と同じ読み取りと通信の制限を掛けられるまで、collector が無視する
#   ONECO_REPAIR_MAX        1 晩に直す slug の上限（既定 5）
#   ONECO_REPAIR_WALL_MIN   repair-night 全体の時間の上限（分。既定 90。エージェント・検査・PR 作成を含む。上限に近づいたら残りの slug は始めない）
#   ONECO_REPAIR_AGY_SANDBOX  agy を閉じ込める sandbox（outer＝agy 本体を sandbox-exec に入れる・既定、agy＝agy 自身の --sandbox）
#   ONECO_REPAIR_AGY_HOME_FILES  agy の専用 HOME に写す認証のファイル（: で区切る。既定は何も写さない。写せるのは .gemini/oauth_creds.json だけ）
#   ONECO_REPAIR_AGY_LOOPBACK_PORT  agy の sandbox で手元（loopback）への通信を 1 つだけ許すポート（既定は無し）
#   ONECO_REPAIR_CLONE      propose / repair-night が PR を作る作業用 clone（既定: $ONECO_V2_DIR/../.repair-clone）
#   CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID / ONECO_PAGES_PROJECT   deploy（ONECO_PAGES_PROJECT = Worker 名。無ければ deploy を飛ばす。Mac は wrangler login の OAuth でトークン不要）
#   HEALTHCHECK_URL         healthchecks.io などの ping URL（無ければ飛ばす）
#   WRANGLER                wrangler の呼び方（既定: "npx --yes wrangler"）
set -u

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
#    エージェント方式のときは、収集の中の旧 AI 修復（1 発生成）を止める（修復は最後の 7 の repair-night が行う）
RUN_ARGS=()
if [ "${ONECO_REPAIR_AGENT:-}" = "1" ]; then
  RUN_ARGS=(--no-ai-repair)
fi
step run "$PY" -m collector run ${RUN_ARGS[@]+"${RUN_ARGS[@]}"}

# 2. 通知（直近の report を見て、異常があるときだけ Discord に 1 通）
step notify "$PY" -m collector notify

# 2b. AI が書いたレシピ案（data/proposals）を draft PR にする。merge はオーナー（ONECO_AI_REPAIR=1 のときだけ）
#     ONECO_REPAIR_AGENT=1 なら propose は動かさず、修復エージェント（最後の 7）に任せる
if [ "${ONECO_REPAIR_AGENT:-}" != "1" ] && [ "${ONECO_AI_REPAIR:-}" = "1" ]; then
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

# 7. 夜間の修復エージェント（ONECO_REPAIR_AGENT=1 のときだけ。選別 → エージェント → 固定の検査 → draft PR → Discord 1 通）。
#    1 晩で最大 ONECO_REPAIR_WALL_MIN 分（既定 90）かかるので、公開（deploy）・死活監視の ping・失敗の通知のあとの最後に回す。
#    修復の失敗は日次収集の失敗に数えない（discover と同じく step を使わず rc を変えない）
if [ "${ONECO_REPAIR_AGENT:-}" = "1" ]; then
  echo "== [$(date '+%H:%M:%S')] repair_agent"
  if "$PY" -m collector repair-night; then
    echo "-- repair_agent: ok"
  else
    repair_agent_code=$?
    echo "-- repair_agent: 失敗 (exit ${repair_agent_code}) 日次収集の失敗には数えない"
  fi
fi
exit "$rc"
