# 台股動能選股系統

每天收盤後自動抓全市場日線資料 → 存入 Parquet(歷史價量)+ SQLite(選股歷史標記)→ 跑動能策略 → 輸出觀察名單。
全程使用免費公開資源,排程跑在 GitHub Actions(不用自己開機)。

名單輸出在三個地方:**Actions 執行 log**、repo 內的 **`latest_picks.md`**(在 GitHub 上點開即可看表格),
以及給朋友看的 **Cloudflare Pages 靜態網站**(見〈朋友可查閱的網站〉)。

## 架構

執行流程(資料流動架構圖，site/ 為唯一公開內容):

```text
┌────────────────────────────────────────────────────────────────────────┐
│                      ⏰ GitHub Actions (排程 / 手動觸發)                 │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼────────────────────────────────────┐
│         run_daily.py + publish_site.py (同一台臨時 Runner VM)          │
│                                                                        │
│  fetch.py (打 TWSE + TPEx 官方 API)                                    │
│     │                                                                  │
│     ▼                                                                  │
│  prices.py (寫入 data/prices/{YYYY-MM}.parquet)                        │
│     │                                                                  │
│     ▼                                                                  │
│  strategy.py / accumulation.py (DuckDB 讀取近期交易日資料)              │
│     │                                                                  │
│     ▼                                                                  │
│  marks.py (讀寫 stocks.db 之 pick_history 選股歷史)                    │
│     │                                                                  │
│     ▼                                                                  │
│  report.py (輸出 latest_*.md、history/*.md)                            │
│     │                                                                  │
│     ▼                                                                  │
│  publish_site.py (轉成 site/ 靜態頁)                                   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │ git commit + push
┌───────────────────────────────────▼────────────────────────────────────┐
│                    GitHub Repository (Private Repo)                    │
│                                                                        │
│  [永遠留在 Private 核心]                   [公開發布目錄]              │
│  • config.py / 策略核心程式碼              • site/ (靜態網頁)          │
│  • data/prices/*.parquet 歷史價量資料           │                       │
│  • stocks.db 選股歷史庫                        │ Cloudflare GitHub App  │
└────────────────────────────────────────────────┼───────────────────────┘
                                                 │ 偵測到 push
┌────────────────────────────────────────────────▼───────────────────────┐
│              Cloudflare Pages (自動發布 https://xxx.pages.dev)         │
│                        朋友打開瀏覽器就能直接查看                      │
└────────────────────────────────────────────────────────────────────────┘
```

`data/prices/` 按月分割,只有「當月」的檔案會被每天覆寫,已結束的月份永遠凍結,git 歷史才不會被逐日重寫的大檔案塞爆:

```text
┌──────────────────────────────────────────────┐       ┌──────────────────────┐
│       已結束月份（檔案凍結，不再被寫入）       │       │    當前執行月份      │
│  2026-04.parquet  2026-05.parquet            │ ────► │  2026-08.parquet     │
│  2026-06.parquet  2026-07.parquet            │       │  (每天覆蓋更新當月)  │
└──────────────────────────────────────────────┘       └──────────────────────┘
```

各檔案職責:

| 檔案 | 角色 | 負責什麼 |
|------|------|---------|
| `run_daily.py` | 總指揮 | 每日主流程入口:依序呼叫 fetch → strategy → report。Actions 與手動執行都跑這支 |
| `fetch.py` | 抓資料 | 打證交所+櫃買官方 OpenAPI,把當日全市場開高低收量寫進歷史資料(含民國→西元、空值處理) |
| `prices.py` | 歷史價量存取層 | Parquet(按月分割)+ DuckDB 查詢。**唯一直接碰 `data/prices/*.parquet` 的地方** |
| `db.py` | 選股歷史存取層 | 只管 `pick_history`(每日入選標記用)這張小表,SQLite |
| `strategy.py` | 選股策略(突破) | 動能突破型:突破+放量+K棒實體收高+多頭+動能+防追高評分,輸出出手池名單 |
| `accumulation.py` | 選股策略(埋伏) | 吸籌埋伏型:VCP價量收斂+OBV背離+底部標準化墊高,輸出觀察池名單 |
| `marks.py` | 歷史標記 | 依 `pick_history` 為每檔標 🆕/🔁/連續/⭐埋伏轉突破,並整合策略警示標記 |
| `report.py` | 輸出名單 | 通用輸出器:名單印到終端機 + 產生 Markdown 檔 |
| `publish_site.py` | 產生朋友看的網頁 | 讀 `latest_*.md` / `history/*.md` 轉成靜態 HTML,輸出到 `site/`(給 Cloudflare Pages 發佈) |
| `config.py` | 設定 | 集中所有參數:DB 路徑、API 網址、均線天數、突破窗格、量能倍數、K棒強弱比、防追高門檻、過濾門檻 |
| `chips.py` | 籌碼資料 | 三大法人買賣超(TWSE T86 + TPEx),存 stocks.db;名單加法人買超/連買欄位。首次啟用自動回補 90 天,也可手動 `python chips.py backfill 90` |
| `adj.py` | 除權息還原 | 抓除權息計算結果算還原因子存 stocks.db,`prices.load_recent()` 讀取時往前還原 OHLC。首次啟用自動回補上市 10 年因子(上櫃端點只給最新一日,靠每日累積) |
| `backfill.py` | 一次性工具 | 用 yfinance 批次補歷史(預設 10 年),不在每日流程裡 |
| `inspect_db.py` | 檢查工具 | 看歷史資料概況/抽樣/健康檢查,核對資料正確性 |
| `notify.py` | (備用) | SMTP 寄信,目前流程未用;要 email 通知再接回 |
| `.github/workflows/daily.yml` | 排程設定 | 告訴 Actions「台北時間週二至週六 06:30（抓前一交易日資料）跑 run_daily.py + publish_site.py 並把結果 commit 回來」 |

產出 / 資料檔(非程式):`data/prices/*.parquet`(歷史價量,按月分割)、`stocks.db`(僅選股歷史標記)、
`latest_picks.md`(最新名單)、`site/`(給 Cloudflare Pages 發佈的靜態網頁)、`requirements.txt`(套件清單)、
`.env.example`(備用寄信變數範本)。

設計重點:**單一職責**(改策略只動 strategy、換資料源只動 fetch)、**prices.py 為唯一歷史價量入口**、
**config.py 集中參數**(調策略不用翻程式碼)。

> 想改成寄 email 也行:`notify.py` 已備好(SMTP,相容 Gmail),把它接回 `run_daily.py` 並在 repo 設定 SMTP secrets 即可。

## 資料來源(免費、免金鑰)

| 市場 | 端點 |
|------|------|
| 上市 TWSE | `https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL` |
| 上櫃 TPEx | `https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes` |

兩者皆一次回傳「當日全部個股」的開高低收與成交量,不需逐檔呼叫。

## 動能策略(`config.py` 可調)

入選需「五類條件」**同時成立**:

| 類別 | 條件 |
|------|------|
| **A. 區間突破** | ① 收盤 > 過去 20 日最高價<br/>② 突破當天放量(量 > 5 日均量 × 1.5)<br/>③ **K 棒實體收高**：收紅 K (收盤 ≥ 開盤) 且全日強弱比 `(close-low)/(high-low) >= 0.65`(排除長上影線與當沖倒貨假突破) |
| **B. 趨勢確認** | ④ 收盤 > MA20 且 MA5 > MA20(多頭排列) |
| **C. 動能** | ⑤ 近 20 日報酬率(ROC) ≥ +5%<br/>⑥ RSI(14) 在 55~90(站多方但不追極度超買) |
| **D. 流動性(剔除冷門股)** | ⑦ 收盤 ≥ 5、今日量 ≥ 100 萬股<br/>⑧ 近 20 日平均成交值 ≥ 5000 萬元 |

### 綜合評分機制（起漲甜蜜點加分 + 防追高懲罰）

名單排序依**綜合分數**由大到小排序，取前 30 檔：
- **動能基準分**：以近 20 日 ROC 為基準（上限 30 分，避免極端妖股失真）。
- **🎯 起漲甜蜜點（突破 0% ~ 3.5%）**：剛脫離成本區、風險最低且賺賠比最高，給予最高評分加成（+10 ~ +12 分）。
- **⚠️ 延伸追高區（突破 > 6.0%）**：已大幅噴出甚至逼近漲停，實施逐級扣分降權，避免追在動能末端。

流動性的「平均成交值」用 `收盤 × 量` 估算，不受資料來源缺成交金額影響。

### 兩張清單(互補)

| 清單 | 程式 | 輸出檔 | 抓什麼 | 用途 |
|------|------|--------|--------|------|
| **動能突破(出手池)** | `strategy.py` | `latest_picks.md` | 已突破 20 日高 + 放量 + K棒收高 + 動能確認 | 確認後出手 |
| **吸籌埋伏(觀察池)** | `accumulation.py` | `latest_watchlist.md` | **尚未突破**:箱型整理 + VCP 價量收斂(振幅收斂+量縮沉澱) + OBV 量價背離 + 底部墊高(標準化斜率) | 主力默默布局、貼近箱頂蓄勢,先盯著等突破 |

吸籌埋伏依「**箱位%**(收盤在箱體的相對高度)」排序——越靠近箱頂、越接近突破的排越前。
兩張清單共用同一套流動性過濾(剔除冷門股)。突破型偏晚但確認,埋伏型偏早但需等發動,兩者並用。

**支撐/壓力與籌碼欄位**（2026-12-15 新增，動能+籌碼定位）：
- 突破池：`支撐`=被突破的 20 日前高（回測不破為進場依據）、`距支撐%`、`壓力`=21~120 日前波段高點（已突破則顯示「創高」）、
  `賺賠比`=(壓力-收盤)/(收盤-支撐)、`法人5日(張)`/`法人連買`=外資+投信買超。支撐/壓力為還原權息價。
- 觀察池：`法人20日(張)`、`法人佔量%`=法人 20 日買超佔近 20 日成交量比、`法人連買`。
- 籌碼目前只做欄位與標記，未改評分排序（待驗證權重）。

**績效驗證摘要**（2026-06-22~12-10 歷史名單，隔日開盤進場，未扣成本）：
突破池 10 日平均 -2.84%、20 日 -7.11%，各分組皆負、評分排序無鑑別力；
大盤過濾有效（0050 在 MA20 之上 10 日 -1.29% vs 之下 -7.53%），回測支撐進場無效（-2.56%）；
法人連買 ≥3 日有鑑別力。regime OFF（0050<MA20）時突破名單應降級看待，出場規則待測，測完前不建議照名單實單進場。

### 歷史標記(`標記` 欄)

系統結合 `pick_history` 歷史資料與當日技術指標特徵，在名單最後一欄提供完整標註：

| 標記 | 意義 | 說明 |
|------|------|------|
| 🎯起漲點 | **買點甜蜜區** | 剛突破關鍵壓力 0% ~ 3.5%，風險最低、賺賠比最佳 |
| ⚠️爆量 | **爆量警示** | 今日量比 ≥ 4.0 倍，提醒提防主力竭盡或當沖過熱倒貨 |
| ⚠️追高 | **延伸追高警示** | 今日突破幅度 > 6.0%，已有較大漲幅，不宜過度追價 |
| ⭐埋伏轉突破 | **主力發動** | **突破清單專屬**：該檔近 20 交易日曾在觀察池（吸籌埋伏），今日正式放量突破，最值得關注 |
| 🤫量縮蓄勢 | **籌碼洗淨** | **觀察清單專屬**：近期成交量縮 25% 以上，浮額清洗乾淨，蓄勢待發 |
| 🏦法人連買{n}日 | **籌碼確認** | 外資+投信連續買超 ≥3 日（2026-12 驗證：有鑑別力，10 日超額 +1.44% vs 連買不足 -0.89%） |
| 🚀準備進攻 | **進攻訊號** | **觀察清單專屬**：箱位 ≥90% 且今日放量（> 近半段均量 1.5 倍）收紅 |
| 🆕 | **首次入選** | 近期未曾入選 |
| 🔁{n}次 | **多次入選** | 近 60 交易日在同一張清單出現 n 次 |
| 連{s}日 | **連續入選** | 連續 s 個交易日都在同一張清單（趨勢持續性強） |

> 標記隨每天累積的歷史而變豐富;剛上線時多為 🆕,跑一段時間後 🔁 / 連 / ⭐ 才會浮現。

### 每日歷史存檔

`latest_*.md` 只保留最新一天(會被覆蓋)。每次執行另會把當天名單**帶日期存一份**,永久保留:

```
history/2026-06-18-picks.md        # 當天的突破名單(含完整數據)
history/2026-06-18-watchlist.md    # 當天的觀察名單
```

在 GitHub 上點 `history/` 資料夾即可逐日回顧(今天的觀察名單 vs 明天的差異一目了然)。
另可用 `history.py` 從 `pick_history` 表快速查詢:

```bash
python history.py                 # 列出有記錄的日期與每日入選數
python history.py 2026-06-18      # 該日兩張清單的代號
python history.py 2330            # 某檔曾在哪些日期、上哪一張清單
```

## 本機測試

```bash
pip install -r requirements.txt
python fetch.py                 # 抓今日資料進 data/prices/
python backfill.py              # (選用) 用 yfinance 回補 10 年歷史(可傳年數,如 python backfill.py 5)
python strategy.py              # 印出今日入選名單(先不寄信)

# 跑完整流程(抓資料 → 選股 → 印出名單 + 產生 latest_picks.md)
python run_daily.py

python publish_site.py          # (選用) 產生給朋友看的靜態網頁到 site/
```

> 不跑 `backfill.py` 也行 —— 系統每天累積資料,約 20 個交易日後策略自然有完整窗格。
> `backfill.py` 只會補「既有資料最早日期之前」的區間,不會覆蓋 `fetch.py` 已經抓到的官方資料。

## 部署到 GitHub Actions

1. 把這個資料夾推成一個 GitHub repo(`data/prices/`、`stocks.db`、`latest_picks.md`、`site/` 會由流程自動更新並 commit 回來)。
2. Actions 頁面手動 **Run workflow** 測一次;之後台北時間週二至週六 06:30 自動執行（抓前一交易日收盤資料）。
3. 看結果:Actions run 的 log,或 repo 內的 `latest_picks.md`;想給朋友看,見下面〈朋友可查閱的網站〉。

> ⚠️ **必做設定**:repo → Settings → Actions → General → **Workflow permissions** 選
> **「Read and write permissions」**,否則 workflow 跑完無法把資料 push 回 repo。

## 朋友可查閱的網站(Cloudflare Pages)

每天 Actions 跑完後,`publish_site.py` 會把 `latest_picks.md` / `latest_watchlist.md` / `history/*.md`
轉成純靜態 HTML,輸出到 `site/` 並一起 commit 回這個 repo。**`site/` 是唯一會公開給朋友看的內容**——
不含程式碼、`config.py`、`stocks.db`、`data/prices/*.parquet`。

設定步驟(一次性,手動操作):

1. 免費註冊 [Cloudflare](https://dash.cloudflare.com/sign-up) 帳號。
2. Dashboard → **Workers & Pages** → **Create** → **Pages** → **Connect to Git**,
   用 Cloudflare 的 GitHub App 授權存取這個 repo(**private repo 也可以連**,Cloudflare 只會讀取內容來 build,不會公開你的程式碼)。
3. Build 設定:**Build command** 留空、**Build output directory** 填 `site`。
4. 部署完成後會拿到一個 `https://xxx.pages.dev` 網址——之後每次 Actions push 新資料,Cloudflare 會自動重新發布。

> 預設不寄信。若要 email 通知,把 `notify.py` 接回 `run_daily.py` 並在 Settings → Secrets 加
> `SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASS/MAIL_FROM/MAIL_TO`(Gmail 應用程式密碼,見 `.env.example`)。

## 自動執行如何運作(無實體機器也能 commit)

GitHub Actions 每次觸發時會**開一台臨時的雲端虛擬機(runner)**:
`actions/checkout` 把 repo clone 進這台 VM → 在 VM 上跑 `run_daily.py` 寫入 `stocks.db` →
用 GitHub 自動注入的 `GITHUB_TOKEN` 從 VM 把結果 `git push` 回 repo → 跑完 VM 銷毀。
所以「實體位置」就是這台用完即丟的雲端 VM,你本機完全不參與。

## 日常使用 / 資料同步

- **雲端資料**(GitHub 上的 `data/prices/*.parquet` 與 `stocks.db`)由 Actions 每天自動更新;**本機**不會自動跟著變。
- 想把雲端最新資料抓回本機:在本機資料夾執行 `git pull`。
- ⚠️ **避免衝突**:這些都是二進位/資料檔。請**讓 Actions 當唯一更新者**,本機只 `git pull` 同步、
   不要在本機 commit(本機要測就跑 `python strategy.py` 只讀不 commit;
   若本機資料被改動想還原,用 `git checkout -- data/prices stocks.db`)。

## 檢查歷史資料內容

```bash
python inspect_db.py          # 整體概況 + 抽樣 + 健康檢查(收盤<=0、高<低、重複鍵)
python inspect_db.py 2330     # 某檔最近 10 筆,可上網對照當日收盤是否正確
```

Parquet 檔也可以用任何支援 Parquet 的工具直接打開(例如 [DuckDB CLI](https://duckdb.org/docs/api/cli.html)
執行 `SELECT * FROM 'data/prices/*.parquet' LIMIT 10;`),或用 Python `pandas.read_parquet()`。

## 注意

- 名單僅供觀察研究,**非投資建議**。
- 假日 / 無新資料時官方 API 會回傳前一交易日資料,因主鍵覆蓋寫入,重跑為冪等不重複累積。
- **資料時效性**:官方 OpenAPI 偶爾比實際收盤晚一個交易日才更新(實測上市/上櫃兩端點也可能差一天)。
  系統以「歷史資料內最新日期」為準運算,即使晚一天也會在隔日補上,不影響策略正確性;
  若要當天盤後就拿到,可把 `fetch.py` 的端點改為 `www.twse.com.tw` 盤後即時版(屬後續強化)。
- 股名以該檔最近一次有值者為準,故 yfinance 回補(無股名)不會讓名單出現空白。
- **還原權息**:價格以原始價儲存,讀取時依 stocks.db 的因子往前還原。
  上市因子可用 `python adj.py backfill 10` 回補歷史;上櫃官方端點只回傳最新一日,
  因子自啟用後每日累積,啟用前的上櫃除權息跳空仍未還原。
- **資料完整性**:上市/上櫃任一失敗、日期不一致或筆數異常時整批不寫入並讓 workflow 失敗,
  不再產出半套名單;最近 14 天內的缺日會自動以指定日期 API 補抓(假日自動跳過)。
- **存活者偏差(survivorship bias)**:`backfill.py` 用 yfinance 回補歷史時,已下市、合併、改名的股票
  可能抓不到或抓不完整,未來拿這份歷史資料做回測時,結果會偏樂觀(只看到「活到現在」的股票表現)。
  這是已知限制,目前未處理。
