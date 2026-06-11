from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from . import store

log = logging.getLogger(__name__)

DEFAULTS: dict[str, str] = {
    "email_from": "register@altlife.top",
    "email_from_name": "AltLife",
    "smtp_host": "localhost",
    "smtp_port": "25",
    "activation_required": "true",
    "allowed_email_domains": "qq.com,gmail.com",
    "site_base_url": "https://altlife.top:14719",
}


def get_email_config() -> dict[str, str]:
    saved = store.get_site_settings()
    merged = dict(DEFAULTS)
    merged.update(saved)
    return merged


def send_activation_email(to_email: str, username: str, activation_url: str) -> bool:
    config = get_email_config()
    from_addr = config["email_from"]
    from_name = config.get("email_from_name", "AltLife")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "激活你的 AltLife 账户"
    msg["From"] = f"{from_name} <{from_addr}>"
    msg["To"] = to_email

    plain = _plain_text(username, activation_url)
    html = _html_body(username, activation_url)
    msg.attach(MIMEText(plain, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        host = config.get("smtp_host", "localhost")
        port = int(config.get("smtp_port", "25"))
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.sendmail(from_addr, [to_email], msg.as_string())
        return True
    except Exception:
        log.exception("Failed to send activation email to %s", to_email)
        return False


def _plain_text(username: str, activation_url: str) -> str:
    return f"""你好，{username}

欢迎加入 AltLife。

请点击以下链接激活你的账户：
{activation_url}

该链接将在 24 小时后失效。

如果你没有注册 AltLife，请忽略此邮件。

——AltLife
"""


def _html_body(username: str, activation_url: str) -> str:
    return f"""\
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#111315;font-family:Georgia,'Noto Serif SC',serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#111315;padding:40px 0;">
<tr><td align="center">
<table width="480" cellpadding="0" cellspacing="0" style="background:#1a1c1e;border:1px solid rgba(255,248,232,0.12);border-radius:8px;max-width:480px;width:100%;">
  <tr><td style="padding:32px 36px 0;">
    <h1 style="margin:0 0 4px;font-size:22px;font-weight:700;color:#f2ead8;letter-spacing:2px;">AltLife</h1>
    <p style="margin:0;font-size:12px;color:#8a7e6a;letter-spacing:1px;">另一种人生档案馆</p>
  </td></tr>
  <tr><td style="padding:24px 36px;">
    <p style="margin:0 0 16px;font-size:15px;color:#d9cdae;line-height:1.7;">
      你好，<strong style="color:#f2ead8;">{username}</strong>
    </p>
    <p style="margin:0 0 24px;font-size:14px;color:#a89b84;line-height:1.7;">
      欢迎来到 AltLife。你的账户已创建，但需要激活后才能开始你的第一段人生。
    </p>
    <table cellpadding="0" cellspacing="0" style="margin:0 auto 24px;">
    <tr><td align="center" style="background:#c7ad7d;border-radius:6px;">
      <a href="{activation_url}" target="_blank" style="display:inline-block;padding:12px 32px;font-size:15px;font-weight:700;color:#302719;text-decoration:none;letter-spacing:1px;">
        激活账户
      </a>
    </td></tr>
    </table>
    <p style="margin:0 0 8px;font-size:12px;color:#6b6156;line-height:1.6;word-break:break-all;">
      如果按钮无法点击，请复制以下链接到浏览器：<br>
      <a href="{activation_url}" style="color:#8a7e6a;">{activation_url}</a>
    </p>
    <p style="margin:0;font-size:12px;color:#6b6156;">该链接将在 24 小时后失效。</p>
  </td></tr>
  <tr><td style="padding:16px 36px 28px;border-top:1px solid rgba(255,248,232,0.06);">
    <p style="margin:0;font-size:11px;color:#5a5347;">如果你没有注册 AltLife，请忽略此邮件。</p>
  </td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""
