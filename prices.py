"""歷史價量資料存取層：Parquet（按月分割）+ DuckDB 查詢。

取代原本 db.py 裡 daily_price 表的角色。設計原則：
  - 每個月一個檔案 data/prices/{YYYY-MM}.parquet，只有「當月」的檔案會被重寫，
    已結束的月份永遠不會再被動到（git 歷史增長乾淨）。
  - 查詢一律用 DuckDB 對整個資料夾 glob 讀取，SQL 語法對應原本 SQLite 的邏輯。
"""

import glob
import os

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet

PRICES_DIR = "data/prices"
ADJ_PATH = "data/adj_factors.parquet"   # 除權息還原因子（date, code, factor）

COLUMNS = ["date", "code", "name", "market", "open", "high", "low", "close", "volume", "amount"]

# 明確指定 schema 再寫檔：某些月份（例如 yfinance 回補的資料）name/amount 整欄都是 None，
# 若讓 pyarrow 自行推斷型別會寫成 NULL 型欄位，導致 DuckDB glob 讀取多個檔案時
# 「以第一個檔案的 schema 為準」而在其他檔案的同一欄位型別不同時噴錯。
PA_SCHEMA = pa.schema([
    ("date", pa.string()),
    ("code", pa.string()),
    ("name", pa.string()),
    ("market", pa.string()),
    ("open", pa.float64()),
    ("high", pa.float64()),
    ("low", pa.float64()),
    ("close", pa.float64()),
    ("volume", pa.float64()),
    ("amount", pa.float64()),
])

# 讀取端也加 union_by_name=True 當第二層防線：即使哪天又混進 schema 不一致的檔案，
# 用欄位名而非欄位順序/型別對齊來合併，比直接噴錯更保險。


def _month_path(yyyymm: str) -> str:
    return os.path.join(PRICES_DIR, f"{yyyymm}.parquet")


def glob_pattern() -> str:
    return os.path.join(PRICES_DIR, "*.parquet").replace("\\", "/")


def has_data() -> bool:
    return bool(glob.glob(os.path.join(PRICES_DIR, "*.parquet")))


def upsert(rows):
    """rows: list of dict（欄位同 COLUMNS）。以 (date, code) 為主鍵覆蓋寫入對應月檔。

    語義對應原 db.upsert_rows：同一 (date, code) 再次寫入時，name/market 若新值為空則保留舊值，
    其餘欄位以新值覆蓋。
    """
    if not rows:
        return 0

    os.makedirs(PRICES_DIR, exist_ok=True)
    new_df = pd.DataFrame(rows)
    for col in COLUMNS:
        if col not in new_df.columns:
            new_df[col] = None
    new_df = new_df[COLUMNS]
    new_df["_yyyymm"] = new_df["date"].str.slice(0, 7)

    written = 0
    for yyyymm, group in new_df.groupby("_yyyymm"):
        group = group.drop(columns="_yyyymm")
        path = _month_path(yyyymm)
        if os.path.exists(path):
            old_df = pd.read_parquet(path)
            merged = pd.concat([old_df, group], ignore_index=True)
            # name/market：新值為空則保留舊值（COALESCE 語義）
            merged["_new"] = merged.index >= len(old_df)
            merged = merged.sort_values("_new").drop_duplicates(
                subset=["date", "code"], keep="last"
            )
            # 找回被丟棄的舊 name/market（當新資料沒帶 name/market 時）
            old_lookup = old_df.set_index(["date", "code"])[["name", "market"]]
            merged = merged.set_index(["date", "code"])
            for col in ("name", "market"):
                need_fill = merged[col].isna() & merged.index.isin(old_lookup.index)
                if need_fill.any():
                    merged.loc[need_fill, col] = old_lookup.loc[
                        merged.index[need_fill], col
                    ].values
            merged = merged.reset_index().drop(columns="_new")
        else:
            merged = group

        merged = merged[COLUMNS].sort_values(["date", "code"]).reset_index(drop=True)
        for col in ("date", "code", "name", "market"):
            merged[col] = merged[col].astype("string").astype(object).where(merged[col].notna(), None)
        for col in ("open", "high", "low", "close", "volume", "amount"):
            merged[col] = pd.to_numeric(merged[col], errors="coerce")

        table = pa.Table.from_pandas(merged, schema=PA_SCHEMA, preserve_index=False)
        # 寫到暫存檔再 rename，確保任何時候讀者看到的都是完整檔案
        # （就地覆寫原檔中途被讀取或中斷會拿到壞掉的 parquet）
        tmp_path = path + ".tmp"
        pa.parquet.write_table(table, tmp_path, compression="snappy")
        os.replace(tmp_path, path)
        written += len(group)

    return written


def existing_dates(start: str, end: str) -> set:
    """[start, end] 區間內已存在的交易日期集合（缺日偵測用）。"""
    if not has_data():
        return set()
    pattern = glob_pattern()
    df = duckdb.sql(f"""
        SELECT DISTINCT date FROM read_parquet('{pattern}', union_by_name=True)
        WHERE date BETWEEN '{start}' AND '{end}'
    """).df()
    return set(df["date"].tolist())


# --- 除權息還原因子 ---
# 原始價永遠存 raw；讀取時才往前還原：除權息日之前的 OHLC 乘上
# factor（= 參考價 / 除權息前收盤價），消除除權息跳空對突破/ROC/均線的污染。
# 今日價格不受影響（因子只套用到除權息日之前的列），名單顯示的收盤仍是實際價。

def upsert_adj_factors(rows) -> int:
    """rows: list of dict(date, code, factor)。以 (date, code) 為主鍵覆蓋。"""
    rows = [r for r in rows if r.get("factor") and 0 < r["factor"] != 1.0]
    if not rows:
        return 0
    os.makedirs(os.path.dirname(ADJ_PATH), exist_ok=True)
    new_df = pd.DataFrame(rows)[["date", "code", "factor"]]
    if os.path.exists(ADJ_PATH):
        old_df = pd.read_parquet(ADJ_PATH)
        merged = pd.concat([old_df, new_df], ignore_index=True)
        merged = merged.drop_duplicates(subset=["date", "code"], keep="last")
    else:
        merged = new_df.drop_duplicates(subset=["date", "code"], keep="last")
    merged = merged.sort_values(["date", "code"]).reset_index(drop=True)
    tmp_path = ADJ_PATH + ".tmp"
    merged.to_parquet(tmp_path, index=False)
    os.replace(tmp_path, ADJ_PATH)
    return len(new_df)


def _apply_adjustment(df: pd.DataFrame) -> pd.DataFrame:
    """就地把 df 的 OHLC 還原權息，並保留 raw_close（成交值估算用實際價）。"""
    df["raw_close"] = df["close"]
    if df.empty or not os.path.exists(ADJ_PATH):
        return df
    factors = pd.read_parquet(ADJ_PATH)
    lo, hi = df["date"].min(), df["date"].max()
    # 只需窗格內的除權息事件；窗格之後的事件對所有列等比例縮放，不影響相對比較
    factors = factors[(factors["date"] > lo) & (factors["date"] <= hi)]
    for _, f in factors.iterrows():
        mask = (df["code"] == f["code"]) & (df["date"] < f["date"])
        if mask.any():
            df.loc[mask, ["open", "high", "low", "close"]] *= f["factor"]
    return df


def load_recent(lookback_trading_days: int) -> pd.DataFrame:
    """對應原 strategy.load_recent：最近 N 個交易日的所有列（OHLC 已還原權息）。"""
    if not has_data():
        return pd.DataFrame(columns=COLUMNS + ["raw_close"])
    pattern = glob_pattern()
    df = duckdb.sql(f"""
        WITH d AS (
            SELECT DISTINCT date FROM read_parquet('{pattern}', union_by_name=True)
            ORDER BY date DESC LIMIT {int(lookback_trading_days)}
        )
        SELECT p.* FROM read_parquet('{pattern}', union_by_name=True) p
        JOIN d ON p.date = d.date
    """).df()
    return _apply_adjustment(df)


def trading_days(limit: int):
    """最近 N 個交易日（由新到舊）。"""
    if not has_data():
        return []
    pattern = glob_pattern()
    df = duckdb.sql(f"""
        SELECT DISTINCT date FROM read_parquet('{pattern}', union_by_name=True)
        ORDER BY date DESC LIMIT {int(limit)}
    """).df()
    return df["date"].tolist()


def latest_date():
    if not has_data():
        return None
    pattern = glob_pattern()
    res = duckdb.sql(f"SELECT MAX(date) FROM read_parquet('{pattern}', union_by_name=True)").fetchall()
    return res[0][0] if res and res[0] else None


def distinct_codes():
    """給 backfill.py 用：目前資料裡有哪些 (code, market)。"""
    if not has_data():
        return []
    pattern = glob_pattern()
    df = duckdb.sql(f"SELECT DISTINCT code, market FROM read_parquet('{pattern}', union_by_name=True)").df()
    return list(df.itertuples(index=False, name=None))


def earliest_date():
    if not has_data():
        return None
    pattern = glob_pattern()
    res = duckdb.sql(f"SELECT MIN(date) FROM read_parquet('{pattern}', union_by_name=True)").fetchall()
    return res[0][0] if res and res[0] else None


def row_count():
    if not has_data():
        return 0
    pattern = glob_pattern()
    return duckdb.sql(f"SELECT COUNT(*) FROM read_parquet('{pattern}', union_by_name=True)").fetchall()[0][0]
