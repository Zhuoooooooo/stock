"""把已產生的 latest_picks.md / latest_watchlist.md / history/*.md 轉成靜態 HTML，
輸出到 site/，交給 Cloudflare Pages 發佈給朋友看。

只讀取這幾個已經公開等級的 markdown 檔（本來就會被 commit 回 repo 給人看），
完全不碰 config.py、data/prices/*.parquet、stocks.db 等內部資料/程式碼。
"""

import glob
import html
import os
import re

SITE_DIR = "site"

STYLE = """
<style>
  :root {
    --bg: #ffffff; --fg: #1a1a1a; --muted: #666666; --border: #e5e5e5;
    --accent: #0a66c2; --row-alt: #fafafa;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #14161a; --fg: #e8e8e8; --muted: #9a9a9a; --border: #2b2e33; --row-alt: #1b1e23; }
  }
  * { box-sizing: border-box; }
  body {
    background: var(--bg); color: var(--fg); margin: 0; padding: 1.5rem;
    font-family: -apple-system, "Segoe UI", "Microsoft JhengHei", sans-serif;
    line-height: 1.5;
  }
  main { max-width: 900px; margin: 0 auto; }
  h1 { font-size: 1.4rem; margin-bottom: 0.2rem; }
  h2 { font-size: 1.1rem; margin-top: 2rem; }
  .meta { color: var(--muted); font-size: 0.9rem; margin-bottom: 1rem; }
  .note { color: var(--muted); font-size: 0.9rem; margin: 0.5rem 0 1rem; }
  .disclaimer { color: var(--muted); font-size: 0.8rem; margin-top: 2.5rem; border-top: 1px solid var(--border); padding-top: 1rem; }
  table { border-collapse: collapse; width: 100%; font-size: 0.9rem; margin-bottom: 1.5rem; }
  th, td { padding: 0.4rem 0.6rem; text-align: left; border-bottom: 1px solid var(--border); white-space: nowrap; }
  tr:nth-child(even) { background: var(--row-alt); }
  th { color: var(--muted); font-weight: 600; }
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
  .table-wrap { overflow-x: auto; }
  ul.history-list { list-style: none; padding: 0; }
  ul.history-list li { padding: 0.3rem 0; border-bottom: 1px solid var(--border); }
</style>
"""

REPORT_RE = re.compile(
    r"^#\s*(?P<title>.+?)\s*—\s*(?P<date>\S+)\s*$"
)


def _page(title, body_html, nav=""):
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
{STYLE}
</head>
<body>
<main>
{nav}
{body_html}
<p class="disclaimer">本站名單僅供觀察研究，非投資建議。資料每個交易日自動更新。</p>
</main>
</body>
</html>
"""


def _md_table_to_html(lines):
    """把 markdown pipe table 的行轉成 <table>。lines 不含前後空白行。"""
    if len(lines) < 2:
        return ""
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    rows = []
    for line in lines[2:]:  # 跳過分隔線
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        rows.append(cells)

    out = ['<div class="table-wrap"><table>', "<tr>"]
    out += [f"<th>{html.escape(h)}</th>" for h in header]
    out.append("</tr>")
    for cells in rows:
        out.append("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in cells) + "</tr>")
    out.append("</table></div>")
    return "\n".join(out)


def parse_report_md(path):
    """解析 report.py 產生的 markdown，回傳 {title, date, note, html}。"""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        lines = [l.rstrip("\n") for l in f]

    title, date = "", ""
    body_start = 0
    for i, line in enumerate(lines):
        m = REPORT_RE.match(line)
        if m:
            title, date = m.group("title"), m.group("date")
            body_start = i + 1
            break

    note_lines = []
    table_lines = []
    empty_msg = ""
    for line in lines[body_start:]:
        s = line.strip()
        if not s:
            continue
        if s.startswith("|"):
            table_lines.append(s)
        elif s.startswith(">"):
            empty_msg = s.lstrip(">").strip()
        elif s.startswith("共 "):
            continue  # 「共 N 檔」這行不需要額外顯示，表格本身就看得出來
        else:
            note_lines.append(s)

    body = _md_table_to_html(table_lines) if table_lines else f"<p>{html.escape(empty_msg)}</p>"
    note = " ".join(note_lines)
    return {"title": title, "date": date, "note": note, "table_html": body}


def _section_html(parsed):
    if not parsed:
        return ""
    note_html = f'<p class="note">{html.escape(parsed["note"])}</p>' if parsed["note"] else ""
    return f'<h2>{html.escape(parsed["title"])}</h2>{note_html}{parsed["table_html"]}'


def build_today_page():
    picks = parse_report_md("latest_picks.md")
    watch = parse_report_md("latest_watchlist.md")
    date = (picks or {}).get("date") or (watch or {}).get("date") or ""
    body = f'<h1>台股動能選股名單</h1><p class="meta">資料日期：{html.escape(date)}</p>'
    body += _section_html(picks)
    body += _section_html(watch)
    nav = '<p><a href="history/">歷史名單 →</a></p>'
    os.makedirs(SITE_DIR, exist_ok=True)
    with open(os.path.join(SITE_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(_page("台股動能選股名單", body, nav))


def _history_dates():
    dates = set()
    for path in glob.glob(os.path.join("history", "*-picks.md")) + \
                glob.glob(os.path.join("history", "*-watchlist.md")):
        name = os.path.basename(path)
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(picks|watchlist)\.md", name)
        if m:
            dates.add(m.group(1))
    return sorted(dates, reverse=True)


def build_history_pages():
    dates = _history_dates()
    out_dir = os.path.join(SITE_DIR, "history")
    os.makedirs(out_dir, exist_ok=True)

    items = "\n".join(
        f'<li><a href="{d}.html">{d}</a></li>' for d in dates
    )
    index_body = f"<h1>歷史名單</h1><ul class='history-list'>{items}</ul>"
    nav = '<p><a href="../">← 回今日名單</a></p>'
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(_page("歷史名單", index_body, nav))

    for d in dates:
        picks = parse_report_md(os.path.join("history", f"{d}-picks.md"))
        watch = parse_report_md(os.path.join("history", f"{d}-watchlist.md"))
        body = f'<h1>{html.escape(d)} 選股名單</h1>'
        body += _section_html(picks)
        body += _section_html(watch)
        nav = '<p><a href="./">← 回歷史列表</a> ・ <a href="../">回今日名單</a></p>'
        with open(os.path.join(out_dir, f"{d}.html"), "w", encoding="utf-8") as f:
            f.write(_page(f"{d} 選股名單", body, nav))


def main():
    build_today_page()
    build_history_pages()
    print(f"[publish_site] 已產出 {SITE_DIR}/（今日頁 + {len(_history_dates())} 天歷史頁）")


if __name__ == "__main__":
    main()
