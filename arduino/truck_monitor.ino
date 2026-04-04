/*
  Truck Driver Monitor — Arduino LED Controller
  ================================================
  Serial Commands from Python:
    G → Green LED ON  (গাড়ি চালানো যাবে)
    Y → Yellow LED ON (সতর্কতা — বিশ্রাম নিন)
    R → Red LED ON    (চালানো নিষিদ্ধ)
    B → All OFF       (Blank / লগআউট)
    F → All FLASH     (Error / প্রবেশ নিষেধ)
    P → Green PULSE   (লগইন সফল animation)
*/

const int PIN_GREEN  = 8;
const int PIN_YELLOW = 9;
const int PIN_RED    = 10;

void allOff() {
  digitalWrite(PIN_GREEN,  LOW);
  digitalWrite(PIN_YELLOW, LOW);
  digitalWrite(PIN_RED,    LOW);
}

void setup() {
  pinMode(PIN_GREEN,  OUTPUT);
  pinMode(PIN_YELLOW, OUTPUT);
  pinMode(PIN_RED,    OUTPUT);
  Serial.begin(9600);
  // Startup test: flash all LEDs once
  allOff();
  for (int i = 0; i < 3; i++) {
    digitalWrite(PIN_GREEN,  HIGH);
    digitalWrite(PIN_YELLOW, HIGH);
    digitalWrite(PIN_RED,    HIGH);
    delay(200);
    allOff();
    delay(150);
  }
  Serial.println("READY");
}

void loop() {
  if (Serial.available() > 0) {
    char cmd = Serial.read();
    allOff();

    if (cmd == 'G') {
      // Green: গাড়ি চালানো যাবে
      digitalWrite(PIN_GREEN, HIGH);
      Serial.println("GREEN");

    } else if (cmd == 'Y') {
      // Yellow: সতর্কতা
      digitalWrite(PIN_YELLOW, HIGH);
      Serial.println("YELLOW");

    } else if (cmd == 'R') {
      // Red: চালানো নিষিদ্ধ
      digitalWrite(PIN_RED, HIGH);
      Serial.println("RED");

    } else if (cmd == 'B') {
      // Blank: সব বন্ধ
      allOff();
      Serial.println("OFF");

    } else if (cmd == 'F') {
      // Flash: Error / প্রবেশ নিষেধ — লাল দ্রুত জ্বলা
      for (int i = 0; i < 6; i++) {
        digitalWrite(PIN_RED, HIGH);
        delay(120);
        digitalWrite(PIN_RED, LOW);
        delay(120);
      }
      Serial.println("FLASHED");

    } else if (cmd == 'P') {
      // Pulse: লগইন সফল — সবুজ ধীরে জ্বলা
      for (int i = 0; i < 3; i++) {
        digitalWrite(PIN_GREEN, HIGH);
        delay(300);
        digitalWrite(PIN_GREEN, LOW);
        delay(200);
      }
      digitalWrite(PIN_GREEN, HIGH);
      Serial.println("PULSED");

    } else if (cmd == 'W') {
      // Warning flash: হলুদ জ্বলা-নেভা (৪ ঘ. পার)
      for (int i = 0; i < 4; i++) {
        digitalWrite(PIN_YELLOW, HIGH);
        delay(250);
        digitalWrite(PIN_YELLOW, LOW);
        delay(250);
      }
      digitalWrite(PIN_YELLOW, HIGH);
      Serial.println("WARN_FLASH");
    }
  }
}
