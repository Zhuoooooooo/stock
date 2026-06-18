"""動能選股策略。

進場條件（全部成立才入選）：
  1. 區間突破：今日收盤 > 過去 N 日(不含今日)最高價
  2. 量能放大：今日成交量 > 過去 M 日均量 × 倍數
  3. 趨勢確認：收盤 > 長均線，且 短均線 > 長均線（多頭排列）
另加流動性 / 價格門檻過濾雞蛋水餃與冷門股。
輸出依「突破幅度」由大到小排序。
"""

import pandas as pd

import config
import db


def load_recent(lookback_days: int) -> pd.DataFrame:
    """載入最近 N 個交易日的全市場資料。"""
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


def run():
    # 需要足夠天數：取突破與均線窗格的最大值，再多抓一些緩衝
    lookback = max(config.BREAKOUT_WINDOW, config.MA_LONG) + 5
    df = load_recent(lookback)
    if df.empty:
        return None, []

    latest = df["date"].max()
    if config.ONLY_COMMON_STOCKS:
        df = df[df["code"].str.fullmatch(r"\d{4}")]

    picks = []
    for code, g in df.sort_values("date").groupby("code"):
        if len(g) < config.MA_LONG + 1:
            continue  # 歷史天數不足，跳過
        today = g.iloc[-1]
        if today["date"] != latest:
            continue  # 該檔今日無資料

        close = today["close"]
        volume = today["volume"] or 0
        if close is None or close < config.MIN_CLOSE or volume < config.MIN_VOLUME:
            continue

        prior = g.iloc[:-1]  # 不含今日
        prior_high = prior["high"].tail(config.BREAKOUT_WINDOW).max()
        ma_short = g["close"].tail(config.MA_SHORT).mean()
        ma_long = g["close"].tail(config.MA_LONG).mean()
        vol_ma = prior["volume"].tail(config.VOLUME_MA).mean()

        breakout = close > prior_high
        volume_surge = vol_ma and volume > vol_ma * config.VOLUME_MULTIPLIER
        uptrend = close > ma_long and ma_short > ma_long

        if breakout and volume_surge and uptrend:
            # 股名取該檔最近一次有值者（回補資料可能無股名，避免顯示 nan）
            names = g["name"].dropna()
            name = names.iloc[-1] if not names.empty else code
            picks.append({
                "code": code,
                "name": name,
                "market": today["market"],
                "close": round(close, 2),
                "突破幅度%": round((close / prior_high - 1) * 100, 2),
                "量比": round(volume / vol_ma, 2),
                "ma5": round(ma_short, 2),
                "ma20": round(ma_long, 2),
            })

    picks.sort(key=lambda x: x["突破幅度%"], reverse=True)
    return latest, picks[: config.MAX_RESULTS]


if __name__ == "__main__":
    date, picks = run()
    print(f"資料日期 {date}，入選 {len(picks)} 檔")
    for p in picks:
        print(p)
