# BOOT28 kernel probe

## Artifact status

The iteration 28 `bzImage` was built from the isolated ACK 6.18.21 snapshot with the BOOT28 PS4 AMDGPU bridge patch. The USB bundle is at `/run/media/majorxghost/781E-BE0E/BOOT28-kernel-probe/`; its `SHA256SUMS` covers the kernel, BOOT27 diagnostic initramfs, boot arguments, metadata and VRAM setting. The initramfs is inherited from BOOT27. This bundle probes kernel startup and PS4 hardware discovery; it is not a BOOT28 Android userspace image.

## Capture console output

Before starting the PS4 probe, run this Fish-compatible listener on the host:

```fish
python3 -u -c '
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", 6666))
print("Listening for BOOT28 on UDP 6666...")
while True:
    data, addr = s.recvfrom(65535)
    print(data.decode(errors="replace"), end="", flush=True)
' | tee ~/GB01-netconsole-boot28.log
```

The same listener can be run from Bash:

```bash
python3 -u -c '
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", 6666))
print("Listening for BOOT28 on UDP 6666...")
while True:
    data, addr = s.recvfrom(65535)
    print(data.decode(errors="replace"), end="", flush=True)
' | tee "$HOME/GB01-netconsole-boot28.log"
```

The current boot arguments target host `10.0.0.71` and UDP port `6666`. The host currently has that address on `wlan0`; the PS4 must have network reachability to it. If the host address or PS4 network interface differs, update the `netconsole=` boot argument for the test before booting.

## Probe and report

Use the existing BOOT27 loader procedure and select the BOOT28 probe files from `BOOT28-kernel-probe`. Keep the known-working loader and firmware delivery. Do not treat the presence of files on the USB as a boot result. Record whether the kernel starts, which network interface netconsole uses, AMDGPU bridge discovery and initialization messages, PCI/KMS results, and the final initramfs probe status. Preserve the complete log at `~/GB01-netconsole-boot28.log` for analysis.

The expected test is a kernel/initramfs hardware probe only. Android init, HWC3, display scanout, Vulkan, gaming and 1080p60 remain unvalidated until a matching BOOT28 userspace image is assembled and booted.

## Host smoke result

On 2026-12-02, QEMU/KVM booted the iteration 28 kernel with this initramfs and reached Android first-stage init. The kernel parsed the requested netconsole endpoints (`10.0.0.21:6665` to `10.0.0.71:6666`). First-stage init then failed because the VM had no device containing boot partition UUID `461befee-a437-4cde-9d9d-b3d8a7d3f5a1`, followed by the expected init-exit panic. The full output is `android17-generated/kernel-build-boot28/qemu-smoke.log` in the development workspace. This confirms only generic VM startup and argument parsing; QEMU did not expose PS4 hardware or validate the PS4 bridge, Jaguar compatibility, or graphics.
