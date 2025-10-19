#line 1 "C:\\Users\\radme\\Documents\\arduinoCode\\Robot\\ArcadeDrive.cpp"
#include "ArcadeDrive.h"

#include <algorithm>
#include <cmath>

namespace {
    constexpr float kMinOutput = -1.0f;
    constexpr float kMaxOutput = 1.0f;
}

ArcadeDrive::ArcadeDrive()
    : joystickX(0.0f),
      joystickY(0.0f),
      leftOutput(0.0f),
      rightOutput(0.0f),
      leftInverted(false),
      rightInverted(false) {
    recomputeOutputs();
}

ArcadeDrive::ArcadeDrive(float x, float y)
    : joystickX(x),
      joystickY(y),
      leftOutput(0.0f),
      rightOutput(0.0f),
      leftInverted(false),
      rightInverted(false) {
    recomputeOutputs();
}

void ArcadeDrive::updateJoystickValues(float x, float y) {
    joystickX = clamp(x, kMinOutput, kMaxOutput);
    joystickY = clamp(y, kMinOutput, kMaxOutput);
    recomputeOutputs();
}

float ArcadeDrive::left() const {
    return leftOutput;
}

float ArcadeDrive::right() const {
    return rightOutput;
}

std::array<float, 2> ArcadeDrive::drivetrainValues() const {
    return { leftOutput, rightOutput };
}

void ArcadeDrive::setMotorInversion(bool invertLeft, bool invertRight) {
    leftInverted = invertLeft;
    rightInverted = invertRight;
    recomputeOutputs();
}

float ArcadeDrive::clamp(float value, float minVal, float maxVal) {
    if (value < minVal) return minVal;
    if (value > maxVal) return maxVal;
    return value;
}

void ArcadeDrive::recomputeOutputs() {
    const float forward = clamp(joystickY, kMinOutput, kMaxOutput);
    const float turn = clamp(joystickX, kMinOutput, kMaxOutput);

    float left = forward + turn;
    float right = forward - turn;

    const float maxMagnitude = std::max({1.0f, std::fabs(left), std::fabs(right)});
    left /= maxMagnitude;
    right /= maxMagnitude;

    leftOutput = clamp(applyInversion(left, leftInverted), kMinOutput, kMaxOutput);
    rightOutput = clamp(applyInversion(right, rightInverted), kMinOutput, kMaxOutput);
}

float ArcadeDrive::applyInversion(float value, bool invert) const {
    return invert ? -value : value;
}
