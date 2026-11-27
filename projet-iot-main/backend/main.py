"""
IoT Cuisine Dashboard — v4.0
Lancement : uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
Dashboard  : http://localhost:8000
API Docs   : http://localhost:8000/docs
"""

import asyncio
import logging
from collections import deque
from datetime import datetime
from typing import Optional

import uvicorn
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator

from config import (
    API_KEY,
    FRONTEND_PATH,
    HISTORIQUE_MAX,
    SEUIL_GAZ_PCT,
    SEUIL_TEMP,
)
from database import (
    get_alertes_db,
    get_historique_db,
    get_stats_db,
    init_db,
    insert_alerte,
    insert_mesure,
)
from notifications import notifier_alerte
from ai import anomaly as ai_anomaly
from ai import forecast as ai_forecast

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("iot")

# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="IoT Cuisine Dashboard",
    version="3.0.0",
    description="Surveillance temps réel — DHT11 / MQ-4 / PIR via ESP32",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── État en mémoire (performances WebSocket) ──────────────────────────────────
historique: deque = deque(maxlen=HISTORIQUE_MAX)
alertes:    deque = deque(maxlen=50)
derniere:   dict  = {}
demarrage:  datetime = datetime.now()

_stats: dict = {
    "count": 0, "alertes": 0,
    "temp_min": None, "temp_max": None, "temp_sum": 0.0,
    "hum_min":  None, "hum_max":  None, "hum_sum":  0.0,
    "gaz_max":  0.0,
}

_ws_lock    = asyncio.Lock()
_ws_clients: list = []
_ai_counter: int  = 0   # déclenche l'envoi forecast toutes les 15 lectures

# ── Lifecycle ─────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def _startup() -> None:
    await init_db()
    # Pré-charger l'historique depuis la DB
    rows = await get_historique_db(limit=HISTORIQUE_MAX)
    historique.extend(rows)
    rows_alertes = await get_alertes_db(limit=50)
    alertes.extend(rows_alertes)
    log.info("DB initialisée — %d mesures, %d alertes chargées", len(historique), len(alertes))

    # Charger ou entraîner le modèle IA
    if not ai_anomaly.load_saved():
        # 1. Essayer d'entraîner depuis la DB
        rows_all = await get_historique_db(limit=5000)
        trained  = ai_anomaly.train(rows_all)

        # 2. Si pas assez de données en DB, compléter avec les CSV exportés
        if not trained:
            import glob
            from config import BASE_DIR
            csv_files = sorted(glob.glob(str(BASE_DIR / "data" / "*.csv")))
            csv_readings: list[dict] = []
            for f in csv_files:
                csv_readings.extend(ai_anomaly.load_from_csv(f))
            if csv_readings:
                log.info("Données CSV chargées : %d lectures", len(csv_readings))
                ai_anomaly.train(rows_all + csv_readings)

        if ai_anomaly.is_trained():
            log.info("Isolation Forest prêt")
        else:
            log.warning("Isolation Forest : données insuffisantes, sera entraîné à la volée")

    print("=" * 60)
    print("  IoT Cuisine Dashboard  v4.0 + IA")
    print(f"  Dashboard  -> http://localhost:8000")
    print(f"  API Docs   -> http://localhost:8000/docs")
    print(f"  Seuil gaz  : {SEUIL_GAZ_PCT}%   Seuil temp : {SEUIL_TEMP} C")
    print(f"  IA         : {'entraîné' if ai_anomaly.is_trained() else 'en attente'}")
    print("=" * 60)

# ── Modèle ESP32 ──────────────────────────────────────────────────────────────
class DonneeCapteur(BaseModel):
    temp:     float
    hum:      float
    gaz:      int
    presence: bool
    rssi:     Optional[int] = None

    @field_validator("temp")
    @classmethod
    def valider_temp(cls, v: float) -> float:
        if not -40 <= v <= 125:
            raise ValueError(f"Température hors plage : {v}°C")
        return round(v, 2)

    @field_validator("hum")
    @classmethod
    def valider_hum(cls, v: float) -> float:
        if not 0 <= v <= 100:
            raise ValueError(f"Humidité hors plage : {v}%")
        return round(v, 2)

    @field_validator("gaz")
    @classmethod
    def valider_gaz(cls, v: int) -> int:
        if not 0 <= v <= 4095:
            raise ValueError(f"Valeur ADC hors plage 12 bits : {v}")
        return v

# ── Utilitaires ───────────────────────────────────────────────────────────────
def _verifier_cle(x_api_key: Optional[str]) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Clé API invalide ou absente")


def _maj_stats(lecture: dict) -> None:
    s = _stats
    t, h, g = lecture["temp"], lecture["hum"], lecture["gaz_pct"]
    s["count"]   += 1
    s["temp_sum"] += t
    s["hum_sum"]  += h
    s["temp_min"] = t if s["temp_min"] is None else min(s["temp_min"], t)
    s["temp_max"] = t if s["temp_max"] is None else max(s["temp_max"], t)
    s["hum_min"]  = h if s["hum_min"]  is None else min(s["hum_min"],  h)
    s["hum_max"]  = h if s["hum_max"]  is None else max(s["hum_max"],  h)
    s["gaz_max"]  = max(s["gaz_max"], g)
    if lecture["alerte_gaz"] or lecture["alerte_temp"]:
        s["alertes"] += 1


def _stats_publiques() -> dict:
    n = max(_stats["count"], 1)
    return {
        "count":    _stats["count"],
        "alertes":  _stats["alertes"],
        "temp_min": _stats["temp_min"],
        "temp_max": _stats["temp_max"],
        "temp_avg": round(_stats["temp_sum"] / n, 1),
        "hum_min":  _stats["hum_min"],
        "hum_max":  _stats["hum_max"],
        "hum_avg":  round(_stats["hum_sum"] / n, 1),
        "gaz_max":  _stats["gaz_max"],
        "seuils":   {"gaz_pct": SEUIL_GAZ_PCT, "temp": SEUIL_TEMP},
    }


async def _diffuser(message: dict) -> None:
    async with _ws_lock:
        morts = []
        for ws in _ws_clients:
            try:
                await ws.send_json(message)
            except Exception:
                morts.append(ws)
        for ws in morts:
            _ws_clients.remove(ws)
            log.warning("Client WS retiré (connexion perdue)")

# ── Routes ────────────────────────────────────────────────────────────────────
@app.post("/data", summary="Réception données ESP32", tags=["ESP32"])
async def recevoir_donnees(
    data: DonneeCapteur,
    x_api_key: Optional[str] = Header(default=None),
):
    _verifier_cle(x_api_key)

    gaz_pct     = round((data.gaz / 4095) * 100, 1)
    alerte_gaz  = gaz_pct > SEUIL_GAZ_PCT
    alerte_temp = data.temp > SEUIL_TEMP
    now         = datetime.now()

    lecture = {
        "temp":        data.temp,
        "hum":         data.hum,
        "gaz":         data.gaz,
        "gaz_pct":     gaz_pct,
        "presence":    data.presence,
        "rssi":        data.rssi,
        "alerte_gaz":  alerte_gaz,
        "alerte_temp": alerte_temp,
        "timestamp":   now.strftime("%H:%M:%S"),
        "date":        now.strftime("%d/%m/%Y"),
    }

    historique.append(lecture)
    derniere.clear()
    derniere.update(lecture)
    _maj_stats(lecture)

    # Persistance DB (non bloquant)
    asyncio.create_task(insert_mesure(lecture))

    if alerte_gaz or alerte_temp:
        alerte_rec = {
            "timestamp": lecture["timestamp"],
            "date":      lecture["date"],
            "type":      "gaz" if alerte_gaz else "temp",
            "valeur":    gaz_pct if alerte_gaz else data.temp,
            "unite":     "%" if alerte_gaz else "°C",
            "message": (
                f"FUITE DE GAZ — {gaz_pct}%" if alerte_gaz
                else f"TEMPÉRATURE CRITIQUE — {data.temp}°C"
            ),
        }
        alertes.append(alerte_rec)
        await _diffuser({"type": "alerte", "data": alerte_rec})
        log.warning("ALERTE : %s", alerte_rec["message"])
        asyncio.create_task(insert_alerte(alerte_rec))
        asyncio.create_task(notifier_alerte(alerte_rec))

    # ── IA : anomalie + forecast ───────────────────────────────────────────────
    global _ai_counter
    ai_result = ai_anomaly.predict_one(lecture)
    live_data  = {**lecture, "ai": ai_result}

    await _diffuser({"type": "live",  "data": live_data})
    await _diffuser({"type": "stats", "data": _stats_publiques()})

    # Envoyer le forecast toutes les 15 lectures (≈30 secondes)
    _ai_counter += 1
    if _ai_counter % 15 == 0:
        forecast = ai_forecast.forecast_all(list(historique), steps=10)
        if forecast.get("gaz", {}).get("predictions"):
            asyncio.create_task(_diffuser({"type": "forecast", "data": forecast}))

    log.info(
        "T=%.1f°C  H=%.1f%%  Gaz=%d (%.1f%%)  P=%s%s",
        data.temp, data.hum, data.gaz, gaz_pct,
        "OUI" if data.presence else "NON",
        f"  RSSI={data.rssi}dBm" if data.rssi is not None else "",
    )
    return {"status": "ok", "timestamp": lecture["timestamp"]}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    async with _ws_lock:
        _ws_clients.append(ws)
    log.info("WS connecté — %d client(s)", len(_ws_clients))
    try:
        await ws.send_json({"type": "historique", "data": list(historique)})
        await ws.send_json({"type": "stats",      "data": _stats_publiques()})
        await ws.send_json({"type": "alertes",    "data": list(alertes)})
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        async with _ws_lock:
            if ws in _ws_clients:
                _ws_clients.remove(ws)
        log.info("WS déconnecté — %d restant(s)", len(_ws_clients))


@app.get("/", include_in_schema=False)
async def dashboard():
    return FileResponse(FRONTEND_PATH)


@app.get("/api/derniere", summary="Dernière mesure reçue", tags=["API"])
async def api_derniere():
    if not derniere:
        raise HTTPException(status_code=503, detail="Aucune donnée reçue")
    return derniere


@app.get("/api/historique", summary="Historique (DB)", tags=["API"])
async def api_historique(limit: int = 120):
    return await get_historique_db(limit=min(limit, 1000))


@app.get("/api/stats", summary="Statistiques de la session", tags=["API"])
async def api_stats():
    uptime = datetime.now() - demarrage
    return {
        **_stats_publiques(),
        "uptime_s":  int(uptime.total_seconds()),
        "uptime":    str(uptime).split(".")[0],
        "ws_actifs": len(_ws_clients),
    }


@app.get("/api/alertes", summary="Historique des alertes (DB)", tags=["API"])
async def api_alertes(limit: int = 50):
    return await get_alertes_db(limit=min(limit, 500))


@app.get("/api/ai/status", summary="État du modèle IA", tags=["IA"])
async def api_ai_status():
    return ai_anomaly.status()


@app.get("/api/ai/anomalies", summary="Détection d'anomalies (Isolation Forest)", tags=["IA"])
async def api_ai_anomalies(n: int = 100):
    rows = await get_historique_db(limit=min(n, 1000))
    return ai_anomaly.predict_batch(rows)


@app.get("/api/ai/forecast", summary="Prévision séries temporelles", tags=["IA"])
async def api_ai_forecast(steps: int = 10):
    return ai_forecast.forecast_all(list(historique), steps=min(steps, 30))


@app.post("/api/ai/retrain", summary="Réentraîner le modèle depuis la DB", tags=["IA"])
async def api_ai_retrain():
    rows = await get_historique_db(limit=2000)
    success = ai_anomaly.train(rows)
    return {"success": success, "n_echantillons": len(rows), **ai_anomaly.status()}


@app.get("/api/health", summary="Santé du serveur", tags=["Système"])
async def api_health():
    uptime = datetime.now() - demarrage
    return {
        "status":          "ok",
        "version":         "4.0.0",
        "uptime":          str(uptime).split(".")[0],
        "uptime_s":        int(uptime.total_seconds()),
        "ws_clients":      len(_ws_clients),
        "mesures_recues":  _stats["count"],
        "alertes_totales": _stats["alertes"],
        "derniere_donnee": derniere.get("timestamp", "jamais"),
        "seuil_gaz_pct":   SEUIL_GAZ_PCT,
        "seuil_temp":      SEUIL_TEMP,
    }


# ── Lancement direct ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
