"""從證交所 / 櫃買中心官方 OpenAPI 抓取「當日全市場」日線資料。

兩個端點都免金鑰、免費，且一次回傳當天所有個股，不需逐檔呼叫。
"""

import time
from datetime import date, timedelta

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


def _validate(rows, market, min_rows):
    """單一市場完整性驗證：筆數足夠、全部同一日期。回傳資料日期。"""
    if len(rows) < min_rows:
        raise RuntimeError(f"{market} 筆數異常：{len(rows)} < {min_rows}，疑似資料不完整")
    dates = {r["date"] for r in rows}
    if len(dates) != 1:
        raise RuntimeError(f"{market} 日期不一致：{sorted(dates)}")
    return dates.pop()


def fetch_twse_date(iso_date: str):
    """指定日期上市行情（缺日補抓）。假日回傳空 list。"""
    payload = _get_json(config.TWSE_DATE_URL.format(date=iso_date.replace("-", "")))
    for table in payload.get("tables", []):
        fields = table.get("fields") or []
        if "證券代號" not in fields or "收盤價" not in fields:
            continue
        idx = {name: i for i, name in enumerate(fields)}
        rows = []
        for d in table.get("data") or []:
            rows.append({
                "date": iso_date,
                "code": str(d[idx["證券代號"]]).strip(),
                "name": str(d[idx["證券名稱"]]).strip(),
                "market": "TWSE",
                "open": _num(d[idx["開盤價"]]),
                "high": _num(d[idx["最高價"]]),
                "low": _num(d[idx["最低價"]]),
                "close": _num(d[idx["收盤價"]]),
                "volume": _int(d[idx["成交股數"]]),
                "amount": _int(d[idx["成交金額"]]),
            })
        return [r for r in rows if r["close"] is not None]
    return []


def fetch_tpex_date(iso_date: str):
    """指定日期上櫃行情（缺日補抓）。假日回傳空 list。"""
    payload = _get_json(config.TPEX_DATE_URL.format(date=iso_date.replace("-", "/")))
    for table in payload.get("tables", []):
        fields = table.get("fields") or []
        if "代號" not in fields or "收盤" not in fields:
            continue
        idx = {name: i for i, name in enumerate(fields)}
        rows = []
        for d in table.get("data") or []:
            rows.append({
                "date": iso_date,
                "code": str(d[idx["代號"]]).strip(),
                "name": str(d[idx["名稱"]]).strip(),
                "market": "TPEx",
                "open": _num(d[idx["開盤"]]),
                "high": _num(d[idx["最高"]]),
                "low": _num(d[idx["最低"]]),
                "close": _num(d[idx["收盤"]]),
                "volume": _int(d[idx["成交股數"]]),
                "amount": _int(d[idx["成交金額(元)"]]),
            })
        return [r for r in rows if r["close"] is not None]
    return []


def _fill_gaps(data_date: str) -> int:
    """檢查最近 GAP_FILL_DAYS 天內的缺日並補抓。

    舊版只抓最新一天：Actions 掛掉或 API 延遲超過一天，中間交易日永久缺失。
    平日但兩市場都無資料視為假日跳過；只有單一市場有資料不寫入（避免半套）。
    """
    end = date.fromisoformat(data_date)
    start = end - timedelta(days=config.GAP_FILL_DAYS)
    have = prices.existing_dates(start.isoformat(), data_date)
    filled = 0
    day = start
    while day < end:
        day += timedelta(days=1)
        iso = day.isoformat()
        if day.weekday() >= 5 or iso in have:
            continue
        try:
            twse_rows = fetch_twse_date(iso)
            tpex_rows = fetch_tpex_date(iso)
        except Exception as e:
            print(f"[warn] 缺日補抓 {iso} 失敗：{e}")
            continue
        if not twse_rows and not tpex_rows:
            continue  # 假日
        if len(twse_rows) < config.TWSE_MIN_ROWS or len(tpex_rows) < config.TPEX_MIN_ROWS:
            print(f"[warn] {iso} 單一市場資料不完整（上市 {len(twse_rows)}、"
                  f"上櫃 {len(tpex_rows)}），不寫入")
            continue
        filled += prices.upsert(twse_rows + tpex_rows)
        print(f"[gap-fill] 補上 {iso}：{len(twse_rows) + len(tpex_rows)} 筆")
    return filled


def fetch_all():
    """抓上市 + 上櫃，驗證完整後寫入 Parquet，回傳 (筆數, 資料日期)。

    任一市場失敗、日期不一致或筆數異常時 raise、不寫入任何資料：
    舊版會靜默產出半套名單，且隔天因日期相同被 skip，缺的那半永遠補不回來。
    讓 workflow 失敗（紅燈）比產出錯誤名單好。
    """
    db.init_db()
    # 上櫃 API 更新比上市早，清晨排程可能遇到兩邊日期差一天：
    # 不直接失敗，每 15 分鐘重試、最多等 4 小時讓上市 API 同步
    # （排程可提前觸發避開 GitHub 延遲，資料沒更新就等到更新為止）
    # （等效於把排程延後，且比改 cron 更穩；workflow 檔案 App 無權限修改）
    last_err = None
    for attempt in range(1, 17):
        try:
            twse_rows = [r for r in fetch_twse() if r["close"] is not None]
            tpex_rows = [r for r in fetch_tpex() if r["close"] is not None]
            twse_date = _validate(twse_rows, "TWSE", config.TWSE_MIN_ROWS)
            tpex_date = _validate(tpex_rows, "TPEx", config.TPEX_MIN_ROWS)
            if twse_date != tpex_date:
                # 「最新」批次 API 常有一邊慢一天，改用指定日期 API 抓較新那天：
                # 兩邊都抓得到且筆數足夠就直接用，不必等批次同步
                target = max(twse_date, tpex_date)
                tw = fetch_twse_date(target)
                tp = fetch_tpex_date(target)
                if (len(tw) >= config.TWSE_MIN_ROWS
                        and len(tp) >= config.TPEX_MIN_ROWS):
                    print(f"[fetch] 批次日期不一致（{twse_date} vs {tpex_date}），"
                          f"改用指定日期 API 取得 {target}")
                    twse_rows, tpex_rows, twse_date = tw, tp, target
                    break
                raise RuntimeError(
                    f"上市/上櫃資料日期不一致（{twse_date} vs {tpex_date}），"
                    f"指定日期 API 亦未齊（上市 {len(tw)}、上櫃 {len(tp)}）")
            break
        except Exception as e:
            last_err = e
            if attempt == 16:
                raise
            print(f"[fetch] 第 {attempt} 次嘗試未同步：{e}，15 分鐘後重試")
            time.sleep(900)
    n = prices.upsert(twse_rows + tpex_rows)
    _fill_gaps(twse_date)
    return n, twse_date


if __name__ == "__main__":
    n, d = fetch_all()
    print(f"已寫入 {n} 筆，資料日期 = {d}")
