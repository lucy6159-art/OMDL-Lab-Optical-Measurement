#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <AccelStepper.h>


// ============================================================
// OLED
// ============================================================

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET -1
#define OLED_ADDRESS 0x3C

Adafruit_SSD1306 display(
  SCREEN_WIDTH,
  SCREEN_HEIGHT,
  &Wire,
  OLED_RESET
);


// ============================================================
// PIN 설정
// ============================================================

// ---------------- TB6600 ----------------

const int STEP_PIN = 2;     // TB6600 PUL-
const int DIR_PIN  = 3;     // TB6600 DIR-


// ---------------- 버튼 ----------------

const int BUTTON_1    = 5;  // Setup 1
const int BUTTON_2    = 6;  // Setup 2
const int BUTTON_3    = 7;  // Setup 3
const int BUTTON_HOME = 8;  // Home


// ---------------- Limit Switch ----------------

const int HOME_SWITCH = 9;
const int END_SWITCH  = 10;


// ---------------- 상태 LED ----------------

const int STATUS_LED = 13;


// ============================================================
// STEPPER
// ============================================================

AccelStepper stepper(
  AccelStepper::DRIVER,
  STEP_PIN,
  DIR_PIN
);


// ============================================================
// MOTOR / STAGE PARAMETERS
// ============================================================

// 57HS56
// Step angle = 1.8°
// → 360 / 1.8 = 200 step/rev

const float MOTOR_STEPS_PER_REV = 200.0;


// TB6600 DIP 설정
// S1 = OFF
// S2 = ON
// S3 = OFF
// → 1/8 subdivision

const int MICROSTEPS = 8;


// HPV7
// T8 × 2 mm/rev

const float LEAD_MM = 2.0;


// 실제 유효 이동거리
const float STAGE_TRAVEL_MM = 400.0;


// ============================================================
// STEPS / MM 계산
// ============================================================
//
// 200 step/rev × 8 microstep = 1600 pulse/rev
//
// 1600 pulse/rev ÷ 2 mm/rev
// = 800 pulse/mm
//
// ============================================================

const float STEPS_PER_MM =
  (MOTOR_STEPS_PER_REV * MICROSTEPS)
  / LEAD_MM;


// ============================================================
// SETUP 위치
// ============================================================
//
// !!! 이 부분은 나중에 실제 광학 셋업 위치를 측정해서 수정 !!!
//
// HOME = 0 mm
// Setup 1 = 50 mm
// Setup 2 = 200 mm
// Setup 3 = 350 mm
//
// 아래 숫자만 바꾸면 됨.
//
// 예:
// 실제 Setup 1이 63 mm라면
// const float SETUP1_MM = 63.0;
// ============================================================

const float SETUP1_MM = 50.0;    // ★ 나중에 실제 위치로 수정
const float SETUP2_MM = 200.0;   // ★ 나중에 실제 위치로 수정
const float SETUP3_MM = 350.0;   // ★ 나중에 실제 위치로 수정


// ============================================================
// MOTOR SPEED
// ============================================================
//
// 현재 설정에서는:
//
// 4000 step/s ÷ 800 step/mm
// = 5 mm/s
//
// 처음 시운전하기에는 비교적 천천히 설정
// ============================================================

const float MAX_SPEED = 4000.0;      // ★ 필요하면 나중에 조정
const float ACCELERATION = 2000.0;   // ★ 필요하면 나중에 조정


// ============================================================
// HOMING SPEED
// ============================================================

const float HOME_FAST_SPEED = 800.0;
const float HOME_SLOW_SPEED = 200.0;


// HOME 스위치에서 한번 빠져나올 거리
const float HOME_BACKOFF_MM = 3.0;


// ============================================================
// 상태
// ============================================================

enum StageState
{
  STATE_STARTING,

  STATE_HOMING_FAST,
  STATE_HOMING_BACKOFF,
  STATE_HOMING_SLOW,

  STATE_READY,
  STATE_MOVING,
  STATE_HOME_COMPLETE,

  STATE_LIMIT_ERROR
};

StageState stageState = STATE_STARTING;


// ============================================================
// 버튼 debounce
// ============================================================

const unsigned long DEBOUNCE_TIME = 40;


bool lastButton1 = HIGH;
bool lastButton2 = HIGH;
bool lastButton3 = HIGH;
bool lastButtonHome = HIGH;


unsigned long lastButtonTime1 = 0;
unsigned long lastButtonTime2 = 0;
unsigned long lastButtonTime3 = 0;
unsigned long lastButtonTimeHome = 0;


// ============================================================
// OLED 업데이트 시간
// ============================================================

unsigned long lastDisplayUpdate = 0;

const unsigned long DISPLAY_INTERVAL = 200;


// ============================================================
// mm → steps
// ============================================================

long mmToSteps(float mm)
{
  return (long)(mm * STEPS_PER_MM);
}


// ============================================================
// steps → mm
// ============================================================

float stepsToMM(long steps)
{
  return (float)steps / STEPS_PER_MM;
}


// ============================================================
// 상태 문자열
// ============================================================

const char* getStateText()
{
  switch (stageState)
  {
    case STATE_STARTING:
      return "START";

    case STATE_HOMING_FAST:
      return "HOMING";

    case STATE_HOMING_BACKOFF:
      return "BACKOFF";

    case STATE_HOMING_SLOW:
      return "HOMING";

    case STATE_READY:
      return "READY";

    case STATE_MOVING:
      return "MOVING";

    case STATE_HOME_COMPLETE:
      return "HOME OK";

    case STATE_LIMIT_ERROR:
      return "LIMIT ERR";

    default:
      return "UNKNOWN";
  }
}


// ============================================================
// OLED GUI
// ============================================================
//
// 화면 예:
//
// LINEAR STAGE
// ----------------
// POS  125.00 mm
// STEP 100000
// TGT  200.00 mm
// MOVING
//
// ============================================================

void updateOLED()
{
  display.clearDisplay();

  display.setTextColor(SSD1306_WHITE);


  // ----------------------------------------------------------
  // 제목
  // ----------------------------------------------------------

  display.setTextSize(1);

  display.setCursor(0, 0);
  display.println("LINEAR STAGE");


  // 구분선
  display.drawLine(
    0, 9,
    127, 9,
    SSD1306_WHITE
  );


  // ----------------------------------------------------------
  // 현재 위치
  // ----------------------------------------------------------

  float currentMM =
    stepsToMM(stepper.currentPosition());


  display.setCursor(0, 13);
  display.print("POS  ");


  display.setTextSize(2);
  display.print(currentMM, 2);


  display.setTextSize(1);
  display.print(" mm");


  // ----------------------------------------------------------
  // 현재 STEP
  // ----------------------------------------------------------

  display.setCursor(0, 31);

  display.print("STEP ");
  display.print(stepper.currentPosition());


  // ----------------------------------------------------------
  // 목표 위치
  // ----------------------------------------------------------

  float targetMM =
    stepsToMM(stepper.targetPosition());


  display.setCursor(0, 42);

  display.print("TGT  ");
  display.print(targetMM, 2);
  display.print(" mm");


  // ----------------------------------------------------------
  // 상태
  // ----------------------------------------------------------

  display.setCursor(82, 31);

  display.print(getStateText());


  // ----------------------------------------------------------
  // Limit 상태
  // ----------------------------------------------------------

  display.setCursor(82, 43);

  if (digitalRead(HOME_SWITCH) == LOW)
  {
    display.print("HOME");
  }
  else if (digitalRead(END_SWITCH) == LOW)
  {
    display.print("END");
  }
  else
  {
    display.print("----");
  }


  display.display();
}


// ============================================================
// 상태 LED
// ============================================================

void updateLED()
{
  static unsigned long lastBlink = 0;
  static bool ledState = false;

  unsigned long now = millis();


  // ----------------------------------------------------------
  // 이동 / Homing 중 → 점멸
  // ----------------------------------------------------------

  if (
    stageState == STATE_MOVING ||
    stageState == STATE_HOMING_FAST ||
    stageState == STATE_HOMING_BACKOFF ||
    stageState == STATE_HOMING_SLOW
  )
  {
    if (now - lastBlink >= 150)
    {
      lastBlink = now;

      ledState = !ledState;

      digitalWrite(
        STATUS_LED,
        ledState
      );
    }
  }


  // ----------------------------------------------------------
  // ERROR → 빠르게 점멸
  // ----------------------------------------------------------

  else if (
    stageState == STATE_LIMIT_ERROR
  )
  {
    if (now - lastBlink >= 80)
    {
      lastBlink = now;

      ledState = !ledState;

      digitalWrite(
        STATUS_LED,
        ledState
      );
    }
  }


  // ----------------------------------------------------------
  // READY → ON
  // ----------------------------------------------------------

  else
  {
    digitalWrite(
      STATUS_LED,
      HIGH
    );
  }
}


// ============================================================
// 특정 mm 위치로 이동
// ============================================================

void moveToMM(float positionMM)
{
  // ----------------------------------------------------------
  // 소프트 리밋
  // ----------------------------------------------------------

  if (positionMM < 0.0)
  {
    positionMM = 0.0;
  }

  if (positionMM > STAGE_TRAVEL_MM)
  {
    positionMM = STAGE_TRAVEL_MM;
  }


  // ----------------------------------------------------------
  // mm → step
  // ----------------------------------------------------------

  long targetSteps =
    mmToSteps(positionMM);


  // ----------------------------------------------------------
  // 이동 명령
  // ----------------------------------------------------------

  stepper.moveTo(targetSteps);

  stageState = STATE_MOVING;


  // Serial 출력
  Serial.print("TARGET = ");
  Serial.print(positionMM, 2);
  Serial.print(" mm");

  Serial.print(" / ");
  Serial.print(targetSteps);
  Serial.println(" steps");
}


// ============================================================
// Homing 시작
// ============================================================

void startHoming()
{
  Serial.println("HOMING START");


  // ----------------------------------------------------------
  // Homing 속도
  // ----------------------------------------------------------

  stepper.setMaxSpeed(
    HOME_FAST_SPEED
  );

  stepper.setAcceleration(
    1000.0
  );


  // ----------------------------------------------------------
  // 이미 HOME switch가 눌린 경우
  // 먼저 뒤로 빠짐
  // ----------------------------------------------------------

  if (
    digitalRead(HOME_SWITCH) == LOW
  )
  {
    stageState =
      STATE_HOMING_BACKOFF;


    stepper.move(
      mmToSteps(
        HOME_BACKOFF_MM
      )
    );


    return;
  }


  // ----------------------------------------------------------
  // HOME 방향
  //
  // 현재는 음(-) 방향으로 가정
  // ----------------------------------------------------------

  stageState =
    STATE_HOMING_FAST;


  stepper.moveTo(
    -1000000L
  );
}


// ============================================================
// Homing 처리
// ============================================================

void handleHoming()
{
  // ----------------------------------------------------------
  // 빠르게 HOME 찾기
  // ----------------------------------------------------------

  if (
    stageState ==
    STATE_HOMING_FAST
  )
  {
    // HOME switch 감지
    if (
      digitalRead(HOME_SWITCH) == LOW
    )
    {
      stepper.stop();

      stageState =
        STATE_HOMING_BACKOFF;

      return;
    }


    stepper.run();
  }


  // ----------------------------------------------------------
  // HOME switch에서 빠져나오기
  // ----------------------------------------------------------

  else if (
    stageState ==
    STATE_HOMING_BACKOFF
  )
  {
    if (
      stepper.distanceToGo() != 0
    )
    {
      stepper.run();
      return;
    }


    // 다시 천천히 HOME 접근
    stageState =
      STATE_HOMING_SLOW;


    stepper.setMaxSpeed(
      HOME_SLOW_SPEED
    );


    stepper.moveTo(
      stepper.currentPosition()
      -
      mmToSteps(
        HOME_BACKOFF_MM * 2.0
      )
    );
  }


  // ----------------------------------------------------------
  // 천천히 HOME 찾기
  // ----------------------------------------------------------

  else if (
    stageState ==
    STATE_HOMING_SLOW
  )
  {
    if (
      digitalRead(HOME_SWITCH) == LOW
    )
    {
      stepper.stop();


      while (
        stepper.isRunning()
      )
      {
        stepper.run();
      }


      // 현재 위치 = 0
      stepper.setCurrentPosition(0);


      // 정상 속도 복귀
      stepper.setMaxSpeed(
        MAX_SPEED
      );

      stepper.setAcceleration(
        ACCELERATION
      );


      stageState =
        STATE_HOME_COMPLETE;


      Serial.println(
        "HOME COMPLETE"
      );

      Serial.println(
        "POSITION = 0 mm"
      );
    }
    else
    {
      stepper.run();
    }
  }
}


// ============================================================
// END Limit 확인
// ============================================================

void checkEndLimit()
{
  if (
    digitalRead(END_SWITCH) == LOW &&
    stageState == STATE_MOVING
  )
  {
    // 즉시 정지
    stepper.stop();


    stageState =
      STATE_LIMIT_ERROR;


    Serial.println(
      "!!! END LIMIT ACTIVATED !!!"
    );
  }
}


// ============================================================
// 버튼 입력 확인
//
// 버튼이 HIGH → LOW로 바뀌는 순간을 감지
// ============================================================

bool buttonPressed(
  int pin,
  bool &lastState,
  unsigned long &lastTime
)
{
  bool currentState =
    digitalRead(pin);

  unsigned long now =
    millis();


  // ----------------------------------------------------------
  // 버튼 눌림 감지
  // ----------------------------------------------------------

  if (
    lastState == HIGH &&
    currentState == LOW
  )
  {
    // debounce
    if (
      now - lastTime >
      DEBOUNCE_TIME
    )
    {
      lastTime = now;

      lastState =
        currentState;

      return true;
    }
  }


  lastState =
    currentState;

  return false;
}


// ============================================================
// 버튼 확인
// ============================================================

void checkButtons()
{
  // ==========================================================
  // HOME 버튼
  //
  // 이동 중에도 HOME 가능
  // ==========================================================

  if (
    buttonPressed(
      BUTTON_HOME,
      lastButtonHome,
      lastButtonTimeHome
    )
  )
  {
    // 현재 이동 중이면 정지
    stepper.stop();


    while (
      stepper.isRunning()
    )
    {
      stepper.run();
    }


    startHoming();

    return;
  }


  // ==========================================================
  // Setup 버튼
  //
  // Homing 중에는 무시
  // ==========================================================

  if (
    stageState == STATE_READY ||
    stageState == STATE_HOME_COMPLETE
  )
  {
    // --------------------------------------------------------
    // Setup 1
    // --------------------------------------------------------

    if (
      buttonPressed(
        BUTTON_1,
        lastButton1,
        lastButtonTime1
      )
    )
    {
      moveToMM(
        SETUP1_MM
      );
    }


    // --------------------------------------------------------
    // Setup 2
    // --------------------------------------------------------

    else if (
      buttonPressed(
        BUTTON_2,
        lastButton2,
        lastButtonTime2
      )
    )
    {
      moveToMM(
        SETUP2_MM
      );
    }


    // --------------------------------------------------------
    // Setup 3
    // --------------------------------------------------------

    else if (
      buttonPressed(
        BUTTON_3,
        lastButton3,
        lastButtonTime3
      )
    )
    {
      moveToMM(
        SETUP3_MM
      );
    }
  }
}


// ============================================================
// SETUP
// ============================================================

void setup()
{
  Serial.begin(115200);


  // ==========================================================
  // 버튼
  // ==========================================================

  pinMode(
    BUTTON_1,
    INPUT_PULLUP
  );

  pinMode(
    BUTTON_2,
    INPUT_PULLUP
  );

  pinMode(
    BUTTON_3,
    INPUT_PULLUP
  );

  pinMode(
    BUTTON_HOME,
    INPUT_PULLUP
  );


  // ==========================================================
  // Limit Switch
  // ==========================================================

  pinMode(
    HOME_SWITCH,
    INPUT_PULLUP
  );

  pinMode(
    END_SWITCH,
    INPUT_PULLUP
  );


  // ==========================================================
  // LED
  // ==========================================================

  pinMode(
    STATUS_LED,
    OUTPUT
  );

  digitalWrite(
    STATUS_LED,
    LOW
  );


  // ==========================================================
  // Stepper
  // ==========================================================

  stepper.setMaxSpeed(
    MAX_SPEED
  );

  stepper.setAcceleration(
    ACCELERATION
  );


  // ==========================================================
  // OLED
  // ==========================================================

  if (
    !display.begin(
      SSD1306_SWITCHCAPVCC,
      OLED_ADDRESS
    )
  )
  {
    Serial.println(
      "OLED initialization failed!"
    );

    // OLED를 찾지 못하면 정지
    while (1)
    {
    }
  }


  // ==========================================================
  // START 화면
  // ==========================================================

  display.clearDisplay();

  display.setTextColor(
    SSD1306_WHITE
  );

  display.setTextSize(2);

  display.setCursor(20, 15);

  display.println("START");

  display.display();

  delay(1000);


  // ==========================================================
  // 전원 켜지면 자동 HOME
  // ==========================================================

  startHoming();
}


// ============================================================
// LOOP
// ============================================================

void loop()
{
  // ==========================================================
  // HOMING
  // ==========================================================

  if (
    stageState == STATE_HOMING_FAST ||
    stageState == STATE_HOMING_BACKOFF ||
    stageState == STATE_HOMING_SLOW
  )
  {
    handleHoming();
  }


  // ==========================================================
  // NORMAL MOVEMENT
  // ==========================================================

  else if (
    stageState == STATE_MOVING
  )
  {
    // END limit 확인
    checkEndLimit();


    // 에러가 아니면 계속 이동
    if (
      stageState !=
      STATE_LIMIT_ERROR
    )
    {
      stepper.run();


      // 목표 위치 도착
      if (
        stepper.distanceToGo() == 0
      )
      {
        stageState =
          STATE_READY;


        Serial.println(
          "TARGET REACHED"
        );
      }
    }
  }


  // ==========================================================
  // HOME 완료
  // ==========================================================

  else if (
    stageState ==
    STATE_HOME_COMPLETE
  )
  {
    // HOME OK를 OLED에 잠깐 보여준 뒤 READY
    static unsigned long homeCompleteTime = 0;

    if (homeCompleteTime == 0)
    {
      homeCompleteTime = millis();
    }


    if (
      millis() - homeCompleteTime > 1000
    )
    {
      stageState =
        STATE_READY;

      homeCompleteTime = 0;
    }
  }


  // ==========================================================
  // 버튼 확인
  // ==========================================================

  checkButtons();


  // ==========================================================
  // OLED 업데이트
  // ==========================================================

  unsigned long now =
    millis();

  if (
    now - lastDisplayUpdate
    >= DISPLAY_INTERVAL
  )
  {
    lastDisplayUpdate = now;

    updateOLED();
  }


  // ==========================================================
  // 상태 LED
  // ==========================================================

  updateLED();
}