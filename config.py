"""集中管理可調整參數。"""

import os

# --- 資料庫 ---
DB_PATH = os.environ.get("DB_PATH", "stocks.db")

# --- 資料來源 ---
TWSE_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
HTTP_TIMEOUT = 30

# --- 選股範圍 ---
# 只看 4 位數代號的普通股（排除 ETF 00xx、權證、特別股等）。設 False 則全收。
ONLY_COMMON_STOCKS = True

# --- 動能策略參數 ---
BREAKOUT_WINDOW = 20      # 突破前 N 日最高價
MA_SHORT = 5              # 短均線
MA_LONG = 20              # 長均線
VOLUME_MA = 5             # 量能均線天數
VOLUME_MULTIPLIER = 1.5   # 今日量需 > N 日均量 × 此倍數（放量）
MIN_CLOSE = 5.0           # 過濾雞蛋水餃股
MIN_VOLUME = 500_000      # 今日最低成交量（股），過濾冷門股
MAX_RESULTS = 30          # 名單最多輸出幾檔
