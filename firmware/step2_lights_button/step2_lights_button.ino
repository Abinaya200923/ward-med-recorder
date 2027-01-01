// Step 2: the red LED, the green LED and the record button.
// Red and green take turns 3 times. After that, each press switches the red LED on or off.
// Open Tools > Serial Monitor at 115200 baud.

const int PIN_BTN = 7, PIN_RED = 15, PIN_GREEN = 16;   // same pins as bed_box.ino

bool redOn = false;
int presses = 0;

bool buttonPressed() {            // true once per press
  static int last = HIGH;
  static uint32_t changedAt = 0;
  int now = digitalRead(PIN_BTN);
  if (now == last || millis() - changedAt < 50) return false;   // a button "bounces" for a few ms
  last = now;
  changedAt = millis();
  return now == LOW;              // LOW = pressed, because the other leg goes to GND
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_RED, OUTPUT);
  pinMode(PIN_GREEN, OUTPUT);
  for (int i = 0; i < 3; i++) {
    Serial.println("Red");
    digitalWrite(PIN_RED, HIGH);   delay(700); digitalWrite(PIN_RED, LOW);
    Serial.println("Green");
    digitalWrite(PIN_GREEN, HIGH); delay(700); digitalWrite(PIN_GREEN, LOW);
  }
  if (digitalRead(PIN_BTN) == LOW) {
    Serial.println("The button reads as pressed already. Turn it by 90 degrees, or use two diagonal legs.");
  }
  Serial.println("Now press the button 10 times. The count must go up by exactly 1 each time.");
}

void loop() {
  if (buttonPressed()) {
    presses++;
    redOn = !redOn;
    digitalWrite(PIN_RED, redOn);
    Serial.printf("Press %d, red is %s\n", presses, redOn ? "on" : "off");
  }
}
