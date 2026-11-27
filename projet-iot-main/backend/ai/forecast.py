"""
Prévision de séries temporelles — Exponential Smoothing (statsmodels).
Prévoit les N prochaines valeurs de gaz et de température.
"""

import logging

import numpy as np

log = logging.getLogger("iot.ai.forecast")


def _tendance(values: list[float]) -> str:
    if len(values) < 4:
        return "stable"
    diff = values[-1] - values[max(0, len(values) - 5)]
    if diff > 1.5:
        return "hausse"
    if diff < -1.5:
        return "baisse"
    return "stable"


def forecast_series(values: list[float], steps: int = 10) -> dict:
    """
    Prévoit `steps` valeurs futures via Holt-Winters Exponential Smoothing.
    Retourne prédictions + intervalle de confiance à 95%.
    """
    if len(values) < 10:
        return {"predictions": [], "lower": [], "upper": [], "tendance": "stable"}
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing

        series = values[-120:]  # utiliser au plus 4 min de données
        model = ExponentialSmoothing(series, trend="add", initialization_method="estimated")
        fit   = model.fit(optimized=True)
        pred  = fit.forecast(steps)

        # Intervalle de confiance : ±2σ sur les résidus récents
        std = max(float(np.std(fit.resid[-30:])), 0.1)
        lower = np.clip(pred - 2 * std, 0, None)
        upper = pred + 2 * std

        return {
            "predictions": [round(float(v), 2) for v in pred],
            "lower":       [round(float(v), 2) for v in lower],
            "upper":       [round(float(v), 2) for v in upper],
            "tendance":    _tendance(list(pred)),
        }
    except Exception as exc:
        log.debug("forecast_series error: %s", exc)
        return {"predictions": [], "lower": [], "upper": [], "tendance": "stable"}


def forecast_all(historique: list[dict], steps: int = 10) -> dict:
    """
    Prévoit température et gaz depuis l'historique en mémoire.
    Les lectures avec temp=0 sont exclues de la prévision de température.
    """
    gaz_values  = [r.get("gaz_pct", 0) for r in historique]
    temp_values = [r.get("temp", 0) for r in historique if r.get("temp", 0) > 0]

    return {
        "gaz":        forecast_series(gaz_values,  steps),
        "temp":       forecast_series(temp_values, steps),
        "steps":      steps,
        "interval_s": 2,
    }
