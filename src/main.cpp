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
#define CONTROL_MS          20
#define MAX_LINE_LENGTH     64

// Drive control: turn = FF * w + KP * rate_error + KH * heading_error
// w > 0 turns left (counterclockwise seen from above)
#define GYRO_SIGN           1.0     // -1 if the mpu reads counterclockwise as negative
#define DEFAULT_FF          1.0     // pwm per deg/s of target turn rate
#define DEFAULT_KP          0.5     // pwm per deg/s of rate error
#define DEFAULT_KH          3.0     // pwm per degree of heading error
#define HEADING_ERR_MAX     20.0    // degrees, limits the integral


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
unsigned long last_control_time = 0;
bool motors_on = false;

float gz = 0;                // last turn rate, deg/s
bool drive_on = false;       // closed loop mode
int drive_v = 0;             // -255..255
float drive_w = 0;           // deg/s
float heading_err = 0;       // degrees
float gain_ff = DEFAULT_FF;
float gain_kp = DEFAULT_KP;
float gain_kh = DEFAULT_KH;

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
    return GYRO_SIGN * (mpu.getRotationZ() - gyro_offset_z) / GYRO_LSB_PER_DPS;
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

void stop(){
    drive_on = false;
    heading_err = 0;
    move(0, 0);
}

// Keep the turn rate at drive_w using the gyro, so w = 0 drives straight
void drive_control(float dt){
    float rate_err = drive_w - gz;
    float turn = gain_ff * drive_w;
    if (mpu_ok){
        heading_err = constrain(heading_err + rate_err * dt, -HEADING_ERR_MAX, HEADING_ERR_MAX);
        turn += gain_kp * rate_err + gain_kh * heading_err;
    }
    move(int(drive_v - turn), int(drive_v + turn));
}

// {"motors": {"left": -255..255, "right": -255..255}}   open loop
// {"drive": {"v": -255..255, "w": deg/s}}                closed loop
// {"gains": {"ff": x, "kp": x, "kh": x}}                  tuning, not saved
void handle_line(){
    StaticJsonDocument<96> doc;
    if (deserializeJson(doc, line)) return;

    JsonObject motors = doc["motors"];
    if (!motors.isNull()){
        drive_on = false;
        move(motors["left"] | 0, motors["right"] | 0);
        last_cmd_time = millis();
        return;
    }

    JsonObject drive = doc["drive"];
    if (!drive.isNull()){
        int v = constrain(drive["v"] | 0, -255, 255);
        float w = drive["w"] | 0.0;
        if (v == 0 && w == 0){
            stop();
        } else {
            if (!drive_on) heading_err = 0;
            drive_on = true;
            drive_v = v;
            drive_w = w;
        }
        last_cmd_time = millis();
        return;
    }

    JsonObject gains = doc["gains"];
    if (!gains.isNull()){
        gain_ff = gains["ff"] | gain_ff;
        gain_kp = gains["kp"] | gain_kp;
        gain_kh = gains["kh"] | gain_kh;
    }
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

// {"bat": mV, "gz": deg/s, "he": deg, "mot": 0|1}
void send_telemetry(){
    StaticJsonDocument<96> doc;
    doc["bat"] = read_battery_mv();
    doc["gz"] = serialized(String(gz, 1));
    doc["he"] = serialized(String(heading_err, 1));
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
    if ((motors_on || drive_on) && now - last_cmd_time > CMD_TIMEOUT_MS){
        stop();
    }

    if (now - last_control_time >= CONTROL_MS){
        float dt = (now - last_control_time) / 1000.0;
        last_control_time = now;
        gz = read_gyro_z();
        if (drive_on) drive_control(dt);
    }
    digitalWrite(LED_BUILTIN, motors_on ? HIGH : LOW);

    if (now - last_telemetry_time >= TELEMETRY_MS){
        last_telemetry_time = now;
        send_telemetry();
    }
}
