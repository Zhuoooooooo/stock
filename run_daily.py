"""每日主流程：抓資料 -> 寫庫 -> 跑兩套策略 -> 輸出兩張名單（終端機 + Markdown 檔）。

  latest_picks.md      動能突破名單（出手池）—— strategy.py
  latest_watchlist.md  吸籌埋伏名單（觀察池）—— accumulation.py

排程每天收盤後觸發即可。遇到假日 / 無新資料時，官方 API 會回傳最近一個
交易日的資料，因 (date, code) 主鍵覆蓋寫入，重跑為冪等、不會重複累積。
"""

import sys

import fetch
import strategy
import accumulation
import report


def main():
    n, data_date = fetch.fetch_all()
    print(f"[fetch] 寫入 {n} 筆，資料日期 = {data_date}")
    if not data_date:
        print("[stop] 沒抓到任何資料，結束。")
        return 1

    date, picks = strategy.run()
    report.write("📈 動能突破名單（出手池）", date, picks, strategy.COLUMNS,
                 "latest_picks.md",
                 note="突破 20 日高 + 放量 + 多頭排列 + 動能(ROC/RSI)，已確認、可出手。")

    date2, watch = accumulation.run()
    report.write("🕵️ 吸籌埋伏名單（觀察池）", date2, watch, accumulation.COLUMNS,
                 "latest_watchlist.md",
                 note="箱型整理 + 波動收斂(VCP) + OBV 量價背離 + 底部墊高，尚未突破、宜盯盤等訊號。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
