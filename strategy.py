"""動能選股策略（區間突破 + 動能 + 流動性過濾）。

入選需「四類條件」同時成立：

  A. 區間突破
     1. 今日收盤 > 過去 N 日(不含今日)最高價
     2. 突破當天放量：今日量 > 過去 M 日均量 × 倍數

  B. 趨勢確認（多頭排列）
     3. 收盤 > 長均線，且 短均線 > 長均線

  C. 動能（價格強弱）
     4. 近 N 日報酬率(ROC) ≥ 門檻（確實在上漲）
     5. RSI 在多方區間（> 下限 且 < 上限，避免追極度超買）

  D. 流動性（剔除冷門股）
     6. 股價 ≥ 下限、今日量 ≥ 下限
     7. 近 N 日「平均成交值」≥ 門檻（用 收盤×量 估算）

輸出依綜合動能分數(突破幅度% + ROC%)由大到小排序。
"""

import pandas as pd

import config
import db

# 給 report 用的輸出欄位(key, 顯示名)
COLUMNS = [
    ("code", "代號"), ("name", "名稱"), ("market", "市場"),
    ("close", "收盤"), ("突破幅度%", "突破幅度%"), ("動能20日%", "動能20日%"),
    ("RSI", "RSI"), ("量比", "量比"), ("均量值(萬)", "均量值(萬)"), ("分數", "分數"),
    ("標記", "標記"),
]


def load_recent(lookback_days: int) -> pd.DataFrame:
    with db.connect() as conn:
        dates = pd.read_sql(
            "SELECT DISTINCT date FROM daily_price ORDER BY date DESC LIMIT ?",
            conn, params=(lookback_days,),
        )["date"].tolist()
        if not dates:
            return pd.DataFrame()
        placeholders = ",".join("?" * len(dates))
        df = pd.read_sql(
            f"SELECT * FROM daily_price WHERE date IN ({placeholders})",
            conn, params=dates,
        )
    return df


def rsi(close: pd.Series, period: int) -> float:
    """Wilder RSI，回傳最後一日的值（資料不足回 NaN）。"""
    if len(close) <= period:
        return float("nan")
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    return float((100 - 100 / (1 + rs)).iloc[-1])


def run():
    # 需要足夠天數：取所有窗格的最大值再加緩衝
    lookback = max(config.BREAKOUT_WINDOW, config.MA_LONG,
                   config.ROC_WINDOW, config.TURNOVER_WINDOW,
                   config.RSI_PERIOD) + 10
    df = load_recent(lookback)
    if df.empty:
        return None, []

    latest = df["date"].max()
    if config.ONLY_COMMON_STOCKS:
        df = df[df["code"].str.fullmatch(r"\d{4}")]

    min_history = max(config.MA_LONG, config.ROC_WINDOW,
                      config.RSI_PERIOD, config.TURNOVER_WINDOW) + 1

    picks = []
    for code, g in df.sort_values("date").groupby("code"):
        if len(g) < min_history:
            continue
        today = g.iloc[-1]
        if today["date"] != latest:
            continue  # 該檔今日無資料

        close = today["close"]
        volume = today["volume"] or 0
        if close is None or close <= 0:
            continue

        # --- D. 流動性（先擋掉冷門股，省後續計算）---
        turnover = (g["close"] * g["volume"]).tail(config.TURNOVER_WINDOW).mean()
        if (close < config.MIN_CLOSE
                or volume < config.MIN_VOLUME
                or pd.isna(turnover) or turnover < config.MIN_AVG_TURNOVER):
            continue

        prior = g.iloc[:-1]  # 不含今日
        prior_high = prior["high"].tail(config.BREAKOUT_WINDOW).max()
        ma_short = g["close"].tail(config.MA_SHORT).mean()
        ma_long = g["close"].tail(config.MA_LONG).mean()
        vol_ma = prior["volume"].tail(config.VOLUME_MA).mean()
        roc = (close / g["close"].iloc[-1 - config.ROC_WINDOW] - 1) * 100
        rsi_val = rsi(g["close"], config.RSI_PERIOD)

        # --- A. 區間突破 ---
        breakout = close > prior_high
        volume_surge = bool(vol_ma) and volume > vol_ma * config.VOLUME_MULTIPLIER
        # --- B. 趨勢 ---
        uptrend = close > ma_long and ma_short > ma_long
        # --- C. 動能 ---
        momentum = roc >= config.MIN_MOMENTUM_PCT
        rsi_ok = (not pd.isna(rsi_val)
                  and config.MIN_RSI < rsi_val < config.MAX_RSI)

        if breakout and volume_surge and uptrend and momentum and rsi_ok:
            names = g["name"].dropna()
            name = names.iloc[-1] if not names.empty else code
            breakout_pct = (close / prior_high - 1) * 100
            picks.append({
                "code": code,
                "name": name,
                "market": today["market"],
                "close": round(close, 2),
                "突破幅度%": round(breakout_pct, 2),
                "動能20日%": round(roc, 2),
                "RSI": round(rsi_val, 1),
                "量比": round(volume / vol_ma, 2),
                "均量值(萬)": round(turnover / 1e4),
                "分數": round(breakout_pct + roc, 2),
            })

    picks.sort(key=lambda x: x["分數"], reverse=True)
    return latest, picks[: config.MAX_RESULTS]


if __name__ == "__main__":
    date, picks = run()
    print(f"資料日期 {date}，入選 {len(picks)} 檔")
    for p in picks:
        print(p)
