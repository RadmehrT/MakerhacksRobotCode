#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\Motor.h"
#ifndef MOTOR_H
#define MOTOR_H

#include <Arduino.h>

class Motor {
public:
    Motor(int pwmPin, int in1Pin, int in2Pin);

    void dutyCycleConfig(int ledChannel, int frequency = 20000, int resolution = 8);
    void setDuty(float duty);

private:
    int _pinPWM;
    int _pinIn1;
    int _pinIn2;
    int _channel;
    int _frequency;
    int _resolution;
};

#endif
