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
