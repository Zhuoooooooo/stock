"""SQLite 存取層：只放小的「每日選股歷史」表（pick_history）。

歷史價量資料（daily_price）已改用 Parquet + DuckDB，見 prices.py。
trading_days() 委派給 prices.py，讓 marks.py 不用改。
"""

import sqlite3
from contextlib import contextmanager

import config
import prices

SCHEMA = """
-- 每日選股結果歷史，用來標註「反覆出現」與「觀察轉突破」
CREATE TABLE IF NOT EXISTS pick_history (
    date      TEXT NOT NULL,   -- 入選日期
    code      TEXT NOT NULL,
    list_type TEXT NOT NULL,   -- 'breakout'(突破) 或 'accumulation'(吸籌埋伏)
    PRIMARY KEY (date, code, list_type)
);
CREATE INDEX IF NOT EXISTS idx_hist_code ON pick_history(code, list_type, date);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.executescript(SCHEMA)


def latest_date():
    return prices.latest_date()


def trading_days(limit):
    """最近 N 個交易日（由新到舊）。"""
    return prices.trading_days(limit)


# --- 選股歷史(供標註用) ---

def record_picks(date, list_type, codes):
    """記錄某日某清單的入選代號（重跑同日為冪等）。"""
    if not date or not codes:
        return
    with connect() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO pick_history (date, code, list_type) VALUES (?, ?, ?)",
            [(date, c, list_type) for c in codes],
        )


def code_pick_dates(code, list_type, limit=120):
    """某檔在某清單的歷史入選日期（由新到舊）。"""
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT date FROM pick_history WHERE code=? AND list_type=? "
            "ORDER BY date DESC LIMIT ?", (code, list_type, limit)
        )]
