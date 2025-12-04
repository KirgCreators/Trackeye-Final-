#include <WiFi.h>
#include <HTTPClient.h>
#include <TinyGPS++.h>

// ================== WIFI CONFIG ==================
const char* ssid     = "Tenda";      // SSID kau
const char* password = "kirg1234";      // password kau

// ================== SERVER CONFIG ==================
const char* serverUrl = "http://trackeye.local:3001/api/save_gps";

// ================== GPS CONFIG ==================
TinyGPSPlus gps;
HardwareSerial GPS_Serial(2);  // UART2: RX2/TX2

// ubah ikut wiring kau
static const int RXPin = 16;   // ESP32 RX2 (terima dari GPS TX)
static const int TXPin = 17;   // ESP32 TX2 (hantar ke GPS RX - jarang guna)
static const uint32_t GPSBaud = 9600;

// ================== TIMING ==================
unsigned long lastGpsSend = 0;
const unsigned long sendIntervalMs = 1000; // 1s sekali hantar

void connectWiFi() {
  Serial.print("Connecting to WiFi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);

  int retries = 0;
  while (WiFi.status() != WL_CONNECTED && retries < 30) {
    delay(500);
    Serial.print(".");
    retries++;
  }

  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("WiFi connected, IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("WiFi connect failed");
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("ESP32 GPS -> Flask /api/save_gps");

  // GPS serial
  GPS_Serial.begin(GPSBaud, SERIAL_8N1, RXPin, TXPin);

  // WiFi
  connectWiFi();
}

void loop() {
  // ========== BACA DATA GPS ==========
  while (GPS_Serial.available() > 0) {
    char c = GPS_Serial.read();
    gps.encode(c);
  }

  // setiap sendIntervalMs, cuba hantar kalau data valid
  unsigned long now = millis();
  if (now - lastGpsSend >= sendIntervalMs) {
    lastGpsSend = now;

    if (gps.location.isValid() && gps.location.age() < 5000) {
      double lat = gps.location.lat();
      double lng = gps.location.lng();

      Serial.print("GPS: ");
      Serial.print(lat, 6);
      Serial.print(", ");
      Serial.println(lng, 6);

      // Hantar ke server
      if (WiFi.status() != WL_CONNECTED) {
        connectWiFi();
      }

      if (WiFi.status() == WL_CONNECTED) {
        HTTPClient http;
        http.begin(serverUrl);
        http.addHeader("Content-Type", "application/json");

        // Build JSON
        String payload = "{";
        payload += "\"latitude\": " + String(lat, 6) + ",";
        payload += "\"longitude\": " + String(lng, 6);
        payload += "}";

        int httpCode = http.POST(payload);
        Serial.print("[HTTP] POST /api/save_gps code: ");
        Serial.println(httpCode);

        if (httpCode > 0) {
          String resp = http.getString();
          Serial.println(resp);
        } else {
          Serial.print("HTTP POST failed: ");
          Serial.println(http.errorToString(httpCode));
        }

        http.end();
      } else {
        Serial.println("WiFi not connected, cannot send GPS");
      }

    } else {
      Serial.println("GPS not fixed yet...");
    }
  }
}