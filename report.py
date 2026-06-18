"""把選股名單輸出成終端機文字 + Markdown 檔（latest_picks.md），不寄信。

Markdown 檔會被 GitHub Actions commit 回 repo，直接在 GitHub 上點開即可檢視。
"""

REPORT_FILE = "latest_picks.md"

COLUMNS = [
    ("code", "代號"), ("name", "名稱"), ("market", "市場"),
    ("close", "收盤"), ("突破幅度%", "突破幅度%"), ("動能20日%", "動能20日%"),
    ("RSI", "RSI"), ("量比", "量比"), ("均量值(萬)", "均量值(萬)"), ("分數", "分數"),
]


def to_console(date, picks):
    lines = [f"=== 台股動能觀察名單 {date}　共 {len(picks)} 檔 ==="]
    if not picks:
        lines.append("（今日無符合條件的標的）")
    else:
        header = " | ".join(label for _, label in COLUMNS)
        lines.append(header)
        lines.append("-" * len(header))
        for p in picks:
            lines.append(" | ".join(str(p[key]) for key, _ in COLUMNS))
    return "\n".join(lines)


def to_markdown(date, picks):
    out = [f"# 📈 台股動能觀察名單 — {date}", ""]
    out.append(f"共 **{len(picks)}** 檔（區間突破 + 放量 + 多頭排列）。僅供觀察研究，非投資建議。")
    out.append("")
    if not picks:
        out.append("> 今日無符合條件的標的。")
    else:
        out.append("| " + " | ".join(label for _, label in COLUMNS) + " |")
        out.append("|" + "|".join("---" for _ in COLUMNS) + "|")
        for p in picks:
            out.append("| " + " | ".join(str(p[key]) for key, _ in COLUMNS) + " |")
    out.append("")
    return "\n".join(out)


def write(date, picks):
    text = to_console(date, picks)
    print(text)
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write(to_markdown(date, picks))
    print(f"\n[report] 已寫入 {REPORT_FILE}")
