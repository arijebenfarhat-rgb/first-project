#include "DHT.h"

// Configuration du DHT11
#define DHTPIN 4
#define DHTTYPE DHT11

// Création de l'objet DHT
DHT dht(DHTPIN, DHTTYPE);

void setup() {
  Serial.begin(115200);

  // Initialisation du capteur DHT11
  dht.begin();
}

void loop() {
  // Lecture de l'humidité et de la température
  float h = dht.readHumidity();
  float t = dht.readTemperature();

  // Vérification de la lecture
  if (isnan(h) || isnan(t)) {
    Serial.println("Failed to read from DHT11!");
    return;
  }

  // Affichage des valeurs
  Serial.printf("Humidity: %.2f %% | Temperature: %.2f °C\n", h, t);

  delay(2000);
}