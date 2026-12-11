#include <Arduino.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <MPU6050.h>
#include <avr/wdt.h>

#define MOTOR_L_IN1         8
#define MOTOR_L_IN2         9
#define MOTOR_L_PWM         10
#define MOTOR_R_IN1         6
#define MOTOR_R_IN2         7
#define MOTOR_R_PWM         11
#define BATTERY_AIN         A6

#define BATTERY_MV_PER_STEP 15.375  // voltage divider, mV per adc step
#define GYRO_LSB_PER_DPS    131.0   // MPU6050 at +-250 deg/s

#define CMD_TIMEOUT_MS      500     // stop motors if no command arrives
#define TELEMETRY_MS        100
#define MAX_LINE_LENGTH     64


// A watchdog reset leaves the watchdog enabled, so turn it off before setup()
void disable_wdt_on_boot() __attribute__((naked, used, section(".init3")));
void disable_wdt_on_boot(){
    MCUSR = 0;
    wdt_disable();
}


MPU6050 mpu;
bool mpu_ok = false;
float gyro_offset_z = 0;

unsigned long last_cmd_time = 0;
unsigned long last_telemetry_time = 0;
bool motors_on = false;

char line[MAX_LINE_LENGTH + 1];
uint8_t line_length = 0;
bool line_overflow = false;


void calibrate_gyro(){
    long sum = 0;
    const int samples = 500;
    for (int i = 0; i < samples; i++) {
        sum += mpu.getRotationZ();
        delay(3);
        wdt_reset();
    }
    gyro_offset_z = sum / (float)samples;
}

float read_gyro_z(){
    if (!mpu_ok) return 0;
    return (mpu.getRotationZ() - gyro_offset_z) / GYRO_LSB_PER_DPS;
}

int read_battery_mv(){
    return int(analogRead(BATTERY_AIN) * BATTERY_MV_PER_STEP);
}

void set_driver(int in1_pin, int in2_pin, int pwm_pin, int speed) {
    speed = constrain(speed, -255, 255);
    if (speed > 0) {
        digitalWrite(in1_pin, HIGH);
        digitalWrite(in2_pin, LOW);
    } else if (speed < 0) {
        digitalWrite(in1_pin, LOW);
        digitalWrite(in2_pin, HIGH);
        speed = -speed;
    } else {
        digitalWrite(in1_pin, LOW);
        digitalWrite(in2_pin, LOW);
    }
    analogWrite(pwm_pin, speed);
}

void move(int lw, int rw) {
    set_driver(MOTOR_L_IN1, MOTOR_L_IN2, MOTOR_L_PWM, lw);
    set_driver(MOTOR_R_IN1, MOTOR_R_IN2, MOTOR_R_PWM, rw);
    motors_on = (lw != 0 || rw != 0);
}

// {"motors": {"left": -255..255, "right": -255..255}}
void handle_line(){
    StaticJsonDocument<96> doc;
    if (deserializeJson(doc, line)) return;
    JsonObject motors = doc["motors"];
    if (motors.isNull()) return;
    move(motors["left"] | 0, motors["right"] | 0);
    last_cmd_time = millis();
}

void read_serial(){
    while (Serial.available()){
        char c = (char)Serial.read();
        if (c == '\n' || c == '\r'){
            if (line_length > 0 && !line_overflow){
                line[line_length] = '\0';
                handle_line();
            }
            line_length = 0;
            line_overflow = false;
        }
        else if (line_length < MAX_LINE_LENGTH){
            line[line_length++] = c;
        }
        else {
            line_overflow = true;
        }
    }
}

// {"bat": mV, "gz": deg/s, "mot": 0|1}
void send_telemetry(){
    StaticJsonDocument<64> doc;
    doc["bat"] = read_battery_mv();
    doc["gz"] = serialized(String(read_gyro_z(), 1));
    doc["mot"] = motors_on ? 1 : 0;
    serializeJson(doc, Serial);
    Serial.println();
}


void setup(){
    pinMode(LED_BUILTIN, OUTPUT);
    pinMode(MOTOR_L_IN1, OUTPUT);
    pinMode(MOTOR_L_IN2, OUTPUT);
    pinMode(MOTOR_L_PWM, OUTPUT);
    pinMode(MOTOR_R_IN1, OUTPUT);
    pinMode(MOTOR_R_IN2, OUTPUT);
    pinMode(MOTOR_R_PWM, OUTPUT);
    move(0, 0);
    wdt_enable(WDTO_500MS);  // reset the board if the loop hangs

    Serial.begin(115200);
    Wire.begin();
    Wire.setWireTimeout(3000, true);
    mpu.initialize();
    mpu_ok = mpu.testConnection();
    if (mpu_ok) calibrate_gyro();

    Serial.print(F("{\"boot\":1,\"mpu\":"));
    Serial.print(mpu_ok ? 1 : 0);
    Serial.println(F("}"));
}

void loop(){
    wdt_reset();
    read_serial();

    unsigned long now = millis();
    if (motors_on && now - last_cmd_time > CMD_TIMEOUT_MS){
        move(0, 0);
    }
    digitalWrite(LED_BUILTIN, motors_on ? HIGH : LOW);

    if (now - last_telemetry_time >= TELEMETRY_MS){
        last_telemetry_time = now;
        send_telemetry();
    }
}
