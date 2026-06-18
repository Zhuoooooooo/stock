"""（選用）首次啟動用：以 yfinance 批次回補歷史日線，讓策略立刻有足夠天數可算。

用法：先跑一次 `python fetch.py` 取得今日全市場代號，再執行本檔。
只回補策略會用到的 4 位數普通股（與 config.ONLY_COMMON_STOCKS 一致），
並以批次方式向 yfinance 下載以加速。抓不到的個股自動略過。
不跑也可以——系統每天累積，約 20 個交易日後策略自然就有完整窗格。
"""

import sys

import pandas as pd

import config
import db

CHUNK = 80  # 每批下載的代號數


def list_codes():
    with db.connect() as conn:
        rows = conn.execute("SELECT DISTINCT code, market FROM daily_price").fetchall()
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


def backfill(period="3mo"):
    try:
        import yfinance as yf
    except ImportError:
        print("需要 yfinance：pip install yfinance")
        return 1

    db.init_db()
    codes = list_codes()
    sym_map = {yf_symbol(c, m): (c, m) for c, m in codes}
    symbols = list(sym_map)
    print(f"準備回補 {len(symbols)} 檔（4 位數普通股），期間 {period}，每批 {CHUNK} 檔 ...")

    total = 0
    for i in range(0, len(symbols), CHUNK):
        batch = symbols[i:i + CHUNK]
        try:
            data = yf.download(batch, period=period, auto_adjust=False,
                               group_by="ticker", progress=False, threads=True)
        except Exception as e:
            print(f"  [skip batch {i}] {e}")
            continue
        for sym in batch:
            code, market = sym_map[sym]
            try:
                hist = data[sym] if len(batch) > 1 else data
            except (KeyError, Exception):
                continue
            if hist is None or hist.dropna(how="all").empty:
                continue
            total += db.upsert_rows(_rows_from_hist(hist, code, market))
        print(f"  ...{min(i + CHUNK, len(symbols))}/{len(symbols)} 已處理，累計寫入 {total} 筆")

    print(f"回補完成，共寫入 {total} 筆。")
    return 0


if __name__ == "__main__":
    sys.exit(backfill())
