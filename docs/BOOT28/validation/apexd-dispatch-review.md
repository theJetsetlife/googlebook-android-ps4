# APEXd dependency dispatch review

Source inspection on 2026-12-03. This is partial source evidence, not a runtime compatibility pass or permission to stage a new image.

The Jaguar apexd build completed. Its 33-object closure resolves DT_NEEDED and strong dynamic imports against candidate 010. Generated local reports are `android17-generated/apexd-jaguar-closure-001.json` and `apexd-jaguar-build-closure-001.json`. Symbol availability does not establish C++ behavioral ABI or Android namespace compatibility.

## Verified source guards

* BoringSSL revision `0cd1f6a94b670e6b61af95a06e71e690ae8e3262`, `src/crypto/fipsmodule/sha/internal.h:121`: SHA1 AVX2 capability requires AVX2, BMI2 and BMI1. `src/crypto/fipsmodule/bn/internal.h:360` requires BMI2 and ADX for the MULX/ADX path. These predicates support retaining specialized implementations, but call-site coverage and CPUID initialization still need verification.
* Bionic revision `06356e41c5ed7b12220b24c05ba4fdb873b126a7`, `libc/arch-x86_64/ifuncs.cpp:33`: AVX2 selection uses runtime CPU detection only when `__AVX2__` was not defined while compiling the selector. Otherwise it returns true unconditionally. Therefore function names and presence of an IFUNC are insufficient evidence that candidate libc is safe. Verify the selector's actual machine code and compiler flags for each retained libc, including runtime APEX copies.
* Abseil revision `474258796bcf112de75a1f89d022ba80b6d0b746` (with local namespace patch), `absl/crc/internal/crc_x86_arm_combined.cc:636`: the unknown x86 CPU branch creates the three-CRC-stream, zero-PCLMUL-stream implementation. This is a tuning selection rather than a complete instruction feature gate. Audit the selected template's emitted instructions and its caller before classifying the CRC findings as guarded. The presence of newer instructions in other template instantiations alone does not prove Jaguar executes them.

## Integration decision

Do not stage apexd alone on the basis of its own ISA scan. Candidate dependencies include unsupported instructions in ordinary library functions. Jaguar builds eliminate findings in several such dependencies, including libbase, libbinder, libvintf, libtinyxml2, libfs_mgr and libfec, but replacing shared system libraries requires reverse-dependency ABI review.

Next gates are emitted selector validation, complete bootstrap APEX dependency and signature review, and preservation of the proprietary desktop configuration service through validated ISA support. Candidate 010 and independent recovery artifacts remain the reference until those checks justify the next batch.
