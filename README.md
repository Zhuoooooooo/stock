# 台股動能選股系統

每天收盤後自動抓全市場日線資料 → 存入 SQLite → 跑動能策略 → 把觀察名單寄到 email。
全程使用免費公開資源,排程跑在 GitHub Actions(不用自己開機)。

## 流程

```
證交所/櫃買 OpenAPI ──fetch.py──▶ SQLite(stocks.db) ──strategy.py──▶ 名單 ──notify.py──▶ Email
                                         ▲
                              GitHub Actions 每天 15:00 觸發 run_daily.py
```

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

# 設好 .env(參考 .env.example)後跑完整流程
python run_daily.py
```

> 不跑 `backfill.py` 也行 —— 系統每天累積資料,約 20 個交易日後策略自然有完整窗格。

## 部署到 GitHub Actions

1. 把這個資料夾推成一個 GitHub repo(`stocks.db` 會由流程自動建立並 commit 回來)。
2. repo → Settings → Secrets and variables → Actions,新增:
   `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASS` `MAIL_FROM` `MAIL_TO`
   (Gmail 用「應用程式密碼」,見 `.env.example`)。
3. Actions 頁面手動 **Run workflow** 測一次;之後每個交易日 15:00 自動執行。

## 注意

- 名單僅供觀察研究,**非投資建議**。
- 假日 / 無新資料時官方 API 會回傳前一交易日資料,因主鍵覆蓋寫入,重跑為冪等不重複累積。
- 想加籌碼面(外資/投信買超)可再接 TWSE 三大法人 API,屬後續強化。
- **資料時效性**:官方 OpenAPI 偶爾比實際收盤晚一個交易日才更新(實測上市/上櫃兩端點也可能差一天)。
  系統以「DB 內最新日期」為準運算,即使晚一天也會在隔日補上,不影響策略正確性;
  若要當天盤後就拿到,可把 `fetch.py` 的端點改為 `www.twse.com.tw` 盤後即時版(屬後續強化)。
- 股名以該檔最近一次有值者為準,故 yfinance 回補(無股名)不會讓名單出現空白。
