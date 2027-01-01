// Step 3: the INMP441 microphone. Nothing is recorded or sent.
// Open Tools > Serial Plotter at 115200 baud. Speak or clap, and the line must jump.
#include <ESP_I2S.h>

const int PIN_SCK = 4, PIN_WS = 5, PIN_SD = 6;         // same pins as bed_box.ino
const int SAMPLE_RATE = 16000;
I2SClass i2s;

void setup() {
  Serial.begin(115200);
  i2s.setPins(PIN_SCK, PIN_WS, -1, PIN_SD);            // bclk, ws, dout (unused), din
  while (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT,
                    I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("The board could not start its I2S (digital audio) part.");
    delay(2000);
  }
}

void loop() {
  static int stuck = 0;
  static int32_t buf[800];                             // 800 samples = 1/20 second
  size_t n = i2s.readBytes((char*)buf, sizeof(buf)) / 4;
  int32_t low = INT32_MAX, high = INT32_MIN;
  for (size_t i = 0; i < n; i++) {
    int32_t s = buf[i] >> 14;                          // same scaling as bed_box.ino
    low = min(low, s);
    high = max(high, s);
  }
  int32_t level = n ? high - low : 0;                  // how far the sound wave swings
  Serial.printf("level:%ld\n", (long)level);

  stuck = (level == 0) ? stuck + 1 : 0;                // a real mic is never perfectly still
  if (stuck == 40) {
    Serial.println("No sound data. Check the soldering, VDD to 3V3, L/R to GND, SCK 4, WS 5, SD 6.");
    stuck = 0;
  }
}
