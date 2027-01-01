// Bed box: press to record, press again to stop and upload.
// Board: ESP32-S3 DevKitC-1 N16R8, esp32 core 3.x, PSRAM = OPI PSRAM
#include <WiFi.h>
#include <HTTPClient.h>
#include <ESP_I2S.h>

// ---- Wi-Fi name and password live in secrets.h, which is not uploaded to GitHub ----
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy secrets.example.h to secrets.h and fill in your Wi-Fi details"
#endif

// ---- change these 2 lines ----
const char* SERVER_URL = "http://192.168.43.10:5000/upload";  // laptop IP from ipconfig
const char* BED_ID     = "BED-07";

// ---- pins (see pin table) ----
const int PIN_SCK = 4, PIN_WS = 5, PIN_SD = 6;
const int PIN_BTN = 7, PIN_RED = 15, PIN_GREEN = 16;

const int    SAMPLE_RATE = 16000;
const int    MAX_SECONDS = 90;
const size_t MAX_SAMPLES = (size_t)SAMPLE_RATE * MAX_SECONDS;
const size_t HEADER      = 44;

I2SClass i2s;
uint8_t* wav     = nullptr;  // 44-byte header + samples, kept in PSRAM
int16_t* samples = nullptr;  // points just after the header
size_t   count   = 0;        // samples recorded so far
bool     recording = false;

void put32(uint8_t* p, uint32_t v) { memcpy(p, &v, 4); }
void put16(uint8_t* p, uint16_t v) { memcpy(p, &v, 2); }

void writeWavHeader(size_t dataBytes) {
  memcpy(wav, "RIFF", 4);      put32(wav + 4, 36 + dataBytes);
  memcpy(wav + 8, "WAVEfmt ", 8);
  put32(wav + 16, 16);         put16(wav + 20, 1);   // PCM
  put16(wav + 22, 1);                                 // mono
  put32(wav + 24, SAMPLE_RATE); put32(wav + 28, SAMPLE_RATE * 2);
  put16(wav + 32, 2);          put16(wav + 34, 16);  // 16-bit
  memcpy(wav + 36, "data", 4); put32(wav + 40, dataBytes);
}

bool buttonPressed() {            // true once per press
  static int last = HIGH;
  int now = digitalRead(PIN_BTN);
  bool pressed = (last == HIGH && now == LOW);
  last = now;
  if (pressed) delay(30);         // ignore switch bounce
  return pressed;
}

void blink(int pin, int times, int ms) {
  for (int i = 0; i < times; i++) {
    digitalWrite(pin, HIGH); delay(ms);
    digitalWrite(pin, LOW);  delay(ms);
  }
}

void connectWiFi() {
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Joining Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { blink(PIN_RED, 1, 150); Serial.print("."); }
  Serial.print("\nConnected, box IP: "); Serial.println(WiFi.localIP());
}

void readMic() {
  int32_t buf[256];
  size_t n = i2s.readBytes((char*)buf, sizeof(buf)) / 4;
  for (size_t i = 0; i < n && count < MAX_SAMPLES; i++) {
    int32_t s = buf[i] >> 14;                 // 24-bit mic value -> 16-bit
    if (s > 32767) s = 32767;
    if (s < -32768) s = -32768;
    samples[count++] = (int16_t)s;
  }
}

bool upload() {
  size_t dataBytes = count * 2;
  writeWavHeader(dataBytes);
  HTTPClient http;
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "audio/wav");
  http.addHeader("X-Bed-Id", BED_ID);
  http.setTimeout(30000);
  int code = http.POST(wav, HEADER + dataBytes);
  Serial.printf("Upload finished: HTTP %d\n", code);
  http.end();
  return code == 200;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_RED, OUTPUT);
  pinMode(PIN_GREEN, OUTPUT);

  wav = (uint8_t*)ps_malloc(HEADER + MAX_SAMPLES * 2);   // about 2.9 MB
  if (!wav) { Serial.println("No PSRAM: set Tools > PSRAM > OPI PSRAM"); while (true) blink(PIN_RED, 1, 100); }
  samples = (int16_t*)(wav + HEADER);

  i2s.setPins(PIN_SCK, PIN_WS, -1, PIN_SD);   // bclk, ws, dout (unused), din
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("Mic (I2S) failed to start: check wiring");
    while (true) blink(PIN_RED, 1, 100);
  }
  connectWiFi();
  blink(PIN_GREEN, 1, 500);                    // ready
}

void loop() {
  if (!recording) {
    if (buttonPressed()) {
      count = 0; recording = true;
      digitalWrite(PIN_RED, HIGH);
      Serial.println("Recording...");
    }
    return;
  }
  readMic();
  if (buttonPressed() || count >= MAX_SAMPLES) {
    recording = false;
    digitalWrite(PIN_RED, LOW);
    Serial.printf("Stopped after %.1f s\n", count / (float)SAMPLE_RATE);
    if (WiFi.status() != WL_CONNECTED) connectWiFi();
    if (upload()) blink(PIN_GREEN, 3, 200);
    else          blink(PIN_RED, 6, 80);       // fast red = upload failed
  }
}
