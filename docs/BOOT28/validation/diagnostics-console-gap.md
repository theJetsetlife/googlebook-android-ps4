# Diagnostic console failure under enforcing SELinux

The corrected candidate 010 probe logs an explicit denial at 66.481s:
init cannot read/write `/dev/ttyS0` with type `serial_device`. Its next message
says `gbrunch.diagnostics` could not start because it could not open that
console. The missing diagnostic output is not evidence of missing logcat data.

The retained OEM init source defines this service as shell, with shell/log
groups, and `console ttyS0`. AOSP `private/init.te:194` and
`private/shell.te:360` allow console_device access; `private/file_contexts`
labels `/dev/console` console_device and ttyS devices serial_device.

`patches/boot28-diagnostics-console.patch` changes only this diagnostic
service's console argument to `console`, selecting `/dev/console` through
init's console-path handling. The guest's last kernel console is ttyS0, so
the intended route is the existing serial output through the console device.
This requires no allow rule for general serial devices. Validate actual
output and candidate policy when integrating; source-level reasoning alone
does not prove the service runs.

The patch is prepared against the preserved OEM source at
`/home/majorxghost/GB01/boot28-stage-v2/os/candidate/oem/init.gbrunch.rc`.
It is not yet included in a signed candidate or the running probe.
The persistlogs service separately exits 1 and its GBLOG mount is denied;
this patch does not resolve persistent logging.

## Offline probe integration

The 600-second family22 probe completed by timeout, with repeated allocator
restart chains. Its full serial log is retained as
`logs/qemu-candidate010-family22-serial.log`.

The actual configuration resides in the 64 MiB GBRUNCH ext4 partition, not
the unused OEM partition: GPT sector 37246976. A private extracted copy was
modified only within `/init.gbrunch.rc` data, using two leading spaces on the
new console line to preserve its byte length. Inode ownership, mode, times
and `vendor_file` SELinux xattr remain intact; `e2fsck -fn` passes, and a
fresh debugfs extraction matches the expected configuration.

A new disposable qcow2 overlay contains that changed partition only, backed
by untouched candidate 010. The 180-second probe is running at
`/tmp/boot28-qemu-candidate010-console-001`. Its existing AVB-protected Android
partitions and vbmeta remain unchanged. GBRUNCH already mounts separately
as ext4; this diagnostic test does not establish a verified trust chain for
that auxiliary partition or final deployment signing acceptance.
