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

import chips
import config
import prices

# 給 report 用的輸出欄位(key, 顯示名)
COLUMNS = [
    ("code", "代號"), ("name", "名稱"), ("market", "市場"),
    ("close", "收盤"), ("突破幅度%", "突破幅度%"), ("動能20日%", "動能20日%"),
    ("RSI", "RSI"), ("量比", "量比"), ("均量值(萬)", "均量值(萬)"), ("分數", "分數"),
    ("支撐", "支撐"), ("距支撐%", "距支撐%"), ("壓力", "壓力"), ("賺賠比", "賺賠比"),
    ("法人5日(張)", "法人5日(張)"), ("法人連買", "法人連買"),
    ("標記", "標記"),
]


def resistance_level(prior_highs, breakout_window: int):
    """下一個壓力：突破窗格之前（21~120 日前）的最高價。
    prior_highs 為不含今日的 high 序列（舊→新）。無資料或已被突破回 None（創高）。"""
    older = prior_highs[:-breakout_window] if len(prior_highs) > breakout_window else []
    older = [h for h in older if h and h > 0]
    return max(older) if older else None


def load_recent(lookback_days: int) -> pd.DataFrame:
    """最近 N 個交易日的所有列（改讀 Parquet，見 prices.py）。"""
    return prices.load_recent(lookback_days)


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
    # 130 天：壓力位需看突破窗格之前的波段高點，RSI 也需要較長窗格才穩定
    lookback = max(config.BREAKOUT_WINDOW, config.MA_LONG,
                   config.ROC_WINDOW, config.TURNOVER_WINDOW,
                   config.RSI_PERIOD, 120) + 10
    df = load_recent(lookback)
    chip_metrics = chips.metrics_by_code()
    if df.empty:
        return None, []

    latest = df["date"].max()
    if config.ONLY_COMMON_STOCKS:
        df = df[df["code"].map(config.is_common_stock)]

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
        raw_close = g["raw_close"] if "raw_close" in g else g["close"]
        turnover = (raw_close * g["volume"]).tail(config.TURNOVER_WINDOW).mean()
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
        vol_ratio = round(volume / vol_ma, 2) if vol_ma else 0.0
        volume_surge = bool(vol_ma) and volume > vol_ma * config.VOLUME_MULTIPLIER
        # --- K 棒實體收高過濾（排除長上影線與倒貨黑 K）---
        open_p = today["open"] if pd.notna(today.get("open")) else close
        high = today["high"] if pd.notna(today.get("high")) else close
        low = today["low"] if pd.notna(today.get("low")) else close
        bar_range = high - low
        if bar_range > 0:
            bar_strength = (close - low) / bar_range
            bar_ok = (close >= open_p) and (bar_strength >= config.MIN_BAR_STRENGTH)
        else:
            bar_ok = True
        # --- B. 趨勢 ---
        uptrend = close > ma_long and ma_short > ma_long
        # --- C. 動能 ---
        momentum = roc >= config.MIN_MOMENTUM_PCT
        rsi_ok = (not pd.isna(rsi_val)
                  and config.MIN_RSI < rsi_val < config.MAX_RSI)

        if breakout and volume_surge and uptrend and momentum and rsi_ok and bar_ok:
            names = g["name"].dropna()
            name = names.iloc[-1] if not names.empty else code
            breakout_pct = (close / prior_high - 1) * 100

            # --- 量比與追高警示標籤 ---
            tags = []
            if vol_ratio >= config.VOLUME_WARN_MULTIPLIER:
                tags.append("⚠️爆量")

            # --- 評分機制：兼顧動能強度與買點安全性（防追高懲罰）---
            base_score = min(max(roc, 0.0), 30.0)
            if breakout_pct <= config.SWEET_SPOT_MAX:
                entry_score = 12.0 - (breakout_pct * 0.5)
                tags.append("🎯起漲點")
            elif breakout_pct <= config.OVERBOUGHT_THRESHOLD:
                entry_score = 6.0
            else:
                entry_score = 6.0 - (breakout_pct - config.OVERBOUGHT_THRESHOLD) * 2.0
                tags.append("⚠️追高")

            final_score = round(base_score + entry_score, 2)

            # --- 支撐 / 壓力 ---
            # 支撐 = 被突破的前高（回測不破是進場依據）；壓力 = 更早的波段高點
            support = prior_high
            resistance = resistance_level(
                prior["high"].tail(120).tolist(), config.BREAKOUT_WINDOW)
            if resistance is not None and resistance <= close:
                resistance = None  # 已突破舊壓力，視為創高、無近壓力
            rr = (round((resistance - close) / (close - support), 2)
                  if resistance and close > support else None)

            # --- 籌碼（外資+投信）---
            cm = chip_metrics.get(code)
            if cm and cm["ft_streak"] >= 3:
                tags.append(f"🏦法人連買{cm['ft_streak']}日")

            picks.append({
                "code": code,
                "name": name,
                "market": today["market"],
                "close": round(close, 2),
                "突破幅度%": round(breakout_pct, 2),
                "動能20日%": round(roc, 2),
                "RSI": round(rsi_val, 1),
                "量比": vol_ratio,
                "均量值(萬)": round(turnover / 1e4),
                "分數": final_score,
                "支撐": round(support, 2),
                "距支撐%": round((close / support - 1) * 100, 2),
                "壓力": round(resistance, 2) if resistance else "創高",
                "賺賠比": rr if rr is not None else "—",
                "法人5日(張)": round(cm["ft_5d"] / 1000) if cm else "—",
                "法人連買": cm["ft_streak"] if cm else "—",
                "標記": " ".join(tags),
            })

    picks.sort(key=lambda x: x["分數"], reverse=True)
    return latest, picks[: config.MAX_RESULTS]


if __name__ == "__main__":
    date, picks = run()
    print(f"資料日期 {date}，入選 {len(picks)} 檔")
    for p in picks:
        print(p)
