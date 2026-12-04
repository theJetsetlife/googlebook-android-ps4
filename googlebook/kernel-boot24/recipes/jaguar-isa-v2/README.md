# Jaguar ISA v2 (ACK 6.18, build #19)

Incremental upgrade of v1. Run `python3 install.py --kernel ~/android-kernel-ps4` against the installed v1 source. No network access needed. Original v1 headers are saved under `.jaguar-isa-v2-backup`. Build and test commands are provided for Fish and Bash below. Use `prepare-boot.py` with the original J7 boot set (kernel #17) and the new kernel to create a distinct output directory. The original J7 ramdisk is not changed. `jaguar_isa=1` remains the opt-in; the original handler's startup log still says v1 requested, while the boot-set marker says J7-ISA2.

Adds VPCMPEQQ/VPCMPGTQ, signed and unsigned packed min/max, VPSHUFB, VPSIGN*, VPMULLD, VPERMD, 12 signed/unsigned widening variants, qword variable shifts, and VPMASKMOVD/Q loads. Inactive masked lanes are not accessed; no destination is committed on copy failure. Existing #UD fallback is preserved. Masked stores, gathers, FMA, other AVX2 forms, and instructions which execute differently without trapping (e.g. TZCNT on some CPUs) remain outside the new coverage. Memory failure reporting is approximate SIGSEGV/MAPERR, not exact hardware page-fault metadata. No kernel SIMD use or user copies under the FPU lock are added.

Fish build and boot-set commands:

```fish
cd ~/Downloads/jaguar-isa-v2
python3 install.py --kernel ~/android-kernel-ps4
make -C ~/android-kernel-ps4 LLVM=1 -j(nproc) KBUILD_BUILD_VERSION=19 bzImage
python3 prepare-boot.py --boot ~/GB01/boot-jaguar-boot17 --kernel ~/android-kernel-ps4/arch/x86/boot/bzImage --out ~/GB01/boot-jaguar-isa2
```

Equivalent Bash commands:

```bash
cd "$HOME/Downloads/jaguar-isa-v2"
python3 install.py --kernel "$HOME/android-kernel-ps4"
make -C "$HOME/android-kernel-ps4" LLVM=1 -j"$(nproc)" KBUILD_BUILD_VERSION=19 bzImage
python3 prepare-boot.py --boot "$HOME/GB01/boot-jaguar-boot17" --kernel "$HOME/android-kernel-ps4/arch/x86/boot/bzImage" --out "$HOME/GB01/boot-jaguar-isa2"
```

Host test commands work in both shells:

```sh
gcc -O2 -mavx2 -mbmi2 test_extra.c -o test_extra && ./test_extra
gcc -O2 -mavx2 -mbmi2 test_ops.c -o test_ops && ./test_ops
```

These test pure operations against real AVX2/BMI2, not kernel trap integration or userspace address decoding. 131072 extra and 114688 original comparisons passed. The actual ACK build and PS4 test are pending.
