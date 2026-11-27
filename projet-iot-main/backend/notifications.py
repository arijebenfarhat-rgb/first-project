"""
Service de notifications — Telegram et Email.
Un cooldown de 5 minutes par type d'alerte évite le spam.
"""

import asyncio
import logging
import smtplib
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx

from config import (
    EMAIL_PASSWORD,
    EMAIL_SMTP_HOST,
    EMAIL_SMTP_PORT,
    EMAIL_TO,
    EMAIL_USER,
    TELEGRAM_CHAT_ID,
    TELEGRAM_TOKEN,
)

log = logging.getLogger("iot.notif")

_COOLDOWN = timedelta(minutes=5)
_derniere_notif: dict[str, datetime] = {}


def _peut_notifier(type_alerte: str) -> bool:
    dernier = _derniere_notif.get(type_alerte)
    if dernier is None or datetime.now() - dernier > _COOLDOWN:
        _derniere_notif[type_alerte] = datetime.now()
        return True
    return False


async def _telegram(texte: str) -> bool:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.post(
                url,
                json={"chat_id": TELEGRAM_CHAT_ID, "text": texte, "parse_mode": "HTML"},
            )
            ok = r.status_code == 200
            if ok:
                log.info("Telegram envoyé")
            else:
                log.warning("Telegram erreur %d: %s", r.status_code, r.text)
            return ok
    except Exception as exc:
        log.error("Telegram exception: %s", exc)
        return False


async def _email(sujet: str, corps: str) -> bool:
    if not EMAIL_USER or not EMAIL_TO:
        return False

    def _envoyer() -> None:
        msg = MIMEMultipart()
        msg["From"]    = EMAIL_USER
        msg["To"]      = EMAIL_TO
        msg["Subject"] = sujet
        msg.attach(MIMEText(corps, "plain", "utf-8"))
        with smtplib.SMTP(EMAIL_SMTP_HOST, EMAIL_SMTP_PORT) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.login(EMAIL_USER, EMAIL_PASSWORD)
            smtp.send_message(msg)

    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _envoyer)
        log.info("Email envoyé à %s", EMAIL_TO)
        return True
    except Exception as exc:
        log.error("Email exception: %s", exc)
        return False


async def notifier_alerte(alerte: dict) -> None:
    """Envoie Telegram + Email si le cooldown est passé."""
    type_alerte = alerte["type"]
    if not _peut_notifier(type_alerte):
        return

    icone   = "🔥" if type_alerte == "temp" else "💨"
    message = alerte["message"]
    horodatage = f"{alerte['date']} {alerte['timestamp']}"

    texte_telegram = (
        f"{icone} <b>ALERTE IoT — Cuisine</b>\n"
        f"{message}\n"
        f"🕐 {horodatage}"
    )
    sujet_email = f"[IoT Cuisine] ALERTE — {message}"
    corps_email = (
        f"ALERTE détectée dans la cuisine !\n\n"
        f"Type      : {type_alerte.upper()}\n"
        f"Détail    : {message}\n"
        f"Horodatage: {horodatage}\n\n"
        f"-- Système IoT Cuisine Dashboard --"
    )

    await asyncio.gather(
        _telegram(texte_telegram),
        _email(sujet_email, corps_email),
        return_exceptions=True,
    )
