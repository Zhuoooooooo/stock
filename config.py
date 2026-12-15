"""集中管理可調整參數。"""

import os

# --- 資料庫 ---
DB_PATH = os.environ.get("DB_PATH", "stocks.db")

# --- 資料來源 ---
TWSE_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
# 指定日期補抓（缺日回補用）：{date} = YYYYMMDD（TWSE）/ YYYY/MM/DD（TPEx）
TWSE_DATE_URL = ("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
                 "?date={date}&type=ALLBUT0999&response=json")
TPEX_DATE_URL = ("https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes"
                 "?date={date}&type=EW&response=json")
# 除權息計算結果（還原權息因子 = 參考價 / 除權息前收盤價）
TWSE_EXRIGHT_URL = ("https://www.twse.com.tw/rwd/zh/exRight/TWT49U"
                    "?startDate={start}&endDate={end}&response=json")
TPEX_EXRIGHT_URL = "https://www.tpex.org.tw/openapi/v1/tpex_exright_daily"
HTTP_TIMEOUT = 30
# 雙市場完整性驗證：任一市場筆數低於門檻視為資料不完整，整批不寫入
TWSE_MIN_ROWS = 1000
TPEX_MIN_ROWS = 700
GAP_FILL_DAYS = 14        # 每次執行往回檢查缺日的範圍（天）
HTTP_RETRIES = 3          # 官方 API 偶爾會暫時性失敗，失敗後重試次數
HTTP_RETRY_DELAY = 5      # 每次重試前等待秒數

# --- 選股範圍 ---
# 只看普通股（排除 ETF、權證、特別股、TDR 等）。設 False 則全收。
ONLY_COMMON_STOCKS = True


def is_common_stock(code: str) -> bool:
    """普通股代號判斷：4 位數字、非 0 開頭（00xx 為 ETF/ETN，如 0050）、
    非 91 開頭（TDR，如 9103）。舊版只用 \\d{4}，0050/0056 會誤入選股池。"""
    return (len(code) == 4 and code.isdigit()
            and not code.startswith("0") and not code.startswith("91"))

# --- 動能策略參數 ---

# 區間突破
BREAKOUT_WINDOW = 20      # 今日收盤需 > 過去 N 日最高價
VOLUME_MA = 5             # 量能均線天數
VOLUME_MULTIPLIER = 1.5   # 今日量需 > N 日均量 × 此倍數（突破當天要放量）
VOLUME_WARN_MULTIPLIER = 4.0  # 今日量比大於此倍數時打上爆量出貨警示
MIN_BAR_STRENGTH = 0.65   # K 棒收盤強弱比 (close - low) / (high - low)，排除長上影線
SWEET_SPOT_MAX = 3.5      # 突破幅度在此 % 以內為起漲甜蜜點（給予高分）
OVERBOUGHT_THRESHOLD = 6.0 # 突破幅度超過此 % 視為延伸過度（給予追高扣分）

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


# --- 吸籌埋伏策略（觀察池）---
# 抓「主力默默布局、底部墊高、蓄勢但尚未突破」的標的。
BOX_WINDOW = 30              # 箱型 / 整理回看天數
BOX_MAX_RANGE_PCT = 25.0     # 箱體寬度上限 (箱頂-箱底)/箱底 %，超過視為已在趨勢、非整理
FLAT_PRICE_PCT = 12.0        # 期間淨漲跌幅在 ±此 % 內才算「橫盤未發動」（搭配 OBV 背離）
VCP_VOL_RATIO = 0.90         # 近半段均量需 < 前半段均量 × 此倍數（量縮整理確認）
MIN_HIGHER_LOW_SLOPE = 0.0   # 底部墊高標準化日斜率下限（% / 日），> 0 代表低點持續墊高
ACC_MAX_RESULTS = 30
# 流動性門檻沿用上方 MIN_CLOSE / MIN_VOLUME / TURNOVER_WINDOW / MIN_AVG_TURNOVER
