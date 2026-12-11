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
