#include "ec_core.h"

#include <dirent.h>

#include <algorithm>
#include <fstream>
#include <sstream>

namespace ps4ec {
namespace {

std::vector<std::string> listDir(const std::string& dir, const std::string& prefix) {
    std::vector<std::string> names;
    DIR* d = opendir(dir.c_str());
    if (d == nullptr) return names;
    while (dirent* e = readdir(d)) {
        std::string n = e->d_name;
        if (n.compare(0, prefix.size(), prefix) == 0) names.push_back(n);
    }
    closedir(d);
    std::sort(names.begin(), names.end());
    return names;
}

bool readLine(const std::string& path, std::string* out) {
    std::ifstream f(path);
    if (!f) return false;
    std::getline(f, *out);
    while (!out->empty() && (out->back() == '\n' || out->back() == '\r' || out->back() == ' ')) {
        out->pop_back();
    }
    return true;
}

bool readInt(const std::string& path, int32_t* out) {
    std::string s;
    if (!readLine(path, &s) || s.empty()) return false;
    char* end = nullptr;
    long v = strtol(s.c_str(), &end, 10);
    if (end == s.c_str() || *end != '\0') return false;
    *out = static_cast<int32_t>(v);
    return true;
}

bool endsWith(const std::string& s, const std::string& suffix) {
    return s.size() >= suffix.size() && s.compare(s.size() - suffix.size(), suffix.size(), suffix) == 0;
}

// Status light patterns the ps4-led driver defines for the colours IEcExecutor can name.
const char* ledNodeForColor(int32_t color) {
    switch (color) {
        case kBlue:
            return "ps4:blue:status";
        case kWhite:
            return "ps4:white:status";
        case kAmber:
            return "ps4:orange:status";
        default:
            return nullptr;
    }
}

}  // namespace

EcCore::EcCore(std::string sysRoot) : root_(std::move(sysRoot)) {}

Result EcCore::getThermalInfos(std::vector<ThermalInfo>* out) const {
    out->clear();

    const std::string hwmonDir = root_ + "/class/hwmon";
    for (const std::string& chip : listDir(hwmonDir, "hwmon")) {
        const std::string base = hwmonDir + "/" + chip;
        std::string chipName;
        if (!readLine(base + "/name", &chipName) || chipName.empty()) chipName = chip;
        for (const std::string& file : listDir(base, "temp")) {
            if (!endsWith(file, "_input")) continue;
            int32_t milli;
            if (!readInt(base + "/" + file, &milli)) continue;
            std::string type = chipName;
            std::string label;
            const std::string labelFile = file.substr(0, file.size() - 6) + "_label";
            if (readLine(base + "/" + labelFile, &label) && !label.empty()) type += "/" + label;
            out->push_back({milli, type});
        }
    }

    const std::string zoneDir = root_ + "/class/thermal";
    for (const std::string& zone : listDir(zoneDir, "thermal_zone")) {
        const std::string base = zoneDir + "/" + zone;
        int32_t milli;
        std::string type;
        if (!readInt(base + "/temp", &milli)) continue;
        if (!readLine(base + "/type", &type) || type.empty()) type = zone;
        out->push_back({milli, type});
    }

    return out->empty() ? Result::Unsupported : Result::Ok;
}

Result EcCore::setLedColor(int32_t name, int32_t color) const {
    if (name != kPower) return Result::Unsupported;
    const char* node = ledNodeForColor(color);
    if (node == nullptr) return Result::Unsupported;

    const std::string dir = root_ + "/class/leds/" + node;
    DIR* d = opendir(dir.c_str());
    if (d == nullptr) return Result::Unsupported;
    closedir(d);

    std::ofstream f(dir + "/brightness");
    if (!f) return Result::IoError;
    f << "255\n";
    f.flush();
    return f ? Result::Ok : Result::IoError;
}

}  // namespace ps4ec
