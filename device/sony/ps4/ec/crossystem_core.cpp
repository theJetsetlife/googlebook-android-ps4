#include "crossystem_core.h"

#include <cstdio>
#include <fstream>
#include <sstream>
#include <utility>

namespace ps4fw {

Crossystem::Crossystem(std::string state_path) : state_path_(std::move(state_path)) {
    table_ = {
        {"ps4_fw_dummy", {"1", false, "This is a PS4 compatibility stand-in, not firmware"}},
        {"mainfw_act", {"A", false, "Active main firmware"}},
        {"fwid", {"BOOT28-PS4", false, "Active firmware ID"}},
        {"ro_fwid", {"BOOT28-PS4", false, "Read-only firmware ID"}},
        {"fw_result", {"unknown", true, "Result of the current firmware try"}},
        {"fw_try_count", {"0", true, "Remaining firmware tries"}},
        {"fw_try_next", {"A", true, "Firmware slot to try next"}},
        {"fw_tried", {"A", true, "Firmware slot tried"}},
        {"fw_prev_result", {"unknown", true, "Result of the previous firmware try"}},
        {"fw_prev_tried", {"A", true, "Previously tried firmware slot"}},
        {"kernel_max_rollforward", {"0", true, "Maximum kernel version rollforward"}},
        {"oem_lock", {"0", true, "OEM lock state"}},
    };
    load();
}

void Crossystem::load() {
    if (state_path_.empty()) return;
    std::ifstream in(state_path_);
    std::string line;
    while (std::getline(in, line)) {
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        auto it = table_.find(line.substr(0, eq));
        if (it != table_.end() && it->second.writable) it->second.value = line.substr(eq + 1);
    }
}

void Crossystem::save() const {
    if (state_path_.empty()) return;
    std::string tmp = state_path_ + ".tmp";
    {
        std::ofstream out(tmp, std::ios::trunc);
        if (!out) return;  // unwritable: the value stays in memory for this run only
        for (const auto& kv : table_)
            if (kv.second.writable) out << kv.first << '=' << kv.second.value << '\n';
        if (!out) return;
    }
    std::rename(tmp.c_str(), state_path_.c_str());
}

Result Crossystem::run(const std::vector<std::string>& args) {
    Result r;
    if (args.empty()) {
        for (const auto& kv : table_)
            r.out += kv.first + " = " + kv.second.value + "  # " + kv.second.desc + "\n";
        return r;
    }
    bool dirty = false;
    for (const auto& a : args) {
        if (a == "-h" || a == "--help") {
            r.err += "usage: crossystem [name | name?value | name=value]...\n";
            r.exit_code = 1;
            return r;
        }
        size_t op = a.find_first_of("?=");
        std::string name = a.substr(0, op);
        auto it = table_.find(name);
        if (it == table_.end()) {
            r.err += "Unable to get or set " + name + "\n";
            r.exit_code = 1;
            continue;
        }
        if (op == std::string::npos) {
            r.out += it->second.value + "\n";
        } else if (a[op] == '?') {
            if (it->second.value != a.substr(op + 1)) r.exit_code = 1;
        } else if (!it->second.writable) {
            r.err += name + " is read-only\n";
            r.exit_code = 1;
        } else {
            it->second.value = a.substr(op + 1);
            dirty = true;
        }
    }
    if (dirty) save();
    return r;
}

}  // namespace ps4fw
