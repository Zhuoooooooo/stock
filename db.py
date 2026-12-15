"""SQLite 存取層：選股歷史（pick_history）、除權息因子（adj_factors）、
三大法人買賣超（chip_daily）。

這三張都是小表，放 stocks.db 的好處：workflow 本來就會 commit stocks.db，
不需要改 workflow 的 git add 清單。歷史價量大表仍用 Parquet，見 prices.py。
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

-- 除權息還原因子（factor = 參考價 / 除權息前收盤價）
CREATE TABLE IF NOT EXISTS adj_factors (
    date   TEXT NOT NULL,
    code   TEXT NOT NULL,
    factor REAL NOT NULL,
    PRIMARY KEY (date, code)
);

-- 三大法人買賣超（單位：股）
CREATE TABLE IF NOT EXISTS chip_daily (
    date        TEXT NOT NULL,
    code        TEXT NOT NULL,
    foreign_net REAL,
    trust_net   REAL,
    dealer_net  REAL,
    total_net   REAL,
    PRIMARY KEY (date, code)
);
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


# --- 除權息因子 ---

def upsert_adj_factors(rows) -> int:
    rows = [r for r in rows if r.get("factor") and 0 < r["factor"] != 1.0]
    if not rows:
        return 0
    init_db()
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO adj_factors (date, code, factor) VALUES (?, ?, ?)",
            [(r["date"], r["code"], r["factor"]) for r in rows],
        )
    return len(rows)


def adj_factors_between(start: str, end: str):
    """[(date, code, factor), ...]，區間 (start, end]。"""
    init_db()
    with connect() as conn:
        return conn.execute(
            "SELECT date, code, factor FROM adj_factors WHERE date > ? AND date <= ?",
            (start, end),
        ).fetchall()


def adj_earliest_date():
    init_db()
    with connect() as conn:
        row = conn.execute("SELECT MIN(date) FROM adj_factors").fetchone()
    return row[0] if row else None


# --- 三大法人買賣超 ---

def upsert_chips(rows) -> int:
    if not rows:
        return 0
    init_db()
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO chip_daily "
            "(date, code, foreign_net, trust_net, dealer_net, total_net) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(r["date"], r["code"], r.get("foreign_net"), r.get("trust_net"),
              r.get("dealer_net"), r.get("total_net")) for r in rows],
        )
    return len(rows)


def chip_dates_between(start: str, end: str) -> set:
    init_db()
    with connect() as conn:
        return {r[0] for r in conn.execute(
            "SELECT DISTINCT date FROM chip_daily WHERE date BETWEEN ? AND ?",
            (start, end))}


def chip_recent(lookback_trading_days: int):
    """最近 N 個交易日的法人資料 [(date, code, foreign_net, trust_net), ...]。"""
    init_db()
    with connect() as conn:
        return conn.execute(
            """SELECT date, code, foreign_net, trust_net FROM chip_daily
               WHERE date IN (SELECT DISTINCT date FROM chip_daily
                              ORDER BY date DESC LIMIT ?)
               ORDER BY date""",
            (int(lookback_trading_days),),
        ).fetchall()


def chip_day_count() -> int:
    init_db()
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(DISTINCT date) FROM chip_daily").fetchone()[0]


def code_pick_dates(code, list_type, limit=120):
    """某檔在某清單的歷史入選日期（由新到舊）。"""
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT date FROM pick_history WHERE code=? AND list_type=? "
            "ORDER BY date DESC LIMIT ?", (code, list_type, limit)
        )]
