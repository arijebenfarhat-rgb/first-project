"""
Détection d'anomalies — Isolation Forest (scikit-learn).
Entraînement sur les données historiques, prédiction par lecture.
"""

import logging
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

log = logging.getLogger("iot.ai.anomaly")

# Chemins persistance modèle (dans data/)
_BASE = Path(__file__).parent.parent.parent
_MODEL_PATH  = _BASE / "data" / "isolation_forest.joblib"
_SCALER_PATH = _BASE / "data" / "scaler.joblib"

_model:  IsolationForest | None = None
_scaler: StandardScaler  | None = None
_n_samples = 0

# Seuils de sévérité sur le score de décision
_SCORE_CRITIQUE  = -0.05   # score < seuil → critique
_SCORE_ATTENTION =  0.02   # score < seuil → attention


def _features(readings: list[dict]) -> np.ndarray:
    return np.array(
        [[r.get("temp", 0), r.get("hum", 0), r.get("gaz_pct", 0)] for r in readings],
        dtype=float,
    )


def load_from_csv(csv_path: str) -> list[dict]:
    """Parse un CSV exporté par le dashboard et retourne des lectures."""
    import csv as _csv
    readings = []
    try:
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = _csv.DictReader(f, delimiter=";")
            for row in reader:
                try:
                    readings.append({
                        "temp":    float(row.get("Temp °C", 0)    or 0),
                        "hum":     float(row.get("Humidité %", 0) or 0),
                        "gaz_pct": float(row.get("Gaz %", 0)      or 0),
                    })
                except (ValueError, KeyError):
                    continue
    except Exception as exc:
        log.error("Chargement CSV échoué (%s): %s", csv_path, exc)
    return readings


def train(readings: list[dict]) -> bool:
    """Entraîne et sauvegarde le modèle. Retourne True si succès."""
    global _model, _scaler, _n_samples

    # Exclure les lectures de warmup (temp=0 ET hum=0 ET gaz normal)
    # Garder : lectures valides + spikes gaz réels (gaz > 80% même si temp=0)
    valid = [
        r for r in readings
        if r.get("temp", 0) > 0                              # lecture capteur valide
        or r.get("gaz_pct", 0) > 80                         # spike gaz même si capteur chaud
    ]
    if len(valid) < 30:
        log.warning("Isolation Forest : pas assez d'échantillons (%d < 30)", len(valid))
        return False

    # Contamination auto : uniquement les vrais spikes gaz
    n_anom = sum(1 for r in valid if r.get("gaz_pct", 0) > 80)
    contamination = max(0.01, min(0.12, round(n_anom / len(valid) + 0.01, 3)))

    X = _features(valid)
    _scaler = StandardScaler()
    Xs = _scaler.fit_transform(X)
    _model = IsolationForest(contamination=contamination, n_estimators=100, random_state=42)
    _model.fit(Xs)
    _n_samples = len(valid)

    _MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump(_model,  _MODEL_PATH)
    joblib.dump(_scaler, _SCALER_PATH)
    log.info("Isolation Forest entraîné sur %d échantillons", len(valid))
    return True


def load_saved() -> bool:
    """Charge le modèle depuis le disque si disponible."""
    global _model, _scaler, _n_samples
    if _MODEL_PATH.exists() and _SCALER_PATH.exists():
        _model   = joblib.load(_MODEL_PATH)
        _scaler  = joblib.load(_SCALER_PATH)
        _n_samples = getattr(_model, "n_samples_fit_", 0)
        log.info("Isolation Forest chargé depuis disque (%d pts)", _n_samples)
        return True
    return False


def is_trained() -> bool:
    return _model is not None


def status() -> dict:
    return {
        "entraine":       is_trained(),
        "n_echantillons": _n_samples,
        "algorithme":     "Isolation Forest",
        "contamination":  0.05,
    }


def _severite(score: float, is_anomalie: bool) -> str:
    if is_anomalie or score < _SCORE_CRITIQUE:
        return "critique"
    if score < _SCORE_ATTENTION:
        return "attention"
    return "normal"


def predict_one(reading: dict) -> dict:
    """Retourne le résultat d'anomalie pour une seule lecture."""
    if not is_trained():
        return {"anomalie": False, "score": 0.0, "severite": "normal"}
    try:
        X  = _features([reading])
        Xs = _scaler.transform(X)
        label = int(_model.predict(Xs)[0])
        score = float(_model.decision_function(Xs)[0])
        is_anom = label == -1
        return {
            "anomalie": is_anom,
            "score":    round(score, 4),
            "severite": _severite(score, is_anom),
        }
    except Exception as exc:
        log.debug("predict_one error: %s", exc)
        return {"anomalie": False, "score": 0.0, "severite": "normal"}


def predict_batch(readings: list[dict]) -> list[dict]:
    """Retourne les résultats d'anomalie pour une liste de lectures."""
    if not is_trained() or not readings:
        return []
    try:
        X  = _features(readings)
        Xs = _scaler.transform(X)
        labels = _model.predict(Xs)
        scores = _model.decision_function(Xs)
    except Exception:
        return []
    return [
        {
            "timestamp": r.get("timestamp", ""),
            "date":      r.get("date", ""),
            "gaz_pct":   r.get("gaz_pct", 0),
            "temp":      r.get("temp", 0),
            "hum":       r.get("hum", 0),
            "anomalie":  bool(labels[i] == -1),
            "score":     round(float(scores[i]), 4),
        }
        for i, r in enumerate(readings)
    ]
