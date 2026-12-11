# Hardware compatibility policy

The donor userspace was built for ChromeOS-class hardware. The PS4 lacks much of what it asks
for. This policy says what may stand in for missing hardware and where that stops.

## Engineering rule

Native first, hardware translation second, emulation third, synthetic compatibility values last.

1. **Native**: use the PS4 hardware or a PS4-native service.
2. **Hardware translation**: map a donor interface onto the PS4 equivalent (for example `IEcExecutor`
   thermal readings from hwmon, the status light from `ps4-led`).
3. **Emulation**: model the missing device accurately enough that clients behave correctly.
4. **Synthetic compatibility values**: a fixed, documented answer, used only when nothing above
   applies and a client is shown to need a value.

Each stand-in is documented, labelled as a stand-in where it can be (for example `crossystem
ps4_fw_dummy`), and never counted as hardware acceptance evidence.

## Approved fallbacks when native inputs are unavailable

| Subsystem | Approved fallback |
| --- | --- |
| ChromeOS EC | Emulated controller interfaces |
| `crossystem` | Documented synthetic compatibility values |
| `cros_config` and VPD | PS4-specific board configuration and metadata |
| Battery and power management | Stationary AC-powered device profile |
| Sensors | Emulated interfaces or explicit unavailable states |
| ChromeOS firmware interfaces | Compatibility adapters |
| Hardware-dependent AIDL/HIDL services | Native replacements or accurately modeled emulation |
| Proprietary desktop services | Compatibility interfaces for missing hardware dependencies |
| CPU instructions | Emulation only where native recompilation is impractical |

## Boundaries that stay strict

* No falsified cryptographic attestation, TPM or GSC security state, or verified-boot results.
  `crossystem` therefore reports none of: verified-boot flags, developer or recovery state,
  write-protect state, TPM or GSC versions. Those keys fail as unknown.
* No fabricated thermal readings and no suppression of genuine hardware safety conditions.
  Thermal readings come from real sensors or are reported unavailable.
* No false CPU capability reporting. CPUID reports the Jaguar feature set; instructions outside it
  are handled by the kernel emulator or rewritten, never advertised.
* No spoofing of the Android ENG identity or of build provenance.

## Where this applies today

| Area | State |
| --- | --- |
| EC (`IEcExecutor`) | PS4-native service: real thermal and LED backing, "unsupported" for the rest. Spoofed values are added only when a client is shown to need one. |
| `crossystem` | PS4 stand-in with a short table of compatibility values (see `SERVICE-INTEGRATION.md`). |
| Power | `ps4-desktop-power` gives AC-only supplies, the stationary profile. |
| CPU | Kernel instruction emulator plus static rewrites; see `PLAN-platform-stability.md`. |
| `cros_config`, VPD, sensors, other desktop services | Decided one at a time from each client's error path; recorded in `SERVICE-INTEGRATION.md`. |
