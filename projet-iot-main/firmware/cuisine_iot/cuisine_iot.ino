// ============================================================
//   ESP32 — Cuisine IoT  v2.1
//   Capteurs : DHT11, MQ-4, PIR   |   Sortie : LED
//   Envoi    : HTTP POST JSON → Dashboard Python
// ============================================================

#include <WiFi.h>
#include <HTTPClient.h>
#include <DHT.h>
#include <ArduinoJson.h>
#include <esp_task_wdt.h>
#include <esp_idf_version.h>  // Détection version pour watchdog
#include <time.h>

// ─── WiFi ─────────────────────────────────────────────────────────────────────
const char* WIFI_SSID     = "Prof";
const char* WIFI_PASSWORD = "Professeur1";

// ─── Serveur Python ───────────────────────────────────────────────────────────
// Trouver l'IP du PC : cmd → ipconfig → Adresse IPv4
const char* SERVER_URL = "http://10.10.1.17:8000/data";

// Décommenter si IOT_API_KEY est activée dans server.py :
// const char* API_KEY = "ma_cle_secrete";

// ─── Pins ─────────────────────────────────────────────────────────────────────
#define PIN_DHT  4
#define PIN_PIR  14
#define PIN_MQ4  34
#define PIN_LED  26

// ─── Seuils ───────────────────────────────────────────────────────────────────
#define SEUIL_GAZ    2500
#define SEUIL_TEMP   50.0f

// ─── Timing & fiabilité ───────────────────────────────────────────────────────
#define INTERVALLE_MS      2000   // Envoi toutes les 2 secondes
#define WATCHDOG_TIMEOUT_S 20     // Redémarrage si bloqué > 20 s (> 2 retries × 4 s + marge)
#define HTTP_TIMEOUT_MS    4000   // Timeout requête HTTP
#define DHT_RETRIES        3      // Tentatives lecture DHT11
#define HTTP_RETRIES       2      // Tentatives envoi HTTP

// ─── NTP ──────────────────────────────────────────────────────────────────────
#define NTP_SERVER  "pool.ntp.org"
#define TZ_OFFSET   3600          // UTC+1 (France / Tunisie CET)

DHT dht(PIN_DHT, DHT11);
unsigned long dernierEnvoi = 0;

// ============================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println();
  Serial.println("================================================");
  Serial.println("  IoT Cuisine Dashboard  v2.1 — démarrage");
  Serial.println("================================================");

  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);
  dht.begin();

  // ── Watchdog : compatible Core 2.x (ESP-IDF 4.x) ET Core 3.x (ESP-IDF 5.x) ──
  // CORRECTION BUG : l'API esp_task_wdt_init() a changé de signature en ESP-IDF 5.x
#if ESP_IDF_VERSION_MAJOR >= 5
  // Core 3.x — API avec structure de configuration
  esp_task_wdt_config_t wdt_cfg = {
    .timeout_ms     = (uint32_t)(WATCHDOG_TIMEOUT_S * 1000),
    .idle_core_mask = 0,
    .trigger_panic  = true
  };
  esp_task_wdt_init(&wdt_cfg);
#else
  // Core 2.x — ancienne API
  esp_task_wdt_init(WATCHDOG_TIMEOUT_S, true);
#endif
  esp_task_wdt_add(NULL);

  connecterWiFi();

  // Synchronisation NTP (non-bloquante)
  configTime(TZ_OFFSET, 0, NTP_SERVER, "time.google.com");
  Serial.println("[NTP] Synchronisation de l'heure en cours...");
  Serial.println("[OK] Système prêt — envoi vers le dashboard");
}

// ============================================================
void loop() {
  esp_task_wdt_reset();  // Nourrir le watchdog

  if (millis() - dernierEnvoi < INTERVALLE_MS) return;
  dernierEnvoi = millis();

  // ── Lecture des capteurs ─────────────────────────────────
  float temp     = lireDHT(true);
  float hum      = lireDHT(false);
  int   gaz      = analogRead(PIN_MQ4);
  bool  presence = digitalRead(PIN_PIR);

  // CORRECTION BUG : RSSI mis en cache une seule fois par cycle
  // (évite 2 appels WiFi.RSSI() séparés dans logSerial() et envoyerDonnees())
  int rssi = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : -127;

  // ── LED locale ── alerte = gaz élevé ou température critique
  bool alerte = (gaz > SEUIL_GAZ) || (!isnan(temp) && temp > SEUIL_TEMP);
  digitalWrite(PIN_LED, (alerte || presence) ? HIGH : LOW);

  // ── Affichage série ──────────────────────────────────────
  logSerial(temp, hum, gaz, presence, rssi);

  // ── Envoi HTTP ───────────────────────────────────────────
  if (WiFi.status() == WL_CONNECTED) {
    envoyerDonnees(temp, hum, gaz, presence, rssi);
  } else {
    Serial.println("[WiFi] Signal perdu — tentative de reconnexion...");
    connecterWiFi();
  }
}

// ─── Lecture DHT11 avec retry ─────────────────────────────────────────────────
float lireDHT(bool temperature) {
  for (int i = 0; i < DHT_RETRIES; i++) {
    float v = temperature ? dht.readTemperature() : dht.readHumidity();
    if (!isnan(v)) return v;
    delay(250);
  }
  Serial.printf("[ERREUR] DHT11 — %s illisible après %d tentatives\n",
                temperature ? "température" : "humidité", DHT_RETRIES);
  return NAN;
}

// ─── Envoi HTTP JSON avec retry et backoff ────────────────────────────────────
// CORRECTION BUG : ajout de esp_task_wdt_reset() entre les retries pour éviter
// un redémarrage watchdog quand les retries cumulés approchent le timeout.
void envoyerDonnees(float temp, float hum, int gaz, bool presence, int rssi) {
  StaticJsonDocument<256> doc;
  doc["temp"]     = isnan(temp) ? 0.0f : temp;
  doc["hum"]      = isnan(hum)  ? 0.0f : hum;
  doc["gaz"]      = gaz;
  doc["presence"] = presence;
  doc["rssi"]     = rssi;

  char payload[256];
  serializeJson(doc, payload);

  for (int i = 1; i <= HTTP_RETRIES; i++) {
    esp_task_wdt_reset();  // Nourrir le watchdog avant chaque requête HTTP longue

    HTTPClient http;
    http.begin(SERVER_URL);
    http.addHeader("Content-Type", "application/json");
    http.setTimeout(HTTP_TIMEOUT_MS);
    // http.addHeader("x-api-key", API_KEY);  // décommenter si clé activée

    int code = http.POST(payload);
    http.end();

    if (code == 200) {
      if (i > 1) Serial.printf("[HTTP] ✓ Envoyé (tentative %d)\n", i);
      else        Serial.println("[HTTP] ✓ Données envoyées");
      return;
    }

    Serial.printf("[HTTP] Erreur %d — tentative %d/%d\n", code, i, HTTP_RETRIES);
    if (i < HTTP_RETRIES) delay(600 * i);  // backoff progressif
  }
  Serial.println("[HTTP] Échec — serveur démarré ? URL correcte ?");
}

// ─── Log série formaté (rssi passé en paramètre — plus d'appel WiFi.RSSI() ici)
void logSerial(float temp, float hum, int gaz, bool presence, int rssi) {
  float gazPct = (gaz / 4095.0f) * 100.0f;
  if (!isnan(temp)) {
    Serial.printf("[DATA] T=%.1f°C  H=%.1f%%  Gaz=%d (%.1f%%)  P=%s  RSSI=%d dBm\n",
                  temp, hum, gaz, gazPct, presence ? "OUI" : "NON", rssi);
  } else {
    Serial.printf("[DATA] T=ERR  H=ERR  Gaz=%d (%.1f%%)  P=%s  RSSI=%d dBm\n",
                  gaz, gazPct, presence ? "OUI" : "NON", rssi);
  }
}

// ─── Connexion WiFi avec backoff exponentiel ──────────────────────────────────
void connecterWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.printf("[WiFi] Connexion à '%s' ", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int delaiMs   = 500;
  int tentative = 0;
  while (WiFi.status() != WL_CONNECTED && tentative < 24) {
    esp_task_wdt_reset();
    delay(delaiMs);
    Serial.print(".");
    tentative++;
    if (tentative % 6 == 0) delaiMs = min(delaiMs * 2, 4000);
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\n[WiFi] Connecté — IP ESP32 : %s  RSSI : %d dBm\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI());
  } else {
    Serial.println("\n[WiFi] Échec — vérifier SSID / mot de passe");
  }
}
