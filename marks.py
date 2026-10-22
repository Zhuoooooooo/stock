"""為選股名單加上歷史標記。

依 pick_history(每日入選歷史)為每檔標註:
  🆕            首次入選
  🔁{n}次       近期在「同一張清單」出現 n 次
  連{s}日       連續 s 個交易日都在同一張清單
  ⭐埋伏轉突破   突破清單中,該檔近期曾在觀察(吸籌埋伏)清單 → 埋伏成功、主力發動

注意:本模組需在「把今天的入選寫進 pick_history 之前」呼叫,
      計算才會以歷史(不含今日)為基準;查詢時也會主動排除今日,確保重跑冪等。
"""

import db

WINDOW = 60          # 「出現次數」回看的交易日數
TRANSITION_DAYS = 20 # 「埋伏轉突破」回看的交易日數


def enrich(breakout, accumulation):
    """就地為兩張清單的每個 pick 補上 '標記' 欄。"""
    tdays = db.trading_days(WINDOW + 5)  # 由新到舊,tdays[0] = 今日
    if not tdays:
        for p in breakout + accumulation:
            p["標記"] = p.get("標記", "")
        return
    for p in breakout:
        extra = p.get("標記", "")
        mark = _mark(p["code"], "breakout", tdays, transition_from="accumulation")
        p["標記"] = f"{mark} {extra}".strip() if extra else mark
    for p in accumulation:
        extra = p.get("標記", "")
        mark = _mark(p["code"], "accumulation", tdays)
        p["標記"] = f"{mark} {extra}".strip() if extra else mark


def _mark(code, list_type, tdays, transition_from=None):
    today = tdays[0]
    # 歷史入選日(排除今日,確保重跑同日不重複計算)
    past = {d for d in db.code_pick_dates(code, list_type) if d != today}

    window_days = set(tdays[:WINDOW])
    count = 1 + sum(1 for d in past if d in window_days)   # 含今日

    streak = 1
    for d in tdays[1:]:        # 往前逐個交易日檢查是否連續
        if d in past:
            streak += 1
        else:
            break

    tags = []
    if count <= 1:
        tags.append("🆕")
    else:
        tags.append(f"🔁{count}次")
        if streak > 1:
            tags.append(f"連{streak}日")

    if transition_from:
        prior_days = set(tdays[1:TRANSITION_DAYS + 1])
        past_other = {d for d in db.code_pick_dates(code, transition_from) if d != today}
        if past_other & prior_days:
            tags.append("⭐埋伏轉突破")

    return " ".join(tags)
