// PlayStation 4 backing for the vendor.google.desktop.IEcExecutor interface.
//
// The PlayStation 4 has no ChromeOS embedded controller. Every call is answered from a real
// kernel interface when one exists and is otherwise reported as unsupported; no value is invented.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace ps4ec {

enum class Result { Ok, Unsupported, IoError };

// Wire values of the IEcExecutor enums.
enum LedName : int32_t { kBattery = 0, kPower = 1, kAdapter = 2, kLeft = 3, kRight = 4, kLightbar = 5 };
enum LedColor : int32_t {
    kRed = 0,
    kGreen = 1,
    kBlue = 2,
    kYellow = 3,
    kWhite = 4,
    kAmber = 5,
    kMagenta = 6,
};

struct ThermalInfo {
    int32_t temperatureMilliCelsius;
    std::string sensorType;
};

class EcCore {
  public:
    // sysRoot is the directory that contains class/hwmon, class/thermal and class/leds.
    explicit EcCore(std::string sysRoot = "/sys");

    // Reads every hwmon temperature input and thermal zone. Unsupported when none exists.
    Result getThermalInfos(std::vector<ThermalInfo>* out) const;

    // Drives the single ps4-led status light. Only the POWER light and the colours the driver
    // defines (BLUE, WHITE, AMBER) are supported.
    Result setLedColor(int32_t name, int32_t color) const;

  private:
    std::string root_;
};

}  // namespace ps4ec
