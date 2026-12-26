"""Notification channels: in-app (AlertEvent), Telegram bot, email (SMTP). Adapters only call out when
configured; failures are recorded per channel, never raised to the caller."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import requests

from config import Config

log = logging.getLogger(__name__)


def send_telegram(text: str, chat_id: str | None = None) -> tuple[bool, str]:
    token, chat = Config.TELEGRAM_BOT_TOKEN, chat_id or Config.TELEGRAM_CHAT_ID
    if Config.OFFLINE:
        return False, "offline"
    if not token or not chat:
        return False, "Telegram no configurado (TELEGRAM_BOT_TOKEN / chat id)"
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=15)
        if r.status_code != 200:
            return False, f"Telegram HTTP {r.status_code}"
        return True, "ok"
    except requests.RequestException as exc:
        return False, f"Telegram error: {exc}"


def send_email(to: str | None, subject: str, text: str) -> tuple[bool, str]:
    if Config.OFFLINE:
        return False, "offline"
    if not (Config.SMTP_HOST and Config.SMTP_FROM and to):
        return False, "Email no configurado (SMTP_HOST / SMTP_FROM / destinatario)"
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, Config.SMTP_FROM, to
    msg.set_content(text)
    try:
        with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20) as s:
            s.starttls()
            if Config.SMTP_USER:
                s.login(Config.SMTP_USER, Config.SMTP_PASSWORD)
            s.send_message(msg)
        return True, "ok"
    except (smtplib.SMTPException, OSError) as exc:
        return False, f"SMTP error: {exc}"


def deliver(channels: list[str], title: str, message: str, user_settings: dict | None = None) -> dict:
    us = user_settings or {}
    out = {"in_app": "ok"}
    if "telegram" in channels:
        ok, info = send_telegram(f"<b>{title}</b>\n{message}", us.get("telegram_chat_id"))
        out["telegram"] = info if not ok else "ok"
    if "email" in channels:
        ok, info = send_email(us.get("notify_email"), f"[InvestDashboard] {title}", message)
        out["email"] = info if not ok else "ok"
    return out
