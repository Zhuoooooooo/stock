"""吸籌埋伏策略（觀察池）。

抓「主力默默布局、底部墊高、波動收斂、蓄勢但尚未突破」的標的——
也就是慢慢往箱型上緣前進、突破前的埋伏期。與 strategy.py 的「突破確認型」互補。

入選需同時成立：

  0. 流動性（剔除冷門股）：股價 ≥ 下限、今日量 ≥ 下限、近 N 日平均成交值 ≥ 門檻
  1. 仍在箱內（尚未突破）：今日收盤 < 箱頂（過去 N 日最高），且箱體寬度 ≤ 上限（確為整理而非趨勢）
  2. VCP 價量收斂：近半段振幅 < 前半段（振幅收斂）且 近半段均量 < 前半段均量（量縮籌碼沉澱）
  3. OBV 量價背離：OBV(能量潮) 斜率 > 0 而股價橫盤（淨漲跌幅在 ±門檻內）→ 主力默默吃貨
  4. 底部墊高：期間標準化最低價序列斜率 > 0（higher lows，消除高低價股量級差異）

依「箱體位置%(越靠上緣越前面)」排序——最接近突破、最值得盯的排最前。
"""

import numpy as np
import pandas as pd

import chips
import config
import db
from strategy import load_recent  # 共用資料載入

COLUMNS = [
    ("code", "代號"), ("name", "名稱"), ("market", "市場"),
    ("close", "收盤"), ("箱位%", "箱位%"), ("箱寬%", "箱寬%"),
    ("期間漲跌%", "期間漲跌%"), ("均量值(萬)", "均量值(萬)"),
    ("法人20日(張)", "法人20日(張)"), ("法人佔量%", "法人佔量%"),
    ("法人連買", "法人連買"),
    ("標記", "標記"),
]


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """能量潮 OBV：收漲日加量、收跌日減量的累計。"""
    direction = np.sign(close.diff().fillna(0))
    return (direction * volume.fillna(0)).cumsum()


def slope(y) -> float:
    """以最小平方法求序列的線性斜率。"""
    y = np.asarray(y, dtype=float)
    x = np.arange(len(y))
    return float(np.polyfit(x, y, 1)[0])


def run():
    lookback = config.BOX_WINDOW + config.TURNOVER_WINDOW + 10
    df = load_recent(lookback)
    chip_metrics = chips.metrics_by_code()
    if df.empty:
        return None, []

    latest = df["date"].max()
    if config.ONLY_COMMON_STOCKS:
        df = df[df["code"].map(config.is_common_stock)]

    min_history = config.BOX_WINDOW + 1
    half = config.BOX_WINDOW // 2

    picks = []
    for code, g in df.sort_values("date").groupby("code"):
        if len(g) < min_history:
            continue
        today = g.iloc[-1]
        if today["date"] != latest:
            continue
        close = today["close"]
        volume = today["volume"] or 0
        if close is None or close <= 0:
            continue

        # 0. 流動性
        raw_close = g["raw_close"] if "raw_close" in g else g["close"]
        turnover = (raw_close * g["volume"]).tail(config.TURNOVER_WINDOW).mean()
        if (close < config.MIN_CLOSE or volume < config.MIN_VOLUME
                or pd.isna(turnover) or turnover < config.MIN_AVG_TURNOVER):
            continue

        win = g.tail(config.BOX_WINDOW)
        box_high = win["high"].iloc[:-1].max()   # 不含今日的箱頂
        box_low = win["low"].min()
        if box_high <= box_low:
            continue

        # 1. 仍在箱內（尚未突破）+ 箱體須夠窄（整理而非趨勢）
        box_range_pct = (box_high - box_low) / box_low * 100
        if close >= box_high or box_range_pct > config.BOX_MAX_RANGE_PCT:
            continue

        # 2. VCP 波動收斂：近半段振幅 < 前半段
        r_early = win["high"].iloc[:half].max() - win["low"].iloc[:half].min()
        r_recent = win["high"].iloc[half:].max() - win["low"].iloc[half:].min()
        vcp_price = r_recent < r_early
        vol_early = win["volume"].iloc[:half].mean()
        vol_recent = win["volume"].iloc[half:].mean()
        vcp_vol = (vol_early > 0) and (vol_recent <= vol_early * config.VCP_VOL_RATIO)
        vcp = vcp_price and vcp_vol

        # 3. OBV 量價背離：OBV 上升而價格橫盤
        obv_up = slope(obv(win["close"], win["volume"]).values) > 0
        net_pct = (close / win["close"].iloc[0] - 1) * 100
        flat = abs(net_pct) <= config.FLAT_PRICE_PCT

        # 4. 底部墊高
        first_low = win["low"].iloc[0]
        if first_low <= 0:
            continue
        norm_lows = (win["low"].values / first_low - 1) * 100
        higher_lows = slope(norm_lows) > config.MIN_HIGHER_LOW_SLOPE

        if vcp and obv_up and flat and higher_lows:
            names = g["name"].dropna()
            name = names.iloc[-1] if not names.empty else code
            pos = (close - box_low) / (box_high - box_low) * 100

            # --- 籌碼與進攻訊號 ---
            cm = chip_metrics.get(code)
            vol_20d_total = g["volume"].tail(20).sum()
            chip_ratio = (round(cm["ft_20d"] / vol_20d_total * 100, 1)
                          if cm and vol_20d_total else None)
            tags = []
            if vol_early > 0 and vol_recent <= vol_early * 0.75:
                tags.append("🤫量縮蓄勢")
            if cm and cm["ft_streak"] >= 3:
                tags.append(f"🏦法人連買{cm['ft_streak']}日")
            # 準備進攻：貼近箱頂 + 今日放量收紅（量縮整理後的首根攻擊量）
            open_p = today["open"] if pd.notna(today.get("open")) else close
            if pos >= 90 and vol_recent > 0 and volume > vol_recent * 1.5 \
                    and close >= open_p:
                tags.append("🚀準備進攻")

            picks.append({
                "code": code,
                "name": name,
                "market": today["market"],
                "close": round(close, 2),
                "箱位%": round(pos, 1),
                "箱寬%": round(box_range_pct, 1),
                "期間漲跌%": round(net_pct, 1),
                "均量值(萬)": round(turnover / 1e4),
                "法人20日(張)": round(cm["ft_20d"] / 1000) if cm else "—",
                "法人佔量%": chip_ratio if chip_ratio is not None else "—",
                "法人連買": cm["ft_streak"] if cm else "—",
                "標記": " ".join(tags),
            })

    picks.sort(key=lambda x: x["箱位%"], reverse=True)
    return latest, picks[: config.ACC_MAX_RESULTS]


if __name__ == "__main__":
    date, picks = run()
    print(f"資料日期 {date}，吸籌埋伏入選 {len(picks)} 檔")
    for p in picks:
        print(p)
