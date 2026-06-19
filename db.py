"""SQLite 存取層：建表與寫入日線資料。"""

import sqlite3
from contextlib import contextmanager

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_price (
    date    TEXT    NOT NULL,   -- ISO 日期 'YYYY-MM-DD'
    code    TEXT    NOT NULL,   -- 股票代號
    name    TEXT,
    market  TEXT,               -- 'TWSE'(上市) 或 'TPEx'(上櫃)
    open    REAL,
    high    REAL,
    low     REAL,
    close   REAL,
    volume  INTEGER,            -- 成交量（股）
    amount  INTEGER,            -- 成交金額（元）
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_code_date ON daily_price(code, date);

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


def upsert_rows(rows):
    """rows: list of dict（欄位同 daily_price）。以 (date, code) 為主鍵覆蓋寫入。"""
    if not rows:
        return 0
    sql = """
        INSERT INTO daily_price (date, code, name, market, open, high, low, close, volume, amount)
        VALUES (:date, :code, :name, :market, :open, :high, :low, :close, :volume, :amount)
        ON CONFLICT(date, code) DO UPDATE SET
            name=COALESCE(excluded.name, name), market=COALESCE(excluded.market, market),
            open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
            volume=excluded.volume, amount=excluded.amount
    """
    with connect() as conn:
        conn.executemany(sql, rows)
    return len(rows)


def latest_date():
    with connect() as conn:
        cur = conn.execute("SELECT MAX(date) FROM daily_price")
        return cur.fetchone()[0]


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


def trading_days(limit):
    """最近 N 個交易日（由新到舊）。"""
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT date FROM daily_price ORDER BY date DESC LIMIT ?", (limit,)
        )]


def code_pick_dates(code, list_type, limit=120):
    """某檔在某清單的歷史入選日期（由新到舊）。"""
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT date FROM pick_history WHERE code=? AND list_type=? "
            "ORDER BY date DESC LIMIT ?", (code, list_type, limit)
        )]
