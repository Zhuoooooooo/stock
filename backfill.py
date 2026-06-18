"""（選用）首次啟動用：以 yfinance 回補歷史日線，讓策略立刻有足夠天數可算。

用法：先跑一次 `python fetch.py` 取得今日全市場代號，再執行本檔。
本檔會針對 DB 已存在的代號回補最近約 3 個月資料；抓不到的個股略過。
不跑也可以——系統每天累積，約 20 個交易日後策略自然就有完整窗格。
"""

import sys

import pandas as pd

import db


def list_codes():
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT code, market FROM daily_price"
        ).fetchall()
    return rows


def yf_symbol(code, market):
    # yfinance 台股代號：上市 .TW、上櫃 .TWO
    return f"{code}.{'TWO' if market == 'TPEx' else 'TW'}"


def backfill(period="3mo"):
    try:
        import yfinance as yf
    except ImportError:
        print("需要 yfinance：pip install yfinance")
        return 1

    db.init_db()
    codes = list_codes()
    print(f"準備回補 {len(codes)} 檔，期間 {period} ...")
    total = 0
    for i, (code, market) in enumerate(codes, 1):
        sym = yf_symbol(code, market)
        try:
            hist = yf.Ticker(sym).history(period=period, auto_adjust=False)
        except Exception as e:
            print(f"  [skip] {sym}: {e}")
            continue
        if hist is None or hist.empty:
            continue
        rows = []
        for ts, r in hist.iterrows():
            if pd.isna(r["Close"]):
                continue
            rows.append({
                "date": ts.strftime("%Y-%m-%d"),
                "code": code, "name": None, "market": market,
                "open": float(r["Open"]), "high": float(r["High"]),
                "low": float(r["Low"]), "close": float(r["Close"]),
                "volume": int(r["Volume"]) if not pd.isna(r["Volume"]) else None,
                "amount": None,
            })
        total += db.upsert_rows(rows)
        if i % 100 == 0:
            print(f"  ...{i}/{len(codes)} 已處理")
    print(f"回補完成，共寫入 {total} 筆。")
    return 0


if __name__ == "__main__":
    sys.exit(backfill())
