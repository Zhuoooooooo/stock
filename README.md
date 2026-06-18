# 台股動能選股系統

每天收盤後自動抓全市場日線資料 → 存入 SQLite → 跑動能策略 → 輸出觀察名單。
全程使用免費公開資源,排程跑在 GitHub Actions(不用自己開機)。

名單輸出在兩個地方:**Actions 執行 log** 與 repo 內的 **`latest_picks.md`**(在 GitHub 上點開即可看表格)。

## 流程

```
證交所/櫃買 OpenAPI ──fetch.py──▶ SQLite(stocks.db) ──strategy.py──▶ report.py
                                         ▲                              │
                              GitHub Actions 每天 15:00            終端機 log + latest_picks.md
                              觸發 run_daily.py
```

> 想改成寄 email 也行:`notify.py` 已備好(SMTP，相容 Gmail），把它接回 `run_daily.py` 並在 repo 設定 SMTP secrets 即可。

## 資料來源(免費、免金鑰)

| 市場 | 端點 |
|------|------|
| 上市 TWSE | `https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL` |
| 上櫃 TPEx | `https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes` |

兩者皆一次回傳「當日全部個股」的開高低收與成交量,不需逐檔呼叫。

## 動能策略(`config.py` 可調)

入選需同時成立:
1. **區間突破** — 今日收盤 > 過去 20 日最高價
2. **量能放大** — 今日量 > 5 日均量 × 1.5
3. **多頭排列** — 收盤 > MA20 且 MA5 > MA20

另過濾低價股(收盤 < 5)與冷門股(量 < 50 萬股),依突破幅度排序取前 30。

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
