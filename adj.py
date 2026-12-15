"""除權息還原因子抓取。

因子 = 除權息參考價 / 除權息前收盤價，存入 stocks.db 的 adj_factors 表，
prices.load_recent() 讀取時把除權息日之前的 OHLC 乘上因子往前還原。

來源：
- 上市：TWSE TWT49U 除權除息計算結果表，可查日期區間（可回補歷史）。
- 上櫃：TPEx tpex_exright_daily，只回傳最新一日，靠每日排程累積；
  歷史上櫃因子無法由此端點回補（已知限制，見 README）。

用法：
  python adj.py            # 更新最近 45 天（每日流程呼叫 update()）
  python adj.py backfill 10  # 回補上市近 10 年因子（一次性）
"""

import sys
from datetime import date, timedelta

import config
import prices
from fetch import _get_json, _num, roc_to_iso


def _twse_factors(start: date, end: date):
    payload = _get_json(config.TWSE_EXRIGHT_URL.format(
        start=start.strftime("%Y%m%d"), end=end.strftime("%Y%m%d")))
    fields = payload.get("fields") or []
    idx = {name: i for i, name in enumerate(fields)}
    rows = []
    for d in payload.get("data") or []:
        prev_close = _num(d[idx["除權息前收盤價"]])
        ref_price = _num(d[idx["除權息參考價"]])
        if not prev_close or not ref_price:
            continue
        # 資料日期格式：'115年06月01日'
        raw = str(d[idx["資料日期"]]).replace("年", "").replace("月", "").replace("日", "")
        rows.append({
            "date": roc_to_iso(raw),
            "code": str(d[idx["股票代號"]]).strip(),
            "factor": ref_price / prev_close,
        })
    return rows


def _tpex_factors():
    rows = []
    for d in _get_json(config.TPEX_EXRIGHT_URL):
        prev_close = _num(d.get("ClosePriceBeforeExRightsDiviend"))
        ref_price = _num(d.get("ExRightsDiviendQuote"))
        if not prev_close or not ref_price:
            continue
        rows.append({
            "date": roc_to_iso(d["Date"]),
            "code": str(d["SecuritiesCompanyCode"]).strip(),
            "factor": ref_price / prev_close,
        })
    return rows


def update(days: int = 45) -> int:
    """更新近期因子（上市區間查詢 + 上櫃最新一日）。單一來源失敗只警告。

    首次啟用（因子表為空）自動回補上市 10 年歷史，不需手動跑 backfill。
    """
    import db
    if db.adj_earliest_date() is None:
        print("[adj] 因子表為空，自動回補上市 10 年歷史...")
        try:
            backfill(10)
        except Exception as e:
            print(f"[warn] 上市因子自動回補失敗：{e}")
    end = date.today()
    start = end - timedelta(days=days)
    total = 0
    for name, fn in (("TWSE", lambda: _twse_factors(start, end)),
                     ("TPEx", _tpex_factors)):
        try:
            total += prices.upsert_adj_factors(fn())
        except Exception as e:
            print(f"[warn] 除權息因子 {name} 更新失敗：{e}")
    return total


def backfill(years: int = 10) -> int:
    """回補上市歷史因子（逐年查詢，避免單次區間過大）。"""
    total = 0
    end = date.today()
    for _ in range(years):
        start = end - timedelta(days=365)
        total += prices.upsert_adj_factors(_twse_factors(start, end))
        print(f"  {start} ~ {end}：累計 {total} 筆")
        end = start - timedelta(days=1)
    print("注意：上櫃歷史因子無法回補，僅自每日排程啟用後累積。")
    return total


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        sys.exit(0 if backfill(int(sys.argv[2]) if len(sys.argv) > 2 else 10) >= 0 else 1)
    print(f"已更新除權息因子 {update()} 筆")
