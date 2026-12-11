// PS4 stand-in for the ChromeOS `crossystem` tool.
//
// The PS4 has no ChromeOS firmware, so there is nothing for the real tool to read. Donor
// services (boot control HAL, oemlock service, snapshot collector, init rc) only need the
// command to answer and to accept writes. This implementation keeps a small fixed table of
// compatibility values plus a state file for the writable keys. Every value here is a
// compatibility answer, not a hardware reading, and `ps4_fw_dummy` says so.
//
// Boundary (docs/BOOT28/HARDWARE-COMPAT-POLICY.md): no verified-boot, developer-mode,
// write-protect, TPM or GSC state is reported. Keys that describe those are deliberately absent
// and fail as unknown, so a caller cannot read a falsified security state.
#ifndef PS4_CROSSYSTEM_CORE_H
#define PS4_CROSSYSTEM_CORE_H

#include <map>
#include <string>
#include <vector>

namespace ps4fw {

struct Result {
    int exit_code = 0;
    std::string out;
    std::string err;
};

class Crossystem {
  public:
    // state_path may be empty (in-memory only) or unwritable (writes stay in memory).
    explicit Crossystem(std::string state_path);
    Result run(const std::vector<std::string>& args);

  private:
    struct Entry {
        std::string value;
        bool writable;
        const char* desc;
    };
    void load();
    void save() const;
    std::string state_path_;
    std::map<std::string, Entry> table_;
};

}  // namespace ps4fw

#endif
