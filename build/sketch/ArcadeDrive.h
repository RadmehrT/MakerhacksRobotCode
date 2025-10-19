#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\ArcadeDrive.h"
#ifndef ARCADEDRIVE_H
#define ARCADEDRIVE_H

#include <array>

class ArcadeDrive {
public:
    ArcadeDrive();
    ArcadeDrive(float x, float y);

    void updateJoystickValues(float x, float y);

    float left() const;
    float right() const;

    std::array<float, 2> drivetrainValues() const;

    void setMotorInversion(bool invertLeft, bool invertRight);

private:
    static float clamp(float value, float minVal, float maxVal);
    void recomputeOutputs();
    float applyInversion(float value, bool invert) const;

    float joystickX;
    float joystickY;
    float leftOutput;
    float rightOutput;
    bool leftInverted;
    bool rightInverted;
};

#endif
