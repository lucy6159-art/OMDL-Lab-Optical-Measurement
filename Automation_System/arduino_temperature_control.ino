#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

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

const int NTC1_PIN = A0;       // Crystal 1 NTC
const int NTC2_PIN = A1;       // Crystal 2 NTC

const int PELTIER1_PIN = 5;    // Crystal 1 MOSFET
const int PELTIER2_PIN = 6;    // Crystal 2 MOSFET


// ============================================================
// 온도 설정
// ============================================================

const float TARGET_TEMP = 40.0;
const float MAX_SAFE_TEMP = 42.0;


// ============================================================
// NTC 분압저항
//
// +5V -- 10kΩ -- ADC -- NTC -- GND
// ============================================================

const float R_FIXED = 10000.0;


// ============================================================
// 실제 측정한 NTC calibration data
//
// 온도       NTC 저항
//
// 22.77 °C   11.05 kΩ
// 23.21 °C   10.84 kΩ
// 60.00 °C    7.10 kΩ
// 93.30 °C    4.40 kΩ
// ============================================================

const int CAL_POINTS = 4;

const float CAL_TEMP[CAL_POINTS] =
{
  22.77,
  23.21,
  60.00,
  93.30
};

const float CAL_RESISTANCE[CAL_POINTS] =
{
  11050.0,
  10840.0,
  7100.0,
  4400.0
};


// ============================================================
// ADC 평균 측정
// ============================================================

int readADC(int pin)
{
  const int NUM_SAMPLES = 20;

  long sum = 0;

  for (int i = 0; i < NUM_SAMPLES; i++)
  {
    sum += analogRead(pin);
    delayMicroseconds(300);
  }

  return (int)(sum / NUM_SAMPLES);
}


// ============================================================
// ADC → NTC 저항
//
// +5V -- 10kΩ -- ADC -- NTC -- GND
//
// R_NTC = R_FIXED * ADC / (1023 - ADC)
// ============================================================

float adcToResistance(int adc)
{
  if (adc <= 0)
    return 0.0;

  if (adc >= 1023)
    return 9999999.0;

  float resistance =
    R_FIXED * ((float)adc / (1023.0 - adc));

  return resistance;
}


// ============================================================
// NTC 저항 → 온도
//
// 실제 측정값 사이를 선형 보간
// ============================================================

float resistanceToTemperature(float resistance)
{
  // ----------------------------------------------------------
  // Calibration 범위보다 높은 저항
  // ----------------------------------------------------------

  if (resistance >= CAL_RESISTANCE[0])
  {
    float slope =
      (CAL_TEMP[1] - CAL_TEMP[0]) /
      (CAL_RESISTANCE[1] - CAL_RESISTANCE[0]);

    return CAL_TEMP[0] +
           slope * (resistance - CAL_RESISTANCE[0]);
  }


  // ----------------------------------------------------------
  // Calibration 범위보다 낮은 저항
  // ----------------------------------------------------------

  if (resistance <= CAL_RESISTANCE[CAL_POINTS - 1])
  {
    int i = CAL_POINTS - 2;

    float slope =
      (CAL_TEMP[i + 1] - CAL_TEMP[i]) /
      (CAL_RESISTANCE[i + 1] - CAL_RESISTANCE[i]);

    return CAL_TEMP[i + 1] +
           slope *
           (resistance - CAL_RESISTANCE[i + 1]);
  }


  // ----------------------------------------------------------
  // Calibration 범위 내부
  // ----------------------------------------------------------

  for (int i = 0; i < CAL_POINTS - 1; i++)
  {
    if (resistance <= CAL_RESISTANCE[i] &&
        resistance >= CAL_RESISTANCE[i + 1])
    {
      float ratio =
        (resistance - CAL_RESISTANCE[i]) /
        (CAL_RESISTANCE[i + 1] -
         CAL_RESISTANCE[i]);

      float temperature =
        CAL_TEMP[i] +
        ratio *
        (CAL_TEMP[i + 1] - CAL_TEMP[i]);

      return temperature;
    }
  }

  return -999.0;
}


// ============================================================
// NTC 온도 읽기
// ============================================================

float readTemperature(
  int pin,
  int &adcValue,
  float &resistance
)
{
  adcValue = readADC(pin);

  resistance = adcToResistance(adcValue);

  // 센서 이상
  if (adcValue <= 2 || adcValue >= 1021)
  {
    return -999.0;
  }

  return resistanceToTemperature(resistance);
}


// ============================================================
// Peltier PWM 계산
//
// 목표 = 40°C
//
// 35°C 이하 → 100%
// 36°C      → 80%
// 37°C      → 60%
// 38°C      → 40%
// 39°C      → 20%
// 40°C 이상 → OFF
//
// 42°C 이상 → 안전상 강제 OFF
// ============================================================

int calculatePWM(float temperature)
{
  // 센서 이상
  if (temperature < -100.0)
  {
    return 0;
  }


  // 과열 방지
  if (temperature >= MAX_SAFE_TEMP)
  {
    return 0;
  }


  // 목표 온도 이상
  if (temperature >= TARGET_TEMP)
  {
    return 0;
  }


  // 목표 온도와의 차이
  float error = TARGET_TEMP - temperature;


  // 1°C 차이당 약 51 PWM
  //
  // 40°C → 0
  // 39°C → 51
  // 38°C → 102
  // 37°C → 153
  // 36°C → 204
  // 35°C → 255

  int pwm = (int)(error * 51.0);


  if (pwm > 255)
    pwm = 255;

  if (pwm < 0)
    pwm = 0;


  return pwm;
}


// ============================================================
// PWM → 퍼센트
// ============================================================

int pwmToPercent(int pwm)
{
  return (int)((pwm / 255.0) * 100.0 + 0.5);
}


// ============================================================
// OLED Progress Bar
// ============================================================

void drawProgressBar(
  int x,
  int y,
  int width,
  int height,
  int percent
)
{
  // 범위 제한
  if (percent < 0)
    percent = 0;

  if (percent > 100)
    percent = 100;


  // 외곽선
  display.drawRect(
    x,
    y,
    width,
    height,
    SSD1306_WHITE
  );


  // 내부 채우기
  int fillWidth =
    (int)((width - 2) * percent / 100.0);


  if (fillWidth > 0)
  {
    display.fillRect(
      x + 1,
      y + 1,
      fillWidth,
      height - 2,
      SSD1306_WHITE
    );
  }
}


// ============================================================
// OLED GUI
// ============================================================

void updateOLED(
  float temp1,
  float temp2,
  int pwm1,
  int pwm2
)
{
  display.clearDisplay();

  display.setTextColor(SSD1306_WHITE);


  // ==========================================================
  // 제목 / 목표 온도
  // ==========================================================

  display.setTextSize(1);

  display.setCursor(0, 0);
  display.print("TARGET : ");
  display.print(TARGET_TEMP, 1);
  display.print(" C");


  // 구분선
  display.drawLine(
    0, 9,
    127, 9,
    SSD1306_WHITE
  );


  // ==========================================================
  // Crystal 1
  // ==========================================================

  display.setCursor(0, 13);

  display.print("C1  ");

  if (temp1 < -100.0)
  {
    display.print("ERROR");
  }
  else
  {
    display.print(temp1, 1);
    display.print(" C");
  }


  // C1 상태
  int percent1 = pwmToPercent(pwm1);

  display.setCursor(82, 13);

  if (pwm1 > 0)
    display.print("HEAT ");
  else
    display.print("OFF  ");

  display.print(percent1);
  display.print("%");


  // C1 progress bar
  drawProgressBar(
    0,
    25,
    128,
    7,
    percent1
  );


  // ==========================================================
  // Crystal 2
  // ==========================================================

  display.setCursor(0, 36);

  display.print("C2  ");

  if (temp2 < -100.0)
  {
    display.print("ERROR");
  }
  else
  {
    display.print(temp2, 1);
    display.print(" C");
  }


  // C2 상태
  int percent2 = pwmToPercent(pwm2);

  display.setCursor(82, 36);

  if (pwm2 > 0)
    display.print("HEAT ");
  else
    display.print("OFF  ");

  display.print(percent2);
  display.print("%");


  // C2 progress bar
  drawProgressBar(
    0,
    48,
    128,
    7,
    percent2
  );


  // ==========================================================
  // OLED 업데이트
  // ==========================================================

  display.display();
}


// ============================================================
// SETUP
// ============================================================

void setup()
{
  Serial.begin(9600);


  // NTC
  pinMode(NTC1_PIN, INPUT);
  pinMode(NTC2_PIN, INPUT);


  // Peltier MOSFET
  pinMode(PELTIER1_PIN, OUTPUT);
  pinMode(PELTIER2_PIN, OUTPUT);


  // 시작 시 Peltier OFF
  analogWrite(PELTIER1_PIN, 0);
  analogWrite(PELTIER2_PIN, 0);


  // OLED
  if (!display.begin(
        SSD1306_SWITCHCAPVCC,
        OLED_ADDRESS))
  {
    Serial.println("OLED initialization failed!");

    while (1)
    {
    }
  }


  // 시작 화면
  display.clearDisplay();

  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);

  display.setCursor(25, 20);
  display.println("START");

  display.display();

  delay(1500);
}


// ============================================================
// LOOP
// ============================================================

void loop()
{
  // ==========================================================
  // Crystal 1 측정
  // ==========================================================

  int adc1;
  float resistance1;

  float temp1 =
    readTemperature(
      NTC1_PIN,
      adc1,
      resistance1
    );


  // ==========================================================
  // Crystal 2 측정
  // ==========================================================

  int adc2;
  float resistance2;

  float temp2 =
    readTemperature(
      NTC2_PIN,
      adc2,
      resistance2
    );


  // ==========================================================
  // 각각 독립적인 PWM 계산
  // ==========================================================

  int pwm1 = calculatePWM(temp1);
  int pwm2 = calculatePWM(temp2);


  // ==========================================================
  // Peltier 제어
  // ==========================================================

  analogWrite(PELTIER1_PIN, pwm1);
  analogWrite(PELTIER2_PIN, pwm2);


  // ==========================================================
  // Serial Monitor
  // ==========================================================

  Serial.println("----------------------------------------");

  Serial.print("Crystal 1 | ADC = ");
  Serial.print(adc1);

  Serial.print(" | R = ");
  Serial.print(resistance1 / 1000.0, 3);
  Serial.print(" kOhm");

  Serial.print(" | T = ");
  Serial.print(temp1, 2);
  Serial.print(" C");

  Serial.print(" | PWM = ");
  Serial.print(pwm1);

  Serial.print(" (");
  Serial.print(pwmToPercent(pwm1));
  Serial.println("%)");


  Serial.print("Crystal 2 | ADC = ");
  Serial.print(adc2);

  Serial.print(" | R = ");
  Serial.print(resistance2 / 1000.0, 3);
  Serial.print(" kOhm");

  Serial.print(" | T = ");
  Serial.print(temp2, 2);
  Serial.print(" C");

  Serial.print(" | PWM = ");
  Serial.print(pwm2);

  Serial.print(" (");
  Serial.print(pwmToPercent(pwm2));
  Serial.println("%)");


  // ==========================================================
  // OLED
  // ==========================================================

  updateOLED(
    temp1,
    temp2,
    pwm1,
    pwm2
  );


  // ==========================================================
  // 0.5초마다 갱신
  // ==========================================================

  delay(500);
}