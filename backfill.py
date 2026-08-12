"""（選用）用 yfinance 批次回補歷史日線。

用法：
  python fetch.py                # 先跑一次，取得今日全市場代號
  python backfill.py             # 回補到今天往前 10 年（預設）
  python backfill.py 5           # 回補到今天往前 5 年

只回補策略會用到的 4 位數普通股（與 config.ONLY_COMMON_STOCKS 一致），
並以批次方式向 yfinance 下載以加速。抓不到的個股自動略過。

只回補「既有資料最早日期之前」的區間，不會動到已經由官方 API (fetch.py)
寫入的資料——yfinance 的 volume/amount 精確度不如官方來源，蓋掉既有資料會降低品質。
不跑也可以——系統每天累積，約 20 個交易日後策略自然就有完整窗格。
"""

import sys
from datetime import datetime, timedelta

import pandas as pd

import config
import db
import prices

CHUNK = 80  # 每批下載的代號數


def list_codes():
    rows = prices.distinct_codes()
    if config.ONLY_COMMON_STOCKS:
        rows = [(c, m) for c, m in rows if c.isdigit() and len(c) == 4]
    return rows


def yf_symbol(code, market):
    # yfinance 台股代號：上市 .TW、上櫃 .TWO
    return f"{code}.{'TWO' if market == 'TPEx' else 'TW'}"


def _rows_from_hist(hist, code, market):
    rows = []
    for ts, r in hist.iterrows():
        close = r.get("Close")
        if close is None or pd.isna(close):
            continue
        rows.append({
            "date": ts.strftime("%Y-%m-%d"),
            "code": code, "name": None, "market": market,
            "open": float(r["Open"]) if not pd.isna(r["Open"]) else None,
            "high": float(r["High"]) if not pd.isna(r["High"]) else None,
            "low": float(r["Low"]) if not pd.isna(r["Low"]) else None,
            "close": float(close),
            "volume": int(r["Volume"]) if not pd.isna(r["Volume"]) else None,
            "amount": None,
        })
    return rows


def backfill(years=10):
    try:
        import yfinance as yf
    except ImportError:
        print("需要 yfinance：pip install yfinance")
        return 1

    db.init_db()
    codes = list_codes()
    if not codes:
        print("目前沒有任何既有代號（data/prices/ 是空的）。請先跑一次 python fetch.py。")
        return 1

    existing_earliest = prices.earliest_date()
    end_dt = (datetime.strptime(existing_earliest, "%Y-%m-%d")
              if existing_earliest else datetime.utcnow())
    start_dt = end_dt - timedelta(days=365 * years + 5)
    start_str, end_str = start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d")

    sym_map = {yf_symbol(c, m): (c, m) for c, m in codes}
    symbols = list(sym_map)
    print(f"準備回補 {len(symbols)} 檔（4 位數普通股），區間 {start_str} ~ {end_str}"
          f"（不含既有資料，避免蓋掉官方來源），每批 {CHUNK} 檔 ...")

    total = 0
    for i in range(0, len(symbols), CHUNK):
        batch = symbols[i:i + CHUNK]
        try:
            data = yf.download(batch, start=start_str, end=end_str, auto_adjust=False,
                               group_by="ticker", progress=False, threads=True)
        except Exception as e:
            print(f"  [skip batch {i}] {e}")
            continue
        batch_rows = []
        for sym in batch:
            code, market = sym_map[sym]
            try:
                hist = data[sym] if len(batch) > 1 else data
            except (KeyError, Exception):
                continue
            if hist is None or hist.dropna(how="all").empty:
                continue
            batch_rows += _rows_from_hist(hist, code, market)
        total += prices.upsert(batch_rows)
        print(f"  ...{min(i + CHUNK, len(symbols))}/{len(symbols)} 已處理，累計寫入 {total} 筆")

    print(f"回補完成，共寫入 {total} 筆。")
    return 0


if __name__ == "__main__":
    years_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    sys.exit(backfill(years_arg))
