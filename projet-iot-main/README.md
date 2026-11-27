# IoT Maison intelligente avec Dashboard

Système de surveillance en temps réel d'une cuisine connectée, enrichi d'un module IA. L'ESP32 collecte température, humidité, gaz méthane et présence, puis envoie les données à un backend FastAPI qui les persiste en SQLite, envoie des alertes multi-canaux et exécute des modèles de machine learning pour détecter les anomalies et prédire l'évolution des capteurs.

![Dashboard](1.png)

## Fonctionnalités

### Surveillance & Alertes
- **Temps réel** : température, humidité, gaz méthane (MQ-4), détection de présence (PIR)
- **Alertes multi-canaux** : dashboard web + **Telegram** + **Email SMTP** avec cooldown anti-spam (5 min)
- **Seuils configurables** : gaz > 61%, température > 50°C (via `.env`)
- **WebSocket** : push instantané vers tous les clients connectés, sans rechargement

### Intelligence Artificielle
- **Détection d'anomalies** : Isolation Forest (scikit-learn), entraîné sur les données historiques
  - 3 niveaux de sévérité : Normal / Attention / Critique
  - Contamination automatique calibrée depuis les spikes réels du capteur gaz
  - Modèle persisté sur disque, rechargé au démarrage
- **Prévision séries temporelles** : Exponential Smoothing (statsmodels)
  - Prévision gaz et température sur les 10 prochaines lectures (20 secondes)
  - Intervalle de confiance à 95% affiché sur le graphique
  - Tendance : hausse / stable / baisse
- **Affichage dédié** dans le dashboard : graphique anomalies coloré + graphique forecast avec bande de confiance

### Données & API
- **Persistance SQLite** : toutes les mesures et alertes sauvegardées (plus de perte au redémarrage)
- **Historique rechargé** au démarrage depuis la base de données
- **Export CSV** des données de session
- **API REST** complète documentée via Swagger UI (`/docs`)

## Architecture

```
firmware/cuisine_iot.ino  (ESP32 — C++)
        │
        │  HTTP POST JSON toutes les 2s
        ▼
backend/main.py  (FastAPI + Uvicorn)
        ├── config.py          → variables d'environnement
        ├── database.py        → SQLite (aiosqlite)
        ├── notifications.py   → Telegram + Email
        └── ai/
            ├── anomaly.py     → Isolation Forest (scikit-learn)
            └── forecast.py    → Exponential Smoothing (statsmodels)
        │
        │  WebSocket — push temps réel
        ▼
frontend/dashboard.html  (HTML5 · CSS3 · Chart.js 4)
        ├── Métriques temps réel + sparklines
        ├── Graphiques température / humidité / gaz
        └── Section IA : anomalies + prévision
```

## Structure du projet

```
projet-iot/
├── backend/
│   ├── main.py               ← Serveur FastAPI v4.0 (point d'entrée)
│   ├── config.py             ← Configuration centralisée (env vars)
│   ├── database.py           ← Persistance SQLite (aiosqlite async)
│   ├── notifications.py      ← Alertes Telegram + Email (cooldown 5 min)
│   ├── ai/
│   │   ├── anomaly.py        ← Isolation Forest — détection d'anomalies
│   │   └── forecast.py       ← Exponential Smoothing — prévision
│   └── requirements.txt
├── firmware/
│   ├── cuisine_iot/
│   │   ├── cuisine_iot.ino   ← Firmware ESP32 v2.1
│   │   └── config.h.example  ← Template credentials WiFi/serveur
│   └── test/
│       └── test.ino          ← Sketch test capteur DHT11
├── frontend/
│   └── dashboard.html        ← Dashboard SPA (Single Page App)
├── data/                     ← SQLite + modèles IA (gitignore)
├── .env.example              ← Template variables d'environnement
├── .gitignore
└── README.md
```

## Installation

### 1. Backend Python

```bash
# Installer toutes les dépendances (incluant ML)
pip install -r backend/requirements.txt

# Configurer l'environnement
copy .env.example .env
# Renseigner Telegram, Email, seuils dans .env

# Lancer le serveur (depuis la racine du projet)
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

**Dashboard** → `http://localhost:8000`
**API Swagger** → `http://localhost:8000/docs`

### 2. Firmware ESP32

1. Copier `firmware/cuisine_iot/config.h.example` → `firmware/cuisine_iot/config.h`
2. Renseigner SSID, mot de passe WiFi et IP du serveur dans `config.h`
3. Ouvrir `cuisine_iot.ino` dans Arduino IDE et flasher l'ESP32

### 3. Matériel requis

| Composant      | Broche ESP32  | Rôle                     |
|----------------|--------------|--------------------------|
| DHT11          | GPIO 4       | Température & Humidité   |
| MQ-4           | GPIO 34 (ADC)| Détection gaz méthane    |
| PIR HC-SR501   | GPIO 14      | Détection de présence    |
| LED            | GPIO 26      | Indicateur d'alerte local|

## Configuration

Copier `.env.example` en `.env` :

```env
# Seuils d'alerte
SEUIL_GAZ_PCT=61.0
SEUIL_TEMP=50.0
HISTORIQUE_MAX=120

# Telegram (optionnel)
TELEGRAM_TOKEN=votre_token_botfather
TELEGRAM_CHAT_ID=votre_chat_id

# Email Gmail (optionnel)
# Créer un "Mot de passe d'application" : Paramètres Google > Sécurité
EMAIL_USER=votre@gmail.com
EMAIL_PASSWORD=xxxx_xxxx_xxxx_xxxx
EMAIL_TO=destinataire@email.com
```

### Configurer le bot Telegram

1. Chercher **@BotFather** sur Telegram → `/newbot` → copier le **token**
2. Envoyer un message à votre bot, puis ouvrir :
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Copier le `chat_id` dans la réponse JSON

## API

### Capteurs & Dashboard
| Endpoint              | Méthode   | Description                            |
|-----------------------|-----------|----------------------------------------|
| `/`                   | GET       | Dashboard web                          |
| `/data`               | POST      | Réception données ESP32                |
| `/ws`                 | WebSocket | Flux temps réel (live + alertes + IA)  |
| `/api/derniere`       | GET       | Dernière mesure                        |
| `/api/historique`     | GET       | Historique DB (`?limit=500`)           |
| `/api/stats`          | GET       | Statistiques session                   |
| `/api/alertes`        | GET       | Historique alertes (`?limit=100`)      |
| `/api/health`         | GET       | Santé du serveur                       |

### Intelligence Artificielle
| Endpoint              | Méthode   | Description                            |
|-----------------------|-----------|----------------------------------------|
| `/api/ai/status`      | GET       | État du modèle (entraîné, nb échantillons) |
| `/api/ai/anomalies`   | GET       | Détection sur dernières N lectures     |
| `/api/ai/forecast`    | GET       | Prévision (`?steps=10`)                |
| `/api/ai/retrain`     | POST      | Réentraîner le modèle depuis la DB     |

## Stack technique

| Couche             | Technologies                                       |
|--------------------|----------------------------------------------------|
| Firmware           | C++ (Arduino), ESP32, ArduinoJson, DHT lib         |
| Backend            | Python 3.10+, FastAPI, Uvicorn, Pydantic v2        |
| Base de données    | SQLite (aiosqlite — async)                         |
| IA — Anomalies     | scikit-learn (Isolation Forest), joblib, numpy     |
| IA — Prévision     | statsmodels (Exponential Smoothing), scipy         |
| Notifications      | httpx (Telegram Bot API), smtplib (SMTP Email)     |
| Frontend           | HTML5, CSS3, JavaScript, Chart.js 4.4              |
| Protocole          | HTTP REST + WebSocket bidirectionnel               |

## WebSocket — Messages

| Type         | Direction       | Contenu                                      |
|--------------|-----------------|----------------------------------------------|
| `historique` | Serveur → Client| Tableau des dernières mesures (au connect)   |
| `live`       | Serveur → Client| Mesure en temps réel + résultat IA           |
| `stats`      | Serveur → Client| Statistiques min/max/avg de session          |
| `alerte`     | Serveur → Client| Alerte déclenchée (gaz ou température)       |
| `forecast`   | Serveur → Client| Prévision gaz + température (toutes les 30s) |

## Prochaines étapes

- [ ] Support multi-capteurs (plusieurs ESP32 / pièces)
- [ ] Déploiement Docker + docker-compose
- [ ] Authentification dashboard (JWT)
- [ ] Assistant NLP (Claude API) — requêtes en langage naturel sur les données

## Auteur

**Amenflh** — [GitHub](https://github.com/Amenflh)
