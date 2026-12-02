#!/usr/bin/env python3
"""Repack an existing PS4 SSH initramfs for automatic DHCP and IPv4 mDNS.
Requires an independently Jaguar-compatible Dropbear binary; this script
reuses that binary and does not reproduce the hardware-tested binary fix.
Recovery only: passwordless root SSH on a trusted, isolated LAN.
"""
import argparse, gzip, hashlib, pathlib, shutil, stat, struct, subprocess, tempfile

DHCP = r'''#!/bin/sh
export PATH=/bin
case "$1" in
    deconfig|nak|leasefail)
        ip -4 addr flush dev "$interface" 2>/dev/null || :
        ip route del default dev "$interface" 2>/dev/null || :
        rm -f /run/ps4-ssh.ip /run/ps4-ssh.iface
        ;;
    bound|renew)
        ifconfig "$interface" "$ip" netmask "${subnet:-255.255.255.0}" up || exit 1
        ip route del default dev "$interface" 2>/dev/null || :
        for gw in $router; do
            ip route add default via "$gw" dev "$interface" && break
        done
        : > /etc/resolv.conf
        for ns in $dns; do printf 'nameserver %s\n' "$ns" >> /etc/resolv.conf; done
        printf '%s\n' "$interface" > /run/ps4-ssh.iface
        printf '%s\n' "$ip" > /run/ps4-ssh.ip.tmp
        mv /run/ps4-ssh.ip.tmp /run/ps4-ssh.ip
        echo "DHCP $1: $interface $ip subnet=$subnet router=$router"
        printf '<6>ps4ssh: DHCP %s %s %s gateway=%s\n' "$1" "$interface" "$ip" "$router" > /dev/kmsg 2>/dev/null || :
        ;;
esac
exit 0
'''
NETWORK = r'''#!/bin/sh
export PATH=/bin
exec >> /run/ps4-ssh.log 2>&1
ip link set lo up
hostname ps4-recovery
# Only a wired physical interface is eligible; wait indefinitely for link.
while :; do
    iface=''
    for n in /sys/class/net/*; do
        [ -e "$n/device" ] || continue
        [ ! -d "$n/wireless" ] && [ ! -e "$n/phy80211" ] || continue
        [ "$(cat "$n/type" 2>/dev/null)" = 1 ] || continue
        dev=${n##*/}
        ip link set "$dev" up || continue
        [ "$(cat "$n/carrier" 2>/dev/null)" = 1 ] || continue
        iface=$dev; break
    done
    if [ -z "$iface" ]; then echo 'Waiting for wired carrier'; sleep 3; continue; fi
    echo "Carrier on $iface; starting persistent DHCP"
    rm -f /run/ps4-ssh.ip /run/ps4-ssh.iface
    udhcpc -f -i "$iface" -s /bin/ps4-dhcp -p /run/ps4-udhcpc.pid -t 4 -T 3 -A 5 -B -x hostname:ps4-recovery &
    dhcp_pid=$!
    ssh_pid=''; mdns_pid=''; active=''
    while kill -0 "$dhcp_pid" 2>/dev/null && [ "$(cat /sys/class/net/"$iface"/carrier 2>/dev/null)" = 1 ]; do
        addr=$(cat /run/ps4-ssh.ip 2>/dev/null)
        if [ "$addr" != "$active" ]; then
            [ -z "$ssh_pid" ] || kill "$ssh_pid" 2>/dev/null
            [ -z "$mdns_pid" ] || kill "$mdns_pid" 2>/dev/null
            [ -z "$ssh_pid" ] || wait "$ssh_pid" 2>/dev/null
            [ -z "$mdns_pid" ] || wait "$mdns_pid" 2>/dev/null
            ssh_pid=''; mdns_pid=''; active=$addr
        fi
        if [ -n "$active" ]; then
            if [ -z "$ssh_pid" ] || ! kill -0 "$ssh_pid" 2>/dev/null; then
                /bin/dropbear -F -B -j -k -p "$active:22" -r /etc/dropbear/host_ed25519 -P /run/dropbear.pid &
                ssh_pid=$!
                echo "Starting SSH on $active:22"
            fi
            # Advertise only after the actual IPv4 SSH listener is ready.
            if kill -0 "$ssh_pid" 2>/dev/null && netstat -lnt 2>/dev/null | awk -v ep="$active:22" '$1 == "tcp" && $4 == ep && $6 == "LISTEN" { found=1 } END { exit !found }'; then
                if [ -z "$mdns_pid" ] || ! kill -0 "$mdns_pid" 2>/dev/null; then
                    /bin/ps4-mdns "$active" &
                    mdns_pid=$!
                    echo "SSH ready at $active:22; announcing ps4-recovery.local"
                fi
            else
                [ -z "$mdns_pid" ] || kill "$mdns_pid" 2>/dev/null
                [ -z "$mdns_pid" ] || wait "$mdns_pid" 2>/dev/null
                mdns_pid=''
            fi
        fi
        sleep 2
    done
    echo 'Carrier lost or DHCP exited; restarting discovery'
    for pid in "$ssh_pid" "$mdns_pid" "$dhcp_pid"; do
        [ -z "$pid" ] || kill "$pid" 2>/dev/null
    done
    for pid in "$ssh_pid" "$mdns_pid" "$dhcp_pid"; do
        [ -z "$pid" ] || wait "$pid" 2>/dev/null
    done
    interface=$iface /bin/ps4-dhcp deconfig
    sleep 3
done
'''
# Small IPv4 hostname responder: A/ANY for ps4-recovery.local only.
MDNS = r'''#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <strings.h>
#include <errno.h>
static const unsigned char name[]={12,'p','s','4','-','r','e','c','o','v','e','r','y',5,'l','o','c','a','l',0};
static unsigned get16(const unsigned char *p){return ((unsigned)p[0]<<8)|p[1];}
static void put16(unsigned char *p,unsigned n){p[0]=n>>8;p[1]=n;}
static int send_answer(int s, struct sockaddr_in *dst, struct in_addr ip, unsigned id, int legacy, unsigned qtype){
    unsigned char b[128]={0}; size_t n=12;
    put16(b,id);put16(b+2,0x8400);put16(b+6,1);
    if(legacy){put16(b+4,1);memcpy(b+n,name,sizeof(name));n+=sizeof(name);put16(b+n,qtype);put16(b+n+2,1);n+=4;}
    memcpy(b+n,name,sizeof(name));n+=sizeof(name);
    put16(b+n,1);put16(b+n+2,legacy?1:0x8001);n+=4;
    b[n+3]=legacy?10:120;n+=4;put16(b+n,4);n+=2;memcpy(b+n,&ip,4);n+=4;
    return sendto(s,b,n,0,(struct sockaddr*)dst,sizeof(*dst))<0?-1:0;
}
int main(int argc,char **argv){
    struct in_addr ip; if(argc!=2||inet_pton(AF_INET,argv[1],&ip)!=1)return 2;
    int s=socket(AF_INET,SOCK_DGRAM,0),one=1; unsigned char ttl=255,loop=1;
    if(s<0){perror("mdns socket");return 1;}
    struct sockaddr_in bindaddr={.sin_family=AF_INET,.sin_port=htons(5353),.sin_addr.s_addr=htonl(INADDR_ANY)};
    struct sockaddr_in group={.sin_family=AF_INET,.sin_port=htons(5353)};
    inet_pton(AF_INET,"224.0.0.251",&group.sin_addr);
    struct ip_mreq req={.imr_multiaddr=group.sin_addr,.imr_interface=ip};
    if(setsockopt(s,SOL_SOCKET,SO_REUSEADDR,&one,sizeof(one))<0||bind(s,(struct sockaddr*)&bindaddr,sizeof(bindaddr))<0||setsockopt(s,IPPROTO_IP,IP_ADD_MEMBERSHIP,&req,sizeof(req))<0||setsockopt(s,IPPROTO_IP,IP_MULTICAST_IF,&ip,sizeof(ip))<0||setsockopt(s,IPPROTO_IP,IP_MULTICAST_TTL,&ttl,sizeof(ttl))<0){perror("mdns setup");return 1;}
    setsockopt(s,IPPROTO_IP,IP_MULTICAST_LOOP,&loop,sizeof(loop));
    setsockopt(s,IPPROTO_IP,IP_TTL,&(int){255},sizeof(int));
    send_answer(s,&group,ip,0,0,1);
    fprintf(stderr,"mDNS: ps4-recovery.local -> %s\n",argv[1]);
    for(;;){unsigned char b[1500];struct sockaddr_in from;socklen_t fl=sizeof(from);ssize_t z=recvfrom(s,b,sizeof(b),0,(struct sockaddr*)&from,&fl);
        if(z<0){if(errno==EINTR)continue;perror("mdns recv");return 1;}
        if(z<12||(get16(b+2)&0xf800))continue;
        size_t n=12;unsigned count=get16(b+4);
        for(unsigned i=0;i<count;i++){
            size_t start=n;int compressed=0;
            while(n<(size_t)z && b[n]){unsigned l=b[n++];if((l&0xc0)==0xc0){if(n>=(size_t)z){n=(size_t)z;break;}n++;compressed=1;break;}if(l>63||n+l>(size_t)z){n=(size_t)z;break;}n+=l;}
            if(!compressed)n++;
            if(n+4>(size_t)z)break;
            unsigned type=get16(b+n),cls=get16(b+n+2);int legacy=ntohs(from.sin_port)!=5353;
            if(!compressed && n-start==sizeof(name) && !strncasecmp((char*)b+start,(const char*)name,sizeof(name)) && (type==1||type==255) && (cls&0x7fff)==1){
                struct sockaddr_in *dst=(legacy||(cls&0x8000))?&from:&group;
                send_answer(s,dst,ip,legacy?get16(b):0,legacy,type);break;
            }n+=4;
        }
    }
}
'''

def parse_newc(raw):
    entries={}; pos=0
    while pos+110<=len(raw):
        if raw[pos:pos+6]!=b'070701': raise ValueError('Invalid newc header')
        f=[int(raw[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
        size,ns=f[6],f[11]; end=pos+110+ns
        if ns<1 or end>len(raw) or raw[end-1]!=0: raise ValueError('Invalid name')
        name=raw[pos+110:end-1].decode(); start=(end+3)&~3; pos=(start+size+3)&~3
        if pos>len(raw): raise ValueError('Truncated archive')
        if name=='TRAILER!!!': return entries
        if name in entries: raise ValueError('Duplicate archive entry: '+name)
        entries[name]=(f[1],raw[start:start+size],f[9],f[10])
    raise ValueError('Missing archive trailer')

def newc(entries):
    raw=bytearray()
    for ino,(name,(mode,data,major,minor)) in enumerate([*entries.items(),('TRAILER!!!',(0,b'',0,0))],1):
        n=name.encode()+b'\0'; f=(ino,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,major,minor,len(n),0)
        raw.extend(b'070701'+''.join(f'{x:08x}' for x in f).encode()+n);raw.extend(b'\0'*(-len(raw)%4));raw.extend(data);raw.extend(b'\0'*(-len(raw)%4))
    raw.extend(b'\0'*(-len(raw)%512));return bytes(raw)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base',type=pathlib.Path,help='Existing SSH-enabled initramfs, not the original non-SSH archive');p.add_argument('output',type=pathlib.Path);a=p.parse_args()
    if a.output.exists():p.error('Output already exists; choose a new filename')
    e=parse_newc(gzip.decompress(a.base.read_bytes()))
    for k in ('bin/dropbear','etc/dropbear/host_ed25519','bin/ps4-report','bin/ps4-ssh-start','bin/ps4-dhcp','bin/busybox','init'):
        if k not in e:p.error('Not the existing SSH ramdisk: missing '+k)
    if b'/bin/ps4-ssh-start &' not in e['init'][1]:p.error('Missing SSH startup hook')
    cc=shutil.which('x86_64-linux-musl-gcc') or shutil.which('musl-gcc') or shutil.which('gcc')
    if not cc:p.error('A static-capable C compiler is required (musl-gcc or gcc)')
    with tempfile.TemporaryDirectory() as t:
        t=pathlib.Path(t);src=t/'mdns.c';exe=t/'mdns';src.write_text(MDNS)
        subprocess.run([cc,'-O2','-static','-march=x86-64','-mtune=btver2','-Wall','-Wextra','-o',str(exe),str(src)],check=True)
        b=exe.read_bytes();off=struct.unpack_from('<Q',b,32)[0];ent,num=struct.unpack_from('<HH',b,54)
        if b[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',b,18)[0]!=62 or any(struct.unpack_from('<I',b,off+i*ent)[0]==3 for i in range(num)):raise ValueError('mDNS binary must be static x86-64 ELF')
        bb=t/'busybox';bb.write_bytes(e['bin/busybox'][1]);bb.chmod(0o755)
        for s in (DHCP,NETWORK):subprocess.run([str(bb),'sh','-n'],input=s.encode(),check=True)
        for name,data in [('bin/ps4-dhcp',DHCP.encode()),('bin/ps4-ssh-start',NETWORK.encode()),('bin/ps4-mdns',b)]:e[name]=(stat.S_IFREG|0o755,data,0,0)
    raw=newc(e)
    if parse_newc(raw)!=e:raise ValueError('Archive verification failed')
    out=gzip.compress(raw,compresslevel=9,mtime=0)
    with a.output.open('xb') as f:f.write(out)
    a.output.chmod(0o600)
    print(f'Created {a.output.resolve()} ({len(out)} bytes)\nSHA256 {hashlib.sha256(out).hexdigest()}')
    print('DHCP with persistent retry/renewal; IPv4 mDNS ps4-recovery.local; SSH root port 22. No hardcoded IP or gateway.')
    print('WARNING: passwordless root SSH preserved; use only on trusted isolated LAN. Existing host key preserved.')
if __name__=='__main__':main()
