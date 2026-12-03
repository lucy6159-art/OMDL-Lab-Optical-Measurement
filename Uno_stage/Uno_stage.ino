
const int PUL_PIN = 8;
const int DIR_PIN = 6;

const int BTN_FORWARD = 2;
const int BTN_REVERSE = 3;
const int BTN_ENABLE  = 4;

// 모터 속도 설정
const unsigned int PULSE_DELAY = 1000;
const unsigned int DIR_SETUP_US = 50;

// 모터 상태
// 0 = OFF, 1 = ON
bool motorEnabled = false;

// 방향 상태
// 0 = STOP, 1 = FORWARD, -1 = REVERSE
int currentDir = 0;

// D4 디바운싱
bool lastEnableReading = HIGH;
bool stableEnableState = HIGH;

unsigned long lastDebounceTime = 0;
const unsigned long DEBOUNCE_DELAY = 40;


// =====================================
// SETUP
// =====================================

void setup() {

  // 전원 시작 시 항상 OFF
  motorEnabled = false;
  currentDir = 0;

  Serial.begin(9600);

  pinMode(PUL_PIN, OUTPUT);
  pinMode(DIR_PIN, OUTPUT);

  pinMode(BTN_FORWARD, INPUT_PULLUP);
  pinMode(BTN_REVERSE, INPUT_PULLUP);
  pinMode(BTN_ENABLE, INPUT_PULLUP);

  // 펄스 비활성 상태
  digitalWrite(PUL_PIN, HIGH);
  digitalWrite(DIR_PIN, HIGH);

  Serial.println("========================");
  Serial.println("STEPPER MOTOR CONTROLLER");
  Serial.println("Initial State: 0 (OFF)");
  Serial.println("========================");
}


// =====================================
// MAIN LOOP
// =====================================

void loop() {

  // D4 ON/OFF 버튼 확인
  checkEnableButton();

  // OFF 상태에서는 무조건 정지
  if (!motorEnabled) {

    stopMotor();
    currentDir = 0;

    return;
  }

  // 방향 버튼 확인
  bool forward =
    digitalRead(BTN_FORWARD) == LOW;

  bool reverse =
    digitalRead(BTN_REVERSE) == LOW;


  // 정회전
  if (forward && !reverse) {

    if (currentDir != 1) {

      setDirection(1);

      Serial.println("FORWARD");

    }

    stepMotor();
  }


  // 역회전
  else if (reverse && !forward) {

    if (currentDir != -1) {

      setDirection(-1);

      Serial.println("REVERSE");

    }

    stepMotor();
  }


  // 두 버튼을 놓았거나 동시에 눌렀을 때 정지
  else {

    if (currentDir != 0) {

      stopMotor();
      currentDir = 0;

      Serial.println("STOP");

    }
  }
}


// =====================================
// D4 ON/OFF TOGGLE
// =====================================

void checkEnableButton() {

  bool reading = digitalRead(BTN_ENABLE);

  if (reading != lastEnableReading) {

    lastDebounceTime = millis();
    lastEnableReading = reading;

  }

  if (millis() - lastDebounceTime >= DEBOUNCE_DELAY) {

    if (reading != stableEnableState) {

      stableEnableState = reading;

      // 버튼을 누른 순간에만 상태 변경
      if (stableEnableState == LOW) {

        motorEnabled = !motorEnabled;

        stopMotor();
        currentDir = 0;

        if (motorEnabled) {

          Serial.println("MOTOR ON");

        }
        else {

          Serial.println("MOTOR OFF");

        }
      }
    }
  }
}


// =====================================
// DIRECTION CONTROL
// =====================================

void setDirection(int dir) {

  if (dir != currentDir) {

    digitalWrite(
      DIR_PIN,
      (dir == 1) ? HIGH : LOW
    );

    delayMicroseconds(DIR_SETUP_US);

    currentDir = dir;
  }
}


// =====================================
// STEP PULSE
// =====================================

void stepMotor() {

  digitalWrite(PUL_PIN, LOW);
  delayMicroseconds(PULSE_DELAY);

  digitalWrite(PUL_PIN, HIGH);
  delayMicroseconds(PULSE_DELAY);
}


// =====================================
// MOTOR STOP
// =====================================

void stopMotor() {

  digitalWrite(PUL_PIN, HIGH);

}
