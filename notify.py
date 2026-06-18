"""把選股名單組成 HTML 信件並透過 SMTP 寄出（預設相容 Gmail）。"""

import os
import smtplib
import ssl
from email.mime.text import MIMEText
from email.utils import formataddr


def _env(key, default=None, required=False):
    v = os.environ.get(key, default)
    if required and not v:
        raise RuntimeError(f"缺少環境變數 {key}")
    return v


def build_html(date, picks):
    if not picks:
        return f"<p>{date} 依動能策略今日無符合條件的標的。</p>"

    head = "".join(f"<th style='padding:6px 10px;text-align:left'>{h}</th>"
                    for h in ["代號", "名稱", "市場", "收盤", "突破幅度%", "量比", "MA5", "MA20"])
    body = ""
    for p in picks:
        cells = [p["code"], p["name"], p["market"], p["close"],
                 p["突破幅度%"], p["量比"], p["ma5"], p["ma20"]]
        body += "<tr>" + "".join(
            f"<td style='padding:6px 10px;border-top:1px solid #eee'>{c}</td>" for c in cells
        ) + "</tr>"

    return f"""
    <div style="font-family:Arial,'Microsoft JhengHei',sans-serif">
      <h2>📈 台股動能觀察名單 — {date}</h2>
      <p>共 {len(picks)} 檔（區間突破 + 放量 + 多頭排列）。本清單僅供觀察研究，非投資建議。</p>
      <table style="border-collapse:collapse;font-size:14px">
        <thead><tr style="background:#f4f4f4">{head}</tr></thead>
        <tbody>{body}</tbody>
      </table>
    </div>
    """


def send(date, picks):
    host = _env("SMTP_HOST", "smtp.gmail.com")
    port = int(_env("SMTP_PORT", "587"))
    user = _env("SMTP_USER", required=True)
    password = _env("SMTP_PASS", required=True)
    mail_to = _env("MAIL_TO", required=True)
    mail_from = _env("MAIL_FROM", user)

    msg = MIMEText(build_html(date, picks), "html", "utf-8")
    msg["Subject"] = f"[台股動能選股] {date}（{len(picks)} 檔）"
    msg["From"] = formataddr(("台股選股機器人", mail_from))
    msg["To"] = mail_to

    recipients = [a.strip() for a in mail_to.split(",") if a.strip()]
    with smtplib.SMTP(host, port) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(user, password)
        server.sendmail(mail_from, recipients, msg.as_string())
    print(f"已寄出名單給 {mail_to}")
