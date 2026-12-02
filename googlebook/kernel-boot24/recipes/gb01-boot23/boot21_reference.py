#!/usr/bin/env python3
"""Build #21 from the existing ISA3 kernel configuration and package J7 boot files."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, tempfile, time
from pathlib import Path

# Required interfaces: existing working features plus the demonstrated cpuset fix.
REQUIRED='''CGROUPS CGROUP_SCHED FAIR_GROUP_SCHED CFS_BANDWIDTH CPUSETS CPUSETS_V1 MEMCG CGROUP_CPUACCT CGROUP_PIDS CGROUP_FREEZER CGROUP_BPF UCLAMP_TASK UCLAMP_TASK_GROUP PSI NAMESPACES BPF_SYSCALL BPF_JIT SECCOMP SECCOMP_FILTER ANDROID_BINDER_IPC ANDROID_BINDERFS BLK_DEV_LOOP BLK_DEV_DM DM_VERITY DM_VERITY_FEC DM_CRYPT DM_DEFAULT_KEY DM_USER EXT4_FS EROFS_FS F2FS_FS FS_ENCRYPTION FS_VERITY TMPFS TMPFS_XATTR SECURITY_SELINUX DMA_SHARED_BUFFER DMABUF_HEAPS DMABUF_HEAPS_SYSTEM DRM DRM_AMDGPU DRM_AMDGPU_CIK SYNC_FILE'''.split()
# Select only this scoped set from the local ACK x86 GKI defconfig. No blanket GKI merge.
GKI='''ASHMEM ANON_VMA_NAME USERFAULTFD UID_SYS_STATS ZRAM ZRAM_BACKEND_LZ4 ZRAM_BACKEND_ZSTD ZRAM_BACKEND_LZO ZRAM_WRITEBACK ZRAM_MULTI_COMP ZRAM_ANDROID_IOCTL DM_UEVENT DM_BOW CONFIGFS_FS SW_SYNC UDMABUF TMPFS_QUOTA FANOTIFY FANOTIFY_ACCESS_PERMISSIONS XFRM_INTERFACE INET_DIAG INET_UDP_DIAG INET_DIAG_DESTROY IPV6_ROUTER_PREF IPV6_ROUTE_INFO IPV6_OPTIMISTIC_DAD IPV6_MULTIPLE_TABLES IPV6_SUBTREES IPV6_MROUTE IPV6_MROUTE_MULTIPLE_TABLES NF_CONNTRACK_PROCFS NF_CONNTRACK_EVENTS NF_CT_NETLINK NETFILTER_XTABLES_LEGACY NETFILTER_XTABLES_COMPAT IP_NF_IPTABLES_LEGACY IP6_NF_IPTABLES_LEGACY IP_NF_FILTER IP_NF_TARGET_REJECT IP_NF_NAT IP_NF_TARGET_MASQUERADE IP_NF_MANGLE IP_NF_RAW IP_NF_SECURITY IP6_NF_FILTER IP6_NF_TARGET_REJECT IP6_NF_MANGLE IP6_NF_RAW NETFILTER_XT_TARGET_CLASSIFY NETFILTER_XT_TARGET_CONNMARK NETFILTER_XT_TARGET_DSCP NETFILTER_XT_TARGET_IDLETIMER NETFILTER_XT_TARGET_LOG NETFILTER_XT_TARGET_MARK NETFILTER_XT_TARGET_NFQUEUE NETFILTER_XT_TARGET_NOTRACK NETFILTER_XT_TARGET_TEE NETFILTER_XT_TARGET_TPROXY NETFILTER_XT_TARGET_TRACE NETFILTER_XT_MATCH_BPF NETFILTER_XT_MATCH_COMMENT NETFILTER_XT_MATCH_CONNBYTES NETFILTER_XT_MATCH_CONNLIMIT NETFILTER_XT_MATCH_CONNMARK NETFILTER_XT_MATCH_DSCP NETFILTER_XT_MATCH_ESP NETFILTER_XT_MATCH_HASHLIMIT NETFILTER_XT_MATCH_HELPER NETFILTER_XT_MATCH_IPRANGE NETFILTER_XT_MATCH_LENGTH NETFILTER_XT_MATCH_LIMIT NETFILTER_XT_MATCH_MAC NETFILTER_XT_MATCH_MARK NETFILTER_XT_MATCH_MULTIPORT NETFILTER_XT_MATCH_OWNER NETFILTER_XT_MATCH_PKTTYPE NETFILTER_XT_MATCH_QUOTA NETFILTER_XT_MATCH_QUOTA2 NETFILTER_XT_MATCH_QUOTA2_LOG NETFILTER_XT_MATCH_SOCKET NETFILTER_XT_MATCH_STATISTIC NETFILTER_XT_MATCH_STRING NETFILTER_XT_MATCH_TIME NETFILTER_XT_MATCH_U32 NET_SCH_INGRESS NET_CLS_BPF NET_CLS_BASIC NET_CLS_FW NET_CLS_U32 NET_CLS_MATCHALL NET_ACT_BPF NET_ACT_GACT NET_ACT_MIRRED NET_ACT_SKBEDIT NET_ACT_POLICE DUMMY IFB VETH'''.split()
FILES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
BASE='0887369d9e7c76ac22a8237fee0f5784f6f5a316c3928c7b1c440999a4e9de9c'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def config(p):
    d={}
    for l in p.read_text().splitlines():
        m=re.fullmatch(r'CONFIG_(\w+)=(.*)',l)
        if m:d[m[1]]=m[2]
        m=re.fullmatch(r'# CONFIG_(\w+) is not set',l)
        if m:d[m[1]]='n'
    return d
def check(v,m):
    if not v:raise RuntimeError(m)
def run(args,cwd):
    print('+',' '.join(map(str,args)),flush=True);subprocess.run(list(map(str,args)),cwd=cwd,check=True)
def validate_boot(p):
    checks={n.strip():h for h,n in (l.split(maxsplit=1) for l in (p/'SHA256SUMS').read_text().splitlines())}
    for n in FILES:check(checks.get(n)==sha(p/n),'Checksum mismatch: '+n)
    args=(p/'bootargs.txt').read_text().split()
    check('rdinit=/gb01-probe/entry-j7' in args and 'gb01.build=J7' in args,'Use original J7 boot set as source')
    check(sha(p/'bzImage')==BASE,'Expected #17 kernel in original J7 set')
    return args

def package(src,kernel,out,report):
    args=validate_boot(src); k=kernel.read_bytes()
    check(len(k)>=0x264 and k[0x1fe:0x200]==b'\x55\xaa' and k[0x202:0x206]==b'HdrS' and k[0x236]&1,'Invalid x86-64 bzImage')
    check(len(k)<=128*1024*1024 and sha(kernel)!=BASE,'Invalid kernel size or old image')
    cmd=' '.join([x for x in args if not x.startswith(('gb01.build=','jaguar_isa='))]+['gb01.build=J7-ISA3-BOOT21','jaguar_isa=1'])
    check(len(cmd.encode())<min(4096,struct.unpack_from('<I',k,0x238)[0]),'Kernel command line too long')
    md=json.loads((src/'GB01.json').read_text()); md['bootchain_v1']={'kernel_sha256':sha(kernel),'build':21,'isa':'v3','config':report}
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.boot21-',dir=out.parent) as tmp:
        t=Path(tmp)/'boot';t.mkdir();shutil.copy2(kernel,t/'bzImage');(t/'bootargs.txt').write_text(cmd+'\n');(t/'GB01.json').write_text(json.dumps(md,indent=2)+'\n')
        for n in ('initramfs.cpio.gz','vram.txt'):shutil.copy2(src/n,t/n)
        (t/'SHA256SUMS').write_text(''.join(f'{sha(t/n)}  {n}\n' for n in FILES));t.rename(out)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--boot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--jobs',type=int,default=os.cpu_count() or 1);p.add_argument('--config-only',action='store_true');a=p.parse_args();root=a.kernel.resolve();src=a.boot.resolve();out=a.out.resolve();cfg=root/'.config';gki=root/'arch/x86/configs/gki_defconfig';sc=root/'scripts/config';
    check(a.jobs>0,'Jobs must be positive');check(not out.exists(),'Choose new output directory');validate_boot(src)
    check(all(x.is_file() for x in (cfg,gki,sc,root/'Makefile')),'Incomplete kernel source/config')
    isa=root/'arch/x86/kernel/fpu/isa_emu.c';check(isa.is_file() and 'jaguar_isa' in isa.read_text(),'Expected installed Jaguar ISA kernel source')
    # Check the v3 header from the actual package, not the name of the build directory.
    for n,expected in {'jaguar_ext.h': 'c2eef1e93c7e7fccfd408d896fccb4ecebc037dc51ce0b13fb22143450859943', 'jaguar_more.h': 'e731838db4dd27f0994e68fbf09f860bbc574cd0aadfe5e1e888aaa1e460264b', 'jaguar_ops.h': 'c474a8527a60990d55d6dcd3ebc41761d6e2d7376b4f88ab29f9460a86b57a95'}.items():
        x=root/'arch/x86/kernel/fpu'/n;check(x.is_file() and sha(x)==expected,'Missing or changed ISA v3 header: '+n)
    original=config(cfg); stock=config(gki); backup=root/('.gb01-boot21-backup-'+str(time.time_ns()));backup.mkdir();shutil.copy2(cfg,backup/'config')
    oldkernel=root/'arch/x86/boot/bzImage'
    if oldkernel.is_file():shutil.copy2(oldkernel,backup/'bzImage')
    print('Rollback:',backup,flush=True)
    selected={s:'y' for s in REQUIRED};selected.update({s:'y' for s in GKI if stock.get(s) in ('y','m')});selected.update({s:'y' for s in ('ZRAM','CONFIGFS_FS','DM_UEVENT','ANON_VMA_NAME','UID_SYS_STATS') if s in original});selected['BLK_DEV_LOOP_MIN_COUNT']=str(max(16,int(original.get('BLK_DEV_LOOP_MIN_COUNT','8'))))
    # Promote networking match modules explicitly needed by Android netd, where stock requests them.
    for s in ('NETFILTER_XT_MARK','NETFILTER_XT_MATCH_ADDRTYPE','NF_REJECT_IPV6','NF_LOG_IPV6'):
        if stock.get(s) in ('y','m') or original.get(s)=='m':selected[s]='y'
    # Preserve the previous source and all unselected config choices. olddefconfig resolves dependencies.
    try:
        args=[sc,'--file',cfg]
        for s,v in sorted(selected.items()):args.extend(['--enable',s] if v=='y' else ['--set-val',s,v])
        run(args,root);run(['make','LLVM=1','olddefconfig'],root)
        final=config(cfg);missing={s:final.get(s,'absent') for s in REQUIRED if final.get(s)!='y'}
        optional_missing={s:{'requested':v,'resolved':final.get(s,'absent')} for s,v in selected.items() if s not in REQUIRED and final.get(s)!=v}
        changed={s:[original.get(s,'absent'),final.get(s,'absent')] for s in sorted(original.keys()|final.keys()) if original.get(s,'absent')!=final.get(s,'absent')}
        report={'required_missing':missing,'optional_unresolved':optional_missing,'changes':changed,'config_sha256':sha(cfg),'gki_sha256':sha(gki)}
        (backup/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
        check(not missing,'Mandatory features unresolved; inspect '+str(backup/'report.json'))
        # Detect unintended loss of a built-in feature, including PS4 hardware and security.
        lost=[s for s,v in original.items() if v=='y' and final.get(s)!='y'];check(not lost,'Previously built-in features lost: '+', '.join(lost))
        if a.config_only:print('Config prepared; no build requested');return
        run(['make','LLVM=1',f'-j{a.jobs}','KBUILD_BUILD_VERSION=21','bzImage'],root)
        # Validate embedded config, not merely the input .config.
        raw=subprocess.check_output([root/'scripts/extract-ikconfig',oldkernel],cwd=root)
        (backup/'built.config').write_bytes(raw);built=config(backup/'built.config');check(all(built.get(s)=='y' for s in REQUIRED),'Built kernel lacks a required feature')
        check(all(built.get(s)==v for s,v in final.items()),'Embedded configuration differs from resolved configuration')
        package(src,oldkernel,out,report);print('BOOT21 READY:',out,flush=True)
    except BaseException:
        shutil.copy2(backup/'config',cfg)
        if (backup/'bzImage').is_file():shutil.copy2(backup/'bzImage',oldkernel)
        print('Restored saved configuration and previous bzImage.',flush=True);raise
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
