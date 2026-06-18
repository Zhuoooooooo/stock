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

# 區間突破
BREAKOUT_WINDOW = 20      # 今日收盤需 > 過去 N 日最高價
VOLUME_MA = 5             # 量能均線天數
VOLUME_MULTIPLIER = 1.5   # 今日量需 > N 日均量 × 此倍數（突破當天要放量）

# 趨勢確認（多頭排列）
MA_SHORT = 5              # 短均線
MA_LONG = 20             # 長均線

# 動能（價格動能 + 相對強弱）
ROC_WINDOW = 20           # 動能回看天數（N 日報酬率）
MIN_MOMENTUM_PCT = 5.0    # N 日漲幅至少 +5% 才算有動能
RSI_PERIOD = 14           # RSI 週期
MIN_RSI = 55.0            # RSI 需 > 此值（站在多方）
MAX_RSI = 90.0            # RSI 過高（極度超買）則排除，避免追在最高點

# 流動性 / 剔除冷門股
MIN_CLOSE = 5.0           # 過濾雞蛋水餃股（股價下限）
MIN_VOLUME = 1_000_000    # 今日最低成交量（股）
TURNOVER_WINDOW = 20      # 平均成交值回看天數
MIN_AVG_TURNOVER = 50_000_000   # 近 N 日平均成交值（元）下限，剔除冷門股
                                # 用 收盤 × 成交量 估算，不受資料來源缺「成交金額」影響

MAX_RESULTS = 30          # 名單最多輸出幾檔
