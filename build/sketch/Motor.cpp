#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Motor.cpp"
#include <Arduino.h>

#include "Motor.h"

#include <cmath>

Motor::Motor(int pwmPin, int in1Pin, int in2Pin)
    : _pinPWM(pwmPin),
      _pinIn1(in1Pin),
      _pinIn2(in2Pin),
      _channel(-1),
      _frequency(0),
      _resolution(0) {}

void Motor::dutyCycleConfig(int ledChannel, int frequency, int resolution) {
    _channel = ledChannel;
    _frequency = frequency;
    _resolution = resolution;

    pinMode(_pinPWM, OUTPUT);
    pinMode(_pinIn1, OUTPUT);
    pinMode(_pinIn2, OUTPUT);

    ledcAttach(_pinPWM, frequency, resolution);
}

void Motor::setDuty(float duty) {
    duty = constrain(duty, -1.0f, 1.0f);

    const int maxDuty = (1 << _resolution) - 1;
    const int pwm = static_cast<int>(std::fabs(duty) * maxDuty);

    if (duty > 0.0f) {
        digitalWrite(_pinIn1, HIGH);
        digitalWrite(_pinIn2, LOW);
    } else if (duty < 0.0f) {
        digitalWrite(_pinIn1, LOW);
        digitalWrite(_pinIn2, HIGH);
    } else {
        // stop / coast
        digitalWrite(_pinIn1, LOW);
        digitalWrite(_pinIn2, LOW);
    }

    ledcWrite(_channel, pwm);
}
