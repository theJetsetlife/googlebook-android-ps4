# CPU baseline (Jaguar)

Target CPU: AMD Jaguar (x86-64 with AVX, BMI1, PCLMUL, AES, F16C, SSE4a). It has no AVX2, BMI2,
FMA, AVX-512, SHA-NI, ADX, GFNI, VAES, VPCLMULQDQ, FSGSBASE, RDRAND/RDSEED or INVPCID. CPUID reports
exactly that set; nothing here changes what CPUID reports (see `HARDWARE-COMPAT-POLICY.md`).

Instructions outside the set are handled by the kernel `isa_emu` handler on #UD (userspace only),
by static rewrites (BMI2 in `libndk_translation.so`), or are dispatch-gated and never executed.

## Complete audit of the assembled image

`scripts/boot28-isa-audit.py` over 4,205 ELF files (system, vendor, product, system_ext, dlkm
partitions and the boot ramdisks) found 3,661,080 instructions outside the Jaguar set. Every
distinct encoding was replayed through the kernel handler by
`scripts/boot28-isa-emulator-inventory.py` (host harness in `scripts/isa-emu-host/`).

| Class | Instructions | Files | Meaning |
| --- | --- | --- | --- |
| Validated | 2,703,019 | 1,639 | Handler accepts the exact encoding; result compared to hardware (AVX2, BMI2, ADX, SHA-NI) or to independent references (VAES, VPCLMULQDQ, GFNI). |
| Accepted, not verified | 4,905 | 143 | Handler accepts; the harness cannot compare (for example displacement-only gathers, FS/GS-relative memory). |
| EVEX (AVX-512 class) | 952,986 | 107 | Not emulated. Dispatch-gated: 77 of the 78 files that could be read contain both CPUID and XGETBV. The other 29 are inside APEX payloads and were not read. This is byte presence, not proof of gating; the runtime `jaguar_isa: unhandled` log is the check. |
| REP/F2/F3 before VEX | 133 | 29 | #UD on real hardware too, so declining is correct. Decode artifacts. |
| AMD-only or TEE-only | 27 | 12 | XOP (16), FMA4 (5) and RDSEED (6) exist only in dispatch-gated library code and the Trusty images; `vpsllq` (10) is in the Trusty images. |

One AVX-512 finding (`libtags_extractor_jni.so`, `vfmsub213ss`) lies in bytes that decode as
nonsense around it, so it is embedded data, not code.

## Emulator changes from this audit

`googlebook/kernel-boot24/g02-isa-emu-segprefix-vmovntdqa.patch`:

* 256-bit `vmovntdqa` (AVX2), used by the media codec service. Validated against hardware.
* Segment-override prefixes (`26 2e 36 3e 64 65`) before a VEX instruction are accepted. Other legacy
  prefixes before VEX remain refused, as on hardware.

Together with `g02-isa-emu-addr-prefix.patch` (address-size prefix on register-only VEX), these
exist in the kernel source tree only until the combined kernel rebuild.

## Open

* Validate the displacement-only gathers (harness change).
* Check FMA handling of NaN, infinity and denormal inputs; the handler declines them (SIGILL).
* Choose static rewrites only for hot sites measured on the first boot.
* Confirm the AVX-512 dispatch gates for the 29 files inside APEX payloads.

Open items for this document are tracked in the register in `PLAN-platform-stability.md` section 7c.
