# Escape Velocity II — Test 1: Existing ring-0 path, firmware-selected, USB diagnostics

**Target branch:** `hardware-probe` of `theJetsetlife/Escape-Velocity-II`.

**Purpose:** Test firmware-row selection and basic privileged hardware discovery **inside `db_arm()` in kernel context**. Preserve the repository's WebKitty/GoldHEN payload entry, syscall-11 invocation, diagnostic record format, PC receiver, and normal build behavior. This is **not** a UEFI or hardware-takeover test.

## Scope and execution

```
Existing entry -> user.c receiver + UPL fetch -> syscall 11 -> db_arm(stage 0)
   -> LSTAR / kernel base validation
   -> db_fw_select across ALL configured firmware rows
   -> instruction/prologue checks
   -> CPUID vendor/family/features, CR3 read
   -> AMD family 16h MMIO_CFG_BASE MSR 0xC0010058 read
   -> log to existing diag context -> return from kernel callback
   -> user.c flushes the same records to PC and /mnt/usb0 or /mnt/usb1
   -> process exits; no ICC hook, no reboot, no UEFI launch
```

**The hardware read in this revision is only CPUID, CR3 and the Jaguar MMIO configuration MSR.** It deliberately does not dereference PCI ECAM, GPU MMIO, or `phys_avail` on a new firmware. The next hardware test can use the reported ECAM physical base, after proving mapping and page-table invariants on the live console.

## Exact source edits

The accompanying `apply_escape_velocity_test1_ring0.py` applies a conditional `DB_TEST1_ONLY` path to **only**:

- `src/directboot/arm.c`: Retain syscall-11 callback, existing `db_fw_select()` and instruction checks; produce ring-0 CPU/MSR diagnostics; return before the unknown `phys_avail` arming gate. Reject requests to run arm stages 1–9 in the test build.
- `src/directboot/user.c`: Retain the existing launcher, UPL fetch, syscall 11, and record transport; execute only stage 0, suppress hook installation and subsequent takeover, and mirror diagnostic records to uniquely named USB files.

It does **not** change `fwtable.h`, `fwsel.c`, `hook.c`, any Aeolia/Baikal registers, the UEFI loader, or the normal build. Firmware selection uses the existing table; unknown or ambiguous profiles still fail.

## Apply and build on a machine with the repository checked out

```bash
git clone --branch hardware-probe --single-branch https://github.com/theJetsetlife/Escape-Velocity-II.git
cd Escape-Velocity-II
cp /path/to/apply_escape_velocity_test1_ring0.py .
python3 apply_escape_velocity_test1_ring0.py --check
python3 apply_escape_velocity_test1_ring0.py --apply
make clean
make -C src/directboot PC_IP=YOUR_PC_IP PC_PORT=9031 EXTRA_CFLAGS=-DDB_TEST1_ONLY=1
sha256sum src/directboot/directboot.bin
```

**Do not deploy the normal `directboot.bin` build for Test 1.** Only the binary rebuilt with `EXTRA_CFLAGS=-DDB_TEST1_ONLY=1` contains the diagnostic stop gate. If the exact-source `--check` fails, stop: the repository has changed, and the patch must be reviewed instead of forced.

The current `user.c` requires a valid `upl-ps4.elf` through its existing receiver even for stage 0. That dependency is deliberately retained to preserve your existing execution flow. Ensure the PC receiver and UPL fetch are configured as for your earlier hardware-probe runs. The firmware's syscall-11 kernel callback must be working; the dump alone does not establish that.

Insert a writable, mounted USB volume. The test tries `/mnt/usb0` then `/mnt/usb1`, writes a file named `PS4-HAL-TEST1-<unique>.bin` with `O_CREAT|O_EXCL` (no truncation), and calls `fsync`. If neither mount is writable, it reports an error to the PC and **does not enter ring 0**. The USB file is the same binary record stream as the PC log, not a text file. USB I/O remains in the original user-space transport; **all diagnostic hardware reads run in kernel context**.

## What is a PASS?

A positive result includes all of the following in the receiver log:

- Exactly one firmware row matches; version and verification status are recorded.
- `TEST1 kernel base | icc_query_nowait offset`
- `TEST1 CPU vendor` and `TEST1 CPU family`; on the PS4 expect AuthenticAMD, family 0x16.
- `TEST1 MMIO_CFG MSR | ECAM physical base` (if CPU checks passed).
- `TEST1 ring0 firmware checks complete; no hook or takeover`
- `TEST1 PASSED: ring0 arm0 returned; no install, no takeover`
- A persisted USB record file and a clean return to OrbisOS.

A failure is a result to investigate, **not** grounds to retry with 9.00 constants. Version ambiguity, unexpected kernel signatures, `syscall 11` failure, missing USB file, or incomplete logs are separate reported failures.

## Offline evidence from uploaded `kernel.bin`

- Size: `44,040,192` bytes (42 MiB); format: ELF64 / x86-64 / FreeBSD ABI.
- SHA-256: `12d8e84542719320272c0ad9de42d8509122419571a7b5a43db5aeb3f2accc6b`.
- For the existing 13.52 row: `kmem_alloc` at `0x466290` begins `55 48 89 e5`; `icc_query_nowait` at `0x448380` begins `55 48 89 e5`; `smp_rendezvous` at `0x1ad5e0` begins `55 48 89 e5`.
- The `kmem_alloc` patch-site values are `0x07` in this dump, which does **not** demonstrate whether a clean original kernel or an already modified running kernel supplied those bytes.
- None of the above proves that the current running kernel or payload invocation has been validated in the live environment.

## Next hardware gate

**Test 1B (not included here):** with stage-0 logs proving the actual ECAM base and a validated mapping method, read Sony PCI function 00:14.4 vendor/device ID and BAR assignments, and identify the GPU's PCI resources. Still no PCI config writes, GPU reprogramming, interrupt masking or UEFI takeover. Make this an additional opt-in stage, not an automatic consequence of Test 1A.
