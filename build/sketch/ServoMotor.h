#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\ServoMotor.h"
#ifndef SERVOMOTOR_H
#define SERVOMOTOR_H

#include <Arduino.h>
#include <ESP32Servo.h>

class ServoMotor {
public:
  explicit ServoMotor(int pin)
      : _pin(pin), _angle(0) {}

  inline void begin(int minPulse = 1000, int maxPulse = 2000) {
    ESP32PWM::allocateTimer(0);
    ESP32PWM::allocateTimer(1);

    _servo.setPeriodHertz(50);
    _servo.attach(_pin, minPulse, maxPulse);
    writeAngle(_angle);
  }

  inline void writeAngle(int angle) {
    if (angle < 0) angle = 0;
    if (angle > 180) angle = 180;
    _angle = angle;
    _servo.write(angle);
  }

  inline int getAngle() const {
    return _angle;
  }

private:
  Servo _servo;
  int _pin;
  int _angle;
};

#endif
