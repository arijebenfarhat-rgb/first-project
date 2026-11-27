"""
Configuration centralisée — chargée depuis .env ou variables d'environnement.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ── Racine du projet ──────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent

# ── Seuils d'alerte ───────────────────────────────────────────────────────────
SEUIL_GAZ_PCT  = float(os.getenv("SEUIL_GAZ_PCT",  "61.0"))   # %
SEUIL_TEMP     = float(os.getenv("SEUIL_TEMP",     "50.0"))   # °C
HISTORIQUE_MAX = int(os.getenv("HISTORIQUE_MAX",   "120"))    # lectures en mémoire

# ── Sécurité ──────────────────────────────────────────────────────────────────
API_KEY = os.getenv("IOT_API_KEY", "")   # vide = auth désactivée

# ── Base de données ───────────────────────────────────────────────────────────
DB_PATH = str(BASE_DIR / "data" / "iot_cuisine.db")

# ── Telegram ──────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN   = os.getenv("TELEGRAM_TOKEN",   "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Email (SMTP) ──────────────────────────────────────────────────────────────
EMAIL_SMTP_HOST = os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com")
EMAIL_SMTP_PORT = int(os.getenv("EMAIL_SMTP_PORT", "587"))
EMAIL_USER      = os.getenv("EMAIL_USER",     "")
EMAIL_PASSWORD  = os.getenv("EMAIL_PASSWORD", "")
EMAIL_TO        = os.getenv("EMAIL_TO",       "")

# ── Chemins statiques ─────────────────────────────────────────────────────────
FRONTEND_PATH = BASE_DIR / "frontend" / "dashboard.html"
