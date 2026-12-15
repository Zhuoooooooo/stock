"""籌碼資料層：三大法人買賣超（外資 / 投信 / 自營商）。

來源（官方免費 API，可查指定日期，故可回補歷史）：
- 上市：TWSE T86 三大法人買賣超日報
- 上櫃：TPEx 三大法人買賣明細

存 stocks.db 的 chip_daily 表，
欄位：date, code, foreign_net, trust_net, dealer_net, total_net（單位：股）。

用法：
  python chips.py            # 補最近 14 天缺日
  python chips.py backfill 90  # 回補最近 90 個曆日（首次啟用建議跑，讓 20 日指標有資料）
"""

import sys
from datetime import date, timedelta

import pandas as pd

import db
from fetch import _get_json, _int

TWSE_INSTI_URL = ("https://www.twse.com.tw/rwd/zh/fund/T86"
                  "?date={date}&selectType=ALLBUT0999&response=json")
TPEX_INSTI_URL = ("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"
                  "?date={date}&type=Daily&sect=EW&response=json")


def fetch_twse_insti(iso_date: str):
    payload = _get_json(TWSE_INSTI_URL.format(date=iso_date.replace("-", "")))
    fields = payload.get("fields") or []
    if "證券代號" not in fields:
        return []
    idx = {name: i for i, name in enumerate(fields)}
    rows = []
    for d in payload.get("data") or []:
        rows.append({
            "date": iso_date,
            "code": str(d[idx["證券代號"]]).strip(),
            "foreign_net": _int(d[idx["外陸資買賣超股數(不含外資自營商)"]]),
            "trust_net": _int(d[idx["投信買賣超股數"]]),
            "dealer_net": _int(d[idx["自營商買賣超股數"]]),
            "total_net": _int(d[idx["三大法人買賣超股數"]]),
        })
    return rows


def fetch_tpex_insti(iso_date: str):
    """TPEx 欄位名稱重複（多組買進/賣出/買賣超），依固定順序取索引：
    外資(不含自營) 2-4、外資自營 5-7、外資合計 8-10、投信 11-13、
    自營自行 14-16、自營避險 17-19、自營合計 20-22、總計 23。"""
    payload = _get_json(TPEX_INSTI_URL.format(date=iso_date.replace("-", "/")))
    for table in payload.get("tables", []):
        fields = table.get("fields") or []
        if not fields or fields[0] != "代號":
            continue
        rows = []
        for d in table.get("data") or []:
            rows.append({
                "date": iso_date,
                "code": str(d[0]).strip(),
                "foreign_net": _int(d[4]),
                "trust_net": _int(d[13]),
                "dealer_net": _int(d[22]),
                "total_net": _int(d[23]),
            })
        return rows
    return []


def upsert(rows) -> int:
    """存 stocks.db 的 chip_daily 表（workflow 本來就會 commit stocks.db）。"""
    return db.upsert_chips(rows)


def update(end_iso: str, days: int = 14) -> int:
    """補抓 [end-days, end] 內缺的平日法人資料。假日兩市場皆空自動跳過；
    單一市場失敗只警告（籌碼是輔助欄位，不擋選股主流程）。"""
    # 首次啟用自動回補：歷史不足 45 個交易日時擴大到 90 曆日，
    # 讓 20 日籌碼指標不用等一個月（一次性，之後只補缺日）
    if db.chip_day_count() < 45:
        days = max(days, 90)
    end = date.fromisoformat(end_iso)
    start = end - timedelta(days=days)
    have = db.chip_dates_between(start.isoformat(), end_iso)
    total = 0
    day = start
    while day <= end:
        iso = day.isoformat()
        day += timedelta(days=1)
        if date.fromisoformat(iso).weekday() >= 5 or iso in have:
            continue
        try:
            rows = fetch_twse_insti(iso) + fetch_tpex_insti(iso)
        except Exception as e:
            print(f"[warn] 籌碼 {iso} 抓取失敗：{e}")
            continue
        if rows:
            total += upsert(rows)
            print(f"[chips] {iso}：{len(rows)} 筆")
    return total


def metrics_by_code(lookback: int = 25) -> dict:
    """每檔籌碼指標：外資+投信近 5/20 日累計買超（股）、連買天數。

    連買以「外資+投信當日買超 > 0」計，自最新一日往回數。
    資料不足的檔不回傳，呼叫端顯示空白。
    """
    rows = db.chip_recent(lookback)
    if not rows:
        return {}
    df = pd.DataFrame(rows, columns=["date", "code", "foreign_net", "trust_net"])
    df["ft_net"] = df["foreign_net"].fillna(0) + df["trust_net"].fillna(0)
    out = {}
    for code, g in df.sort_values("date").groupby("code"):
        ft = g["ft_net"].tolist()
        streak = 0
        for v in reversed(ft):
            if v > 0:
                streak += 1
            else:
                break
        out[code] = {
            "ft_5d": sum(ft[-5:]),
            "ft_20d": sum(ft[-20:]),
            "ft_streak": streak,
            "days": len(ft),
        }
    return out


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 90
        print(f"回補最近 {days} 天法人資料...")
        n = update(date.today().isoformat(), days=days)
        print(f"完成，共寫入 {n} 筆")
    else:
        print(f"已補法人資料 {update(date.today().isoformat())} 筆")
