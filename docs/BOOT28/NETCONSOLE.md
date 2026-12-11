# Early logging over netconsole

Decision: a failed boot is diagnosed over the network. The ACK kernel already builds in
`NETCONSOLE`, `NETPOLL`, `NET_POLL_CONTROLLER` and `SKY2` (Marvell Yukon 2, the console's Ethernet),
so the kernel change is none: the whole mechanism is one boot argument plus a UDP listener.
Which driver applies depends on the southbridge: `sky2` has the Aeolia and Belize Ethernet IDs, and the
separate Sony `mts` driver (`CONFIG_MTS=y`) has the Baikal one. Both register as `eth<N>` and both
probe before netconsole starts. This was read from the kernel source, not observed on a console.

## What it carries

Everything written to the kernel log: kernel messages, `/dev/kmsg` writes from init (service starts,
exits and restarts), SELinux audit records, and the `jaguar_isa:` emulator messages. The boot
arguments already set `ignore_loglevel`, `loglevel=8`, `printk.devkmsg=on` and `log_buf_len=8M`.
It does not carry `logcat`: Android logging above init stays in userspace buffers.

## Use

1. Choose an unused address on the PS4's network for the console, and use the build machine's
   address and MAC on that network.
2. Print the argument:
   `scripts/boot28-netconsole.py arg --ps4-ip <console-ip> --host-ip <host-ip> --host-mac <host-mac>`
3. Add the printed `netconsole=...` argument to the boot bundle's `bootargs.txt` when the bundle is
   assembled (before the vbmeta digest line is finalized; the argument does not affect the digest).
4. Before booting, start the listener on the host:
   `scripts/boot28-netconsole.py listen --port 6666 --out <log file>`
5. Connect the console's Ethernet to the same network and boot.

The host's firewall must accept inbound UDP on the listener port. The build machine's input policy
accepts it today.

## Limits to know

- netconsole starts at `late_initcall`. If the named interface does not exist by then, the target is
  dropped (`NETCONSOLE_DYNAMIC` is off, so a failed target is not kept). It does not wait for the
  interface to appear. Messages before that point are not sent.
- netpoll opens the interface itself and waits up to 4 seconds for link. The cable must be connected at
  power-on. Without link the setup still proceeds, but nothing reaches the host.
- The device name is assumed to be `eth0`; confirm it from the first log (or pass `--dev`).
- The `mts` driver has no `ndo_poll_controller`. Normal sends work; in contexts with interrupts off
  (a panic, for example) messages can be dropped once the transmit ring is full.
- If userspace brings the interface down or renames it, netconsole stops. A log that ends at network
  start-up is information, not a crash record.
- UDP is lossy; a short gap in the log does not prove the console went quiet.

## If the first boot shows no output

Check, in order: cable and switch port, the address and MAC in the argument, whether the host
listener is bound, and whether the interface exists at `late_initcall`. If it does not, the
fallback is a kernel change: `NETCONSOLE_DYNAMIC=y` keeps the target, and init enables it through
configfs once the interface is up. Writing the same stream to the `GBLOG` partition is the other
option; neither is part of this decision.

## Logging layers

netconsole carries the kernel log only, and it is lossy. A stalled or looping boot needs more than
that, so logging is layered. Each layer covers what the one above it cannot.

| Layer | Carries | Survives a power cycle | Where it is set |
| --- | --- | --- | --- |
| netconsole | Kernel log, replayed from `0.000000` once the interface is up, plus Android log lines from the live logcat service | On the host only | `bootargs.txt`, `scripts/boot28-ps4-bootargs.py` |
| Live logcat service | `logcat` for the main, system, crash and events buffers at info level and above, written to `/dev/kmsg` so netconsole carries it | No | `boot28.klogcat` in `device/sony/ps4/init/init.boot28-ps4.rc` |
| `GBLOG` partition | `gbrunch-logger.sh` snapshots: `logcat -b all`, `dmesg`, process and label lists, `dumpsys` for SurfaceFlinger, window, power and package, repeated ten times | Yes, on the SSD | Formatted FAT32 by `scripts/boot28_logging_partition.py` during assembly |
| Kernel detectors | Hung task (60 s), soft lockup and workqueue stall reports; pstore back ends for a reserved RAM region | Pstore only, once a region is configured | `googlebook/kernel-boot24/logging.fragment.config` |

Two rules keep the layers from hurting each other:

- The live logcat service never reads the kernel buffer. logd fills that buffer from `/dev/kmsg`,
  so reading it back would send the service its own output. `tests/test_boot28_ps4_rc_logging.py`
  fails if `kernel` or `all` appears in its buffer list.
- `printk.time=1` and `printk.devkmsg=on` are required boot arguments. Without the first, log lines
  carry no time; without the second, the kernel rate-limits userspace writes to `/dev/kmsg`.

`GBLOG` exists as a filesystem only if the assembler formats it: the preserved baseline leaves the
partition empty, so the `mount vfat` in the oem rc fails and no on-device capture is written. The
assembler formats it and reads it back before it accepts the image.

The listener writes a `===== boot N began =====` banner into the output file whenever a kernel
start appears in the stream, so a boot loop or a reboot is easy to tell apart in one file.

`scripts/boot28-ps4-bootargs.py check` rejects a command line that names the wrong init rc path,
omits the logging arguments, repeats a per-build value or carries a malformed netconsole argument.
With `--system-erofs` it also confirms that the rc is installed in the system image.
