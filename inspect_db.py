"""檢查歷史價量資料（data/prices/*.parquet）是否正確的小工具。

用法：
  python inspect_db.py            # 顯示整體概況 + 抽樣 + 健康檢查
  python inspect_db.py 2330       # 顯示某檔個股最近 10 筆,核對價格是否正確
"""

import sys

import duckdb

import prices


def overview():
    pattern = prices.glob_pattern()
    if not prices.has_data():
        print("data/prices/ 目前是空的，尚無任何資料。")
        return

    total, dmin, dmax, codes, days = duckdb.sql(f"""
        SELECT COUNT(*), MIN(date), MAX(date),
               COUNT(DISTINCT code), COUNT(DISTINCT date)
        FROM read_parquet('{pattern}', union_by_name=True)
    """).fetchone()
    print("=== 整體概況 ===")
    print(f"總筆數    : {total:,}")
    print(f"日期範圍  : {dmin} ~ {dmax}（{days} 個交易日）")
    print(f"不同個股  : {codes}")

    print("\n=== 最新交易日成交量前 5 大 ===")
    rows = duckdb.sql(f"""
        SELECT code, name, close, volume FROM read_parquet('{pattern}', union_by_name=True)
        WHERE date=(SELECT MAX(date) FROM read_parquet('{pattern}', union_by_name=True))
        ORDER BY volume DESC LIMIT 5
    """).fetchall()
    for code, name, close, vol in rows:
        print(f"  {code} {name or '':<6} 收 {round(close, 2):<8} 量 {int(vol or 0):,}")

    print("\n=== 健康檢查 ===")
    bad_close = duckdb.sql(f"""
        SELECT COUNT(*) FROM read_parquet('{pattern}', union_by_name=True) WHERE close IS NULL OR close<=0
    """).fetchone()[0]
    bad_hl = duckdb.sql(f"""
        SELECT COUNT(*) FROM read_parquet('{pattern}', union_by_name=True) WHERE high<low
    """).fetchone()[0]
    dup = duckdb.sql(f"""
        SELECT COUNT(*) FROM (
            SELECT date,code,COUNT(*) c FROM read_parquet('{pattern}', union_by_name=True)
            GROUP BY date,code HAVING c>1
        )
    """).fetchone()[0]
    print(f"  收盤價異常(<=0 或空)  : {bad_close}（應為 0）")
    print(f"  高價 < 低價的筆數       : {bad_hl}（應為 0）")
    print(f"  重複 (date,code)         : {dup}（應為 0，主鍵已保證）")


def show_stock(code):
    if not prices.has_data():
        print("data/prices/ 目前是空的，尚無任何資料。")
        return
    pattern = prices.glob_pattern()
    rows = duckdb.sql(f"""
        SELECT date, name, open, high, low, close, volume FROM read_parquet('{pattern}', union_by_name=True)
        WHERE code=? ORDER BY date DESC LIMIT 10
    """, params=[code]).fetchall()
    if not rows:
        print(f"查無代號 {code}")
        return
    print(f"=== {code} 最近 10 筆（可上網對照當日收盤是否正確）===")
    print(f"{'日期':<12}{'名稱':<8}{'開':>8}{'高':>8}{'低':>8}{'收':>8}{'量':>14}")
    for d, name, o, h, l, cl, v in rows:
        print(f"{d:<12}{name or '':<8}{o:>8}{h:>8}{l:>8}{cl:>8}{(v or 0):>14,.0f}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        show_stock(sys.argv[1].strip())
    else:
        overview()
