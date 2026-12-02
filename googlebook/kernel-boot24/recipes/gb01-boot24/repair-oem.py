#!/usr/bin/env python3
"""Prepare or explicitly apply the narrow PS4 module fix to custom GBRUNCH only."""
import argparse, os, re, shutil, subprocess, tempfile, stat, difflib
from pathlib import Path
from boot21_reference import config, check, sha
EXPECTED={
 '/system/lib/modules/rfkill.ko':'RFKILL',
 '/system/lib/modules/pps_core.ko':'PPS',
 '/system/lib/modules/ptp.ko':'PTP_1588_CLOCK',
 '/system/lib/modules/libarc4.ko':'CRYPTO_LIB_ARC4',
 '/vendor/lib/modules/cfg80211.ko':'CFG80211',
 '/vendor/lib/modules/iwlwifi.ko':None,
 '/vendor/lib/modules/iwl7000_mac80211.ko':None,
 '/vendor/lib/modules/iwlmvm.ko':None,
}
# Verified against BOOT22 GBRUNCH mount log.
UUID='86352ffa-1644-458f-a61a-ee80580bf2a4'
def transform(s,c):
 for name in set(EXPECTED.values())-{None}:check(c.get(name)=='y','Required built-in missing: CONFIG_'+name)
 check(c.get('MAC80211')=='y','Expected built-in MAC80211')
 check(c.get('IWLWIFI','n')=='n' and c.get('IWLMVM','n')=='n','Intel wireless driver enabled; review before editing')
 lines=s.splitlines(keepends=True); seen=set(); action=''; action_indices=[]
 for i,line in enumerate(lines):
  if line and not line[0].isspace() and not line.startswith('#'):action=line.strip()
  m=re.fullmatch(r'([ \t]+)insmod[ \t]+(\S+)[ \t]*(\r?\n)?',line)
  if not m or m[2] not in EXPECTED:continue
  check(action=='on post-fs-data','Unexpected module directive context: '+action)
  check(m[2] not in seen,'Repeated module directive: '+m[2]);seen.add(m[2]);action_indices.append(i)
  why='ACK built-in CONFIG_'+EXPECTED[m[2]] if EXPECTED[m[2]] else 'Intel-specific driver; PS4 uses its own wireless driver'
  lines[i]=m[1]+'# BOOT24: '+m[2]+' — '+why+(m[3] or '')
 check(seen==set(EXPECTED),'Missing expected directives: '+str(sorted(set(EXPECTED)-seen)))
 # Android init action must have at least one command. Drop just this empty action
 # header if the eight lines were its only commands; leave unrelated actions intact.
 first=action_indices[0]; begin=first-1
 while begin>=0 and (not lines[begin].strip() or lines[begin][0].isspace() or lines[begin].startswith('#')):begin-=1
 end=action_indices[-1]+1
 while end<len(lines) and (not lines[end].strip() or lines[end][0].isspace() or lines[end].startswith('#')):end+=1
 if begin>=0 and lines[begin].strip()=='on post-fs-data' and not any(x.strip() and not x.lstrip().startswith('#') for x in lines[begin+1:end]):
  lines[begin]='# BOOT24: removed empty '+lines[begin]
 return ''.join(lines)
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--rc',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--apply',action='store_true',help='Explicitly update mounted external GBRUNCH, with verified filesystem UUID and backup');a=p.parse_args()
 check(not (a.apply and a.out),'Choose either --apply or --out');rc=a.rc.absolute();check(rc.is_file() and not rc.is_symlink(),'Expected regular init.gbrunch.rc file');orig=rc.read_text();new=transform(orig,config(a.kernel/'.config'))
 print(''.join(difflib.unified_diff(orig.splitlines(True),new.splitlines(True),fromfile=str(rc),tofile='BOOT24/init.gbrunch.rc')),end='')
 if a.out:
  check(not a.out.exists(),'Output exists');a.out.write_text(new);print('Staged:',a.out)
 elif a.apply:
  check(os.geteuid()==0,'--apply requires sudo')
  check(rc.name=='init.gbrunch.rc' and rc.resolve()==rc,'Expected direct, non-symlinked partition-root path')
  source=subprocess.check_output(['findmnt','-rn','-T',str(rc),'-o','SOURCE'],text=True).strip()
  target=subprocess.check_output(['findmnt','-rn','-T',str(rc),'-o','TARGET'],text=True).strip()
  check(Path(target)==rc.parent and source.startswith('/dev/') and Path(source).is_block_device(),'Not a mounted partition root')
  actual=subprocess.check_output(['blkid','-s','UUID','-o','value',source],text=True).strip()
  label=subprocess.check_output(['lsblk','-dn','-o','PARTLABEL',source],text=True).strip()
  check(actual==UUID and label=='GBRUNCH','Not the recorded GBRUNCH partition')
  parent=subprocess.check_output(['lsblk','-dn','-o','PKNAME',source],text=True).strip()
  check(parent and '/' not in parent,'Cannot determine parent disk')
  tran=subprocess.check_output(['lsblk','-dn','-o','TRAN','/dev/'+parent],text=True).strip()
  check(tran=='usb','Refusing to edit non-USB disk')
  backup=rc.with_name('init.gbrunch.rc.boot23-backup');check(not backup.exists(),'Backup already exists; review before retry')
  st=rc.stat();shutil.copy2(rc,backup);os.chown(backup,st.st_uid,st.st_gid);check(sha(backup)==sha(rc),'Backup mismatch')
  fd,name=tempfile.mkstemp(prefix='.boot24-',dir=rc.parent);tmp=Path(name)
  try:
   with os.fdopen(fd,'w') as f:f.write(new);f.flush();os.fsync(f.fileno())
   shutil.copystat(rc,tmp);os.chown(tmp,st.st_uid,st.st_gid);check(tmp.read_text()==new,'Staging mismatch');tmp.replace(rc)
   d=os.open(rc.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)
  finally:tmp.unlink(missing_ok=True)
  print('Applied only to',rc,'; rollback:',backup)
 else:print('Dry run only; no changes')
if __name__=='__main__':
 try:main()
 except (RuntimeError,OSError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
