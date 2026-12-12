#!/usr/bin/env python3
"""Build Googlebook BOOT25 PKG inputs offline. Never write a physical disk."""
import argparse, hashlib, importlib.util, json, os, re, shutil, subprocess, tempfile
from pathlib import Path
from boot21_reference import check, sha, config, FILES
spec=importlib.util.spec_from_file_location('vendor_image',Path(__file__).with_name('vendor-image.py'))
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
OEM_GUID='4ab7c001-7400-4bab-b412-43cbd52b9fb1'
OEM_UUID='86352ffa-1644-458f-a61a-ee80580bf2a4'
MODULES={
 '/system/lib/modules/rfkill.ko':'RFKILL',
 '/system/lib/modules/pps_core.ko':'PPS',
 '/system/lib/modules/ptp.ko':'PTP_1588_CLOCK',
 '/system/lib/modules/libarc4.ko':'CRYPTO_LIB_ARC4',
 '/vendor/lib/modules/cfg80211.ko':'CFG80211',
 '/vendor/lib/modules/iwlwifi.ko':None,
 '/vendor/lib/modules/iwl7000_mac80211.ko':None,
 '/vendor/lib/modules/iwlmvm.ko':None,
}
def regular(p):
    check(p.is_file() and not p.is_symlink(),'Expected regular input: '+str(p))
    return p.resolve()
def layout(raw):
    t=json.loads(v.out('sfdisk','--json',raw))['partitiontable']
    check(t['label']=='gpt' and t['unit']=='sectors' and t['sectorsize']==512,'Expected 512-byte GPT raw image')
    parts={};spans=[]
    for p in t['partitions']:
        name=p.get('name','');off=p['start']*512;n=p['size']*512
        check(name and name not in parts and off>=512 and n>0 and off+n<=raw.stat().st_size,'Invalid GPT extent')
        parts[name]=(off,n,p['uuid'].lower());spans.append((off,off+n))
    spans.sort();check(all(a[1]<=b[0] for a,b in zip(spans,spans[1:])),'Overlapping GPT extents')
    check({'GBVENDOR','GBRUNCH','GBLOG','super','boot_a','userdata'}<=parts.keys(),'Incomplete GBRUNCH raw image')
    check(parts['GBVENDOR'][2]==v.PARTUUID and parts['GBRUNCH'][2]==OEM_GUID,'Unexpected compatibility partition UUID')
    return parts
def extent_hash(p,off,n):
    h=hashlib.sha256()
    with p.open('rb') as f:
        f.seek(off)
        while n:
            b=f.read(min(n,v.CHUNK));check(b,'Short read');h.update(b);n-=len(b)
    return h.hexdigest()
def transfer(src,dst,src_off,dst_off,n,create=False):
    with src.open('rb') as i,dst.open('xb' if create else 'r+b') as o:
        i.seek(src_off);o.seek(dst_off)
        while n:
            b=i.read(min(n,v.CHUNK));check(b,'Short read');o.write(b);n-=len(b)
        o.flush();os.fsync(o.fileno())
def own(p):
    if 'SUDO_UID' in os.environ:os.chown(p,int(os.environ['SUDO_UID']),int(os.environ['SUDO_GID']))
def snapshot(raw,w):
    v.root();raw=regular(raw);off,n,_=layout(raw)['GBVENDOR'];check(not w.exists(),'Choose a fresh offline workspace');w.mkdir(parents=True)
    backup=w/'GBVENDOR-original.erofs';tree=w/'vendor-stock';tree.mkdir();transfer(raw,backup,off,0,n,True)
    h=sha(backup);check(h==extent_hash(raw,off,n),'Snapshot readback mismatch')
    with tempfile.TemporaryDirectory(prefix='gb25-offline-') as td:
        m=Path(td);v.run('mount','-t','erofs','-o','loop,ro,nosuid,nodev,noexec',backup,m)
        try:
            check(sha(m/'build.prop') in v.PROP_HASHES and all(sha(m/k)==x for k,x in v.OLD.items()),'Wrong Ruby vendor')
            v.run('cp','-a','--preserve=all',str(m)+'/.',tree);count=v.repair_copy_metadata(m,tree)
        finally:v.run('umount',m)
    check(os.getxattr(tree/'lib64/libminigbm_gralloc.so','security.selinux').rstrip(b'\0')==b'u:object_r:same_process_hal_file:s0','Missing SP-HAL label')
    (w/'snapshot.json').write_text(json.dumps({'partuuid':v.PARTUUID,'size':n,'backup_sha256':h,'files_verified':count,'source':'offline raw'},indent=2)+'\n');backup.chmod(0o444)
    readable=w/'vendor-build';v.run('cp','-a',tree,readable)
    check('SUDO_UID' in os.environ,'Use sudo from a normal build user')
    v.run('chown','-hR',os.environ['SUDO_UID']+':'+os.environ['SUDO_GID'],readable)
    v.run('find',readable,'-type','d','-exec','chmod','u+rwx','{}','+')
    v.run('find',readable,'-type','f','-exec','chmod','u+rw','{}','+')
    own(w);print('Offline snapshot ready:',w)
def module_fix(s,c):
    for k in set(MODULES.values())-{None}|{'MAC80211'}:check(c.get(k)=='y','Missing built-in CONFIG_'+k)
    check(all(c.get(k,'n')=='n' for k in ('IWLWIFI','IWLMVM')),'Intel wireless still enabled')
    lines=s.splitlines(keepends=True);seen=set();action=None;touched=set()
    for i,l in enumerate(lines):
        if l.strip() and not l[0].isspace() and not l.startswith('#'):action=i
        m=re.fullmatch(r'([ \t]+)insmod[ \t]+(\S+)[ \t]*(\r?\n)?',l)
        if not m or m[2] not in MODULES:continue
        check(action is not None and lines[action].strip()=='on post-fs-data' and m[2] not in seen,'Unexpected module action')
        seen.add(m[2]);touched.add(action);why='ACK built-in CONFIG_'+MODULES[m[2]] if MODULES[m[2]] else 'Intel-specific driver; PS4 uses its own wireless driver'
        lines[i]=m[1]+'# BOOT24: '+m[2]+' — '+why+(m[3] or '')
    check(seen==set(MODULES),'Expected all eight stock module directives')
    for i in touched:
        j=i+1
        while j<len(lines) and (not lines[j].strip() or lines[j][0].isspace() or lines[j].startswith('#')):j+=1
        if not any(x.strip() and not x.lstrip().startswith('#') for x in lines[i+1:j]):lines[i]='# BOOT24: removed empty '+lines[i]
    return ''.join(lines)
def assemble(raw,w,boot24,kconfig,out):
    v.root();raw=regular(raw);kconfig=regular(kconfig);parts=layout(raw);m,_=v.load_snapshot(w);off,n,_=parts['GBVENDOR']
    image=regular(w/'GBVENDOR-boot25-native.erofs');report=json.loads(image.with_suffix('.json').read_text())
    check(n==m['size'] and m['backup_sha256']==extent_hash(raw,off,n),'Raw vendor differs from snapshot')
    check(report['format']=='GB01-BOOT25-EROFS' and report['partuuid']==v.PARTUUID and report['original_sha256']==m['backup_sha256'],'Image provenance mismatch')
    check(report['graphics']['backend']=='native' and not report['camera_isolation'],'Expected native BOOT25 candidate')
    check(0<image.stat().st_size<=n and report['size']==image.stat().st_size and report['sha256']==sha(image),'Image size/hash mismatch')
    check(not out.exists(),'Output exists');out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.gb25-pkg-',dir=out.parent) as td:
        t=Path(td);bundle=t/'bundle';bundle.mkdir();seed=bundle/'googlebook.raw';v.boot(boot24,bundle/'boot','native')
        v.run('cp','--reflink=auto','--sparse=always',raw,seed);raw_hash=sha(raw);check(sha(seed)==raw_hash,'Raw clone mismatch')
        transfer(image,seed,0,off,image.stat().st_size);check(extent_hash(seed,off,image.stat().st_size)==report['sha256'],'Vendor write readback mismatch')
        oo,on,_=parts['GBRUNCH'];oem=t/'oem.ext4';transfer(raw,oem,oo,0,on,True)
        check(v.out('blkid','-p','-s','UUID','-o','value',oem)==OEM_UUID,'Unexpected OEM filesystem')
        mount=t/'mount';mount.mkdir();v.run('mount','-t','ext4','-o','loop,rw,nosuid,nodev,noexec',oem,mount)
        try:
            rc=mount/'init.gbrunch.rc';check(rc.is_file() and not rc.is_symlink(),'Missing OEM init')
            new=module_fix(rc.read_text(),config(kconfig));rc.write_text(new);v.run('sync')
        finally:v.run('umount',mount)
        v.run('e2fsck','-fn',oem);transfer(oem,seed,0,oo,on);check(extent_hash(seed,oo,on)==sha(oem),'OEM readback mismatch')
        check(layout(seed)==parts,'Partition table changed');check(seed.stat().st_size==raw.stat().st_size,'Raw image size changed')
        shutil.copy2(kconfig,bundle/'kernel.config');shutil.copy2(image.with_suffix('.json'),bundle/'vendor-image.json')
        manifest={'format':'GB01-BOOT25-PKG-INPUTS','production_ready':False,'original_raw_sha256':raw_hash,'vendor_sha256':report['sha256'],'kernel_config_sha256':sha(kconfig),'kernel_config_note':'Caller must supply config extracted from the BOOT24 kernel','files':{str(p.relative_to(bundle)):sha(p) for p in sorted(bundle.rglob('*')) if p.is_file()}}
        (bundle/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        for p in bundle.rglob('*'):own(p)
        own(bundle);bundle.rename(out)
    print('PKG INPUTS ONLY (not a PS4 PKG):',out)
def self_test():
    c={k:'y' for k in set(MODULES.values())-{None}|{'MAC80211'}}
    s='on post-fs-data\n'+''.join('    insmod '+k+'\n' for k in MODULES)+'on boot\n    start other\n'
    x=module_fix(s,c);assert '    insmod ' not in x and '# BOOT24: removed empty on post-fs-data' in x and x.endswith('on boot\n    start other\n')
    for bad in (s.replace('on post-fs-data','on boot'),s.replace('    insmod '+next(iter(MODULES))+'\n','')):
        try:module_fix(bad,c)
        except RuntimeError:pass
        else:raise AssertionError('Accepted invalid module directives')
    with tempfile.TemporaryDirectory() as t:
        a=Path(t)/'a';b=Path(t)/'b';a.write_bytes(b'abcdefgh');transfer(a,b,2,0,4,True);assert b.read_bytes()==b'cdef' and extent_hash(a,2,4)==sha(b)
    print('PASS: module action, missing directive, incorrect context, extent transfer')
def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True);sub.add_parser('self-test')
    for name in ('snapshot','assemble'):
        a=sub.add_parser(name);a.add_argument('--raw',type=Path,required=True);a.add_argument('--work',type=Path,required=True)
        if name=='assemble':
            for k in ('boot24','kernel-config','out'):a.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    if a.cmd=='self-test':self_test()
    elif a.cmd=='snapshot':snapshot(a.raw,a.work.resolve())
    else:assemble(a.raw,a.work.resolve(),a.boot24.resolve(),a.kernel_config,a.out.resolve())
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('STOPPED: '+str(e))
