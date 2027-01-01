// Step 1: is this the right board, and do the Arduino settings fit it?
// Wiring: nothing. Only the USB cable, in the port marked COM or UART.
// Open Tools > Serial Monitor at 115200 baud.

void setup() {
  Serial.begin(115200);
}

void loop() {
  float flashMB = ESP.getFlashChipSize() / 1048576.0;
  float psramMB = ESP.getPsramSize() / 1048576.0;      // the extra memory that holds the recording
  Serial.printf("\nChip: %s\nFlash: %.0f MB\nPSRAM: %.0f MB\n", ESP.getChipModel(), flashMB, psramMB);

  if (!String(ESP.getChipModel()).startsWith("ESP32-S3")) {
    Serial.println("RESULT: this is not an ESP32-S3 board.");
  } else if (psramMB < 4) {
    Serial.println("RESULT: no extra memory found. Set Tools > PSRAM > OPI PSRAM and upload again.");
  } else {
    Serial.println("RESULT: PASS. Go to step 2.");
  }
  delay(3000);
}
