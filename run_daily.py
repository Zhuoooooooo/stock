"""每日主流程：抓資料 -> 寫庫 -> 跑兩套策略 -> 輸出兩張名單（終端機 + Markdown 檔）。

  latest_picks.md      動能突破名單（出手池）—— strategy.py
  latest_watchlist.md  吸籌埋伏名單（觀察池）—— accumulation.py

排程每天收盤後觸發即可。遇到假日 / 無新資料時，官方 API 會回傳最近一個
交易日的資料，因 (date, code) 主鍵覆蓋寫入，重跑為冪等、不會重複累積。
"""

import sys

import adj
import chips
import fetch
import strategy
import accumulation
import marks
import db
import report


def main():
    db.init_db()
    prev_date = db.latest_date()
    n, data_date = fetch.fetch_all()
    print(f"[fetch] 寫入 {n} 筆，資料日期 = {data_date}")
    print(f"[adj] 更新除權息因子 {adj.update()} 筆")
    print(f"[chips] 補三大法人資料 {chips.update(data_date)} 筆")
    if not data_date:
        print("[stop] 沒抓到任何資料，結束。")
        return 1
    if data_date == prev_date:
        print(f"[skip] API 仍回傳舊資料 ({data_date})，今日尚未更新，跳過選股。")
        return 0

    date, picks = strategy.run()
    date2, watch = accumulation.run()

    # 依歷史標註（須在寫入今日入選之前計算），再記錄今日入選
    marks.enrich(picks, watch)
    db.record_picks(date, "breakout", [p["code"] for p in picks])
    db.record_picks(date2, "accumulation", [p["code"] for p in watch])

    report.write("📈 動能突破名單（出手池）", date, picks, strategy.COLUMNS,
                 "latest_picks.md",
                 note="突破 20 日高 + 放量 + 多頭排列 + 動能(ROC/RSI)。"
                      "支撐 = 被突破的前高（回測不破為進場依據）、壓力 = 更早的波段高點、賺賠比 = (壓力-收盤)/(收盤-支撐)，支撐/壓力為還原權息價。"
                      "法人5日/連買 = 外資+投信買超。標記 ⭐埋伏轉突破 = 該檔近期曾在觀察池、今日突破；🎯起漲點 = 剛突破<=3.5%起漲甜蜜區；⚠️爆量 = 量比>=4倍防當沖倒貨；⚠️追高 = 突破>6%延伸區。")

    report.write("🕵️ 吸籌埋伏名單（觀察池）", date2, watch, accumulation.COLUMNS,
                 "latest_watchlist.md",
                 note="箱型整理 + 波動收斂(VCP量縮) + OBV 量價背離 + 底部墊高，尚未突破、宜盯盤等訊號。"
                      "法人20日/佔量%/連買 = 外資+投信買超與其佔近20日成交量比；🤫量縮蓄勢 = 近期成交量縮25%以上、浮額洗淨；🚀準備進攻 = 箱位>=90% 且今日放量收紅。")

    # 每日存檔（帶日期、永久保留，可逐日回顧；latest_*.md 仍為最新指標）
    if date:
        report.save_markdown("📈 動能突破名單", date, picks, strategy.COLUMNS,
                             f"history/{date}-picks.md")
    if date2:
        report.save_markdown("🕵️ 吸籌埋伏名單", date2, watch, accumulation.COLUMNS,
                             f"history/{date2}-watchlist.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
