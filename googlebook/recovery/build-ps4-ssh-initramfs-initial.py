#!/usr/bin/env python3
"""Build SSH-enabled PS4 recovery using the verified, previously booted ramdisk."""
import argparse, gzip, hashlib, os, pathlib, shutil, stat, struct, subprocess, tarfile, tempfile

BASE_HASH = 'd2c657f6c00548a7a9cafb56c5e0f07094235bc6df26df9ec8f67c47ccc1b9f2'
VERSION = '2026.94'
SOURCE_HASH = 'e098034a843699200c8c977a991fff73159735bf795d5f72ef672c41a6b1ae81'
DHCP = r'''#!/bin/sh
case "$1" in
    bound|renew)
        ifconfig "$interface" "$ip" netmask "${subnet:-255.255.255.0}" up || exit 1
        echo "$ip" > /run/ps4-ssh.ip
        ;;
esac
exit 0
'''
NETWORK = r'''#!/bin/sh
export PATH=/bin
exec >> /run/ps4-ssh.log 2>&1
ip link set lo up
hostname ps4-recovery
# Do not wait on a specific interface name or require working display hardware.
first=''
for n in /sys/class/net/*; do
    [ -e "$n/device" ] || continue
    [ ! -d "$n/wireless" ] && [ ! -e "$n/phy80211" ] || continue
    [ "$(cat "$n/type" 2>/dev/null)" = 1 ] || continue
    iface=${n##*/}
    ip link set "$iface" up || continue
    [ -n "$first" ] || first=$iface
done
if [ -z "$first" ]; then
    echo 'No wired Ethernet interface found'; exit 1
fi
# Allow autonegotiation; retry interface discovery on subsequent boots.
sleep 5
chosen=''
for n in /sys/class/net/*; do
    [ -e "$n/device" ] || continue
    [ ! -d "$n/wireless" ] && [ ! -e "$n/phy80211" ] || continue
    [ "$(cat "$n/type" 2>/dev/null)" = 1 ] || continue
    iface=${n##*/}
    [ "$(cat "$n/carrier" 2>/dev/null)" = 1 ] || continue
    [ -n "$chosen" ] || chosen=$iface
    rm -f /run/ps4-ssh.ip
    if udhcpc -i "$iface" -s /bin/ps4-dhcp -q -n -t 4 -T 2 -F ps4-recovery && [ -s /run/ps4-ssh.ip ]; then
        chosen=$iface; break
    fi
done
[ -n "$chosen" ] || chosen=$first
if [ ! -s /run/ps4-ssh.ip ]; then
    ip addr add 169.254.77.2/16 dev "$chosen" || exit 1
    echo 169.254.77.2 > /run/ps4-ssh.ip
fi
addr=$(cat /run/ps4-ssh.ip)
echo "SSH on $chosen: $addr:22"
ip addr show
printf '<6>ps4ssh: %s port 22\n' "$addr" > /dev/kmsg 2>/dev/null || :
# Deliberately open root SSH for isolated wired recovery LAN only.
while :; do
    /bin/dropbear -F -E -B -j -k -p "$addr:22" -r /etc/dropbear/host_ed25519 -P /run/dropbear.pid
    echo 'Dropbear stopped; retrying in 5 seconds'
    sleep 5
done
'''
REPORT = r'''#!/bin/sh
export PATH=/bin
uname -a
printf '\n=== cmdline ===\n'; cat /proc/cmdline
printf '\n=== network ===\n'; ip addr show; ip route show; cat /run/ps4-ssh.log
printf '\n=== PCI ===\n'
for p in /sys/bus/pci/devices/*; do
    [ -d "$p" ] || continue
    printf '%s ' "$p"; cat "$p/vendor" "$p/device" "$p/class"; ls -l "$p/driver"
done
printf '\n=== DRM ===\n'; ls -l /dev/dri /sys/class/drm
for p in /sys/class/drm/card*-*; do
    [ -d "$p" ] || continue
    echo "$p"
    for f in status enabled modes; do [ ! -f "$p/$f" ] || cat "$p/$f"; done
done
printf '\n=== framebuffer ===\n'; cat /proc/fb
printf '\n=== interrupts ===\n'; cat /proc/interrupts
printf '\n=== dmesg ===\n'; dmesg
'''

def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)

def parse_newc(raw):
    entries = {}; pos = 0
    while pos < len(raw):
        if raw[pos:pos+6] != b'070701': raise ValueError('Invalid newc header')
        vals = [int(raw[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
        size, namesize = vals[6], vals[11]
        name = raw[pos+110:pos+110+namesize-1].decode()
        start = (pos+110+namesize+3)&~3
        pos = (start+size+3)&~3
        if name == 'TRAILER!!!': return entries
        if name in entries: raise ValueError('Duplicate archive entry: '+name)
        entries[name] = (vals[1], raw[start:start+size], vals[9], vals[10])
    raise ValueError('Missing archive trailer')

def newc(entries):
    raw = bytearray()
    for ino,(name,(mode,data,major,minor)) in enumerate([*entries.items(),('TRAILER!!!',(0,b'',0,0))],1):
        n = name.encode()+b'\0'
        fields = (ino,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,major,minor,len(n),0)
        raw.extend(b'070701'+''.join(f'{x:08x}' for x in fields).encode()+n)
        raw.extend(b'\0'*(-len(raw)%4)); raw.extend(data); raw.extend(b'\0'*(-len(raw)%4))
    raw.extend(b'\0'*(-len(raw)%512))
    return bytes(raw)

def static_elf(path):
    data = path.read_bytes()
    if data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0] != 62:
        raise ValueError(f'{path}: not x86-64 ELF')
    off = struct.unpack_from('<Q',data,32)[0]; ent,n = struct.unpack_from('<HH',data,54)
    if any(struct.unpack_from('<I',data,off+i*ent)[0] == 3 for i in range(n)):
        raise ValueError(f'{path}: dynamic ELF interpreter present')
    return data

def assemble(entries, server, key):
    mode, init, _, _ = entries['init']
    anchor = b"say 'PS4DIAG: rescue shell (no physical disk mounted)'"
    if init.count(anchor) != 1: raise ValueError('Unexpected recovery init')
    entries['init'] = (mode, init.replace(anchor,b'/bin/ps4-ssh-start &\n'+anchor),0,0)
    def add(name, data, mode=0o644): entries[name]=(stat.S_IFREG|mode,data,0,0)
    for name, mode in [('etc/dropbear',0o700)]: entries[name]=(stat.S_IFDIR|mode,b'',0,0)
    add('etc/passwd',b'root::0:0:root:/root:/bin/sh\n')
    add('etc/group',b'root:x:0:\n')
    add('etc/shells',b'/bin/sh\n')
    add('etc/nsswitch.conf',b'passwd: files\ngroup: files\nhosts: files dns\n')
    add('etc/hosts',b'127.0.0.1 localhost ps4-recovery\n')
    add('etc/dropbear/host_ed25519',key,0o600)
    add('bin/dropbear',server,0o755)
    add('bin/ps4-dhcp',DHCP.encode(),0o755)
    add('bin/ps4-ssh-start',NETWORK.encode(),0o755)
    add('bin/ps4-report',REPORT.encode(),0o755)
    return entries

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base',type=pathlib.Path,help='Previously working diagnostic initramfs.cpio.gz')
    p.add_argument('output',type=pathlib.Path)
    p.add_argument('--source',type=pathlib.Path,help='Use a local, verified Dropbear release tarball')
    a=p.parse_args()
    if a.output.exists() or pathlib.Path(str(a.output)+'.known_hosts').exists(): p.error('Output already exists')
    base=a.base.read_bytes()
    if hashlib.sha256(base).hexdigest()!=BASE_HASH: p.error('Not the exact verified diagnostic initramfs; use the supplied original')
    cc=shutil.which('x86_64-linux-musl-gcc') or shutil.which('musl-gcc')
    if not cc: p.error('Install the Arch musl package and GCC first')
    entries=parse_newc(gzip.decompress(base))
    with tempfile.TemporaryDirectory(prefix='ps4-ssh-') as tmp:
        t=pathlib.Path(tmp); archive=t/'dropbear.tar.bz2'
        if a.source: shutil.copyfile(a.source,archive)
        else: run(['curl','--fail','--location','--retry','2','-o',str(archive),f'https://matt.ucc.asn.au/dropbear/releases/dropbear-{VERSION}.tar.bz2'])
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=SOURCE_HASH: p.error('Dropbear release SHA256 mismatch')
        with tarfile.open(archive) as tar: tar.extractall(t,filter='data')
        src=t/f'dropbear-{VERSION}'
        (src/'localoptions.h').write_text('#define DROPBEAR_SVR_PASSWORD_AUTH 1\n#define DROPBEAR_SVR_PAM_AUTH 0\n#define DROPBEAR_SVR_PUBKEY_AUTH 1\n')
        env=os.environ.copy(); env.update(CC=cc,CFLAGS='-O2 -march=x86-64 -mtune=btver2',CPPFLAGS='',LDFLAGS='')
        run(['./configure','--enable-static','--enable-bundled-libtom','--disable-zlib','--disable-pam','--disable-shadow','--disable-syslog','--disable-lastlog','--disable-utmp','--disable-utmpx','--disable-wtmp','--disable-wtmpx','--disable-loginfunc'],cwd=src,env=env)
        run(['make','-j'+str(os.cpu_count() or 2),'PROGRAMS=dropbear dropbearkey'],cwd=src,env=env)
        server=static_elf(src/'dropbear'); static_elf(src/'dropbearkey')
        key=t/'hostkey'
        run([str(src/'dropbearkey'),'-t','ed25519','-f',str(key)])
        info=subprocess.check_output([str(src/'dropbearkey'),'-y','-f',str(key)],text=True)
        hostpub=next(line for line in info.splitlines() if line.startswith('ssh-ed25519 ')).split()[:2]
        entries=assemble(entries,server,key.read_bytes())
        bb=t/'busybox'; bb.write_bytes(entries['bin/busybox'][1]); bb.chmod(0o755)
        applets=set(subprocess.check_output([str(bb),'--list'],text=True).splitlines())
        required=set('sh ip ifconfig udhcpc hostname cat sleep rm ls dmesg uname'.split())
        if not required<=applets: p.error('BusyBox applets missing: '+str(required-applets))
        for path in ('init','bin/ps4-dhcp','bin/ps4-ssh-start','bin/ps4-report'):
            run([str(bb),'sh','-n'],input=entries[path][1])
        raw=newc(entries)
        if parse_newc(raw)!=entries: raise ValueError('Archive round-trip mismatch')
        output=gzip.compress(raw,compresslevel=9,mtime=0)
        a.output.parent.mkdir(parents=True,exist_ok=True)
        with a.output.open('xb') as f: f.write(output)
        a.output.chmod(0o600)
        # HostKeyAlias lets one pinned key work for DHCP or fallback addresses.
        known=pathlib.Path(str(a.output)+'.known_hosts')
        known.write_text('ps4-recovery '+ ' '.join(hostpub)+'\n')
        print(info)
        print(f'{a.output}: {len(output)} bytes; SHA256 {hashlib.sha256(output).hexdigest()}')
        print(f'Host key pin: {known}')
        print('SSH port 22; DHCP first; wired fallback 169.254.77.2/16.')
        print('WARNING: root login with no password; isolated wired LAN only. No default route is installed.')
        print('Recovery shell preserved; no disk mounting or installation.')

if __name__=='__main__': main()
