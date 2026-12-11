#include <Arduino.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <MPU6050.h>

#define MOTOR_L_IN1         8
#define MOTOR_L_IN2         9
#define MOTOR_L_PWM         10
#define MOTOR_R_IN1         6
#define MOTOR_R_IN2         7
#define MOTOR_R_PWM         11
#define BATTERY_AIN         A6


MPU6050 mpu;
float yaw = 0;
unsigned long last_time = 0;
float gyroOffsetZ = 0;


void calibrate_gyro(){
long sum = 0;
    const int samples = 1000;
    for (int i = 0; i < samples; i++) {
        int16_t gx, gy, gz;
        mpu.getRotation(&gx, &gy, &gz);
        sum += gz;
        delay(3);
    }
    gyroOffsetZ = sum / (float)samples;
}

void update_yaw() {
    int16_t gx, gy, gz;
    mpu.getRotation(&gx, &gy, &gz);
    unsigned long now = millis();
    float dt = (now - last_time) / 1000.0;
    last_time = now;
    //yaw += (gz / 131.0) * dt; // 131 LSB/(deg/s)
    yaw = gz;
}

void set_driver(int in1_pin, int in2_pin, int pwm_pin, int speed) {
    if (speed > 0) {
        digitalWrite(in1_pin, HIGH);
        digitalWrite(in2_pin, LOW);
    } else {
        digitalWrite(in1_pin, LOW);
        digitalWrite(in2_pin, HIGH);
        speed *=-1;
    }
    analogWrite(pwm_pin, speed);
}

void move(int lw, int rw) {
    set_driver(MOTOR_L_IN1, MOTOR_L_IN2, MOTOR_L_PWM, lw);
    set_driver(MOTOR_R_IN1, MOTOR_R_IN2, MOTOR_R_PWM, rw);
}



void setup(){
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(MOTOR_L_IN1, OUTPUT);
  pinMode(MOTOR_L_IN2, OUTPUT);
  pinMode(MOTOR_L_PWM, OUTPUT);
  pinMode(MOTOR_R_IN1, OUTPUT);
  pinMode(MOTOR_R_IN2, OUTPUT);
  pinMode(MOTOR_R_PWM, OUTPUT);

  Wire.begin();
  mpu.initialize();
  if(!mpu.testConnection()){
    Serial.println("MPU6050 connection failed");
  }
  else{
    Serial.println("MPU6050 connected!");
  }
  calibrate_gyro();
}


String input_string = "";
bool string_complete = false;

void loop(){
  update_yaw();
  if (string_complete){
    StaticJsonDocument<50> doc;
    DeserializationError error = deserializeJson(doc, input_string);
    if (!error){
      float x_vel = doc["v"];
      float w_vel = doc["w"];
      //move(left_motor, right_motor);
    }
    input_string = "";
    string_complete = false;
  }
  //Serial.println(int(analogRead(BATTERY_AIN)*15.375));
  Serial.println(yaw);
  delay(20);
}

void serialEvent(){
  while (Serial.available()){
    char in_char = (char)Serial.read();
    input_string += in_char;
    if (in_char == '\n'){
      string_complete = true;
    }
  }
}
