// Hermetic tests for the PlayStation 4 EC backing: a fake sysfs tree stands in for the kernel.
#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>

#include "../ec_core.h"

static int failures = 0;
#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);   \
            failures++;                                                      \
        }                                                                    \
    } while (0)

static void mkdirs(const std::string& p) {
    std::string cur;
    for (size_t i = 0; i < p.size(); i++) {
        cur += p[i];
        if (p[i] == '/' || i + 1 == p.size()) mkdir(cur.c_str(), 0755);
    }
}

static void put(const std::string& path, const std::string& text) {
    std::ofstream(path) << text;
}

static std::string get(const std::string& path) {
    std::ifstream f(path);
    std::string s;
    std::getline(f, s);
    return s;
}

int main() {
    char tmpl[] = "/tmp/ps4ec-test-XXXXXX";
    std::string root = mkdtemp(tmpl);

    // Empty sysfs: nothing to report, nothing is invented.
    {
        ps4ec::EcCore core(root);
        std::vector<ps4ec::ThermalInfo> infos;
        CHECK(core.getThermalInfos(&infos) == ps4ec::Result::Unsupported);
        CHECK(infos.empty());
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kBlue) == ps4ec::Result::Unsupported);
    }

    // hwmon and thermal zones.
    mkdirs(root + "/class/hwmon/hwmon0");
    put(root + "/class/hwmon/hwmon0/name", "ps4_fan\n");
    put(root + "/class/hwmon/hwmon0/temp1_input", "58000\n");
    put(root + "/class/hwmon/hwmon0/temp1_crit", "70000\n");
    mkdirs(root + "/class/hwmon/hwmon1");
    put(root + "/class/hwmon/hwmon1/name", "k10temp\n");
    put(root + "/class/hwmon/hwmon1/temp1_input", "41500\n");
    put(root + "/class/hwmon/hwmon1/temp1_label", "Tctl\n");
    put(root + "/class/hwmon/hwmon1/temp2_input", "garbage\n");
    mkdirs(root + "/class/thermal/thermal_zone0");
    put(root + "/class/thermal/thermal_zone0/type", "acpitz\n");
    put(root + "/class/thermal/thermal_zone0/temp", "30000\n");
    {
        ps4ec::EcCore core(root);
        std::vector<ps4ec::ThermalInfo> infos;
        CHECK(core.getThermalInfos(&infos) == ps4ec::Result::Ok);
        CHECK(infos.size() == 3);
        if (infos.size() == 3) {
            CHECK(infos[0].temperatureMilliCelsius == 58000 && infos[0].sensorType == "ps4_fan");
            CHECK(infos[1].temperatureMilliCelsius == 41500 && infos[1].sensorType == "k10temp/Tctl");
            CHECK(infos[2].temperatureMilliCelsius == 30000 && infos[2].sensorType == "acpitz");
        }
    }

    // LED patterns.
    for (const char* n : {"blue", "white", "orange"}) {
        mkdirs(root + "/class/leds/ps4:" + n + ":status");
        put(root + "/class/leds/ps4:" + n + ":status/brightness", "0\n");
    }
    {
        ps4ec::EcCore core(root);
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kBlue) == ps4ec::Result::Ok);
        CHECK(get(root + "/class/leds/ps4:blue:status/brightness") == "255");
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kWhite) == ps4ec::Result::Ok);
        CHECK(get(root + "/class/leds/ps4:white:status/brightness") == "255");
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kAmber) == ps4ec::Result::Ok);
        CHECK(get(root + "/class/leds/ps4:orange:status/brightness") == "255");
        // No defined pattern, or not the one light the console has: unsupported, and no write.
        put(root + "/class/leds/ps4:blue:status/brightness", "0\n");
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kRed) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kGreen) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(ps4ec::kPower, ps4ec::kMagenta) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(ps4ec::kBattery, ps4ec::kBlue) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(ps4ec::kLightbar, ps4ec::kWhite) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(99, ps4ec::kBlue) == ps4ec::Result::Unsupported);
        CHECK(core.setLedColor(ps4ec::kPower, 99) == ps4ec::Result::Unsupported);
        CHECK(get(root + "/class/leds/ps4:blue:status/brightness") == "0");
    }

    std::string cmd = "rm -rf '" + root + "'";
    if (system(cmd.c_str()) != 0) return 2;
    if (failures) return 1;
    puts("ec_core tests passed");
    return 0;
}
