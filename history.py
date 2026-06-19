"""查詢每日選股歷史(來自 pick_history 表)。

用法:
  python history.py                 # 列出有記錄的日期與每日入選數
  python history.py 2026-06-18      # 顯示該日兩張清單的代號
  python history.py 2330            # 顯示某檔曾在哪些日期、上哪一張清單

完整的每日名單(含當天各項數據)另存於 history/{日期}-picks.md / -watchlist.md。
"""

import sys

import db

LABEL = {"breakout": "突破(出手池)", "accumulation": "吸籌埋伏(觀察池)"}


def list_days():
    with db.connect() as c:
        rows = c.execute(
            "SELECT date, list_type, COUNT(*) FROM pick_history "
            "GROUP BY date, list_type ORDER BY date DESC"
        ).fetchall()
    if not rows:
        print("尚無任何選股歷史(pick_history 為空)。跑過 run_daily.py 後才會有記錄。")
        return
    print("=== 每日入選統計 ===")
    agg = {}
    for date, lt, n in rows:
        agg.setdefault(date, {})[lt] = n
    for date in sorted(agg, reverse=True):
        b = agg[date].get("breakout", 0)
        a = agg[date].get("accumulation", 0)
        print(f"  {date}　突破 {b} 檔　/　觀察 {a} 檔")


def show_day(date):
    with db.connect() as c:
        rows = c.execute(
            "SELECT list_type, code FROM pick_history WHERE date=? ORDER BY list_type, code",
            (date,),
        ).fetchall()
    if not rows:
        print(f"{date} 無記錄。")
        return
    print(f"=== {date} 入選清單 ===")
    for lt in ("breakout", "accumulation"):
        codes = [code for t, code in rows if t == lt]
        print(f"\n[{LABEL[lt]}] 共 {len(codes)} 檔")
        print("  " + " ".join(codes) if codes else "  (無)")


def show_stock(code):
    with db.connect() as c:
        rows = c.execute(
            "SELECT date, list_type FROM pick_history WHERE code=? ORDER BY date DESC",
            (code,),
        ).fetchall()
    if not rows:
        print(f"{code} 從未入選。")
        return
    print(f"=== {code} 入選歷史 ===")
    for date, lt in rows:
        print(f"  {date}　{LABEL[lt]}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        list_days()
    else:
        arg = sys.argv[1].strip()
        if "-" in arg and len(arg) == 10:   # 看起來是日期 YYYY-MM-DD
            show_day(arg)
        else:
            show_stock(arg)
