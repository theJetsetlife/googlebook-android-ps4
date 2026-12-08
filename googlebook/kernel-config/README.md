# Kernel configuration fragments

## android-base-fix.config

Options from Android's `kernel/configs` `android-base.config` that the BOOT28 kernels did not set. `scripts/check-android-kernel-config.py` produced the list (compared against the `b/android-6.12` reference; the 6.18 files in the pinned AOSP snapshot are empty placeholders). `CONFIG_INET_DIAG` is added by hand because `ss` and netd's socket destruction use it.

Merge it after the base config:

    scripts/kconfig/merge_config.sh -m .config googlebook/kernel-config/android-base-fix.config
    make LLVM=1 olddefconfig

Userspace depends on these options. Without `CONFIG_NET_KEY`, `NetworkStatsService` crashes `system_server` (`synchronizeKernelRCU failed: -97`).

## Ashmem (needs kernel Rust)

ACK 6.18 implements `/dev/ashmem` in Rust (`CONFIG_ASHMEM` depends on `CONFIG_RUST`). Apps whose target SDK is below libcutils' memfd minimum still use ashmem; without it, bitmap allocation fails (`ashmem_create_region failed for bitmap`) and SetupWizard crashes.

Enabling `CONFIG_RUST` also needs:

- `CONFIG_GENDWARFKSYMS=y`, because `CONFIG_MODVERSIONS` is set;
- LTO off (`CONFIG_LTO_NONE=y`), because gendwarfksyms needs ELF objects.

Toolchain, all from the pinned AOSP prebuilts:

| Make variable | Value |
|---|---|
| `LLVM` | `prebuilts/clang/host/linux-x86/clang-r563880c/bin/` (clang 21) |
| `RUSTC`, `HOSTRUSTC` | `prebuilts/rust-toolchain/linux-x86/1.93.1/bin/rustc` |
| `RUST_LIB_SRC` | `prebuilts/rust-toolchain/linux-x86/1.93.1/lib/rustlib/src/rust/library` |
| `BINDGEN` | `prebuilts/clang-tools/linux-x86/bin/bindgen` (0.72.0) |
| `LIBCLANG_PATH` (environment) | `prebuilts/clang/host/linux-x86/clang-r563880c/lib` |

The compiler and bindgen's libclang must be the same clang. For clang builds the kernel passes the compiler's own flags to bindgen unfiltered (`rust/Makefile` filters flags only for GCC builds), so a libclang older than the compiler fails on warning options it does not know.

Clang 21 is used rather than the newer AOSP clang 22 or the host's clang 23 because of a bindgen problem. With libclang 22 or newer, bindgen 0.72.0 emits an empty, one-byte struct for every type mentioned before its definition, such as `struct file_operations` or `struct inode`; 306 types were affected. The Rust kernel crate then fails with `struct ... has no field named ...`. `make rustavailable` does not detect this.

The resolved PS4 profile in `googlebook/ack-build28.config` now enables Rust, ashmem, `MODVERSIONS`, `GENDWARFKSYMS`, and `LTO_NONE`, in addition to the Android base fragment. For reproducible builds, set the toolchain paths above as `ACK_LLVM`, `RUSTC`, `HOSTRUSTC`, `RUST_LIB_SRC`, `BINDGEN`, and `LIBCLANG_PATH`; the kernel builder validates and passes them to Kbuild.
