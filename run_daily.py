"""每日主流程：抓資料 -> 寫庫 -> 跑策略 -> 寄信。

排程每天收盤後觸發即可。遇到假日 / 無新資料時，官方 API 會回傳最近一個
交易日的資料，因 (date, code) 主鍵覆蓋寫入，重跑為冪等、不會重複累積。
"""

import sys

import fetch
import strategy
import notify


def main():
    n, data_date = fetch.fetch_all()
    print(f"[fetch] 寫入 {n} 筆，資料日期 = {data_date}")
    if not data_date:
        print("[stop] 沒抓到任何資料，結束。")
        return 1

    date, picks = strategy.run()
    print(f"[strategy] 資料日期 {date}，入選 {len(picks)} 檔")
    for p in picks:
        print("  ", p["code"], p["name"], f"突破{p['突破幅度%']}%", f"量比{p['量比']}")

    try:
        notify.send(date, picks)
    except Exception as e:
        print(f"[warn] 寄信失敗（資料已存庫）：{e}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
