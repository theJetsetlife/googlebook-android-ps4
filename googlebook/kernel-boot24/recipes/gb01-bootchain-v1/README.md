# GB01 boot-chain v1 / kernel #21

Build from the existing hardware-tested #20 tree (Jaguar ISA v3). This is a kernel configuration integration batch, not a replacement GPU driver or complete Android compatibility implementation.

```
python3 build.py --kernel ~/android-kernel-ps4 --boot ~/GB01/boot-jaguar-j7 --out ~/GB01/boot-jaguar-boot21
```

The script validates J7 checksums and exact v3 source headers, backs up .config and bzImage, selects the targeted kernel features from the local ACK GKI defconfig, resolves dependencies, checks mandatory features and rejects loss of previously built-in features, compiles #21 and checks the embedded config before packaging. If a step fails it restores the saved config and previous bzImage (not all generated build objects). Optional unresolved features are reported. No partition writes. Do not pass a different kernel tree or replace the existing .config with the GKI defconfig.

Known fatal error in #20: legacy cpuset mount unsupported. Enable CPUSETS_V1, UCLAMP_TASK and UCLAMP_TASK_GROUP and preserve existing cgroup v2 support. Additional scoped GKI features target storage, zram, networking, sync fences and runtime interfaces. No module ABI claims, no forced SELinux permissive mode, no CPUID spoofing, no bypass of verified boot. APEX, Zygote and SurfaceFlinger have not run yet; success of these services is not established.

Optional independent vendor inventory on host: `sudo python3 inspect-vendor.py --image ~/GB01/GB01-android.raw --out ~/GB01/vendor-inventory.zip`. Uses a read-only loop mapping of a regular raw image, mounts only named GBRUNCH and GBVENDOR read-only and gathers configuration and ELF dependency metadata. Requires Linux EROFS support. Does not execute image binaries or include them in the report. Does not inspect logical system partitions. Review before sharing. A genuine Android Bionic RadeonSI/RADV + compatible allocator/mapper/HWC implementation remains required; a Linux glibc Mesa build is not interchangeable. No fabricated HAL or graphics service configuration.

Validation here: Python syntax, known #17 config comparison and synthetic boot packaging with five checksum checks. No full ACK compilation, loop mount or hardware test in this environment.
