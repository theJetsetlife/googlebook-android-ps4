# BOOT28 service integration

Scope: every Ruby (ChromeOS-class donor) platform service that the ENG
image starts, and what backs it on the PS4. The PS4 has no ChromeOS EC, no GBB and no Googlebook
camera stack; it has the Aeolia/Belize/Baikal southbridge with an ICC controller for power, thermal
and fan, a USB camera path, and the K01/K02/K03 kernel drivers. Rules, from
`ruby-chromeos-platform-dependencies.md`: keep the donor interface contracts, never invent EC or
firmware values, never remove a service silently, record every deviation here.

The inventory behind this document comes from `scripts/boot28-service-inventory.py` run over the
unpacked system, system_ext, product and vendor trees (185 init services, 56 HAL entries).

## 1. Disposition table

| Service | Why it exists in the donor | PS4 disposition |
| --- | --- | --- |
| `timberslide` | Drains the ChromeOS EC console log | Inapplicable (no EC). Shipped `disabled` via `system/etc/init/timberslide.rc`. Evidence: class core, not oneshot, 51 restarts on the first boot. |
| `vendor.camera.provider@2.7-service-legacy-wrapper`, `vendor.camera.provider-usb` (donor) | Googlebook camera HAL, links the donor ML core (AVX2/FMA3 baseline) | Replaced. Donor rc files shipped `disabled` through the vendor policy; the source-built external provider takes over (section 3). |
| `vendor.google.desktop.ec-executor` | Serves `IEcExecutor` from the EC | PS4-native `IEcExecutor` service (section 2). |
| `vendor.thermal_profile_setter` | Selects EC thermal profile | Client of `IEcExecutor`; works once section 2 answers it. Unsupported calls return errors, never fabricated data. |
| health HAL (`android.hardware.health-service.android-desktop`) | Battery data through `IEcExecutor` plus `/sys/class/power_supply` | `ps4-ac` and `ps4-battery` supplies (K02) feed the sysfs path; the `IEcExecutor` battery calls return unsupported. Needs a boot check. |
| `suspend_notification_service`, `suspend_diagnostics` | Suspend notifications from the ChromeOS `/dev/suspend_notifier` driver | Inapplicable (driver absent). Both shipped `disabled` (vendor). Evidence: the notifier exits 1 at every lazy start, and the diagnostics client requested it 493 times in one boot. |
| `touchpad-inhibitor` | Disables a laptop touchpad while the lid is closed | Inapplicable (no lid, no touchpad). Shipped `disabled` (vendor); it polled every second. |
| `hal_desktop_charge_control_default` | Battery charge control through `/dev/cros_ec` | Inapplicable (mains powered, no EC). Shipped `disabled` (vendor). |
| `vendor.ec-battery-limits-setprop` | Reads charge limits from the EC (group `cros_ec`) | Inapplicable. Only this service is `disabled` in the health rc; `vendor.health-default` and `vendor.charger` stay enabled. |
| `storage_metrics_service` | Storage metrics through `com.google.android.snapshot.ISnapshot` | Inapplicable (no partition provides `ISnapshot`). Shipped `disabled` (vendor); 1045 service requests in one boot. |
| `android.system.desktop.security.udsattestation` | Device attestation through the Google Security Chip (`IGsc`) | Inapplicable (no GSC; attestation is never simulated). Shipped `disabled` (system); 1043 `IGsc` requests in one boot. |
| `misctrl`, `bert_collector` | ChromeOS misc-partition messages; ACPI Boot Error Record Table | Left as shipped. Both are AOSP modules built from source and `oneshot`: each runs once per boot and exits 1 (no misc message, no ACPI BERT), with no restart. |
| `apgetty` (system_ext) | Serial getty on `desktop.apgetty.device` | Inapplicable (no serial port registered). `init.boot28-ps4.rc` stops it after its first exit. |
| `gbrunch.diagnostics` | GBRUNCH startup diagnostics | Redeclared in `init.boot28-ps4.rc` without `console ttyS0`; output goes to the kernel log (netconsole). |
| `vendor.oemlock-default` | OEM lock state | Left as shipped; no failure observed. |
| `disabled,oneshot` helpers (`i2c-executor`, `vpd-executor`, `futility-executor`, `keyboard_proxy_service`, `camera-tool-executor`, `powerhal_proxy_service`) | On-demand helpers | Not started at boot; left as shipped. |

## 2. PS4-native `IEcExecutor` (interface `vendor.google.desktop.IEcExecutor`, version 2)

Recovered from the shipped client library by disassembly (transaction codes from the proxy
methods, parcel field order from the serializers). Field names inside the parcelables are not
present in the binary; the types and order are exact.

| Code | Method | Arguments | Result |
| --- | --- | --- | --- |
| 1 | getVersionForComponentManifest | | string |
| 2 | getVersion | int | string |
| 3 | i2cPassthru | int, int, int, int, byte[] | byte[] |
| 4 | pdNumPorts | | int |
| 5 | pdChipFwName | int | string |
| 6 | pdChipInfo | int, int | PdChipInfo { int, int, string } |
| 7 | setNormalChargingRange | int, int | |
| 8 | batteryCutoff | | |
| 9 | getThermalInfos | | ThermalInfo[] where ThermalInfo { int, string } |
| 10 | getFansSpeed | | int[] |
| 11 | setFanSpeed | int, int | |
| 12 | setFansSpeedAuto | | |
| 13 | setLedColor | int, int | |
| 14 | setLedColorAuto | int | |
| 15 | setWriteProtect | int, bool | |
| 16 | getWriteProtect | int | bool |
| 17 | fetchBatteryCtLabel | | string |
| 18 | cbiGet | int, int, int | byte[] |
| 19 | cbiSet | int, int, int, byte[] | |
| 20 | fetchSmartBatteryInfo | | SmartBatteryInfo { string, int, string, string } |
| 21 | getSleepSignalTransitions | | int |

Meta transactions (standard AIDL NDK convention, read from the V1 client stub): code 16777215
(0xffffff) is `getInterfaceVersion`, code 16777214 (0xfffffe) is `getInterfaceHash`. Codes 1 to 20
are identical in the V1 stub and in V2, so clients linked against either answer from the same
service. Argument lists of codes 1, 2, 4 and 5 differ between the V1 stub (which takes a
DeviceType first) and the table above; the PS4 service does not parse arguments for any call it
does not implement, so this does not affect it.

Enum values recovered from the V2 `Debug` formatters (order is the wire value):

* DeviceType: 0 CROS_EC, 1 CROS_ISH, 2 CROS_FP.
* LedName: 0 BATTERY, 1 POWER, 2 ADAPTER, 3 LEFT, 4 RIGHT, 5 LIGHTBAR.
* LedColor: 0 RED, 1 GREEN, 2 BLUE, 3 YELLOW, 4 WHITE, 5 AMBER, 6 MAGENTA.
* ThermalInfo { int temperaturesMilliCelsius; String sensorType } (names from the Java mirror
  class in `desktop-services.jar`, order from the wire).
* PdChipInfo { int vendorId; int productId; String fwName }.

Emulation policy: see `HARDWARE-COMPAT-POLICY.md` (native first, hardware translation second,
emulation third, synthetic compatibility values last, with strict boundaries on security state,
thermal data, CPU capability and ENG identity). A call with real PS4 hardware behind it is backed
by that hardware. A call with none answers "unsupported" while every client shown to tolerate that
does so; where a client needs a value to work, the service answers with a documented
compatibility value (as `crossystem` does below). No client read so far needs a spoofed EC value.

Backing on the PS4, from the kernel drivers actually built in:

* getThermalInfos: hwmon `temp*_input` (the `ps4-fan` driver exposes the APU temperature as
  `temp1_input`, milli-degrees) and `thermal_zone*` entries, as `{temperature, sensor type}`.
* setLedColor, POWER only: the `ps4-led` driver exposes one status light as
  `/sys/class/leds/ps4:<pattern>:status`. BLUE, WHITE and AMBER map to the `blue`, `white` and
  `orange` patterns. RED, GREEN, YELLOW and MAGENTA have no defined pattern and answer
  unsupported. Other LED names answer unsupported.
* Unsupported (no hardware): getFansSpeed, setFanSpeed, setFansSpeedAuto (the `ps4-fan` driver is
  a temperature and threshold monitor with no tachometer and no speed control), setLedColorAuto,
  getVersion, getVersionForComponentManifest, pdNumPorts, pdChipInfo, pdChipFwName, cbiGet,
  cbiSet, i2cPassthru, setWriteProtect, getWriteProtect, batteryCutoff, fetchSmartBatteryInfo,
  fetchBatteryCtLabel, setNormalChargingRange, getSleepSignalTransitions.

Client error paths (read from the shipped binaries):

| Client | EC use | Behaviour without the call |
| --- | --- | --- |
| `android.hardware.health-service.android-desktop` | `AServiceManager_isDeclared`, then `checkService`; calls one method on the proxy | Not found logs a warning and continues; a non-OK status takes a branch that continues. No emulation needed. |
| `suspend_diagnostics` | `wait_for_service`, then calls the EC | Blocks forever when no service exists; logs "EcExecutor returned error" and continues when the call fails. Needs a registered service, no emulated values. |
| `thermal_profile_setter`, `vendor.google.desktop.charge-control-hal`, `suspend_notification_service` | None (not IEcExecutor clients) | Not applicable. |
| `desktop-services.jar`, `com.android.desktop.serviceability` | Java mirror of the thermal, fan, PD and battery calls | Exception from the service reaches the Java caller; to be read in the serviceability triage. |

`vendor.google.desktop.oemlock-service` (Rust, `IOemLock/default`): the startup strings are
"Starting Desktop OEMLock HAL" followed by "Failed to register OEMLock Service", so registration is
what the process does at start. The ChromeOS `crossystem` tool (shipped in the vendor image) is
spawned per call with a timeout, and a non-zero exit is reported as an error string. The PS4
stand-in described below answers these calls with stored compatibility values. Evidence level: string and structure reading only. The call-path
claim (no `crossystem` spawn at startup) is to be confirmed from the first boot log: the service
must stay registered and not restart.

SELinux for the EC service: the donor policy already labels `/vendor/bin/hw/vendor.google.desktop.ec-executor`
(`ec_executor_exec`) and the service name `vendor.google.desktop.IEcExecutor/default`
(`ec_executor_service`), and the PS4 binary keeps both paths, so no label is added. The donor domain
was written for ChromeOS EC device nodes, so under enforcing mode it is expected to deny the hwmon
and thermal reads and the LED brightness write. Following `sepolicy/vendor/README.md`, no allow rule is
added until those denials appear in an AVC log from a PS4 boot. The development image boots permissive.
`crossystem` keeps `firmware_tool_exec` for the same reason.

### Remaining ChromeOS services: evidence-level triage

Read from each service's rc entry and binary strings only; no call path has been decompiled, and
none has run on the PS4. "First boot" means the decision is confirmed or reversed from the
first boot log (the service stays up, or restarts).

| Service | What it touches | Decision |
| --- | --- | --- |
| `vendor.thermal_profile_setter` | Registers `IThermalProfileSetter` and writes Android system properties on request. No hardware node. | Leave as is. |
| `touchpad-inhibitor` | Looks in `/dev/input` for a device named `cros_ec_H1` and writes its `inhibited` sysfs attribute. The PS4 has no such input device. | Inapplicable. Confirm on first boot that it exits or idles without restarting. |
| `hal_desktop_charge_control_default` | No device node or EC string found. Not an `IEcExecutor` client. | Leave as is. A stationary AC profile has no charge to control. |
| `storage_metrics_service` | Reads `/sys/fs`; takes a protobuf config. Restart-looped on the earlier boot. | Cause not yet read; take it from the first boot log. |
| `suspend_notification_service` | Opens `/dev/suspend_notifier`, a ChromeOS kernel node. `oneshot`. | Inapplicable unless the node exists. Confirm on first boot; a Java client that waits for it would need a compatibility adapter. |
| `vendor.ec-battery-limits-setprop` | Sets battery-limit properties through a Rust library. `oneshot`. | Leave; the AC-only profile has no battery. Confirm on first boot. |
| `misctrl`, `bert_collector` | ChromeOS misc-partition messages; ACPI Boot Error Record Table | Left as shipped. Both are AOSP modules built from source and `oneshot`: each runs once per boot and exits 1 (no misc message, no ACPI BERT), with no restart. |

### ChromeOS firmware interface (`crossystem`)

Policy: spoofing the ChromeOS EC and firmware interfaces for compatibility is approved. The PS4
has no ChromeOS firmware, so `/vendor/bin/crossystem` is replaced by a PS4 stand-in
(`device/sony/ps4/ec/crossystem_*.cpp`). It answers from a fixed table of compatibility values and
keeps the writable keys in `/data/vendor/vboot/crossystem.state` (in memory if that is not
writable). None of these values is a hardware reading, and `crossystem ps4_fw_dummy` returns `1`
so a dummy cannot be mistaken for firmware. It supports the real tool's `name`, `name?value`
(exit 0 only on equality) and `name=value` forms.

| Caller | Command | Stand-in behaviour |
| --- | --- | --- |
| Boot control HAL | `crossystem mainfw_act` | Prints `A`. |
| Boot control HAL, `markBootSuccessful` | `crossystem fw_result=success fw_try_count=0` | Accepted and stored; the HAL otherwise logs "Failed to set firmware success status". |
| `vendor.google.desktop.oemlock-service` | `crossystem oem_lock?1`, `oem_lock=` | Test and set on a stored value, default `0`. The meaning of the value on the HAL side is not verified yet; the first boot log shows it. |
| `desktop_kernel_max_rollforward_boot.rc` | `crossystem kernel_max_rollforward=0xfffffffe` | Accepted and stored. |
| `snapshot_collector`, `fwtool` | `ro_fwid`, `fwid` | Fixed dummy values. |

Verified-boot, developer-mode, write-protect, TPM and GSC keys are deliberately absent (policy boundary). Anything not in the table fails with exit 1 and a message on stderr, as the real tool does for an
unknown parameter. The table is extended only when a caller is shown to need another key.

Android status light: the kernel driver programs purple at probe. `init.boot28-ps4.rc` writes the
`orange` pattern at `on init` instead, because the driver defines no red pattern and orange is the
closest defined emitter. A real red pattern must be measured on hardware before the node is
replaced.

## 3. Camera hotplug

Kernel: `MEDIA_SUPPORT`, `MEDIA_CAMERA_SUPPORT`, `MEDIA_USB_SUPPORT`, `VIDEO_DEV` and
`USB_VIDEO_CLASS` built in (they are off today, so there is no `/dev/video*`). The options are in
`googlebook/kernel-boot24/camera-uvc.fragment.config`, merged at the combined kernel rebuild; the
pinned configs are not edited, and the build must confirm each option survives `olddefconfig`. Userspace: the
AOSP external camera provider, built from source for Jaguar, with its init rc, VINTF fragment and
sepolicy. The provider package (`android.hardware.camera.provider-V1-external-service`), its VINTF fragment
(`device/sony/ps4/camera/`) and the external-camera feature file are in `device.mk`. The vendor
libraries the provider pulls in are not yet in the pipeline's artifact lists: they come from the
first Soong build's installed-files list and are added then, not guessed. Hotplug is detected by the
provider's inotify watch on `/dev`. Acceptance: ten
plug/unplug cycles per USB controller with no provider restart.

## 4. CPU baseline (unsupported instructions)

Method. The kernel's own `isa_emu` sources are compiled into a userspace harness
(`scripts/isa-emu-host/`) and every distinct instruction encoding found by the ISA audit is replayed
through the real #UD handler. `scripts/boot28-isa-emulator-inventory.py` turns the result into the
inventory the audit consumes. Per exact encoding:

* AVX2, BMI2, ADX and SHA-NI encodings run natively and through the emulator from identical
  random register, memory and flag states (rsp-, rip- and absolute-addressed forms included);
  every architecturally defined result must match.
* VAES, VPCLMULQDQ and GFNI cannot run on the build host. Their emulation core is checked against
  independent references (per-lane AES-NI, PCLMUL, the GF(2^8) definition) and the encoding must
  be accepted by the handler.

Findings, from the 113,723 distinct encodings of the first audit:

| Finding | Action |
| --- | --- |
| 22 sites of `vpaddq` behind an address-size prefix on a register-only instruction were declined | Fixed in the emulator (`googlebook/kernel-boot24/g02-isa-emu-addr-prefix.patch`); the prefix is stripped for register-form VEX instructions only |
| All other non-AVX-512 encodings were accepted; 94,664 validated against hardware or references, 0 mismatches | none |
| 354 gather encodings with a displacement-only address could not be run natively | accepted, not verified; the same gather logic is verified through 3,005 other encodings |
| AVX-512 (about 129,000 sites in 64 files) is not emulated by design | Each of the 64 files queries CPUID/XGETBV, so the AVX-512 paths are dispatch-selected and are not taken on a CPU without AVX-512. Residual risk is tracked through the `jaguar_isa: unhandled` log on the first physical boot. |
| The first audit left about 755 MB of executable code undecoded (the decoder stopped at the first data-in-text byte), including `libart.so`, `libbluetooth_jni.so`, `libwebviewchromium.so` | `boot28-isa-audit.py` now resynchronises past undecodable bytes and reports the count; the audit was re-run on the same trees. Results below. |

### 4a. BoringSSL in Google APEXes and vendor

The donor's BoringSSL (`libcrypto.so`, `libssl.so`) in five Google APEXes and in vendor is built with
SHA, ADX and BMI2 required at compile time and calls them without a CPUID check. Jaguar has none of
them, so every hash and big-number operation trapped into the kernel emulator (134 million traps in
about five minutes of the first boot), which made the desktop unusably slow. The libraries carry a
FIPS integrity self-check, so they cannot be rewritten in place.

The source-built BoringSSL dispatches at run time on CPUID and its own FIPS hash is valid. It replaces
the donor copies:

- system stage: `scripts/boot28_eng_apex_boringssl.py` repacks conscrypt, wifi,
  configinfrastructure, bt and ondevicepersonalization with the source-built pair and signs each
  with its BOOT28 engineering key (never the vendor's release key). The ledger
  `apex-boringssl.json` records every input, output and replaced hash.
- tethering keeps the donor copy: its payload imports BoringSSL symbols the source-built pair does
  not export, and an APEX with unresolved symbols would not start.
- vendor: `libcrypto.vendor` and `libssl.vendor` replace the donor pair on both vendor partitions;
  every vendor import resolves against them.

### 4b. Native code inside the APEX payloads

The static recompiler rewrote the system partition, but the native code inside the APEX packages was never
scanned. The donor's APEXes are built for CPUs with BMI2 and AVX2: the ART runtime alone holds 27,071 sites
(8,183 of them BMI2 in `libart.so`), so every Java process trapped into the kernel emulator continuously.

`scripts/boot28_eng_apex_jaguar.py` extracts the payload of every APEX in `system/apex`, scans it with the same
recompiler (`boot28_static_recompile.find_targets`; modules that check their own integrity are never touched),
rewrites each file that holds sites and returns the replacements. The system stage repacks each changed
package once, together with its BoringSSL replacement where one applies, and signs it with the package's BOOT28
engineering key. Only native libraries and executables are rewritten; ART's compiled boot image is left as
built. Packages built from source for Jaguar (`com.android.runtime`, `com.google.android.adbd`) and packages
without an EROFS payload are recorded as skipped. The ledger is `apex-jaguar.json`; the build fails if any BMI2
instruction is left.

## 5. Integration records

Every service decision above is recorded in the component policy, the device rc overrides and this
file, and covered by `tests/test_boot28_eng_vendor_inputs.py` (overrides required on every vendor
partition), `tests/test_boot28_platform_integration.py` and `tests/test_service_inventory.py`.

Open items for this document are tracked in the register in `PLAN-platform-stability.md` section 7c.
