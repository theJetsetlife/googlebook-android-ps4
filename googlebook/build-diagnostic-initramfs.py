#!/usr/bin/env python3
"""Build a PS4 diagnostic-only gzip/newc ramdisk from the original Thebe BusyBox."""
import argparse, gzip, hashlib, pathlib, stat, struct, subprocess, tarfile, tempfile

INIT = r'''#!/bin/sh
export PATH=/bin
export HOME=/
export TERM=linux
umask 022
/bin/busybox --install -s /bin
say() {
    printf '%s\n' "$*"
    if [ -c /dev/kmsg ]; then printf '<6>ps4diag: %s\n' "$*" > /dev/kmsg 2>/dev/null || :; fi
}
# Keep PID 1 alive even if a virtual filesystem or console fails.
say 'PS4DIAG: PID 1 started'
for item in 'proc proc /proc' 'sysfs sysfs /sys' 'devtmpfs devtmpfs /dev' 'tmpfs tmpfs /run'; do
    set -- $item
    mount -t "$1" "$2" "$3" || say "PS4DIAG: mount $3 failed"
done
mkdir -p /dev/pts /run /mnt
mount -t devpts devpts /dev/pts || say 'PS4DIAG: devpts unavailable'
say 'PS4DIAG: virtual filesystems initialized'
# No disk discovery, filesystem repair, installer, key handling or switch_root.
{
    uname -a
    echo '=== boot arguments ==='; cat /proc/cmdline
    echo '=== mounts ==='; cat /proc/mounts
    echo '=== interrupts ==='; cat /proc/interrupts
    echo '=== PCI devices ==='
    for p in /sys/bus/pci/devices/*; do
        [ -d "$p" ] || continue
        echo "$p"; cat "$p/vendor" "$p/device" "$p/class"; ls -l "$p/driver"
    done
    echo '=== DRM ==='; ls -l /dev/dri /sys/class/drm
    for p in /sys/class/drm/card*-*/status; do
        [ -f "$p" ] || continue
        echo "$p"; cat "$p"
    done
    echo '=== framebuffer ==='; cat /proc/fb
    echo '=== USB ==='; ls -l /sys/bus/usb/devices
    echo '=== input ==='; cat /proc/bus/input/devices
    echo '=== storage ==='; cat /proc/partitions
    echo '=== network ==='; ls -l /sys/class/net
    echo '=== kernel log ==='; dmesg
} > /run/ps4-boot-report.txt 2>&1 &
say 'PS4DIAG: userspace ready; collecting /run/ps4-boot-report.txt'
# Optional distinct LED marker; never make the rescue shell wait for ICC.
case " $(cat /proc/cmdline 2>/dev/null) " in
    *' ps4diag.led=1 '*)
        ( p=/sys/class/leds/ps4:pink:status/brightness
          if [ -w "$p" ]; then printf '255\n' > "$p"; fi ) & ;;
esac
say 'PS4DIAG: rescue shell (no physical disk mounted)'
while :; do
    /bin/busybox setsid /bin/busybox cttyhack /bin/sh -i
    sleep 1
done
'''
EXPECTED = '14ce98046aa669f7b285e45493ae2ac895ba9eda787995318900af559ebbe5ab'
APPLET = 'sh mount mkdir setsid cttyhack sleep cat ls uname dmesg'.split()
REQUIRED = 'BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT DEVTMPFS PROC_FS SYSFS TMPFS TTY VT VT_CONSOLE UNIX98_PTYS'.split()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('thebe_archive',type=pathlib.Path)
    ap.add_argument('output',type=pathlib.Path)
    ap.add_argument('--config',type=pathlib.Path,help='Validate a kernel configuration without changing it')
    a=ap.parse_args()
    if a.output.exists(): ap.error('Output exists; choose a new file')
    if a.config:
        conf=set(a.config.read_text().splitlines())
        missing=[s for s in REQUIRED if 'CONFIG_'+s+'=y' not in conf]
        if missing: ap.error('Missing built-in configuration: '+', '.join(missing))
    if hashlib.sha256(a.thebe_archive.read_bytes()).hexdigest()!=EXPECTED: ap.error('Unexpected Thebe archive SHA-256')
    with tarfile.open(a.thebe_archive,'r:gz') as t:
        member=t.getmember('thebe-initramfs-latest/rootfs/bin/busybox')
        if not member.isfile(): ap.error('BusyBox is not a regular file')
        bb=t.extractfile(member).read()
    if bb[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',bb,18)[0]!=62: ap.error('BusyBox is not x86-64 ELF')
    phoff=struct.unpack_from('<Q',bb,32)[0]; entsize,count=struct.unpack_from('<HH',bb,54)
    if any(struct.unpack_from('<I',bb,phoff+i*entsize)[0]==3 for i in range(count)): ap.error('BusyBox requires dynamic interpreter')
    with tempfile.TemporaryDirectory() as tmp:
        p=pathlib.Path(tmp)/'busybox'; p.write_bytes(bb); p.chmod(0o755)
        applets=set(subprocess.check_output([p,'--list'],text=True).splitlines())
        if not set(APPLET)<=applets: ap.error('Required BusyBox applets missing')
        subprocess.run([p,'sh','-n'],input=INIT,text=True,check=True)
    raw=bytearray(); ino=0
    def add(name,mode,data=b'',major=0,minor=0):
        nonlocal ino
        ino+=1; name=name.encode()+b'\0'
        fields=(ino,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,major,minor,len(name),0)
        raw.extend(b'070701'+''.join(f'{x:08x}' for x in fields).encode()+name)
        raw.extend(b'\0'*(-len(raw)%4)); raw.extend(data); raw.extend(b'\0'*(-len(raw)%4))
    for d in ('bin','dev','proc','sys','run','mnt','etc','tmp','root'):
        add(d,stat.S_IFDIR|(0o1777 if d=='tmp' else 0o755))
    add('dev/console',stat.S_IFCHR|0o600,major=5,minor=1)
    add('dev/null',stat.S_IFCHR|0o666,major=1,minor=3)
    add('bin/busybox',stat.S_IFREG|0o755,bb)
    add('bin/sh',stat.S_IFLNK|0o777,b'busybox')
    add('init',stat.S_IFREG|0o755,INIT.encode())
    add('TRAILER!!!',0)
    raw.extend(b'\0'*(-len(raw)%512))
    blob=gzip.compress(raw,compresslevel=9,mtime=0)
    assert gzip.decompress(blob)==raw
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('xb') as f: f.write(blob)
    print(f'{a.output}: {len(blob)} bytes; SHA256 {hashlib.sha256(blob).hexdigest()}')
    print('Diagnostic only: no Android root, no installer, no physical disk writes.')
if __name__=='__main__': main()
