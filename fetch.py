"""從證交所 / 櫃買中心官方 OpenAPI 抓取「當日全市場」日線資料。

兩個端點都免金鑰、免費，且一次回傳當天所有個股，不需逐檔呼叫。
"""

import time

import requests

import config
import db
import prices


def _get_json(url):
    """GET url 並回傳 JSON；失敗時依 config 設定重試幾次（官方 API 偶爾會暫時性失敗）。"""
    last_err = None
    for attempt in range(1, config.HTTP_RETRIES + 1):
        try:
            r = requests.get(url, timeout=config.HTTP_TIMEOUT)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            if attempt < config.HTTP_RETRIES:
                time.sleep(config.HTTP_RETRY_DELAY)
    raise last_err


def roc_to_iso(roc: str) -> str:
    """民國日期字串 '1150617' -> '2026-06-17'。"""
    roc = roc.strip()
    year = int(roc[:-4]) + 1911
    month = roc[-4:-2]
    day = roc[-2:]
    return f"{year}-{month}-{day}"


def _num(v):
    """把 API 的字串數值轉成 float；空值 / '--' 視為 None。"""
    if v is None:
        return None
    s = str(v).replace(",", "").replace("+", "").strip()
    if s in ("", "--", "---", "X", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _int(v):
    f = _num(v)
    return int(f) if f is not None else None


def fetch_twse():
    """上市（TWSE）。"""
    rows = []
    for d in _get_json(config.TWSE_URL):
        rows.append({
            "date": roc_to_iso(d["Date"]),
            "code": d["Code"].strip(),
            "name": d["Name"].strip(),
            "market": "TWSE",
            "open": _num(d.get("OpeningPrice")),
            "high": _num(d.get("HighestPrice")),
            "low": _num(d.get("LowestPrice")),
            "close": _num(d.get("ClosingPrice")),
            "volume": _int(d.get("TradeVolume")),
            "amount": _int(d.get("TradeValue")),
        })
    return rows


def fetch_tpex():
    """上櫃（TPEx）。"""
    rows = []
    for d in _get_json(config.TPEX_URL):
        rows.append({
            "date": roc_to_iso(d["Date"]),
            "code": d["SecuritiesCompanyCode"].strip(),
            "name": d["CompanyName"].strip(),
            "market": "TPEx",
            "open": _num(d.get("Open")),
            "high": _num(d.get("High")),
            "low": _num(d.get("Low")),
            "close": _num(d.get("Close")),
            "volume": _int(d.get("TradingShares")),
            "amount": _int(d.get("TransactionAmount")),
        })
    return rows


def fetch_all():
    """抓上市 + 上櫃，寫入 Parquet，回傳 (筆數, 資料日期)。"""
    db.init_db()
    rows = []
    for source in (fetch_twse, fetch_tpex):
        try:
            rows += source()
        except Exception as e:  # 單一來源失敗不影響另一個
            print(f"[warn] {source.__name__} 失敗：{e}")
    # 只留有收盤價的資料
    rows = [r for r in rows if r["close"] is not None]
    n = prices.upsert(rows)
    data_date = max((r["date"] for r in rows), default=None)
    return n, data_date


if __name__ == "__main__":
    n, d = fetch_all()
    print(f"已寫入 {n} 筆，資料日期 = {d}")
