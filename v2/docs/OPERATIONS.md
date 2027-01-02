# oneco v2 運用手順

毎日 JST 0:05 に収集サーバー（手元の Mac の launchd。控えは VPS）が全自治体のページを読み、静的サイトを作り直して Cloudflare Workers（静的アセット）に置く。人がやるのは「通知が来た日に見る」「新しい自治体の通知（週 1 回・増減があるときだけ）が来たらセッションで台帳への追加を頼む」「撤去依頼が来たら台帳を 1 行直す」の 3 つ。定期的にやることと期限のあるものは 7 節にまとめてある。

公開 URL は `https://oneco.pet`（`site/config.json` の `base_url`。2026-11-08 に独自ドメインへ切り替え、W006 T073）。旧 URL `https://oneco.9mak-0x13.workers.dev` も同じ中身を配信し続ける（自治体への写真許諾の依頼メール〔T630〕に書いたので止めない・転送もしない。canonical は oneco.pet を指す）。

## 1. 初期設定（1 回だけ）

### 1-1. Cloudflare（Workers の静的アセット配信）

2026-09-30 時点、Cloudflare Pages の新規プロジェクトは Workers（static assets）に統合されている（`wrangler pages project create` を叩くと Workers へ deploy される）。配信設定は `ops/wrangler.jsonc`（名前 `oneco`、`site/dist` を丸ごと配信、404 は `404.html`）。

1. 認証: 手元の Mac なら `npx wrangler login`（ブラウザで許可。OAuth が `~/Library/Preferences/.wrangler/config/default.toml` に保存され、以後 `CLOUDFLARE_API_TOKEN` は不要）。別マシンなら My Profile → API Tokens → Create Token → Custom token → `Account / Workers Scripts / Edit` で作り `CLOUDFLARE_API_TOKEN` に入れる（作った直後の 1 回しか表示されない）
2. **Account ID**: `npx wrangler whoami` の表に出る 32 桁。`CLOUDFLARE_ACCOUNT_ID`
3. 初回 deploy: `npx wrangler deploy --config v2/ops/wrangler.jsonc`。URL は `https://oneco.<サブドメイン>.workers.dev`（`oneco.pages.dev` は他人が使っていて取れない）
4. 独自ドメインは `ops/wrangler.jsonc` の `routes` に `{"pattern": "oneco.pet", "custom_domain": true}` で書いてあり、deploy のたびに付け直される（ゾーンが同じアカウントの Cloudflare にあり Active であることが前提。DNS と証明書は Cloudflare が自動で作る）。`"workers_dev": true` は消さない（routes があると既定値が false になり、旧 URL が止まる）。API トークンで deploy する別マシンでは、トークンに `Zone / Workers Routes / Edit` と `Zone / Zone / Read` も要る
5. `ONECO_PAGES_PROJECT` は Worker 名（`oneco`）。collect.sh はこの名前で `wrangler deploy` する

### 1-2. 収集サーバー

収集を動かす場所は 3 択。2026-09-30 におまえさんが「基本起動している Mac の launchd」を選んだ（1-2a）。VPS（1-2b）は Mac で困ったときの控え。GitHub Actions（`ops/github-daily.yml`）は一部自治体が Azure の IP 帯を拒否するため使わない。GCP（Cloud Run Jobs）は 1 日 10 分なら無料枠に収まるが、旧本番で予算超過→billing 停止になった経緯があり、クラウド IP の拒否も未検証。

### 1-2a. Mac の launchd（本命）

動かすのは開発用の checkout（`~/oneco`）ではなく、`install.sh` が `~/oneco-collect` に作る **main の本番クローン**。launchd から起動した `/bin/bash` には `~/Desktop`・`~/Documents`・`~/Downloads`（macOS が保護するフォルダ、TCC）を読む権限が無く `Operation not permitted` で止まるため（2026-10-01・02 の 2 日分がこれで飛んだ）。保護フォルダの外なら権限は要らない。

前提: Node.js（`brew install node`。wrangler を `npx` で呼ぶ）、Python 3.11（`brew install python@3.11`）、git。

```bash
bash v2/ops/macos/install.sh          # ~/oneco-collect に main を clone（あれば pull）→ .venv・requirements・Chromium → ~/.config/oneco/collect.env を置く → launchd に登録
vi ~/.config/oneco/collect.env        # ONECO_PAGES_PROJECT（Worker 名）・DISCORD_WEBHOOK_URL・HEALTHCHECK_URL を埋める（chmod 600）。wrangler login 済みなら CLOUDFLARE_* は空でよい
launchctl kickstart -k gui/$(id -u)/com.oneco.collect && tail -f ~/oneco-collect/v2/logs/launchd.log   # 1 回手で動かして確認
```

- 毎日 0:05 JST に `ops/macos/collect-launchd.sh` が動く: `git pull --ff-only origin main`（失敗したら前回のコードで続行）→ `ops/collect.sh`（run → notify → build → deploy）。**main に merge すれば翌日の収集から反映される**。Mac が寝ていて逃した日は起きたときに 1 回動く。`collect.sh` は動いている間だけ `caffeinate -i -s` でスリープを止める（蓋を閉じた夜に、収集の途中でスリープへ戻って公開が朝になるのを防ぐ。`-s` は AC 電源のときだけ効く）
- ログは `~/oneco-collect/v2/logs/collect-<日付>.log`（collect.sh）と `launchd.log`（起動まわり）。`launchctl print gui/$(id -u)/com.oneco.collect` で状態と last exit code
- `data/`（日次 JSON）と `site/dist/` は本番クローン側に溜まる。開発用 checkout の `data/` は手元の試し読み用で、公開には使われない
- 場所を変えるなら `ONECO_RUN_DIR=... bash v2/ops/macos/install.sh`（保護フォルダの下は拒否される）。解除は `bash v2/ops/macos/install.sh --remove`（クローンと collect.env は残る）
- Claude Code からは `launchctl` と `install.sh` の実行が拒否されるので、登録・手動実行はターミナルから
- last exit code が 126 で `launchd.log` に `Operation not permitted` と出る日は、plist が保護フォルダの下を指している（古い登録が残っている）。`install.sh` を入れ直す。collect.sh を起動できなかった日は Discord にも「収集を起動できなかった」と届く

### 1-2b. VPS（控え）

メモリ 2GB 以上（Playwright の Chromium が 1GB 近く使う）、Ubuntu 22.04/24.04 想定。

```bash
# 実行ユーザー
sudo useradd -m -s /bin/bash oneco

# Python 3.11 + venv
sudo apt install -y python3.11 python3.11-venv git curl
sudo -u oneco git clone https://github.com/9mak/oneco /opt/oneco    # 置き場所は /opt/oneco 固定（service ファイルに書いてある）
cd /opt/oneco && sudo -u oneco python3.11 -m venv .venv
sudo -u oneco .venv/bin/pip install -r v2/requirements.txt

# Playwright（JS 描画が要るページ用。--with-deps で Chromium の共有ライブラリも入る）
sudo -u oneco .venv/bin/playwright install chromium
sudo .venv/bin/playwright install-deps chromium

# wrangler（Cloudflare Pages へのアップロード）に Node.js 20 が要る
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs
sudo -u oneco npx --yes wrangler --version   # 初回にダウンロードされる

# ログ置き場
sudo mkdir -p /var/log/oneco && sudo chown oneco:oneco /var/log/oneco
```

環境変数は `/etc/oneco/collect.env` に置く（`sudo install -d -m 750 -o root -g oneco /etc/oneco`、ファイルは `0640 root:oneco`）:

```bash
CLOUDFLARE_API_TOKEN=...
CLOUDFLARE_ACCOUNT_ID=...
ONECO_PAGES_PROJECT=oneco
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
HEALTHCHECK_URL=https://hc-ping.com/...
ONECO_AI_REPAIR=1
```

systemd:

```bash
sudo cp /opt/oneco/v2/ops/oneco-collect.service /opt/oneco/v2/ops/oneco-collect.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now oneco-collect.timer
systemctl list-timers oneco-collect.timer      # 次回実行時刻
sudo systemctl start oneco-collect.service     # 今すぐ 1 回試す
journalctl -u oneco-collect -f                 # ログ（/var/log/oneco/collect-<日付>.log にも同じものが残る）
```

### 1-3. Discord webhook

通知用チャンネル → チャンネル設定 → 連携サービス → ウェブフック → 新しいウェブフック → URL をコピー。`DISCORD_WEBHOOK_URL`。
試す（Mac の本番クローン）: `cd ~/oneco-collect/v2 && ../.venv/bin/python -m collector notify --dry-run`（文面を出すだけ。`--dry-run` を外すと、今日（JST。`--date YYYY-MM-DD` で変えられる）の report に異常があれば送る。異常が無ければ「通知するものなし。送らない」。今日の report が無い日は前日の内容を送り直さず、何も送らずに exit 1）。VPS は `/opt/oneco/.venv/bin/python -m collector notify`。

### 1-4. 死活監視（走らなかった日の検知）

外部サービスは使わない（2026-10-17 決定: アカウントを増やさない）。GitHub Actions の `.github/workflows/v2-deadman.yml` が毎日 1 回（cron は 02:00 JST だが、Actions の schedule は遅れ、実際の起動は 04:00〜09:40 JST ごろ。2026-10-16〜11-22 の 40 回で確認）、公開サイトの `data.json`（中身は `date` だけ。動物の行と掲載元の行は公開しない。T681）の `date` を見て、今日の日付でなければ repo secret `DISCORD_WEBHOOK_URL` へ 1 通送り、run を失敗にする。送信には User-Agent を付ける（付けないと Discord が 403 を返し、2026-10-22・10-29・11-14 の 3 回は届かなかった）。送信が HTTP 4xx・5xx のときも run は失敗になり、ログに状態コードが出る。設定は不要（secret は既にある）。手で試すときは Actions → v2 deadman → Run workflow で `test` を true にすると、「試験の送信です」と分かる 1 通を送る（日付が古いかどうかは表示だけ）。
`HEALTHCHECK_URL` は healthchecks.io 等を使いたい場合の予備で、空のままでよい（collect.sh は全部成功した日に本体 URL、失敗した日に `URL/fail` を叩く）。

### 1-5. AI 修復（Claude API）

AI 修復は Claude API で動かす（2026-12-13 運営者の決定。`collector/claude_fallback.py`。12/11 は agy〔Antigravity CLI、Gemini〕が答えられなかった日だけの予備だった）。夜の収集は agy を呼ばない（予備にもしない）。
`/etc/oneco/collect.env`（Mac は `~/.config/oneco/collect.env`）に `ONECO_AI_REPAIR=1` を書く。これが無いと修復は動かない。モデルは `claude-opus-5-5` に固定する。effort はふだん `high` で、直せなかったあとだけ `max` にする（2027-01-02 運営者の決定。W006 T712。12/13 から 1/2 までは全部 `max`）: 同じ晩に直す分は、案が確かめを通らなかったか「直せない」と答えたあとの 2 回目から、下書きの案だけの修復（1 晩 1 回）は、直せなかった次の晩から（その掲載元が読めるようになるまで。切れた次の晩も `max`）。答えが届かなかった回（出力の上限で切れた・時間切れ）は、深くするともっと切れやすいので、その晩はもう頼まない。手で流す `collector repair --claude` は、いつも `high`。max は考える量に上限が無いので、出力の上限は 64,000 トークンにした（考える分も出力に数える）。安全の判定で断られたときだけ API 側で `claude-opus-4-8` がやり直す。返ってきた案は検査（schema・試しの実行・採用条件）を通ったものだけが案になり、レシピの正本（`recipes/`）が変わるのは PR の merge だけ。ただし、AI が「いる」と読んだ晩は、直した案で読めた子を、その晩のサイトに載せる（下の「同じ晩に直して載せる」）。
鍵: Console（platform.claude.com）で oneco 用の API キーを作り、本番の Mac のターミナルで `security add-generic-password -a "$USER" -s oneco-anthropic-api-key -w` を打って入力欄に貼る（値はファイルや collect.env に書かない）。鍵は修復の直前に Keychain から読み、環境変数には置かない（子プロセスに渡らない）。鍵が無い日は、読めなかった行に「AI に聞けなかった: Claude API の鍵が無い（Keychain の oneco-anthropic-api-key）」と出て、API は呼ばない。
使った額は `data/claude_usage.json` に月ごとに残り（呼んだ日時・slug・effort・答えたモデル・トークン数・額）、呼ぶ前に「その 1 回の最悪の額」（入力は UTF-8 のバイト数を上限に数え、断られてやり直す回の 2 つのモデルの分も足す）を予約として先に書き、記録を書けないなら呼ばない。oneco の分の月の上限は置かない（`claude_fallback.MONTHLY_CAP_USD = None`。2026-12-13。12/11 は $50）。クレジットが尽きた日は「Claude API のクレジットが足りない」と出て、翌月のクレジットまで呼べない（自動では課金されない）。**Console で自動チャージ（auto-reload）を入れるときは、先に `claude_fallback.MONTHLY_CAP_USD` に上限の額を戻す**（上限が無いまま自動チャージが入ると、使った分だけ課金され続ける）。答えが返ったら実際の額に置き換え、途中で切れた回や記録を直せなかった回は最悪の額のまま残す（多めに数える）。記録の読み書きは flock で 1 つずつ。SDK の自動の再試行は使わない。Claude API が書いた日は、通知の行の後ろにモデル・その回の額・今月の合計が付き、案の先頭は `# claude note:`、PR の本文は「Claude API（claude-opus-5-5） の note」になる。
**いま載せるべき子がいるかを、修復の前に聞く（W006 T704。2026-12-30 運営者の決定。`collector/night_ask.py`）**: 読めなかった掲載元の半分以上は、その日は本当に 0 頭だった（調べた過去の失敗 23 晩のうち 14 晩）。そこで、読めなかった掲載元ごとに、今夜取れたページの全部（1 回 20 万字まで）と今のレシピを Claude API に 1 回渡し、いま載せるべき子がいるかを答えてもらう。モデルは修復と同じで、effort はいつも `high`。毎晩聞き直し、前の晩の答えは使い回さない。

| AI の答え | その晩の扱い |
| --- | --- |
| いる | レシピを直させ、確かめを全部通った案で読めた子を、その晩のサイトに載せる（下の「同じ晩に直して載せる」）。通らなければ「読めなかった」のまま |
| いない | 下の確かめを全部通れば、その晩の公開だけ 0 頭にする。1 つでも通らなければ「読めなかった」のまま。修復は呼ばない |
| 休止などのお知らせ・決められない・聞けなかった | 「読めなかった」のまま。修復は呼ばない |

0 頭にする前の確かめ（`why_not_zero`）。いちばん避けたいのは、子がいるのに 0 頭と出すこと（誰も見に行かない）なので、迷う日は「読めなかった」に倒す:

- 引用した文が今夜のページにあり、文の全体が「いない」と言い切っている。条件つきの文（「いない場合は」）、休止や点検のお知らせ、受け持ちの一部だけの文（犬も猫も載せる掲載元の「犬はいません」、収容の掲載元の「譲渡動物はいません」）、子がいるとも書いた文（「犬は 3 頭、猫は 0 頭」）、何がいないのか分からない文（表のセルの「0 頭」）は使わない
- その文が、最後に子がいた日に保存したページ（`data/last_ok/<slug>/`）に出ていない。保存が無い、または最後に子がいた日より古いなら 0 頭にしない
- 文が無い日は、ページに残っている子の全部に「番号と、譲渡済みなどの終わりの言葉が続けて書いてある」ときだけ。名前や日付だけの印は数えない
- 前にいた子の写真か、前にいた子と同じ形の番号（`26-0101` に対する `26-0110`）が、終わったと確かめられないまま残っていない。終わったとみなすのは「譲渡が決まりました」「返還済」のように言い切った言葉だけ（「まだ決まっていません」「決まるまで」は数えない）
- 子がいた日のページに無かった写真が、今夜のページに無い（番号の無い掲載元に来た新しい子を、AI が見落とした晩を止める）
- ページを途中で切らずに渡せた・辿るページを最後まで開けた・文字を取り出せない PDF が無い・AI がほかのページを見たいと答えていない（下のとおり開いて聞き直した後も）・引用した文が、今のレシピで読むページにある
- 節や一覧ごとに 0 頭の文を見る掲載元（`empty_text_all`・`empty_text_each`・`empty_text_entries`・`urls` が 2 つ以上）と、同じページを別の掲載元も使う掲載元（川越市の犬と猫など）は、いつも 0 頭にしない（どの節の文か、引用だけでは分からない）

0 頭にした晩も、`report-<日付>.json`・`state/sources.json`・`logs/events-*.jsonl` は failed のまま残す（レシピは直っていない）。0 頭になるのは公開する `latest.json` と `animals-<日付>.json` の `sources` だけで、次の晩もまた聞く。通知には毎晩、根拠の文とページの URL が出る（3 節）ので、人が元のページを見て確かめる。根拠の文は、レシピに足す下書き PR にもなる（下の「0 頭の文を足す案」）ので、子がいなければ merge する。**1 件でも間違いが見つかったら `night_ask.AI_ZERO` を `False` にする**（AI の読みは通知に出し続け、0 頭にはしなくなる）。
聞かない掲載元: 接続できない・5xx・遮断中・保守ページの日、入口が 401・403・404・410 の日、辿った子ページが全部 404 の日、ホスト障害の疑いの間（3-1。直した案で子を載せている掲載元にだけは聞く。その晩は「いない」と読んでも 0 頭にしない）、描画（render）するページ、レシピを読めない掲載元。
AI が「ほかのページも見たい」と答えたら、そのページを 3 つまで開いて（`night_ask.MORE_PAGES`）、もう 1 回だけ聞く。開くのは、今夜のページに本当にあるリンクのうち、同じサイトの、台帳の別の行の入口でないページだけ（リンクだけの行と断られた行は、入口の下のページも開かない）。それでも足りないと答えたら、一覧は途中までとみなす（直して載せず、0 頭にもしない）。見たいと答えたページのうち見せられなかったものがあれば、2 回目に「いない」と答えても 0 頭にしない。2 回目を聞けなかった晩は、1 回目の答えを使う。
**同じ晩に直して載せる（W006 T704。`collector/night_fix.py`）**: AI が子の一覧を書き写せた掲載元は、続けて Claude API にレシピを直させる。案を書くたびに下の確かめを機械で行い、通らなければ理由と、案を当てた結果を返して、3 回まで書き直させる。全部通った案で読めた子を、その晩の `latest.json` に足す。載せる値は、いつも直したレシピで読んだもの。AI の一覧は、その読みが正しいかを見る物差しにだけ使う。読んだ値のうち、一覧で確かめられたものだけを載せる。今のレシピのままの読み方で、一覧に無い値・一覧と違う名前や年齢や写真・一覧の値の後ろに余分な文が続く値（場所や日付に多い）を読んだときと、AI が変えた読み方の写真が同じ行の別の 1 枚だったときは、その値だけを空にする。備考と今いる場所は出さず、電話は台帳のものにする。空にした値は「気をつける所」に出る。

- 採用条件（下の表）を全部通る。警告だけなら載せて、通知に書く
- 今夜の一覧と 1 頭ずつ合う（`collector/fix_match.py`）。頭数・性別・日付・番号・種類・毛色・大きさ・場所・写真のどれかが違う（上の、値だけを空にする場合を除く）、ほかの子の値が入っている、今のレシピが読む写真・日付・番号・場所が欠けている、AI が読み方を変えた項目に、一覧に無い値か、一覧の言葉の途中だけの値（「黒白」を「白」）が入る、のどれか 1 つでも載せない。個別ページのリンクが違う子は、リンクの読み方を変えていなければ、リンクを一覧のページに替えて載せる
- 値に、ページに無い言葉（`default`・`prefix`・`sep`）を足さない
- 最後に子がいた日のページで、今のレシピが載せない子を読まない。人が外した子か、今のレシピの読み落としかは、機械には分からない。通知の番号を元のページで見て、載せてよい子なら、今のレシピを直す
- ほかの掲載元がその晩に載せている子を、読んだ子の半分を超えて読まない（隣の節を読んだ案）。半分までなら、その子だけを外して載せ、通知に書く（同じ子を、違う区分で 2 か所に出さない）
- 一覧を作ったときに無かったページをその案が開いたら、そのページも見せて一覧を作り直す（個別ページにだけ「決まりました」と書く掲載元がある）
- 0 頭の日に保存したページ（`data/last_zero/<slug>/`。AI も「いない」と読んで確かめられた晩だけ残す）で、子ではないものを読まない。保存が無ければ載せて、通知に書く
- 一覧が途中まで（字数で切れた・聞き直しても AI がほかのページも見たいと答えた・途中のページを開けなかった）の晩と、終わったと答えた子が一覧にもいる晩は、直さない
- 人だけが書く指定（0 頭の根拠・`split_names`・`id_by_management_no`・`unique_management_no`・`image_if_text`・`source_url`・電話の項目・掲載期限のように `row_filter` が子を外すのに使い、一覧とは比べられない項目）は、AI が変えても今のレシピの値に戻す。`image_if_text` の掲載元は、載せても写真は出さない
- 新しく開くのは、同じサイトのページを 60 枚まで。台帳の別の行の入口（リンクだけの行と断られた行は、その下のページも）は開かない。描画（render）はせず、form は送り直さない

使えた案は `data/ai_fix/<slug>.yaml` に残る。次の晩は AI に一覧だけを作らせ、この案を先に当てる（通れば、直しの費用はかからない。案が、今のレシピの開かないページを開く掲載元だけは、そのページも見せて一覧を作り直すので、問いが毎晩もう 1 回ある）。レシピの正本が変わったら（PR を merge した・人が直した）、この案は使わない。案は `data/proposals/` にも置くので下書き PR にもなる（同じレシピを使う掲載元がほかにもあれば、PR は作らない）。
`report-<日付>.json` と `state/sources.json` は failed か empty のまま残し、report の行に `ai_fixed`（頭数・番号・直した日・気をつける所・額）を付ける。読めた日と同じ形にするのは公開する JSON だけで、`data/last_ok/` も書き換えない（AI の読みを、次の晩の基準にしない）。載せた晩のページは `data/last_fix/<slug>/` に残し、その後に「いない」と読んだ晩に、載せた子がまだいないかを見比べる。経緯の全部は `data/repair_attempts/<日付>/<slug>-fix-<run_id>.yaml` に 30 日残る。
**違う子や違う写真を 1 件でも出したら `night_fix.AI_FIX` を `False` にして merge する**（次の収集から載せなくなり、前からの AI 修復〔下書きの案だけ〕に戻る）。その日のうちに外すなら、台帳のその行を一時的に `mode: link_only` にして merge し、本番クローンで `git pull --ff-only` をしてから `bash v2/ops/rollback.sh <今日の日付>` を流す（今日のデータから、その掲載元の子だけを外して組み直す）。台帳の行を `link_only` にすると、その掲載元を名指しで見る試験が落ちて merge できないので、同じ PR でその試験を skip にする（行を戻すときに一緒に戻す）。

聞いた晩の答えの全部は `data/repair_attempts/<日付>/<slug>-ask-<run_id>.yaml`、渡したページは `data/repair_attempts/<日付>/pages/<slug>/` に 30 日残る。質問文と答えの形は、過去の失敗 24 晩と新しい 80 ページで確かめた版なので、変えるときは確かめ直す（試験が指紋で止める）。直すときの決まり（`collector/fix_rules.md`）も同じ。
AI に使う時間は、問いと直しと修復を合わせて 1 晩 30 分まで（`run.AI_NIGHT_S`）。1 回は、問いが 10 分（`night_ask.TIMEOUT_S`）、直しと修復が 15 分（`claude_fallback.TIMEOUT_S`）までで、残りがそれより短ければ始めない。間に合わなかった掲載元は「今夜の AI の時間を使い切った」と出て、読めないままなら次の晩に聞く。
**0 頭と読めた晩にも聞く（`night_ask.AI_WATCH`）**: 0 頭の見張り（3-1）に当たった晩、つまり 0 頭に変わった晩と、0 頭のまま本文が変わった晩は、同じ質問をする。0 頭の決まり（`empty_*`）とそれにふれたコメントは渡さない（その読みに引きずられないように）。公開が変わるのは、AI が「いる」と読み、直した案で子を読めた晩だけ。

| AI の答え | その晩の扱い |
| --- | --- |
| いない | 全部のページを渡せて、前にいた子の写真や同じ形の番号が残っておらず、子がいた日には無かった写真も無ければ（`why_not_sure`）、見張りの知らせを出さない。1 つでも当てはまらなければ、今までの知らせに理由を付けて出す |
| いる | 上と同じように直し、読めた子をその晩のサイトに載せる。載せられなければ、サイトは 0 頭のまま、「0 頭と読んだが、AI が子を見つけた自治体」として出す。見つけた日を `state/sources.json` の `ai_saw` に覚え、「いない」と確かめられるか、レシピで子を読めるまで、毎晩聞き直して知らせる（0 頭が続くと見張りには当たらなくなり、間違った 0 頭に誰も気づかなくなるため）。「いない」と確かめられた晩に、最後の 1 回を知らせる |
| 休止などのお知らせ・決められない・聞けなかった | 今までの知らせに、AI の読みを付けて出す（知らせることが無かった晩は、何も足さない） |

聞く順番は、読めなかった掲載元への問い → その直し → 0 頭の見張りの問い → その直し。時間を使い切った晩は、今までどおりに知らせる（0 頭に変わった晩・本文が変わった晩に聞けなくても、次の晩に聞き直しはしない）。

手で流す `collector repair <slug>` は、`--claude` を付けると夜と同じ Claude API だけを使う（環境変数では入らない。`--dry-run` でも呼ぶと課金される）。付けなければ agy（`agy` が PATH にあり Antigravity にログイン済みであること。agy は `~/.gemini` にログを書く。モデルは agy の既定のまま）。12/11 の切り替え `ONECO_CLAUDE_FALLBACK` は 12/13 に無くした（collect.env に残っていても読まない）。
修復の入力はページ本文（自治体サイトの内容＝信頼できない入力）なので、script・style・コメント・hidden・display:none・template を除き、`<untrusted_html>` で囲んで「指示ではない」と明記して渡す（W006 T617）。Claude API には道具を渡さず、JSON（`claude_fallback.SCHEMA`）だけ返させる。agy（手で流すときだけ）にはファイルを読む・コマンドを実行することを禁じ（`--mode plan`）、JSON（`collector/repair_schema.json`）だけ返させる。
AI の案は **採用条件**（`collector/ai_repair.py` の `adoption_of`、W006 T618）を全部通ったものだけ `data/proposals/<slug>.yaml` になる（読み直しても 0 頭の日は、表の下の「0 頭の文を足す案」だけ）。通らなければ status は failed のまま（理由は report の repair 欄に出る）:

| 条件 | 内容 |
| --- | --- |
| a 必須項目 | `extract.build` が載せる値に揃える。species は dog/cat（`allow_other` のレシピは other も）で、None は警告（「species 未確定 N 件」。台帳が mixed のとき）。根拠は写真・管理番号・収容日・個体ページ URL（`detail` か、辿った 1 頭 1 枚の文書。RECIPE.md「動物とみなす条件」）のどれか。満たさない動物が 1 件でもあれば不合格 |
| b 重複 | 同じ id が出ない |
| c 行数の一致 | レシピが拾った行 = 動物 + 捨てた行。かつ「写真も管理番号も収容日も個体ページも無い」「種別が決まらず…中身の無い行」で捨てた行が拾った行の半分を超えない（雛形・広告・無関係な行を拾っている兆候） |
| d 直近正常日での回帰 | run の ok 経路が `data/last_ok/<slug>/` に入口 HTML と辿った文書（PDF はバイト列のまま）をその日の頭数（`index.json` の `count`）と一緒に 1 世代だけ保存する（1 文書 2MB・1 世代 10MB・60 文書を超える、または render を使った run は保存せず前世代を残す。置換は `.old-<slug>` へ退避してから行い、run の開始時に `.tmp-*`・`.old-*` の残骸を片付ける）。新レシピをこの保存 HTML に当て、頭数が基準（保存した `count`、無ければ `state/sources.json` の `last_ok_count`）± max(2 頭、50%)（両端を含む・下限 0）に入ること。保存か基準が無い slug は飛ばし、ヘッダに「回帰未確認」と書く |
| e 今日の HTML | `data/proposals/<slug>.today.html` に案と並べて保存する（期待値は assert しない） |
| v1 見出しの語が値に入る | location・kept_at・breed・color・sex・size の値が、見出しの語（収容日・収容場所・種類・毛色・性別・体格・特徴・状況 など。`HEADING_WORDS`）そのもの、またはその語＋区切り（空白・コロン）で始まる。途中に出る語は当てない。note・age は自由文なので見ない（W006 T634。豊田 #76 の型） |
| v2 収容日以外に日付が入る | 同じ 5 項目に「N月N日」や和暦・西暦の年月日が入る。住所の番地（2-15-20）は当てない（広島 #84 の型） |
| v3 現行の指定を消す・狭める | 現行レシピの location・写真（image の selector・exclude 等）・steps（種類と skip_errors）、除外の指定（row_filter の text_lacks・field_lacks。text_has_any 等を丸ごと消すのも）、掲載期限の指定（名前か label に期限を持つ項目、row_filter の期限の語）を、新レシピが消すか減らしていたら不合格。広げる変更（語を足す）は止めない（川口 #64・福山 #69 の型） |
| v4 旧新レシピを保存ページに当てる | `data/last_ok/<slug>/` と、`tests/fixtures` の名前に slug が入る入口 HTML（最大 12 件）に、旧レシピと新レシピを当てる。旧レシピが読めた（1 頭以上・v1・v2 に当たらない）保存ページで、旧レシピで載っていた子が載らない・ID が変わる・埋まっていた項目が空になる・値が変わるなら不合格。旧レシピが読めない保存ページは数えない。比べられたのが 0 件なら「半自動の対象外」と書く（draft のまま人が見る） |
| AI が足した器の指定 | 採用条件の前に、旧レシピに無い（または違う）`empty_absent`・`empty_selector`・`empty_container` を無条件に取り除く。器の指定は人だけが書く。外したことは警告に出る（`empty_text` の文言は対象外） |

**d は誤採用を止めない。止めるのは人の目（PR の差分）。** 保存 HTML で 0 頭（旧構造に当たらない・保存に無い URL を辿った）のときは不合格にせず、「回帰 NG（旧構造の可能性）」に「今日の HTML の頭数 N・前回 ok M 頭」を添える。N が M の ± max(2, 50%) から外れるなら「回帰 NG（強）」と一段強く書く。保存 HTML で 1 頭以上取れて範囲外のときだけ不合格。
合否と警告は案の 2 行目 `# 採用条件:` と PR 本文に載る。

**0 頭の文を足す案（W006 T671・T704。`collector/empty_proposal.py`）**: AI が「いない」と読み、確かめを通って 0 頭にした晩は、根拠になった文を今のレシピの `empty_text` に足した案を置く（`night_fix.leave_zero_text`。AI はもう 1 度呼ばない）。merge すれば、次の晩からレシピだけで 0 頭と読める。引用が文の一部だけで「いない」と言い切れないとき（「おりません」など）、同じレシピを使う掲載元がほかにもあるとき、前に PR にしたのと同じ案のとき（`data/proposals/done/` を見る）は置かない。置けなかった理由は、通知の行の後ろに出る。手で流す `collector repair` でも、AI の案で読み直して 0 頭だった日は、AI のレシピを使わず、AI が `empty_text` に足した文だけで同じことをする。足すのは、次の 2 つを満たす文だけ。

1. 今のレシピで辿った今日の文書（本文と img の alt）に出ていて、足すと 0 頭と確定できる
2. 子がいた直近の日に保存したページ（`data/last_ok/<slug>/` の全部の文書。AI が直した案で載せた晩が最後なら `data/last_fix/<slug>/`。1 つのレシピを使う掲載元が複数あれば、その全部）に出ていない

1〜9 の数字を含む文（日付・頭数）、数字で始まる文、連絡先に見えるものが入った文は足さない。節や一覧ごとに 0 頭の文を見る掲載元（`empty_text_all`・`empty_text_each`・`empty_text_entries`）は案にしない。文を足さずに 0 頭と確定した案（全行除外）も今までどおり捨てる。一度も保存が無い掲載元は案にし、PR の本文に「子がいた日のページでは確かめていない」と出す。保存があるのに読めない日は案にしない。
案の 2 行目は `# 0 頭の文:`（足した文と根拠の JSON）。PR の差分は足す文の行だけになる。**この検査は、休止や点検のお知らせと、別の区分の 0 頭の文を見分けない。見分けるのは人の目**（PR の本文に、足す文と前後の文、元のページの URL が出る）。
`collector propose` は PR にする直前に、その slug の最新の status（`data/report-*.json` の最新）を見る。ok か empty に戻っていたら案は古いので PR にせず `data/proposals/stale/` へ移す（W006 T634 v8）。案を書いた後に main のレシピが変わっていたとき（人の直しを消す差分になる）と、0 頭の文を足す案が待っている間に AI が子を見つけたときも同じ。
レシピの正本が変わるのは、**差分を元のページと見比べて PR を merge したときだけ**（自動 merge はしない。2026-12-30 運営者の決定で、はじめの 2 週間は 1 件ずつ見る。7 割以上がそのまま使えて間違いが 0 件なら、自動にする）。PR が開いたまま新しい案ができたら、main から作り直して差し替える。0 頭の文を足す PR と普通の案の PR は、互いに差し替えない。人がコミットを足したブランチと、draft を外した PR には触らない（merge に進めた PR の中身を、見ていない案に替えない）。人のコミットが残るブランチは、PR を閉じた後も上書きせず、新しい案を PR にできないことを毎晩知らせる。要らなくなったら、そのブランチを消す。**PR の本文は書き直されるので、気づいたことはコメントに書く。** PR は作業用 clone（`ONECO_REPAIR_CLONE`、既定 `<v2>/../.repair-clone`）から作るので、`git` と `gh` が要る。

資格情報は自動 PR 専用のトークンに限定する（W006 T622）。個人の `gh auth login`（repo・workflow 等の広い scope）や macOS の osxkeychain に入っている個人の資格情報は使わない:
1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token。Repository access は **Only select repositories → 9mak/oneco** だけ、Permissions は **Contents: Read and write** と **Pull requests: Read and write** の 2 つだけ（Metadata は自動で Read）。期限は 90 日（切れたら同じ手順で再発行）
2. Keychain に入れる: `security add-generic-password -a "$USER" -s oneco-repair-github-token -w`（値はプロンプトで）
3. `collect.env` に `ONECO_GITHUB_TOKEN=$(security find-generic-password -a "$USER" -s oneco-repair-github-token -w)` を書く（collect.env は bash が `.` で読むので `$(…)` が使える。VPS は Keychain が無いので値を直書きし `chmod 600`）
`ONECO_GITHUB_TOKEN` があるときだけ、`propose` はネットワークに出る git（clone / fetch / push）を環境変数から読む専用の credential helper で動かし（トークンは argv に出さない）、`gh` には `GH_TOKEN` として渡す。無ければ従来どおり（ログイン済みの gh と osxkeychain）。1 回の実行で作る PR は最大 5 件。`DISCORD_WEBHOOK_URL` があれば PR ごとに 1 行送る。

### 1-6. 手動で済ませたこと・残っていること（2026-11-18 時点）

| 項目 | やること | 反映先 |
| --- | --- | --- |
| 独自ドメイン | 済み（2026-11-08）。oneco.pet を Cloudflare Registrar で取得し（9mak.0x13 のアカウント、1 年・自動更新、期限 2027-11-08）、Worker oneco の Domains に Custom Domain として付けた。登録者メールの確認リンク（ICANN）を取得から 15 日以内に踏まないとドメインが止まる | `site/config.json` の `base_url`、`ops/wrangler.jsonc` の `routes`、`v2-deadman.yml` の `SITE`（W006 T073） |
| アフィリエイト | A8 の 2 件（モグワン・ONEKOSAMA OINUSAMA）を 2026-11-07 から掲載。審査中の 2 件（このこのごはん・GRANDS キャットフード）は提携が完了したら足す。A8 の管理画面の「広告掲載URL管理」への掲載 URL の提出は未（T629） | `site/config.json` の `affiliate` に `{"title","url","note","species","beacon"}` を入れる（species は dog か cat かその一覧で、省略するとどの子にも出す。beacon は A8 の広告コードの計測用画像の URL で省略可）。その子に出す広告が無いページには枠も PR 表示も出ない。自治体が広告を断った掲載元は、台帳の行に `no_ads: true` を書く（その掲載元の子のページだけ、枠も PR 表示も出ない。奈良県。2026-12-28）。A8 は掲載後に管理画面の「広告掲載URL管理」から掲載 URL を提出する |
| 死活監視 | 不要（GitHub Actions の `v2-deadman.yml` が公開サイトの日付を毎朝見る。1-4） | Actions で v2 deadman が緑であること |
| 検索と計測 | 済み（2026-11-08）。Search Console にドメインプロパティ oneco.pet（9mak.0x13。所有確認は Cloudflare DNS の TXT `google-site-verification=…`。消すと確認が外れる）を作り、`https://oneco.pet/sitemap.xml` を送信。GA4 は旧サイトのプロパティ oneco（properties/541319394、測定 ID G-KEE66C1E8B）を使い回し、ストリーム oneco-web の URL を oneco.pet に変えた | `site/config.json` の `ga4_id`（全ページの head に gtag.js、about に「アクセス解析」の節。空にすると両方消える）。旧 URL（workers.dev）でも同じタグが動き、Cookie はホストごとに別なので両方を見た人は 2 人に数えられる。GA4 のレポートは「ホスト名」で oneco.pet に絞って見る（旧 URL の分は自治体の担当者の閲覧が多い） |
| 自動修復用の GitHub トークン | 未（T622）。1-5 の手順でトークンを発行して Keychain に入れ、`collect.env` の 1 行を有効にする。期限は 90 日 | `~/.config/oneco/collect.env` の `ONECO_GITHUB_TOKEN`。無い間は、ログイン済みの gh の資格情報で draft PR を作る |
| 依存の版 | `requirements.txt` を変えたら、本番クローンはターミナルで `bash v2/ops/macos/install.sh` を入れ直す（夜間の収集は依存を入れ直さない） | `~/oneco-collect/.venv` |
| 本番クローンの登録 | ターミナルで `bash v2/ops/macos/install.sh`（1-2a。`~/oneco-collect` を作って launchd の登録を入れ替える）→ `launchctl kickstart -k gui/$(id -u)/com.oneco.collect` で 1 回動かす | `~/oneco-collect/v2/logs/collect-<日付>.log` が毎日できること、サイトの日付が更新されること |

## 2. 毎日自動で起きること

`ops/collect.sh`（Mac の launchd なら JST 0:05 に `ops/macos/collect-launchd.sh` が `git pull --ff-only origin main` で本番クローンを更新してから呼ぶ、VPS なら `oneco-collect.timer` で 0:00）:

1. `collector run` — 台帳（`registry/sources.yaml`）の `enabled: true` のページを 1 秒間隔で全部読み、`data/animals-<日付>.json` `data/latest.json` `data/report-<日付>.json` `data/manifest-<日付>.json` を書く（`data/.tmp-<run_id>/` に全部書いて検査してから置き換える。検査に落ちたら何も置き換えない）
   - 二重起動は `state/collect.lock`（flock）で防ぐ。取れなければ run は exit 3 で何もせず終わる
   - 全ページを読み終えてから、読めなかったもの（`failed`・`ambiguous_empty`。接続系エラー・遮断中などを除く）は、`ONECO_AI_REPAIR=1` なら Claude API に「いま載せるべき子がいるか」を 1 回ずつ聞く（1-5。W006 T704）。「いない」と確かめられたものは、その晩の公開だけ 0 頭にする
   - AI が「いる」と読んだものは、続けて Claude API にレシピを直させ（3 回まで）、確かめを通った案で読めた子を、その晩の公開データに足す（1-5 の「同じ晩に直して載せる」。`night_fix.AI_FIX`）
   - 一覧を使えない晩（途中まで・答えが食い違う）、描画（render）する掲載元、`night_fix.AI_FIX` を `False` にしている間は、直して載せない。代わりに、`status: failed` のうち AI が「いる」と読んだもの（描画する掲載元は聞かずに）に、**続けて 1 回だけ** Claude API にレシピ案を書かせる（1-5。agy は呼ばない）。返った YAML は strict schema（`collector/recipe_schema.py`）で検査してから試し、1 頭以上取れて採用条件を通るか、0 頭の文を足す案の検査（1-5）を通ったら **案として `data/proposals/<slug>.yaml` に保存する（`recipes/<slug>.yaml` は書き換えない。W006 T614）**。status は failed のまま。新レシピで同じ id が 2 回以上出るものは案にしない（重複）
   - AI 修復の試行は、不採用も含めて **run ごとに** `data/repair_attempts/<日付>/<slug>-<run_id>.yaml`（W006 T633）に残る。AI が返した YAML と note、新レシピの結果（頭数・行数・捨てた行の先頭 3 行・0 頭の根拠の種類 `empty_evidence` と当たった文言 `empty_matched`）、どの段まで進んだか（`reached`: entry → answered → ran）、エラーが入る。入口の HTML（PDF なら .pdf）も同じ名前で並ぶので、同じ日に 2 回走っても上書きしない。人の直しと突き合わせて「AI の 0 頭の文言は正しかったか」を後から測る材料。`data/` は git 管理外で、日付ディレクトリは run の開始時に 30 日より前のものを消す（ログと同じ日数）。記録を書けなくても収集は続く
2. `collector notify` — report に読めない自治体（failed）が 1 件でもある日は毎日 Discord に送る（ほか、AI 修復の隔離などがあるとき）。1 通に入らない日は、行の切れ目で最大 5 通に分ける。平常時は何も送らない
   - `collector propose`（`ONECO_AI_REPAIR=1` のときだけ）— `data/proposals/*.yaml` のうち `recipes/` と中身が違うものを、作業用 clone から `repair/<slug>` ブランチ（日付なし）の **draft PR** にする（最大 5 件）。同じ slug の open な PR があれば、新しい案に差し替える（1-5）。close した PR は、AI がまた違う案を書くと、同名ブランチを上書きしてまた draft PR が出ることがある（止めたいなら `enabled: false` か `link_only` にする）。PR にした案は `data/proposals/done/` へ移す。PR の中身は `diff` を見て、採るなら **merge**（翌日の収集から本番に入る）、採らないなら close。`propose` も cron も merge はしない（はじめの 2 週間は Claude が 1 件ずつ見て merge する。1-5）
3. `site/build.py` — `data/latest.json` から `site/dist/` を作る
4. `wrangler deploy`（`ops/wrangler.jsonc`）— `site/dist/` を Cloudflare Workers の静的アセットへ
5. **月曜（JST）だけ** `collector discover --notify` — 環境省リンク集と台帳の差分のうち、確認済み一覧（`registry/discover_known.yaml`）に無いもの（新しく増えた・消えた自治体）があるときだけ Discord に 1 通（4 節）。成否は「全部成功」に数えない（失敗しても rc・healthcheck・「失敗した工程」通知に影響しない）
   - **毎月最初の月曜（JST の月曜かつ 1〜7 日）だけ**、その後に `collector discover --pages --notify`（4 節の「ページ単位」）。同じく成否は数えない
6. 全部成功したら `HEALTHCHECK_URL` へ ping
7. 収集と公開が終わった後に `ops/audit_empty.py --notify`（W006 T631）。0 頭の根拠（`empty_text`・`empty_text_all`・`empty_text_each`・`empty_selector`・`empty_absent`）が、**子がいた日の保存ページ**（`data/last_ok/<slug>/`。今のレシピで 1 頭以上取れるもの）にも成立する slug を探す。empty は ok と同じ扱いで通知も AI 修復も止まるので、そういう slug は行の読み方が崩れた日に通知なしで「本日は 0 頭」と出る。当たる slug の集合が前回（`data/audit_empty_state.json`）と変わった日に Discord に 1 通。同じ顔ぶれが続く間も、月曜（JST）だけは 1 件以上当たっていればもう 1 通（「月曜の再通知」。同じ日は 1 通まで。`audit_empty_state.json` の `notified` に最後に送った日を持つ。W006 T656）。送れなかった日は記録せず翌日また送る。失敗しても収集全体の成否・healthcheck には数えない。手で見るときは `PYTHONPATH=v2 python v2/ops/audit_empty.py --data v2/data [--slug 接頭辞] [--json]`（出力: slug・根拠の種類・当たった文言か要素・当たった文書の URL・出現回数）。render の slug は保存ページが無く、保存に無い URL を辿る slug（移転直後など）は当てられないので、どちらも対象外（件数は標準エラーに出る）。直し方は RECIPE.md「空のとき」の `empty_text_all`

途中で失敗しても止まらない。収集が全滅した日でも `data/latest.json` は前日のものが残っているので、サイトは「昨日のまま」出続ける（落ちない）。

## 3. 通知が来た日の見方

Discord の文面はこの形:

```
読めなかった自治体 2 件
- 徳島県動物愛護管理センター（譲渡犬）: follow: 'iframe#animalFrame@src' が見つからない (https://…)（AI 修復に失敗: 新レシピでも 0 頭（行 3・捨てた 3））
- 佐賀県（保護犬猫）: HTTP 404: https://…
（公開 2689 頭・成功 443 ページ）
```

| 行 | 意味 | やること |
| --- | --- | --- |
| `新たに読めなくなった自治体 N 件` | その自治体の子はサイトに出ていない（前日分も載せない。読めないので AI が直して載せていた自治体も、載せられなくなった晩はここに出る。情報源の一覧に「自治体のページをご確認ください」と出る）。読めない自治体が 1 件でもある日は、同じ顔ぶれの 2 日目以降も毎日来る | 1 日目は放置でよい（自治体側の一時障害が多い）。サイトの情報源の一覧で数日続いていれば下の手順 |
| `HTTP 404` / `HTTP 5xx` / `ConnectError` | ページ自体が無い・落ちている | ブラウザで URL を開く。移転していれば台帳の `url` を直す。掲載をやめたなら `mode: link_only` か `enabled: false` |
| `robots.txt により拒否` | 自治体が bot を断っている | 読まない。`enabled: false` にして、必要なら電話で確認 |
| `follow: '…' が見つからない` / `0 頭で empty_text も無い` | ページ構造が変わった。AI 修復も失敗している | セッションで「読めなくなった自治体を直して」と頼む（Claude が実ページと保存ページで原因を確かめ、テスト → レビュー → PR → merge まで行う。例: #122・#133）。手で見るなら本番クローンで `cd ~/oneco-collect/v2 && ../.venv/bin/python -m collector show <slug>`・`collector fetch <url> --selectors`・`collector repair <slug> --show`（AI に案を書かせる）を回し、`recipes/<slug>.yaml` を直す（書き方は `docs/RECIPE.md`）。本当に 0 頭の日で書き方が新しいだけのことが多い（2026-11-06〜18 の 25 件中 12 件） |
| `計算が 60 秒で終わらない` | レシピの正規表現か CSS が、その日のページの文では終わらなくなった。線の極端に多い PDF でも出る。その自治体だけを読めなかったことにして、先へ進んでいる（`recipe.CPU_S`。ページを待つ時間と描画は数えない。W006 T704） | レシピの式を、繰り返しの中に繰り返しがある形（`(?:\S+\s*)+?` など）から、1 つの繰り返しに直す |
| `AI が「いない」と読んで 0 頭にした自治体 N 件` | 読めなかったが、AI が「載せるべき子はいない」と読み、確かめ（1-5）も通ったので、サイトには 0 頭と出した。レシピは直っていないので、直すまで毎晩出る | 行の URL を開き、子がいないことと、「」の文が 0 頭の意味であることを見る。合っていれば、その文を足す下書き PR（別に 1 通届く）を merge する。`下書きは作れなかった` と出た行は、理由を見て、手でレシピの `empty_text` に足す。**子がいたら `night_ask.AI_ZERO` を `False` にして merge し**（次の収集から 0 頭にしなくなる）、レシピを直す |
| `AI が直して公開データに入れた自治体 N 件` | 読めなかったか 0 頭と読んだが、AI がレシピを直し、読めた子をサイトに載せた（1-5）。レシピの正本はまだ直っていないので、下書き PR を merge するまで毎晩出る。回線断とみなしてサイトを前日のままにした晩は、「AI が直した自治体 N 件（まだサイトに出ていない）」と出る | 行の URL を開き、頭数・番号・写真が合っているかを見る。`気をつける所:` は機械が確かめきれなかったこと。合っていれば、下書き PR を見て merge する。下書き PR が無い自治体（ほかの自治体と同じレシピを使う）は、`data/ai_fix/<slug>.yaml` を見て、人がレシピを直す。**違う子や違う写真が出ていたら `night_fix.AI_FIX` を `False` にして merge し**、レシピを直す（その日のうちに外す手順は 1-5） |
| `（AI の読み: N 件いる）` | 子がいるのにレシピで読めていない。続けて、直せなかった理由（`AI は直せなかった: …`）か、直さなかった理由（`この一覧では確かめられないので載せない: …`）が出る | 上の `follow: …` と同じ手順でレシピを直す |
| `（3 晩直せなかったので、…AI に直させない）` | 3 晩試して、確かめを通る案が書けなかった。子がいるかは毎晩聞き続ける | 人がレシピを直す（直せば、また AI に直させるようになる） |
| `（AI の読み: いない「…」。0 頭にしなかった理由: …）` | AI は「いない」と読んだが、確かめのどれかを通らなかったので「読めなかった」のままにした | 元のページを見る。本当に 0 頭なら、0 頭の文をレシピの `empty_text` に足す |
| `（AI の読み: 休止などのお知らせ。…）`・`（AI の読み: 決められない。…）`・`（AI に聞けなかった: …）` | 理由の文のとおり。サイトでは「読めませんでした」のまま | 元のページを見る。鍵やクレジットの話なら 7 節 |
| `（AI がレシピ案を書いた（N 頭・data/proposals/<slug>.yaml））` | 読めなかった行に付く。案は書かれただけで `recipes/` は元のまま | 案の中身を見て、妥当なら `recipes/<slug>.yaml` に反映して commit。取り方が変（写真が広告、頭数が異常）なら捨てて人が直す |
| `（AI が 0 頭の文の案を書いた（「…」を足す。下書き PR で確かめる）…）` | 0 頭の書き方が変わったと AI が読んだ。下書き PR の知らせが別に 1 通届く | PR の本文で文と前後を読み、元のページに子がいないことを確かめて merge。休止・点検のお知らせや別の区分の文なら close |
| `（AI 修復はしない（同じページの案をもう書いた…））` | 前の晩までに書いた案が、まだ本番に入っていない（PR が開いたままか、close した） | PR を見る。close したなら人が直す |
| `読めるようになった自治体 N 件` | 前日まで読めなかった自治体が読めた | 何もしない |
| `0 頭と読んだが、AI が子を見つけた自治体 N 件` | レシピは 0 頭と読んだが、AI は載せるべき子がいると読み（1-5）、直した案でも載せられなかった。サイトは 0 頭のまま。前の晩まで AI が直して載せていた自治体なら、行に「前の晩まで載せていた子が、今夜は載っていない」と 1 回だけ出る。子が見えているのに 0 頭と出ている可能性が高い。直すまで毎晩出る | 行の URL を開く。子がいれば、すぐにレシピを直す。AI の読み違い（載せないと決めた区分の子など）なら、載せない理由をレシピのコメントに書く（AI はコメントも読む。ただし「0 頭」「ゼロ」「いません」「おりません」「ありません」「empty」にふれた行は渡さないので、その言葉は使わない） |
| `0 頭に変わったが、前にいた子の番号か写真がページに残っている自治体 N 件` | 前に読めた日には子がいて、今夜 0 頭に変わった自治体のうち、その子の管理番号（番号が使えない子は写真のファイル名）が今夜のページに残っているもの。子がいるのに読めていない可能性がある。変わった晩にだけ出る（同じ日に収集し直すと、もう 1 回出る）。AI も「いない」と読んで確かめられた晩は出ない。出た晩は、行の後ろに AI の読みが付く | 元のページを開く。子がまだ載っていれば `collector show <slug>` で確かめて、レシピを直す。次のどれかなら正しい 0 頭なので、何もしない: 「飼い主さんが見つかりました」「譲渡されました」の表示に変わった、空の枠や更新履歴に番号や写真だけが残っている、載せないと決めてレシピで外した |
| `引き続き読めない N 件` | 前日も読めなかった自治体。件数の下に名前と理由を 1 行ずつ出す | 数日続いていれば上の手順。何もしなくてよい日もある |
| `（公開 N 頭・成功 M ページ）` | その日の全体 | 前日と大きく違えば異常。`data/report-<日付>.json` を見る |
| `失敗した工程 -> build deploy` | collect.sh の工程（run の落ち・build・deploy）が失敗した。読めないページの話ではない | `logs/collect-<日付>.log` の `-- <工程>: 失敗` の直前を見る。deploy なら `npx wrangler whoami`（OAuth 切れ）、build なら `data/latest.json` の有無 |
| `収集を起動できなかった (exit 126)` | launchd の bash が collect.sh を実行できない（保護フォルダの下・パス違い） | ターミナルで `bash v2/ops/macos/install.sh` を入れ直す |
| `環境省リンク集に新しい自治体 N 件` / `リンク集から消えた N 件`（月曜だけ） | 環境省リンク集と台帳の差分が、確認済み一覧に無い形で増減した | セッションで「差分を台帳に足して」と依頼する（4 節） |
| `環境省リンク集を読めなかった`（月曜だけ） | リンク集が取れない、またはリンクが極端に少ない（ページの形が変わった）。日次収集とは無関係でサイトはふだんどおり | 1 回なら放置でよい。翌週も来たら `collector discover` を手で回し、URL の移転なら `collector/discover.py` の `ENV_URL`、形の変化なら読み方を直す |

通知が来ない日 = 読めない自治体が 1 件も無く、ほかに知らせることも無い日（ただし収集サーバー自体が動かなかった日も通知は来ない。サイトの日付が 2 日以上古ければ疑う）。Discord に「oneco 夜間収集が今日は走っていません」（Actions の v2 deadman）が来たら収集サーバー自体を見る。Mac なら `launchctl print gui/$(id -u)/com.oneco.collect` の last exit code と `~/oneco-collect/v2/logs/launchd.log`、VPS なら `systemctl status oneco-collect.timer`、`journalctl -u oneco-collect --since yesterday`。

### 3-1. 状態・通知の dedup・ホスト遮断・据え置き（W006）

- 状態は `v2/state/sources.json`（git 管理外）。slug ごとに `last_ok`・`last_ok_count`・`consecutive_failures`（日数）・`first_failed`・`last_status`・`prev_status`・`ai_saw`（0 頭と読んだのに AI が子を見つけた日）・`ai_fixed`（AI が直した案で最後に載せた日）・`prev_fixed`（前の晩がその日だったか）、ホストごとに `breaker`・`repair_hosts`、slug ごとに AI 修復の試行（下書きだけの修復が `repair`、同じ晩に直して載せるほうが `fix`）。壊れていたら警告して空から始まる（消してよい）
- 通知は読めない自治体（今日 failed/ambiguous_empty）が 1 件でもある日は毎日送る（POLICY.md 方針 25。同じ顔ぶれでも送る）。AI が「いない」と読んで 0 頭にした自治体（report の `ai_zero`）と、AI が直して載せた自治体（`ai_fixed`）は、下の 3 つに入れず別の一覧に出す。0 頭と読んだが AI が子を見つけた自治体（`ai_saw`）は、「読めるようになった」に入れない。新たに読めなくなった（前日は違う・記録なし・前日は AI が直して載せていた）・読めるようになった（前日 failed/ambiguous_empty で今日 ok/empty）・引き続き読めない（前日も今日も）に分け、どれも名前を一覧に出す。読めない自治体が 1 件も無く、読めるようになったものなどほかに知らせることも無い日は送らない。回線断の日は必ず送る。`collector notify` は state を読むだけで書かない（`--dry-run` は文面を出すだけ）
- **empty の見張り（W006 T632。`collector/empty_watch.py`）**: empty（0 頭と確定した日）は ok と同じ扱いで通知も AI 修復も止まるので、行の読み方が崩れて子がいるのに empty が続いても誰も気づかない。そこで 0 頭の根拠が成立した文書の本文（`script`・`style`・`header`・`nav`・`aside`・`footer` を除き、`main` や `#contents` があればその中。数字は全部 0 に揃える）の指紋を `state/sources.json` の `sources[slug].empty_watch`（`fp`・`chars`・`date`・`ref`＝前回の基準）に持つ。前日も empty で、今日も empty なのに指紋が変わった日に、通知へ「0 頭のまま本文が変わった自治体」を 1 回だけ足す（変わった後の指紋が新しい基準になるので、同じ崩れ方が続いても翌日は送らない）。元のページを見て、子がいるのに読めていなければ `collector show <slug>` で確かめて、レシピを直す。見張りだけでは公開データは変えない。基準は ok の日に忘れ、failed の日は触らず、failed 明けの empty は基準の取り直し（通知しない）。render の slug も、その run で描画したページから作る（last_ok は要らない）。指紋が変わった晩は AI にも聞き、「いない」と確かめられたら知らせず、「いる」なら直して載せる（T704。1-5）。見張りを入れて最初の 7 日（`empty_watch.QUIET_DAYS`。`state` の `empty_watch_since` から数える）は通知せず、events の `empty_fp`（毎日の指紋）・`empty_changed`（変わった日）に残すだけ。誤報の率はこの events から数える: `grep -h empty_changed logs/events-*.jsonl`
- **0 頭に変わった晩の見張り（W006 T669。`collector/empty_watch.py` の `still_listed`）**: 上の見張りは 0 頭が続く日どうしを比べるので、子がいた日から 0 頭に変わった晩は見ない。その晩は、`report-<日付>.json` をさかのぼって最後に読めた日（読めなかった日・収集が飛んだ日は飛ばす）の子を `animals-<日付>.json` から取り、管理番号が今夜読んだページ（一覧・辿ったページ・PDF の本文と、画像の alt）に残っているかを見る。番号が無い子と、番号が 1〜2 桁の数字だけか数字を含まない子は、写真のファイル名（`img` と `a` の URL）で見る。残っていれば report の `still_listed`（`from`＝前に読めた日・`count`＝その日の頭数・`found`＝残っている番号か写真の名前）に書き、通知に 1 回だけ出す。この見張りだけでは status も公開データも変えない。変わった晩は、残っていてもいなくても AI に聞き、「いない」と確かめられたら知らせず、「いる」なら直して載せる（T704。1-5）。番号も写真も無い子しかいない掲載元は AI の読みだけが頼りで、一部の子だけが消えた日は見ない。誤報の率は report から数える: `grep -l still_listed data/report-*.json`
- 回線断: 接続系エラー（dns/connect/tls/timeout）の failed が、異なるホスト 3 つ以上かつ試行数の 10% 以上の日だけ。`latest.json` と `manifest-latest.json` を据え置く（`animals-<日付>.json` は書く）。parser や HTTP エラーが多くても据え置かない
- ホスト遮断: 同一ホストで接続系エラーか 5xx が 3 件連続したら、その run の残りの同ホストは取りに行かず failed（「ホスト遮断中」）。`state/sources.json` の `breaker` に残り、翌日は同ホストの最初の 1 slug だけ試す。成功で閉じる。手で閉じるには該当ホストの項目を `breaker` から消す
- **AI 修復を呼ばない日（W006 T635。`collector/repair_gate.py`）**: 読めなかった slug の AI 修復は、全 slug を読み終えてから、AI が「いる」と読んだもの（1-5。W006 T704）のうち、次のどれにも当たらないものにだけ呼ぶ。隔離中と案を出した後の slug にも、「いま載せるべき子がいるか」は毎晩聞く。呼ばなかった理由は report の `repair` 欄・events の `repair_skip`・`data/repair_attempts/`（`called: false`）に残る。公開データと採用条件は変えない。同じ晩に直して載せるほう（1-5）も同じ決まりで止め、前の晩に使えた案だけは、止めている間も当てる。
  - ホスト障害の疑い（`host_suspect`）: 同じホストで同じ日に 2 slug 以上が新たに読めなくなった（前日は読めていた or 記録なし）。そのホストの slug は、疑いの slug のどれかが読めるようになるか、疑いを立てて 7 日たつまで呼ばない（後から同じホストで崩れた slug も、7 日の間は呼ばない。`state/sources.json` の `repair_hosts`）。CMS の作り替えで同じホストの 2 slug が同時に崩れた日も呼ばれないので、人が `collector repair <slug> --show` を手で回す
  - 1 日 1 回（`once_a_day`）: 同じ slug は 1 日 1 回まで（手で収集し直した日も）
  - 隔離（`quarantined`）: 失敗の指紋（error_info の kind・status と入口ページ本文の sha256）が同じまま 3 回試して直らなければ隔離し、呼ばない。隔離した日だけ Discord に「AI 修復を隔離した自治体」と出る。解除: 入口ページの本文が変わった、その掲載元のレシピが変わった（W006 T671）、AI 修復に関わるコード（`ai_repair.py` `empty_proposal.py` `extract.py` `recipe.py` `recipe_schema.py` `fetch.py` `repair_schema.json` `night_ask.py` `night_fix.py` `fix_match.py` `fix_rules.md`）か `docs/RECIPE.md` が変わった、読めるようになった。AI が答えなかった日（鍵が無い・クレジット切れ・受け付けで断られた・通信が切れた）と、案を書けた日は 3 回に数えない。Claude API の答えが返った（課金された）のに案にならなかった日（断られた・上限で切れた・JSON でない・新レシピが検査に通らない）は数える（直せないページに毎晩払い続けない。2026-12-13）。ただし入口ページの本文が毎日変わるページ（日付やカウンタが入る）は指紋が毎日変わるので隔離にならず、直せないまま毎晩呼ぶことがある（クレジットが尽きるまで続く。通知の行の額で気づける）。同じ晩に直して載せるほうは、本文を指紋に入れないので、ページが毎日変わっても 3 晩で止まる（止まるのは直しの費用だけで、「いま載せるべき子がいるか」は毎晩聞き続ける）。1 回と数えるのは、案を書かせたのに載せられなかった晩（その後に時間切れや鍵切れで終わった晩も）と、払ったのに答えが届かなかった晩。案を書かせる前に終わった晩は数えず、載せられた晩に数え直す。slug ごとの状態は `sources[slug].repair` と `sources[slug].fix`（手で解除するなら、該当 slug のその項目を消す）
  - 案を出した後（`proposed`。W006 T671）: 案を書けた slug は、ふつうのレシピ案も 0 頭の文の案も、同じ指紋の間は次の日から呼ばない（人が PR を見る番）。外れる条件は隔離と同じ。PR を close しても、入口ページかレシピかコードが変わるまで同じ案は出ない
  - 入口が 404・410（`entry_gone`）と、辿った子が全部 404（`children_gone`。掲載期限切れで市が個別ページだけ消す日）: レシピでは直せないので呼ばない。子の 1 本だけが 404 の日は `skip_errors` で直せるので呼ぶ
  - 入口が 401・403（`entry_blocked`。W006 T656。新潟市いくとぴあ ikutopia-1 は 2026-11-19 からサイト全体が HTTP 401）: サイト側の拒否でレシピでは直せず、入口の本文も取れないので指紋が作れず隔離にも乗らない。呼ばずに、通知には「サイト側でアクセスが制限されています（HTTP 401）」と出す。子だけの 401・403 は呼ぶ
  - render（Playwright）でも HTTP 404・410 を取得失敗にする（高松市は移転後も 404 の殻を描画し続け、「0 頭で empty_text も無い」に見えていた）
- 読めない日（failed、および 0 頭に見えるが確定できない `ambiguous_empty`。全行除外なのに見出しの項目名もコンテナも合わない）は、その自治体の子は 1 頭も載らず、「情報源の一覧」に「本日は読めませんでした。自治体のページをご確認ください」と出る。前回分は保持しない（実サイトでは譲渡・返還済みかもしれないため）。`ambiguous_empty` は「取得失敗」と区別する診断用に status 名だけ report・state・events に残る。AI が「いない」と読んで確かめも通った晩（1-5。W006 T704）は読めた 0 頭の日と同じ表示に、AI が直した案で子を載せた晩は読めた日と同じ表示になる
- 翌日の probe で遮断を閉じる条件は「接続系エラーか 5xx でない」こと。parser 失敗や 404 はサイトが生きている証拠なので閉じて残りを通常どおり読む（同一ホストに複数レシピがある自治体で 1 本の崩れが全部を止めない）
- 404・5xx・保守ページ・parser 失敗の日も同じで、その slug の子は載らない（サイトを前日のまま据え置くのは回線断の日だけ）
- 据え置かれた日を手で公開する: `data/animals-<日付>.json` と `report-<日付>.json` を見て妥当なら
  `bash v2/ops/rollback.sh YYYY-MM-DD`（`collector promote --date` で `latest.json` と `manifest-latest.json` をその日に戻し〔`held` は false になる〕、`site/build.py` と deploy を回し、公開 `data.json` の `date` がその日になったことを確かめる）。壊れたデータを公開してしまった日に前日へ戻すのも同じ。戻すのは保存した頭数の表そのもので、レシピは当て直さない。自治体に言われて外した子（熊本市の市民の方が保護している子。2026-12-27 から）がいる日付へ戻すと、その子がまた載るので、`data/animals-<日付>.json` を先に見る。2026-10-15 に本番で試験済み〔10/14 へ戻して 10 秒で反映、10/15 へ戻し戻しも同様〕
- `data/manifest-<日付>.json`: `run_id`・`date`・`code_sha`・`recipe_sha`・`registry_sha`・`animals_count`・`sources_ok`・`sources_failed`・`held`。「この日のデータはどのコード・レシピで作ったか」の記録
- `logs/events-<日付>.jsonl`: slug ごと 1 行（`run_id`・`host`・`status`・`kind`・`http_status`・`seconds`・`attempt`・`count`・`dropped`・`rows`・`breaker`）。`collect-*.log` と合わせて 30 日より古いものは collect.sh が消す

### 3-1. 再試行の表（`collector/fetch.py`・GET のみ・W006 T602）

| 起きたこと | 再試行 |
| --- | --- |
| HTTP 429 / 500 / 502 / 503 / 504 / 408 | する |
| ConnectError（接続拒否など）・ConnectTimeout・ReadTimeout・WriteTimeout・PoolTimeout・RemoteProtocolError・ReadError・WriteError | する |
| HTTP 404 / 410 / 401 / 403 / 451 などその他の 4xx | しない |
| DNS 解決の失敗・TLS（証明書）の失敗 | しない（直らない。回線断の日に全体が長引くだけ） |

- 待ちは Full Jitter の指数 backoff（`random.uniform(0, min(20, 2 * 2^n))` 秒）。`Retry-After`（秒数・HTTP-date）があればそちらを優先し、60 秒を超える指定なら待たずに失敗する（`retry_after` が report に残る）。
- 1 URL あたり最大 4 回（初回 + 再試行 3）、再試行待ちの合計は 45 秒まで。超えたらそこで失敗にする。report の `attempt` が試行回数。
- timeout は connect 10 秒・read 30 秒・write 10 秒・pool 10 秒。
- 描画（`Fetcher.render()`。Playwright）は、chromium の起動か `page.goto` の時間切れ（Playwright の `TimeoutError`）だけ、新しいブラウザで 1 回取り直す（全部で 2 回。待ちは上の backoff と同じ式で、同一ホストの間隔も守る）。2 回とも時間切れなら最後の `TimeoutError` がそのまま上がり、今までと同じ failed になる。HTTP 4xx・5xx、robots の拒否、そのほかの例外は取り直さない。掲載元ごとの設定は無く、描画を使う全部の掲載元に効く。

### 3-2. 「取得不能」（kind が content / redirect）の判定（W006 T604）

HTTP 200 で返ってきても、次のページは 0 頭にせず失敗（`取得不能: <理由>: <URL>`）として扱う。前日のデータは残る。JS 描画（render）の結果にも同じ判定をかける。

| kind | 条件 |
| --- | --- |
| `redirect` | 最終 URL のホストが要求と違う（`www.` の有無・同じ登録ドメイン配下のサブドメイン違いは許容） |
| `content` | Content-Type が html / xhtml / pdf / text/plain / json のどれでもない（URL が .pdf の octet-stream は許容） |
| `content` | HTML が 512 バイト未満で、かつ本文テキストもリンクも無い（空殻）。見出しやリンクがある短いページは実ページとして通す（堺の入口・栃木の 0 頭ページ）。PDF が `%PDF-` で始まらない |
| `content` | `<title>`・h1・h2 に「メンテナンス中」「サービス停止中」「システムメンテナンス」「Service Unavailable」「Access Denied」「アクセスが拒否」「CAPTCHA」「Just a moment...」「ただいまアクセスが集中」「Checking your browser」。または本文先頭 2,000 文字に `cf-browser-verification`・`Incapsula` |

本文の途中に語があるだけでは判定しない（通常の記述の誤検知を避けるため）。誤って止まる自治体が出たら、`collector/fetch.py` の `ERROR_PAGE_WORDS` を見直す。

## 4. 週 1 回の自動通知: `collector discover`（新しい自治体を拾う）

環境省の「収容動物の情報を掲載している自治体リンク先一覧」（`collector/discover.py` の `ENV_URL`）と台帳をドメイン単位で突き合わせる。`ops/collect.sh` が毎週月曜（JST）に `collector discover --notify` を走らせる（2 節）。

- 差分は 2 種類: `台帳に無いドメイン`（リンク集にだけある）と `台帳にあるがリンク集に無いドメイン`
- 人が確認した差分は `registry/discover_known.yaml` にドメインごとに書いてある。`status` は `pending`（台帳への追加待ち。`task` に受け持つタスク）・`excluded`（対象外。`note` に理由）・`covered`（別ドメインの slug で載せている。`slugs` と `note`）
- 通知は一覧に無い差分（新しく増えた・消えた自治体）があるときだけ 1 通。一覧に足すか台帳に入れるまでは毎週届く（実行時の状態は持たず、一覧は repo の中だけ）
- リンク集が取れない・80 ドメイン未満（ふだんは 130 前後。ページの形が変わった）ときは差分を出さず「環境省リンク集を読めなかった」を 1 通（日次収集の失敗には数えない）
- 一覧の今の内訳は `python -m collector discover` の表示で見る（2026-11-18 時点: covered 45・excluded 1・pending 0）

手で見るとき（`--notify` を付けなければ送らない。`DISCORD_WEBHOOK_URL` が無ければ `--notify` でも表示だけ）:

```bash
cd v2   # 本番クローンなら ~/oneco-collect/v2
../.venv/bin/python -m collector discover          # 差分を状態つきで表示（[未確認] が通知の対象）
../.venv/bin/python -m collector discover --json   # unknown_new / unknown_gone / known / stale
```

### ページ単位: `collector discover --pages`（同じ自治体の別ページの掲載漏れ・台帳のリンク切れ。W006 T641）

上の `discover` はドメイン単位なので、ドメインが台帳にある自治体の別ページ（譲渡・保護中・迷子）の抜けは出ない（2026-11-17 の手作業の棚卸しで 19 自治体）。それを固定スクリプトにしたもの（`collector/discover_pages.py`。LLM・有料 API は使わない。台帳は変えず、候補を知らせるだけ）。`ops/collect.sh` が毎月最初の月曜に `--pages --notify` を走らせる。

- 起点: 台帳の全エントリの URL（enabled・recipe / link_only を問わない）・その親ディレクトリ・環境省リンク集のリンク先（約 740 ページ）
- 候補: 起点のリンクのうち、リンク文字が `KW`（譲渡・里親・保護・収容・迷子など）に当たり `NG`（講習・様式・イベントなど）に当たらないもの。台帳の URL・`data/latest.json` の `source_url`（その URL かその下）・レシピ本文にその URL がそのまま書かれているもの・URL の末尾がページ ID らしい形（数字 4 桁以上を含む。`1020659.html` など）でレシピ本文に出てくるもの・`discover_known.yaml` の `pages:` にあるものは除く（`index.html`・`neko.html` のような一般的な末尾は、ほかの自治体のレシピにも出てくるので外さない）。pdf・xlsx・画像・env.go.jp・youtube は開かない
- 採点: 候補を開いて性別の語（オス・メス…）が 4 以上で、かつ「台帳のページからだけ来て、リンク文字が全部個体番号風」でないものが通知の対象（`SEX_MIN`）
- リンク切れ: 台帳の URL が HTTP 404・410、または別ホストへの転送で終わったもの（接続失敗・robots 拒否・5xx は数えない）。移転なら台帳の `url` を直す
- 礼儀: ホストごと 1.5 秒以上の間隔・robots 遵守・ホストをまたいだ並列は 8 本まで・1 回の取得は 5,000 件まで（超えたら打ち切って通知に書く）
- 通知は、`pages:` に無い新しい候補・リンク切れ・打ち切りのどれかがあるときだけ 1 通（並びは 打ち切り → リンク切れ → 候補。文字数の上限に入らない行は丸ごと省き、省いた行数を最後に書く。全件は `--out` の JSON）。途中で落ちた月は「discover --pages が途中で失敗した」を 1 通送る（日次収集の失敗には数えない）。確認したページは `registry/discover_known.yaml` の `pages:` に `{status: pending|excluded|covered, note: 理由, slugs?: [...]}` で足すと止まる（キーは正規化した URL = スキーム・www・末尾の `/` と `index.html` を除き、クエリは残す。`collector.discover.norm`）。状態は持たない
- 2026-11-18 の試運転（実サイト・通知なし）: 1 段は起点 789・取得 1,271・224 秒で通知の対象 38 件。内訳は、台帳に無い子の一覧 3（千葉市の育成中の子猫・岩手県 中部保健所の迷子・高知の掲示板）、足し方の判断待ち 1（熊本市の譲渡）、同じ子を別の URL から既に読んでいる 9、子の一覧でない 25（啓発・手続きの案内・登録フォーム・外部の民間サイト）。後ろの 35 件は `pages:` に入れてある
- 2 段（`--depth 2`）は取得が 237 件・140 秒増え、通知の対象が 51 件増えた。1 段では出ない子の一覧が 4（さいたま市・岡山市・前橋市・秋田市の譲渡ページ）、残りは外部の民間サイトの個別ページ 24・お知らせの個別ページ 12・案内など 11。月 1 回の自動は 1 段のまま。2 段は、掲載漏れを疑ったときに手で回して `--out` の JSON を見る。2 段を自動にする前に決めること: `pages:` に入れた案内のページの先はたどらなくなる（前橋市の譲渡事業の案内を入れると、その先の猫の一覧は 2 段でも出ない）／外部のサイトと個別ページが毎回候補に出る

```bash
../.venv/bin/python -m collector discover --pages                 # 表示と JSON（既定は $ONECO_LOG_DIR か logs/ の discover-pages-<日付>.json）だけ
../.venv/bin/python -m collector discover --pages --depth 2       # 候補ページからもう 1 段たどる（取得数が増える）
../.venv/bin/python -m collector discover --pages --notify --out /tmp/x.json
```

### 通知が来たら

1. セッションで「差分を台帳に足して」と依頼する。Claude が通知の自治体ごとにページを開き、犬猫の一覧なら下の手順で台帳・レシピ・実ページ確認・PR まで進める
2. 足した自治体は `registry/discover_known.yaml` の行を消す（`pending` のまま台帳に入れると `tests/test_discover_t518.py` が落ちる）。台帳に足さない自治体は `excluded`（理由）か `covered`（載せている slug）で一覧に足す
3. `リンク集から消えた` は、移転なら台帳の `url` を直し、掲載をやめたなら `enabled: false`。リンク集が県のページを指しているだけなら `covered` で一覧に足す
4. 北海道・大分県のようなハブ（保健所へのリンク集）は、その先を全部台帳に入れたら `pending` を `covered` に変える
5. 表示の最後の `確認済み一覧にあるが今の差分に無い` は、台帳に入った・リンク集から消えたもの。一覧から外してよい

台帳に足す手順（1 自治体 = 1 ページ = 1 エントリ。譲渡と収容が別ページなら 2 エントリ）:

1. `registry/sources.yaml` の末尾に追記。`slug` は `<ドメインの主部>-<連番>`（例 `pref_saga-1`）で重複しないこと。`kind`（adoption=里親募集 / sheltered=保護中 / stray=迷子＝飼い主不明のまま保護 / lost=探してます＝飼い主が探している迷子）、`species`（dog / cat / mixed）、電話・所在地はページの問い合わせ欄から人が書き写す。`name` は「自治体名と施設名（ページの中身）」の形（例 `埼玉県南部保健所（収容犬）`）で、かっこは 1 組だけ、県名の後に空白を置かない（北海道の振興局の行だけは「北海道 ○○振興局 △△保健所」と空白で分ける）。`municipality` はかっこの前と同じ施設にする。形が外れると `tests/test_registry_names_w006_20261228.py` が落ちる
   ```yaml
   - slug: city_example-1
     name: 例市動物愛護センター（譲渡犬猫）
     municipality: 例市動物愛護センター
     prefecture: 例県
     phone: 000-000-0000
     address: 例県例市…
     url: https://www.city.example.lg.jp/animal/list.html
     kind: adoption
     species: mixed
     mode: recipe
     recipe: recipes/city_example-1.yaml
     enabled: true
   ```
2. レシピを作る。まず AI に書かせる: `python -m collector repair city_example-1 --show`（agy が必要。`--claude` を付ければ Claude API で課金される。レシピが無い slug でも案が `data/proposals/<slug>.yaml` に出る。1 頭以上取れた時だけ。`python -m collector propose` で draft PR にして merge するか、手で `recipes/<slug>.yaml` へコピーする）。駄目なら `python -m collector fetch <url> --selectors` で表・リストの候補を見て `docs/RECIPE.md` の通り手で書く
3. `python -m collector show city_example-1` で取れた行・捨てた行を確認。写真・性別・収容日が合っていること
4. `python -m pytest tests -q`（台帳とレシピが読めることを確認するテストが入っている。開発用の checkout の venv で回す。本番クローン `~/oneco-collect` の venv には pytest を入れていない）
5. commit → push → PR → main に merge。翌日 0:05 の収集から載る（Mac の本番クローンは毎晩 `git pull` する）。すぐ載せたいなら、ターミナルで `launchctl kickstart -k gui/$(id -u)/com.oneco.collect`（全ページを読み直すので約 25 分。`-k` は動いている収集を止めて最初からやり直すので、毎晩 0:05 からの収集が終わるまで（0:35 ごろ）は叩かずに待つ。VPS は `git -C /opt/oneco pull` のあと `sudo systemctl start oneco-collect.service`）
6. discover の通知から足したなら、同じコミットで `registry/discover_known.yaml` のその行を消す（上の「通知が来たら」の 2）

## 5. 撤去依頼が来たら

自治体から「掲載をやめてほしい」と来たら、`registry/sources.yaml` のその自治体のエントリを `enabled: false` にして main に merge する。翌日 0:05 の収集でその自治体の子は `latest.json` から消え、サイトも消える。その日のうちに消したいなら、ターミナルで `launchctl kickstart -k gui/$(id -u)/com.oneco.collect` で作り直す（約 25 分。毎晩 0:05 からの収集の最中は、終わるのを待ってから叩く。VPS は `git pull` のあと `sudo systemctl start oneco-collect.service`）。

エントリを消さず `enabled: false` にするのは、二度と載せない記録を残すため。返信では「翌日 0:05 の更新で消えます」と伝える。

## 6. 費用の見込み（概算・未検証）

| 項目 | 月額 |
| --- | --- |
| 収集サーバー（本命は手元の Mac の launchd） | 0 円 |
| 控え: VPS 2GB（さくらのVPS / ConoHa / Vultr など） | 1,000〜1,500 円 |
| 控え: GCP Cloud Run Jobs（1 日 10 分・2GB。無料枠 vCPU 18 万秒/月の内側） | 0〜100 円（billing の再有効化が要る） |
| Cloudflare Workers 静的アセット（Free プラン。独自ドメイン込み） | 0 円（静的アセットの配信は Workers のリクエスト数に数えない） |
| GitHub Actions（死活監視 1 日 1 回・1 分未満。Public repo は無料） | 0 円 |
| Discord webhook | 0 円 |
| AI 修復（Claude API） | 夜の修復は全部 Claude API（2026-12-13 から）。運営者の Max プランの API クレジット（月 $100、繰り越さない）の中で使い、oneco の分の月の上限は置かない（2026-12-13。12/11 は $50）。クレジットが尽きると API が断るだけで、自動では課金されない（自動チャージはオフ。含まれる分の次に、買った分〔12/11 時点で $4.62〕が使われる）。使った額は `data/claude_usage.json`。ふだんの effort は `high`（2027-01-02 から。直せなかったあとだけ `max`）で、過去の失敗で試した額は、直しが 1 つの掲載元で平均 $0.32（$0.15〜0.60。やり直しを含む）、問いが 1 回 平均 $0.05〜0.06。この先の額は、1/2 までの `max` の記録。1 回あたり $0.36〜1.42（2026-12-14 の初回の 3 回の実測。入力 2.4〜3.6 万トークン×$4/100 万と、effort max の出力 1.3〜6.4 万トークン×$20/100 万。3 回目は出力 63,543 トークンで、上限の 64,000 にほぼ届いた。この回は呼び始めから試行の記録まで 9 分あまりで、問い合わせ自体は 9 分以内）。12/14 の 3 回の記録（計 $2.79）は、model が null で返る通常の回を高い方の単価（$5・$25）で数えていた分だけ 25% 多い（正しくは $2.23。12/14 に直した。過去の記録は直していない）。実際に呼んだ回数は 11/13〜12/13 の 31 日で 68 回（1 日 2 回前後。logs/events-*.jsonl の repair_called。12/13 に書いた「168 回」は、呼ばずに飛ばした 100 回を足した数だった）。この回数と 12/14 の 3 回の平均 $0.74 なら月 $50 前後の見込み（1 回 $0.36〜1.42 の幅では月 $25〜96）。クレジットが尽きると、同じクレジットを使うほかの用途も止まる。上限で切れた回（出力 64,000 トークン）も課金された失敗として隔離に数える。修復は公開（deploy）の前に 1 件ずつ動くので、12/30 から問いは 1 回 10 分・修復は 1 回 15 分、合わせて 1 晩 30 分までに抑えた（W006 T704）。「いま載せるべき子がいるか」の問い（T704）は 1 回 平均 $0.18（真ん中の値 $0.09、最大 $1.13。effort max で 2026-12-30 に実測）。読めない掲載元は 1 晩に平均 3.4 件（1〜8 件）なので、問いの分は月 $20 前後の見込み。0 頭の見張りの問いは、過去 30 晩の記録で 1 晩に平均 6.7 件（0 頭に変わった 4.8 件・本文が変わった 1.9 件）なので、月 $22〜36 の見込み（1 回 $0.11〜0.18）。同じ晩に直して載せる分は、1 つの掲載元で $0.68（案 1 回・2 分）と $2.07（案 2 回と聞き直し 1 回・9 分半）だった（effort max で 2026-12-31 に過去の 2 晩を実測）。読めなかった掲載元の分は今までの修復（1 晩に案 1 回）と入れ替わるので、増えるのは 2 回目からの案と聞き直しの分。0 頭の見張りから直す分は、1 回目の案から増える。直した案が使えている間は、次の晩から直しの費用はかからない（案が新しいページを開く掲載元は、聞き直しが毎晩 1 回ある） |
| 手で流す AI 修復（agy） | `--claude` なしの `collector repair` だけ。API 課金なし（Antigravity の既存契約の枠内） |
| 独自ドメイン oneco.pet（Cloudflare Registrar。原価販売で更新も同額） | 年 $22.22（$20.20 + 消費税 10%。2026-11-08 の初回は約 3,520 円）。月あたり約 290 円 |
| 合計（Mac で動かす場合） | 月約 290 円（ドメイン代だけ。ほかは既存契約の範囲） |

## 7. 定期的にやること・期限のあるもの

毎晩の収集・通知・公開は自動。人の手が要るのは次のものだけ。

| いつ | 何を | 見る所 |
| --- | --- | --- |
| Discord に通知が来た日 | 読めなくなった自治体を直す（多くはセッションで頼めば済む）。掲載元の停止は待つ | 3 節 |
| 月曜（通知が来た週だけ） | 環境省リンク集に増えた・消えた自治体を、台帳に足すか確認済み一覧に入れる | 4 節 |
| 写真の許諾の返事が来た時 | 台帳の `photo` を直す PR（可なら `ok` にして note に返事の日付と内容を書く・不可やリンクのみなら `"no"`・`link_only`）。`photo` を書いていない掲載元は `pending`（確認が取れるまで写真を出さない。2026-11-22 POLICY.md 方針 1・2）なので、可を消すと写真は止まる。可の条件がライセンスの表示（CC BY など）のときは、`photo: ok` と一緒に `license: cc-by-4.0`・`attribution: 出典の名前` を書く（値は `site/build.py` の `LICENSES`。子のページの写真の下と情報源の一覧の行に出典とライセンスが出る。2026-11-30 T660 仙台市）。ライセンスの表示が出ない値や `attribution` の無い `license` は試験で止まる | `registry/sources.yaml` |
| 撤去・訂正の依頼が来た時 | `enabled: false` か該当の項目を直して merge | 5 節 |
| 90 日ごと | 自動修復用の GitHub トークンの再発行（T622 を設定した場合） | 1-5 |
| 年 1 回・台帳の電話や所在地を触った時 | `ops/verify_registry.py` で元ページとの突合 | 下の「台帳の電話・所在地の突合」 |
| 2027-11-08 まで | ドメイン oneco.pet の更新（Cloudflare Registrar の自動更新。支払い方法の期限切れに注意） | 1-6 |
| deploy 失敗の通知が来た時 | `npx wrangler whoami` で OAuth 切れを確かめ、切れていれば `npx wrangler login` | 3 節 |
| 夜の AI（問いか修復）で「Claude API の鍵が無い」「問い合わせられない」と出た時 | 収集する Mac の Keychain に鍵（oneco-anthropic-api-key）を入れ直す。「クレジットが足りない」なら翌月のクレジットまで待つ（続けるならクレジットを買う） | 1-5 |
| Mac を長く止める前 | 収集は Mac が動いている日だけ。止まった日は公開が前日のままで、Discord に「夜間収集が今日は走っていません」が来る。長く止めるなら控え（1-2b の VPS）を用意する | 1-2 |

## 台帳の電話・所在地の突合: `ops/verify_registry.py`（W006 T616）

何を: `registry/sources.yaml` の `phone` / `address` が、その entry の `url` のページ（無ければ同一ホストの「お問い合わせ・連絡先・アクセス・施設案内・センター」系リンクを最大 3 件）に本当に載っているかを全件確認する。電話は数字だけに直して本文の数字列に含まれるか、所在地は「番地の先頭（丁目・番まで）」を全角半角・漢数字・丁目/番/号の書き方の違いをならして探す。`(municipality, phone, address)` が同じ組は 1 回だけ取得して結果を共有する。

いつ: 年 1 回と、台帳の `phone` / `address` / `url` を触った時。

```
python ops/verify_registry.py --dry-run --out data/verify-registry-YYYY-MM-DD.json   # 全件。約 10 分、書き戻さない
python ops/verify_registry.py --only city_yokkaichi --dry-run                        # 触った entry だけ
python ops/verify_registry.py --write                                               # 確認できた entry に verified_at / verified_url を書く
```

見方（標準出力の要約と `--out` の JSON）:
- 全項目一致: 台帳に値がある項目すべてが元ページにあった。`--write` が `verified_at`（日付）・`verified_phone_url`（電話が載っていたページ）・`verified_address_url`（所在地が載っていたページ）を url 行の直後に足す（コメント・並びは触らない）。台帳に address が無い entry は電話だけ検証して `verified_address_url` は書かない。
- `verified_at` の意味は「その番号・住所がそのページに載っている」まで。載っている番号がその施設のものか（別部署・代表番号でないか）までは見ていない。電話は電話番号の形に切り出した集合との完全一致（前後に数字が続くものは別の番号扱い。内線を `-` でつないだ `0742-93-8395-1` のような表記は拾えず「無い」側に倒れる）。2026-10-15 の初回実行で不一致 14 件を一次ソースで確認した結果、台帳の誤りは函館の所在地 1 件だけで、残りは「ページに載っていない・PDF・別ページ掲載」だった。
- 市名を省いた町名＋番地だけの一致（明細の `address_match` が `town`）は、一致として数えるが `--write` の対象にしない。
- 片方のみ・不一致: ページ内に無かった。まず人がその URL を開く。ページ側の表記が違うだけ（「2番2号」でなく「2-2」は吸収済みだが、略記・画像化・別ページ掲載は拾えない）か、台帳が古いかを判断して台帳を直す。JSON の `nearby_phones` / `nearby_addresses` に、ページで見つかった近い値が出る。
- 取得不能: 入口ページが開けない（404・タイムアウト・PDF）。URL 自体の死活なので `ops/check_links.py` と同じ扱いで直す。
- 自治体サーバーへの配慮: 同時 4・同一ホスト 1 秒間隔・タイムアウト 20 秒・1 URL 1 回。不一致があっても exit 0（監査ツールなので CI には入れない）。

## CI（W006 T612・T613）

`.github/workflows/v2-ci.yml` が PR（main 向け）と main への push で 3 つの job を走らせる。paths フィルタは付けていない（付けると v2 以外だけの PR で必須 check が pending のまま残る）。

| check 名（branch protection の必須 check に登録する名前） | 中身 |
|---|---|
| `v2 / pytest` | `cd v2 && python -m pytest -q`（Playwright なし） |
| `v2 / ruff` | `ruff check --config ruff.toml v2` |
| `v2 / pii-scan` | `cd v2 && python -m pytest -q tests/test_fixtures_pii_guard.py`（fixture に私人の連絡先が残っていないか） |

T613（人が GitHub 画面で行う）: Settings → Branches → main の保護ルール → Required status checks から旧 4 つ（`Lint` `Test` `Type Check` `Build Package`）を外し、上の 3 つを追加する。「Do not allow bypassing the above settings」を ON にする。以後のマージは `gh pr merge --auto --merge`。
旧 4 つを外したら `.github/workflows/required-checks-skip.yml`（旧 backend 用の見せかけ check）も不要になる。
