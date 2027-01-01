// Step 4: can the box reach the app on the laptop? No audio is sent, so it costs nothing.
// First copy secrets.h from the bed_box folder into this folder.
// Open Tools > Serial Monitor at 115200 baud.
#include <WiFi.h>
#include <HTTPClient.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy secrets.h from the bed_box folder into this folder first"
#endif

bool joinWiFi() {
  WiFi.disconnect();
  Serial.println("\nLooking for Wi-Fi networks. This board sees 2.4 GHz only.");
  int found = WiFi.scanNetworks();
  bool seen = false;
  for (int i = 0; i < found; i++) {
    Serial.printf("  %s (signal %ld)\n", WiFi.SSID(i).c_str(), (long)WiFi.RSSI(i));
    if (WiFi.SSID(i) == WIFI_SSID) seen = true;
  }
  if (!seen) {
    Serial.printf("RESULT: \"%s\" is not in the list. Switch the hotspot on, set it to 2.4 GHz, and check the spelling.\n", WIFI_SSID);
    return false;
  }
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(500);   // up to 20 s
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("RESULT: found the hotspot but could not join. Check the password.");
    return false;
  }
  Serial.print("Joined. Box IP address: ");
  Serial.println(WiFi.localIP());
  return true;
}

void checkApp() {
  Serial.printf("Calling %s as %s\n", SERVER_URL, BED_ID);
  HTTPClient http;
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "audio/wav");
  http.addHeader("X-Bed-Id", BED_ID);
  int code = http.POST("test");                        // too short to be audio, so the app refuses it
  String reply = code > 0 ? http.getString() : "";
  http.end();

  if (code == 400 && reply.indexOf("audio too short") >= 0) {
    Serial.println("RESULT: PASS. The app answered and knows this bed. Go to step 5.");
  } else if (code == 400 && reply.indexOf("unknown bed") >= 0) {
    Serial.println("RESULT: the app answered but has no bed with this name. Add it on the Manage beds page.");
  } else if (code > 0) {
    Serial.printf("RESULT: something answered with HTTP %d. Check that SERVER_URL ends in /upload.\n", code);
  } else {
    Serial.println("RESULT: no answer. Is the app running? Is the laptop on the same hotspot? Is the IP address in secrets.h right? Is the firewall blocking Python?");
  }
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
}

void loop() {
  if (WiFi.status() == WL_CONNECTED || joinWiFi()) checkApp();
  delay(10000);
}
