#!/vendor/bin/sh
#
# BOOT28 PS4 replacement for Ruby's /vendor/bin/init.adbd-killer.sh.
#
# Why this file exists
# -------------------
# Ruby ships a vendor script that decides whether external ADB access is
# permitted, then signals that decision through the vendor's own property
# trigger in /vendor/etc/init/init.adbd-killer.rc:
#
#     on property:ro.vendor.adbd.unsafe=1
#         setprop service.adb.listen_addrs ""
#         stop adbd
#         start adbd
#
# The shipped script reads that decision from the ChromeOS firmware Google
# Binary Block, via "futility gbb --get --flash --flags", and takes bit 31 as
# the ADB guard. PlayStation 4 hardware has no ChromeOS firmware and no GBB, so
# that read cannot succeed and the shell arithmetic then evaluates an empty
# string, leaving ADB_ENABLED at 0. Ruby's build.prop sets
# service.adb.listen_addrs=tcp:localhost:5555, so adbd binds only to the guest
# loopback address and no external transport is reachable.
#
# This replacement keeps the vendor's mechanism and property contract intact and
# substitutes only the hardware-specific detection that cannot run on PS4. It
# does not fabricate GBB flags, spoof firmware, or modify adbd.
#
# Security scope
# --------------
# This script governs the listening address only. Authentication is unchanged:
# ro.adb.secure stays 1 and adbd still requires a public key present in
# /product/etc/security/adb_keys. Enabling an external listener is a
# development-configuration concession; a production PS4 configuration must
# replace this decision with a deliberate, user-visible platform policy.
#
# Deviation from upstream is intentional and recorded in
# docs/BOOT28/HANDOFF.md.

ADB_ENABLED=0

# eng builds set ro.secure=0.
SECURE="$(getprop ro.secure 1)"
if [ "${SECURE}" -eq "0" ]; then
  ADB_ENABLED=1
else
  # PS4 has no ChromeOS GBB to consult. Restrict the decision to a debuggable
  # build: userdebug and eng system images set ro.debuggable=1, user builds 0.
  # ro.debuggable is the gate Android itself uses for adbd root. ro.build.type
  # is not consulted: it is overridden by whichever partition's build.prop
  # loads last, and Ruby's user /product reports "user" even when the system
  # image is userdebug.
  DEBUGGABLE="$(getprop ro.debuggable 0)"
  if [ "${DEBUGGABLE}" -eq "1" ]; then
    ADB_ENABLED=1
  fi
fi

if [ "${ADB_ENABLED}" -eq 1 ]; then
  setprop ro.vendor.adbd.unsafe 1
fi
