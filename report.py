"""把選股名單輸出成終端機文字 + Markdown 檔(不寄信)。

通用寫法:由各策略提供 columns(欄位 key 與顯示名)與輸出檔名。
Markdown 檔會被 GitHub Actions commit 回 repo,直接在 GitHub 上點開即可檢視。
"""

import os


def to_console(title, date, picks, columns):
    lines = [f"=== {title}　{date}　共 {len(picks)} 檔 ==="]
    if not picks:
        lines.append("（今日無符合條件的標的）")
    else:
        header = " | ".join(label for _, label in columns)
        lines.append(header)
        lines.append("-" * len(header))
        for p in picks:
            lines.append(" | ".join(str(p[key]) for key, _ in columns))
    return "\n".join(lines)


def to_markdown(title, date, picks, columns, note=""):
    out = [f"# {title} — {date}", ""]
    if note:
        out.append(note)
        out.append("")
    out.append(f"共 **{len(picks)}** 檔。僅供觀察研究，非投資建議。")
    out.append("")
    if not picks:
        out.append("> 今日無符合條件的標的。")
    else:
        out.append("| " + " | ".join(label for _, label in columns) + " |")
        out.append("|" + "|".join("---" for _ in columns) + "|")
        for p in picks:
            out.append("| " + " | ".join(str(p[key]) for key, _ in columns) + " |")
    out.append("")
    return "\n".join(out)


def _save(filename, text):
    parent = os.path.dirname(filename)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(filename, "w", encoding="utf-8") as f:
        f.write(text)


def write(title, date, picks, columns, filename, note=""):
    """印到終端機 + 寫檔。"""
    print(to_console(title, date, picks, columns))
    _save(filename, to_markdown(title, date, picks, columns, note))
    print(f"[report] 已寫入 {filename}\n")


def save_markdown(title, date, picks, columns, filename, note=""):
    """只寫檔、不印(供每日存檔用)。"""
    _save(filename, to_markdown(title, date, picks, columns, note))
    print(f"[report] 已存檔 {filename}")
