# 台股動能選股系統

每天收盤後自動抓全市場日線資料 → 存入 SQLite → 跑動能策略 → 輸出觀察名單。
全程使用免費公開資源,排程跑在 GitHub Actions(不用自己開機)。

名單輸出在兩個地方:**Actions 執行 log** 與 repo 內的 **`latest_picks.md`**(在 GitHub 上點開即可看表格)。

## 架構

執行流程(資料怎麼流動):

```
                       ┌──────────────────────────────────────┐
   每天 15:00 排程  →  │            run_daily.py                │  ← 總指揮(orchestrator)
   或手動執行          └──────────────────────────────────────┘
                            │           │            │
                ┌───────────┘           │            └────────────┐
                ▼                        ▼                         ▼
          fetch.py                  strategy.py                report.py
   抓官方API當日全市場          讀DB算動能、篩選            印出名單 + 寫 latest_picks.md
                │                        │                         │
                ▼                        ▼                         │
          ┌──────────────────────────────────────┐                │
          │      db.py  (SQLite 存取層)           │ ◀──────────────┘
          │      檔案：stocks.db                  │
          └──────────────────────────────────────┘
                ▲
          config.py  ← 所有可調參數(均線天數、突破窗格、量能倍數…)被大家共用
```

各檔案職責:

| 檔案 | 角色 | 負責什麼 |
|------|------|---------|
| `run_daily.py` | 總指揮 | 每日主流程入口:依序呼叫 fetch → strategy → report。Actions 與手動執行都跑這支 |
| `fetch.py` | 抓資料 | 打證交所+櫃買官方 OpenAPI,把當日全市場開高低收量寫進 DB(含民國→西元、空值處理) |
| `db.py` | 資料庫存取層 | 建表、寫入(冪等 upsert)、查詢。**唯一直接碰 SQLite 的地方**(日後換 MySQL 只改這支) |
| `strategy.py` | 選股策略(突破) | 動能突破型:突破+放量+多頭+動能,輸出出手池名單 |
| `accumulation.py` | 選股策略(埋伏) | 吸籌埋伏型:VCP+OBV背離+底部墊高,輸出觀察池名單 |
| `marks.py` | 歷史標記 | 依 `pick_history` 為每檔標 🆕/🔁/連續/⭐埋伏轉突破 |
| `report.py` | 輸出名單 | 通用輸出器:名單印到終端機 + 產生 Markdown 檔 |
| `config.py` | 設定 | 集中所有參數:DB 路徑、API 網址、均線天數、突破窗格、量能倍數、過濾門檻 |
| `backfill.py` | 一次性工具 | 用 yfinance 批次補歷史(暖機用),不在每日流程裡 |
| `inspect_db.py` | 檢查工具 | 看 DB 概況/抽樣/健康檢查,核對資料正確性 |
| `notify.py` | (備用) | SMTP 寄信,目前流程未用;要 email 通知再接回 |
| `.github/workflows/daily.yml` | 排程設定 | 告訴 Actions「每交易日 15:00 跑 run_daily.py 並把結果 commit 回來」 |

產出 / 資料檔(非程式):`stocks.db`(資料庫)、`latest_picks.md`(最新名單)、`requirements.txt`(套件清單)、`.env.example`(備用寄信變數範本)。

設計重點:**單一職責**(改策略只動 strategy、換資料源只動 fetch)、**db.py 為唯一資料庫入口**、**config.py 集中參數**(調策略不用翻程式碼)。

> 想改成寄 email 也行:`notify.py` 已備好(SMTP,相容 Gmail),把它接回 `run_daily.py` 並在 repo 設定 SMTP secrets 即可。

## 資料來源(免費、免金鑰)

| 市場 | 端點 |
|------|------|
| 上市 TWSE | `https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL` |
| 上櫃 TPEx | `https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes` |

兩者皆一次回傳「當日全部個股」的開高低收與成交量,不需逐檔呼叫。

## 動能策略(`config.py` 可調)

入選需「四類條件」**同時成立**:

| 類別 | 條件 |
|------|------|
| **A. 區間突破** | ① 收盤 > 過去 20 日最高價　② 突破當天放量(量 > 5 日均量 × 1.5) |
| **B. 趨勢確認** | ③ 收盤 > MA20 且 MA5 > MA20(多頭排列) |
| **C. 動能** | ④ 近 20 日報酬率(ROC) ≥ +5%　⑤ RSI(14) 在 55~90(站多方但不追極度超買) |
| **D. 流動性(剔除冷門股)** | ⑥ 收盤 ≥ 5、今日量 ≥ 100 萬股　⑦ 近 20 日平均成交值 ≥ 5000 萬元 |

依**綜合動能分數(突破幅度% + 動能%)**由大到小排序,取前 30。
流動性的「平均成交值」用 `收盤 × 量` 估算,不受資料來源缺成交金額影響。

### 兩張清單(互補)

| 清單 | 程式 | 輸出檔 | 抓什麼 | 用途 |
|------|------|--------|--------|------|
| **動能突破(出手池)** | `strategy.py` | `latest_picks.md` | 已突破 20 日高 + 放量 + 動能確認 | 確認後出手 |
| **吸籌埋伏(觀察池)** | `accumulation.py` | `latest_watchlist.md` | **尚未突破**:箱型整理 + VCP 波動收斂 + OBV 量價背離 + 底部墊高 | 主力默默布局、貼近箱頂蓄勢,先盯著等突破 |

吸籌埋伏依「**箱位%**(收盤在箱體的相對高度)」排序——越靠近箱頂、越接近突破的排越前。
兩張清單共用同一套流動性過濾(剔除冷門股)。突破型偏晚但確認,埋伏型偏早但需等發動,兩者並用。

### 歷史標記(`標記` 欄)

系統把每日入選存進 `pick_history` 表,據此在名單最後一欄標註:

| 標記 | 意義 |
|------|------|
| 🆕 | 首次入選 |
| 🔁{n}次 | 近 60 交易日在**同一張清單**出現 n 次 |
| 連{s}日 | 連續 s 個交易日都在同一張清單(持續性強) |
| ⭐埋伏轉突破 | **突破清單專屬**:該檔近 20 交易日曾在觀察池 → 埋伏成功、主力發動,最值得關注 |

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
python fetch.py                 # 抓今日資料進 DB
python backfill.py              # (選用) 用 yfinance 回補約 3 個月歷史,讓策略立刻可算
python strategy.py              # 印出今日入選名單(先不寄信)

# 跑完整流程(抓資料 → 選股 → 印出名單 + 產生 latest_picks.md)
python run_daily.py
```

> 不跑 `backfill.py` 也行 —— 系統每天累積資料,約 20 個交易日後策略自然有完整窗格。

## 部署到 GitHub Actions

1. 把這個資料夾推成一個 GitHub repo(`stocks.db` 與 `latest_picks.md` 會由流程自動更新並 commit 回來)。
2. Actions 頁面手動 **Run workflow** 測一次;之後每個交易日 15:00 自動執行。
3. 看結果:Actions run 的 log,或 repo 內的 `latest_picks.md`。

> ⚠️ **必做設定**:repo → Settings → Actions → General → **Workflow permissions** 選
> **「Read and write permissions」**,否則 workflow 跑完無法把 `stocks.db` / `latest_picks.md` push 回 repo。

> 預設不寄信。若要 email 通知,把 `notify.py` 接回 `run_daily.py` 並在 Settings → Secrets 加
> `SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASS/MAIL_FROM/MAIL_TO`(Gmail 應用程式密碼,見 `.env.example`)。

## 自動執行如何運作(無實體機器也能 commit)

GitHub Actions 每次觸發時會**開一台臨時的雲端虛擬機(runner)**:
`actions/checkout` 把 repo clone 進這台 VM → 在 VM 上跑 `run_daily.py` 寫入 `stocks.db` →
用 GitHub 自動注入的 `GITHUB_TOKEN` 從 VM 把結果 `git push` 回 repo → 跑完 VM 銷毀。
所以「實體位置」就是這台用完即丟的雲端 VM,你本機完全不參與。

## 日常使用 / 資料同步

- **雲端 DB**(GitHub 上的 `stocks.db`)由 Actions 每天自動更新;**本機 DB** 不會自動跟著變。
- 想把雲端最新資料抓回本機:在本機資料夾執行 `git pull`。
- ⚠️ **避免衝突**:`stocks.db` 是二進位檔。請**讓 Actions 當唯一更新者**,本機只 `git pull` 同步、
  不要在本機 commit `stocks.db`(本機要測就跑 `python strategy.py` 只讀不 commit;
  若本機 DB 被改動想還原,用 `git checkout stocks.db`)。

## 檢查資料庫內容

```bash
python inspect_db.py          # 整體概況 + 抽樣 + 健康檢查(收盤<=0、高<低、重複鍵)
python inspect_db.py 2330     # 某檔最近 10 筆,可上網對照當日收盤是否正確
```

也可用免費 GUI [DB Browser for SQLite](https://sqlitebrowser.org/) 開 `stocks.db` 直接瀏覽。

## 注意

- 名單僅供觀察研究,**非投資建議**。
- 假日 / 無新資料時官方 API 會回傳前一交易日資料,因主鍵覆蓋寫入,重跑為冪等不重複累積。
- 想加籌碼面(外資/投信買超)可再接 TWSE 三大法人 API,屬後續強化。
- **資料時效性**:官方 OpenAPI 偶爾比實際收盤晚一個交易日才更新(實測上市/上櫃兩端點也可能差一天)。
  系統以「DB 內最新日期」為準運算,即使晚一天也會在隔日補上,不影響策略正確性;
  若要當天盤後就拿到,可把 `fetch.py` 的端點改為 `www.twse.com.tw` 盤後即時版(屬後續強化)。
- 股名以該檔最近一次有值者為準,故 yfinance 回補(無股名)不會讓名單出現空白。
