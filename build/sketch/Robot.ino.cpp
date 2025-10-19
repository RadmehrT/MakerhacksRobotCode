#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
#include <Arduino.h>
#include <ESP32Servo.h>
#include <cctype>
#include <cstdint>

#include "ArcadeDrive.h"
#include "Motor.h"
#include "ServoMotor.h"

#include "BluetoothSerial.h"

#if !defined(CONFIG_BT_ENABLED) || !defined(CONFIG_BLUEDROID_ENABLED)
#error Bluetooth support is not enabled in the ESP32 SDK configuration.
#endif

namespace {
    // Motor pins for ESP32 (adjust to match your wiring)
    constexpr int LEFT_PWM_PIN = 33;
    constexpr int LEFT_IN1_PIN = 34;
    constexpr int LEFT_IN2_PIN = 35;

    constexpr int RIGHT_PWM_PIN = 36;
    constexpr int RIGHT_IN1_PIN = 37;
    constexpr int RIGHT_IN2_PIN = 38;

    constexpr int LEFT_LEDC_CHANNEL = 0;
    constexpr int RIGHT_LEDC_CHANNEL = 1;

    constexpr int PWM_FREQUENCY_HZ = 20000;
    constexpr int PWM_RESOLUTION_BITS = 8;

    constexpr int SERVO_PIN = 26;
    constexpr const char* BLUETOOTH_DEVICE_NAME = "Kendrick";
    constexpr const char* BLUETOOTH_LEGACY_PIN = "1234";
    constexpr uint8_t BLUETOOTH_LEGACY_PIN_LENGTH = 4;
    constexpr const char* BLUETOOTH_HANDSHAKE_PASSWORD = "robot";
    constexpr char BLUETOOTH_HANDSHAKE_REQUEST = '?';
    constexpr char BLUETOOTH_HANDSHAKE_RESPONSE = '!';
    constexpr unsigned long BLUETOOTH_HANDSHAKE_RETRY_MS = 500;
    constexpr unsigned long BLUETOOTH_HANDSHAKE_TIMEOUT_MS = 5000;
}

Motor leftMotor(LEFT_PWM_PIN, LEFT_IN1_PIN, LEFT_IN2_PIN);
Motor rightMotor(RIGHT_PWM_PIN, RIGHT_IN1_PIN, RIGHT_IN2_PIN);
ArcadeDrive drive;
ServoMotor armServo(SERVO_PIN);

BluetoothSerial controlLink;
bool btClientConnected = false;
bool btHandshakeComplete = false;

float currentX = 0.0f;      // turn command
float currentY = 0.0f;      // forward/back command
float speedScalar = 1.0f;   // global speed scale

constexpr unsigned long BLUETOOTH_KEEPALIVE_INTERVAL_MS = 1000;
constexpr const char* BLUETOOTH_KEEPALIVE_MESSAGE = "PING";
unsigned long lastBluetoothActivityMs = 0;
unsigned long handshakeLastAttemptMs = 0;
unsigned long handshakeStartMs = 0;
String handshakeBuffer;

#line 63 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void applyDrive();
#line 73 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void handleInputChar(char input);
#line 114 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void pollSerialInput();
#line 121 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void sendBluetoothHandshakeRequest();
#line 130 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void processBluetoothHandshakeChar(char incoming);
#line 160 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void handleBluetoothConnectionChange(bool connected);
#line 183 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void pollBluetoothInput();
#line 208 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void sendBluetoothKeepalive();
#line 222 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void manageBluetoothHandshake();
#line 241 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void setup();
#line 267 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void loop();
#line 63 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Robot.ino"
void applyDrive() {
    drive.updateJoystickValues(currentX * speedScalar, currentY * speedScalar);

    const float leftDuty = drive.left();
    const float rightDuty = drive.right();

    leftMotor.setDuty(leftDuty);
    rightMotor.setDuty(rightDuty);
}

void handleInputChar(char input) {
    const char lower = static_cast<char>(tolower(static_cast<unsigned char>(input)));
    if (lower == '\n' || lower == '\r') {
        return;
    }

    switch (lower) {
        case 'w':  // forward
            currentY = 1.0f;
            currentX = 0.0f;
            break;
        case 's':  // backward
            currentY = -1.0f;
            currentX = 0.0f;
            break;
        case 'a':  // turn left in place
            currentX = -1.0f;
            currentY = 0.0f;
            break;
        case 'd':  // turn right in place
            currentX = 1.0f;
            currentY = 0.0f;
            break;
        case 'j':  // reduce speed
            speedScalar = constrain(speedScalar - 0.1f, 0.1f, 1.0f);
            break;
        case 'k':  // increase speed
            speedScalar = constrain(speedScalar + 0.1f, 0.1f, 1.0f);
            break;
        case ' ':  // stop
            currentX = 0.0f;
            currentY = 0.0f;
            break;
        default:
            // unsupported command; ignore
            return;
    }

    applyDrive();
}

void pollSerialInput() {
    while (Serial.available() > 0) {
        const char c = static_cast<char>(Serial.read());
        handleInputChar(c);
    }
}

void sendBluetoothHandshakeRequest() {
    if (!btClientConnected) {
        return;
    }
    handshakeBuffer = "";
    controlLink.println(BLUETOOTH_HANDSHAKE_REQUEST);
    handshakeLastAttemptMs = millis();
}

void processBluetoothHandshakeChar(char incoming) {
    if (incoming == '\r') {
        return;
    }
    if (incoming == '\n') {
        if (handshakeBuffer.length() == 0) {
            return;
        }

        const String expected = String(BLUETOOTH_HANDSHAKE_RESPONSE) + BLUETOOTH_HANDSHAKE_PASSWORD;
        if (handshakeBuffer == expected) {
            btHandshakeComplete = true;
            controlLink.println("HANDSHAKE_OK");
            Serial.println("Bluetooth handshake complete.");
            lastBluetoothActivityMs = millis();
        } else {
            btHandshakeComplete = false;
            controlLink.println("HANDSHAKE_FAIL");
            Serial.println("Bluetooth handshake failed (invalid password).");
        }

        handshakeBuffer = "";
        return;
    }

    if (handshakeBuffer.length() < 64) {
        handshakeBuffer += incoming;
    }
}

void handleBluetoothConnectionChange(bool connected) {
    if (btClientConnected == connected) {
        return;
    }

    btClientConnected = connected;
    if (connected) {
        Serial.println("Bluetooth controller connected.");
        btHandshakeComplete = false;
        handshakeStartMs = millis();
        handshakeLastAttemptMs = 0;
        sendBluetoothHandshakeRequest();
        lastBluetoothActivityMs = millis();
    } else {
        Serial.println("Bluetooth controller disconnected.");
        currentX = 0.0f;
        currentY = 0.0f;
        applyDrive();
        btHandshakeComplete = false;
        handshakeBuffer = "";
    }
}

void pollBluetoothInput() {
    const bool hasClient = controlLink.hasClient();
    handleBluetoothConnectionChange(hasClient);

    if (!hasClient) {
        return;
    }

    while (controlLink.available() > 0) {
        const int incoming = controlLink.read();
        if (incoming < 0) {
            break;
        }
        if (!btHandshakeComplete) {
            const char c = static_cast<char>(incoming);
            if (c != '\r' && c != '\n') {
                processBluetoothHandshakeChar(c);
            }
            continue;
        }
        lastBluetoothActivityMs = millis();
        handleInputChar(static_cast<char>(incoming));
    }
}

void sendBluetoothKeepalive() {
    if (!btClientConnected || !btHandshakeComplete) {
        return;
    }

    const unsigned long now = millis();
    if (now - lastBluetoothActivityMs < BLUETOOTH_KEEPALIVE_INTERVAL_MS) {
        return;
    }

    controlLink.println(BLUETOOTH_KEEPALIVE_MESSAGE);
    lastBluetoothActivityMs = now;
}

void manageBluetoothHandshake() {
    if (!btClientConnected || btHandshakeComplete) {
        return;
    }

    const unsigned long now = millis();
    if (handshakeLastAttemptMs == 0 || now - handshakeLastAttemptMs >= BLUETOOTH_HANDSHAKE_RETRY_MS) {
        Serial.println("Sending Bluetooth handshake request...");
        sendBluetoothHandshakeRequest();
    }

    if (now - handshakeStartMs > BLUETOOTH_HANDSHAKE_TIMEOUT_MS) {
        Serial.println("Bluetooth handshake timed out; retrying.");
        handshakeStartMs = now;
        handshakeLastAttemptMs = 0;
        handshakeBuffer = "";
    }
}

void setup() {
    
    Serial.begin(115200);
    Serial.println("ESP32 arcade drive (Bluetooth control) starting up.");

    leftMotor.dutyCycleConfig(LEFT_LEDC_CHANNEL, PWM_FREQUENCY_HZ, PWM_RESOLUTION_BITS);
    rightMotor.dutyCycleConfig(RIGHT_LEDC_CHANNEL, PWM_FREQUENCY_HZ, PWM_RESOLUTION_BITS);
    applyDrive();  // ensure motors are stopped on boot

    armServo.begin();
    armServo.writeAngle(90);

    controlLink.setPin(BLUETOOTH_LEGACY_PIN, BLUETOOTH_LEGACY_PIN_LENGTH);
    if (!controlLink.begin(BLUETOOTH_DEVICE_NAME)) {
        Serial.println("Failed to start Bluetooth controller interface.");
    } else {
        Serial.print("Bluetooth device ready: ");
        Serial.println(BLUETOOTH_DEVICE_NAME);
        Serial.println("Pair this ESP32 with your computer and connect using an RFCOMM serial port.");
        Serial.print("Bluetooth PIN: ");
        Serial.println(BLUETOOTH_LEGACY_PIN);
    }

    drive.setMotorInversion(false, true);
}

void loop() {
    pollSerialInput();
    pollBluetoothInput();
    manageBluetoothHandshake();
    sendBluetoothKeepalive();
}

