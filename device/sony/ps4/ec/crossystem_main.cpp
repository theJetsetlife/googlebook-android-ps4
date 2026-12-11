#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "crossystem_core.h"

int main(int argc, char** argv) {
    const char* state = std::getenv("PS4_CROSSYSTEM_STATE");
    ps4fw::Crossystem cs(state ? state : "/data/vendor/vboot/crossystem.state");
    ps4fw::Result r = cs.run(std::vector<std::string>(argv + 1, argv + argc));
    fputs(r.out.c_str(), stdout);
    fputs(r.err.c_str(), stderr);
    return r.exit_code;
}
