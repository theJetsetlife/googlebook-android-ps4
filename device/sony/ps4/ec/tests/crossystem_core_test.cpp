#include <cstdio>
#include <cstdlib>
#include <string>
#include <unistd.h>

#include "../crossystem_core.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #c); failures++; } } while (0)

using ps4fw::Crossystem;

int main() {
    char dir[] = "/tmp/ps4cs.XXXXXX";
    CHECK(mkdtemp(dir));
    std::string state = std::string(dir) + "/state";
    {
        Crossystem cs(state);
        auto r = cs.run({"mainfw_act"});
        CHECK(r.exit_code == 0 && r.out == "A\n");
        // Boot control HAL: markBootSuccessful.
        r = cs.run({"fw_result=success", "fw_try_count=0"});
        CHECK(r.exit_code == 0 && r.out.empty());
        // rc: kernel_max_rollforward
        CHECK(cs.run({"kernel_max_rollforward=0xfffffffe"}).exit_code == 0);
        // oemlock query syntax: name?value exits 0 only on equality, prints nothing.
        r = cs.run({"oem_lock?1"});
        CHECK(r.exit_code == 1 && r.out.empty());
        CHECK(cs.run({"oem_lock=1"}).exit_code == 0);
        CHECK(cs.run({"oem_lock?1"}).exit_code == 0);
        // read-only and unknown keys fail
        r = cs.run({"mainfw_act=B"});
        CHECK(r.exit_code == 1 && !r.err.empty());
        r = cs.run({"no_such_key"});
        CHECK(r.exit_code == 1 && !r.err.empty());
        CHECK(cs.run({"ps4_fw_dummy"}).out == "1\n");
        // Security and verified-boot state is never reported (policy boundary).
        for (const char* k : {"mainfw_type", "devsw_boot", "wpsw_cur", "wpsw_boot", "recovery_reason",
                              "cros_debug", "tpm_fwver", "tpm_kernver", "gsc_fwid", "vdat_flags"}) {
            auto q = cs.run({k});
            CHECK(q.exit_code == 1 && q.out.empty());
        }
    }
    {  // state persists across runs
        Crossystem cs(state);
        CHECK(cs.run({"fw_result"}).out == "success\n");
        CHECK(cs.run({"kernel_max_rollforward"}).out == "0xfffffffe\n");
        CHECK(cs.run({"oem_lock?1"}).exit_code == 0);
        CHECK(cs.run({}).out.find("ps4_fw_dummy = 1") != std::string::npos);
    }
    {  // unwritable state: writes still succeed for this run
        Crossystem cs("/nonexistent-dir/state");
        CHECK(cs.run({"fw_result=success"}).exit_code == 0);
        CHECK(cs.run({"fw_result"}).out == "success\n");
    }
    unlink(state.c_str());
    rmdir(dir);
    if (failures) return 1;
    puts("crossystem_core_test OK");
    return 0;
}
