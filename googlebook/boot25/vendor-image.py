#!/usr/bin/env python3
"""Snapshot and replace ONLY the custom external GBRUNCH GBVENDOR partition. Explicit write/rollback."""
import argparse, hashlib, json, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path
from boot21_reference import sha,check,FILES
from stage_graphics import OLD,PROP_HASHES,CAM,camera,props,validate_elf
PARTUUID='4ab7c002-7400-4bab-b412-43cbd52b9fb1'
LABEL='GBVENDOR';CHUNK=8*1024*1024

def run(*cmd):print('+',' '.join(map(str,cmd)),flush=True);subprocess.run(list(map(str,cmd)),check=True)
def out(*cmd):return subprocess.check_output(list(map(str,cmd)),text=True).strip()
def root():check(os.geteuid()==0,'This operation requires sudo')
def device():
 p=Path('/dev/disk/by-partuuid')/PARTUUID;check(p.exists(),'Connect the PS4 external Android USB disk (GBVENDOR)');d=p.resolve();check(d.is_block_device(),'Not a block device');check(out('lsblk','-dn','-o','TYPE',d)=='part','Not a partition');check(out('lsblk','-dn','-o','PARTLABEL',d)==LABEL,'Wrong partition label');check(out('lsblk','-dn','-o','PARTUUID',d).lower()==PARTUUID,'Wrong PARTUUID');parent=out('lsblk','-dn','-o','PKNAME',d);check(parent and '/' not in parent,'Cannot resolve parent');check(out('lsblk','-dn','-o','TRAN','/dev/'+parent)=='usb','Refusing non-USB disk');check(not out('lsblk','-dn','-o','MOUNTPOINTS',d),'GBVENDOR is mounted; unmount first');holders=Path('/sys/class/block')/d.name/'holders';check(holders.is_dir() and not list(holders.iterdir()),'GBVENDOR has active holders');size=int(out('blockdev','--getsize64',d));check(size>32*1024*1024,'Unexpected partition size');return d,size

def hash_range(p,n):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while n:
   b=f.read(min(n,CHUNK));check(bool(b),'Short read '+str(p));h.update(b);n-=len(b)
 return h.hexdigest()

def copy_range(src,dst,n,exclusive=False):
 with src.open('rb') as i, dst.open('xb' if exclusive else 'r+b') as o:
  while n:
   b=i.read(min(n,CHUNK));check(bool(b),'Short read');o.write(b);n-=len(b)
  o.flush();os.fsync(o.fileno())

def attributes(p):
 s=p.lstat();return (s.st_mode,s.st_uid,s.st_gid,{x:os.getxattr(p,x,follow_symlinks=False) for x in os.listxattr(p,follow_symlinks=False)})

def metadata_diff(x,y):
 a,b=attributes(x),attributes(y)
 fields=('mode','uid','gid','xattrs')
 differences=[]
 for i,k in enumerate(fields):
  if a[i]==b[i]:continue
  # Linux VFS ignores symlink permission bits; EROFS can store non-0777
  # modes that the host filesystem cannot reproduce. Compare the type,
  # target, owner and xattrs independently; never relax regular-file modes.
  if k=='mode' and stat.S_ISLNK(a[i]) and stat.S_ISLNK(b[i]):continue
  if k=='mode':differences.append(f'mode source={a[i]:#o} copy={b[i]:#o}')
  elif k=='xattrs':
   for attr in sorted(a[i].keys()|b[i].keys()):
    if a[i].get(attr)!=b[i].get(attr):differences.append(f'{attr}: source={a[i].get(attr)!r} copy={b[i].get(attr)!r}')
  else:differences.append(f'{k} source={a[i]} copy={b[i]}')
 return '; '.join(differences)

def tree_pairs(a,b):
 paths=[Path('.'),*(x.relative_to(a) for x in a.rglob('*'))];other={Path('.'),*(x.relative_to(b) for x in b.rglob('*'))};check(set(paths)==other,'Copied tree differs in paths');
 for n in paths:
  x=a/n;y=b/n;check(stat.S_IFMT(x.lstat().st_mode)==stat.S_IFMT(y.lstat().st_mode),'File type changed: '+str(n))
  if x.is_symlink():check(os.readlink(x)==os.readlink(y),'Symlink changed: '+str(n))
  elif x.is_file():check(sha(x)==sha(y),'Contents changed: '+str(n))
  elif stat.S_ISCHR(x.lstat().st_mode) or stat.S_ISBLK(x.lstat().st_mode):check(x.lstat().st_rdev==y.lstat().st_rdev,'Device number changed: '+str(n))
  yield n,x,y

def compare_tree(a,b):
 count=0
 for n,x,y in tree_pairs(a,b):
  diff=metadata_diff(x,y);check(not diff,'Metadata mismatch: '+str(n)+'; '+diff);count+=1
 return count

def repair_copy_metadata(a,b):
 # Only repair a local copy after validating EVERY path, type, symlink and regular-file hash.
 pairs=list(tree_pairs(a,b));changed=0
 for n,x,y in pairs:
  diff=metadata_diff(x,y)
  if not diff:continue
  print('Repair copied metadata:',n,diff,flush=True)
  sm,uid,gid,attrs=attributes(x);dm,du,dg,old=attributes(y)
  try:
   if (uid,gid)!=(du,dg):os.chown(y,uid,gid,follow_symlinks=False)
   if sm!=dm and not x.is_symlink():
    os.chmod(y,stat.S_IMODE(sm),follow_symlinks=False)
   # chown/chmod may change ACLs or capabilities, so refresh the destination attributes.
   old=attributes(y)[3]
   for key in sorted(old.keys()-attrs.keys()):os.removexattr(y,key,follow_symlinks=False)
   for key,val in attrs.items():
    if old.get(key)!=val:os.setxattr(y,key,val,follow_symlinks=False)
  except OSError as e:raise RuntimeError(f'Cannot preserve {n}: {diff}; {e}. Host filesystem or LSM may not support this metadata. No disk write.') from e
  diff=metadata_diff(x,y);check(not diff,'Metadata repair incomplete: '+str(n)+'; '+diff);changed+=1
 print('Local metadata repaired:',changed,'entries',flush=True)
 return compare_tree(a,b)

def snapshot(w,resume=False):
 root();d,size=device();backup=w/'GBVENDOR-original.erofs';tree=w/'vendor-stock'
 if resume:
  check(w.is_dir() and not (w/'snapshot.json').exists(),'Expected incomplete snapshot without snapshot.json')
  check(backup.is_file() and not backup.is_symlink() and backup.stat().st_size==size,'Incomplete/missing backup; use a new workspace')
  check(tree.is_dir() and not tree.is_symlink(),'Missing stock tree; use a new workspace')
  print('Resuming existing snapshot:',w,flush=True)
 else:
  check(not w.exists(),'Choose a new snapshot path or use snapshot --resume');w.mkdir(parents=True)
  print('Read-only snapshot:',d,'bytes',size,flush=True);copy_range(d,backup,size,True);tree.mkdir()
 h=sha(backup);check(hash_range(d,size)==h,'Backup readback mismatch; refusing resume');print('Verified original backup SHA256:',h,flush=True)
 with tempfile.TemporaryDirectory(prefix='gb25-vendor-') as t:
  m=Path(t);run('mount','-t','erofs','-o','ro,nosuid,nodev,noexec',d,m)
  try:
   check(sha(m/'build.prop') in PROP_HASHES,'Unexpected Ruby build');check(all(sha(m/n)==x for n,x in OLD.items()),'Unexpected stock graphics libraries')
   if not resume:run('cp','-a','--preserve=all',str(m)+'/.',tree)
   count=repair_copy_metadata(m,tree)
  finally:run('umount',m)
 check(os.getxattr(tree/'lib64/libminigbm_gralloc.so','security.selinux').rstrip(b'\0')==b'u:object_r:same_process_hal_file:s0','Missing stock SP-HAL label');(w/'snapshot.json').write_text(json.dumps({'partuuid':PARTUUID,'size':size,'backup_sha256':h,'files_verified':count,'metadata_policy':'Exact type, target, uid, gid, xattrs, and non-symlink mode; symlink permission bits normalized'},indent=2)+'\n');backup.chmod(0o444)
 if 'SUDO_UID' in os.environ:os.chown(w,int(os.environ['SUDO_UID']),int(os.environ['SUDO_GID']))
 print('Snapshot complete; no disk writes:',w)

def load_snapshot(w):
 m=json.loads((w/'snapshot.json').read_text());b=w/'GBVENDOR-original.erofs';check(m['partuuid']==PARTUUID and b.is_file() and b.stat().st_size==m['size'] and sha(b)==m['backup_sha256'],'Invalid snapshot/backup');return m,b

def copy_label(ref,dst):
 st=ref.stat();os.chown(dst,st.st_uid,st.st_gid);os.chmod(dst,stat.S_IMODE(st.st_mode));label=os.getxattr(ref,'security.selinux');os.setxattr(dst,'security.selinux',label);check(os.getxattr(dst,'security.selinux')==label,'SELinux label copy failed')

def safe_dest(tree,name):
 n=Path(name);check(not n.is_absolute() and '..' not in n.parts and str(n)==name,'Invalid relative path '+name);d=tree/n;check(d.resolve().is_relative_to(tree.resolve()) and not any(p.is_symlink() for p in [d,*d.parents] if p!=tree.parent),'Symlink target '+name);return d

def compress_fit(tmp,tree,limit):
 # Keep the existing kernel's LZ4 compression; all these features predate 6.18.
 attempts=[(65536,'fragments,dedupe,ztailpacking'),(262144,'fragments,dedupe,ztailpacking'),(1048576,'fragments,dedupe,ztailpacking')]
 results=[]
 for cluster,features in attempts:
  check(not tmp.exists(),'Unexpected temporary image')
  options=['-zlz4hc,12',f'-C{cluster}',f'-E{features}']
  try:
   run('mkfs.erofs',*options,'--mount-point=/vendor',tmp,tree)
  except subprocess.CalledProcessError as e:
   results.append(f'{cluster}: mkfs exit {e.returncode}')
   if tmp.exists():tmp.unlink()
   continue
  size=tmp.stat().st_size
  print(f'Compression cluster={cluster}: {size} bytes / {limit} bytes',flush=True)
  if 0<size<=limit:return options
  results.append(f'{cluster}: {size} bytes')
  tmp.unlink()
 raise RuntimeError('No LZ4HC candidate fits: '+ '; '.join(results)+'. No disk write. Preserve all staged files; do not truncate.')

def make_image(w,candidate,disable_camera):
 root();m,b=load_snapshot(w);stock=w/'vendor-stock';check(sha(stock/'build.prop') in PROP_HASHES,'Stock tree modified');manifest=json.loads((candidate/'manifest.json').read_text());check(manifest['format']=='GB01-BOOT25' and manifest['stock']==OLD and manifest['backend'] in ('native','linear'),'Invalid candidate manifest');files=manifest['files'];check('build.prop' in files and set(OLD)<=set(files),'Incomplete candidate');
 for n,h in files.items():
  p=safe_dest(candidate,n);check(p.is_file() and sha(p)==h['sha256'],'Candidate changed: '+n)
  check(n in OLD or n=='build.prop' or n=='etc/libdrm/amdgpu.ids' or (n.startswith('lib64/') and re.fullmatch(r'(?:lib(?:EGL_mesa|GLESv1_CM_mesa|GLESv2_mesa|gallium_dri|gbm_mesa)\.so|vulkan\.(?:radeon|radv)\.so)(?:\.\d+)*|dri_gbm\.so',Path(n).name)),'Unexpected candidate path: '+n)
  if n.startswith('lib64/'):validate_elf(p)
 dest=w/('GBVENDOR-boot25-'+manifest['backend']+('-nocam' if disable_camera else '')+'.erofs');check(not dest.exists(),'Image exists');tree=w/('vendor-stage-'+manifest['backend']+('-nocam' if disable_camera else ''));check(not tree.exists(),'Stage exists; inspect/remove only candidate stage before retry');tree.mkdir();run('cp','-a','--preserve=all',str(stock)+'/.',tree);repair_copy_metadata(stock,tree)
 ref=tree/'lib64/libminigbm_gralloc.so';dirref=tree/'lib64';fc=tree/'etc/selinux/vendor_file_contexts';append=[];linked={}
 for n in files:
  d=safe_dest(tree,n);p=candidate/n
  if n=='build.prop':
   d.write_bytes(p.read_bytes());continue
  # Create new directories with existing vendor directory label/mode; keep stock labels on overwritten files.
  for q in reversed(d.parents):
   if q==tree or not q.is_relative_to(tree):continue
   if not q.exists():q.mkdir();copy_label(dirref if q.is_relative_to(tree/'lib64') else tree/'etc',q)
  if d.exists():check(d.is_file() and not d.is_symlink(),'Unexpected existing path');d.write_bytes(p.read_bytes())
  else:
   key=(d.parent,files[n]['sha256'])
   if n.startswith('lib64/') and key in linked:os.link(linked[key],d)
   else:
    d.write_bytes(p.read_bytes());copy_label(ref if n.startswith('lib64/') else tree/'build.prop',d)
    if n.startswith('lib64/'):linked[key]=d
   if n.startswith('lib64/'):
    pattern=re.escape('/vendor/'+n);existing=fc.read_text();
    if not any(l.split() and l.split()[0]==pattern for l in existing.splitlines()):append.append(pattern+'    u:object_r:same_process_hal_file:s0')
 if append:
  with fc.open('a') as f:f.write('\n# BOOT25 locally built graphics HAL files\n'+'\n'.join(append)+'\n')
 if disable_camera:
  for n,h in CAM.items():p=tree/n;check(sha(p)==h,'Camera service definition differs');p.write_text(camera(p.read_text()))
 # Remove the replaced Intel Vulkan driver only if no static vendor dependency names it.
 old=tree/'lib64/hw/vulkan.intel.so';check(old.is_file(),'Stock Intel Vulkan HAL absent')
 from stage_graphics import vendor_elfs,dyn
 for p in vendor_elfs(tree):
  if p==old:continue
  try:deps,_=dyn(p)
  except subprocess.CalledProcessError:continue
  check('vulkan.intel.so' not in deps,'Stock consumer needs Intel Vulkan library: '+str(p))
 old.unlink()
 # No new compression type: ACK has LZ4 EROFS, not ZSTD/LZMA.
 tmp=dest.with_suffix('.tmp');check(not tmp.exists(),'Partial image exists');compression=compress_fit(tmp,tree,m['size']);run('fsck.erofs',tmp)
 # Mount built image read-only and verify full content and metadata, including all security labels.
 with tempfile.TemporaryDirectory(prefix='gb25-check-') as t:
  p=Path(t);run('mount','-t','erofs','-o','loop,ro,nosuid,nodev,noexec',tmp,p)
  try:count=compare_tree(tree,p)
  finally:run('umount',p)
 tmp.rename(dest);report={'format':'GB01-BOOT25-EROFS','partuuid':PARTUUID,'size':dest.stat().st_size,'sha256':sha(dest),'original_sha256':m['backup_sha256'],'verified_files':count,'metadata_policy':'Exact type, target, uid, gid, xattrs, and non-symlink mode; symlink permission bits normalized','graphics':manifest,'camera_isolation':disable_camera,'compression_options':compression};dest.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n');print('STAGED IMAGE (no disk write):',dest)

def flash(w,img,restore):
 root();m,b=load_snapshot(w);d,size=device();check(size==m['size'],'Partition size changed');
 if restore:src=b;expected=m['backup_sha256'];n=size
 else:
  check(img.is_file() and not img.is_symlink(),'Expected regular candidate image');r=json.loads(img.with_suffix('.json').read_text());check(r['format']=='GB01-BOOT25-EROFS' and r['partuuid']==PARTUUID and r['original_sha256']==m['backup_sha256'],'Candidate belongs to another snapshot');src=img;n=src.stat().st_size;expected=r['sha256'];check(0<n<=size and n==r['size'] and sha(src)==expected,'Image size/hash mismatch');check(hash_range(d,size)==m['backup_sha256'],'Current GBVENDOR differs from stock snapshot; restore first')
 print('WRITE ONLY',d,'PARTUUID',PARTUUID,'bytes',n,flush=True);copy_range(src,d,n);check(hash_range(d,n)==expected,'Readback verification failed; use rollback');run('sync');print('Readback verified',d)

def boot(src,out,backend):
 check(not out.exists(),'Boot destination exists');checks={n.strip():h for h,n in (l.split(maxsplit=1) for l in (src/'SHA256SUMS').read_text().splitlines())};check(all(checks.get(n)==sha(src/n) for n in FILES),'BOOT24 checksum failure');args=(src/'bootargs.txt').read_text().split();check('gb01.build=J7-ISA3-BOOT24' in args and 'jaguar_isa=1' in args,'Expected BOOT24 boot set');check(not any(x.startswith('androidboot.churro.') for x in args),'Unexpected existing Churro properties');out.mkdir(parents=True)
 for n in ('bzImage','initramfs.cpio.gz','vram.txt'):shutil.copy2(src/n,out/n)
 args=[x for x in args if not x.startswith('gb01.build=')]+['gb01.build=J7-ISA3-BOOT25'];
 if backend=='linear':args+=['androidboot.churro.gfx=amd']
 (out/'bootargs.txt').write_text(' '.join(args)+'\n');md=json.loads((src/'GB01.json').read_text());md['boot25']={'kernel':'unchanged BOOT24 #24','graphics_backend':backend,'requires_custom_GBVENDOR_image':True};(out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(out/'SHA256SUMS').write_text(''.join(f'{sha(out/n)}  {n}\n' for n in FILES));print('BOOT25 boot set:',out)

def main():
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
 s=sub.add_parser('snapshot');s.add_argument('--work',type=Path,required=True);s.add_argument('--resume',action='store_true')
 s=sub.add_parser('image');s.add_argument('--work',type=Path,required=True);s.add_argument('--candidate',type=Path,required=True);s.add_argument('--isolate-camera',action='store_true')
 for n in ('apply','rollback'):
  s=sub.add_parser(n);s.add_argument('--work',type=Path,required=True);s.add_argument('--confirm-partuuid',required=True)
  if n=='apply':s.add_argument('--image',type=Path,required=True)
 s=sub.add_parser('boot');s.add_argument('--boot24',type=Path,required=True);s.add_argument('--out',type=Path,required=True);s.add_argument('--backend',choices=['native','linear'],default='native')
 a=p.parse_args()
 if a.cmd=='boot':boot(a.boot24.resolve(),a.out.resolve(),a.backend);return
 w=a.work.resolve()
 if a.cmd=='snapshot':snapshot(w,a.resume)
 elif a.cmd=='image':make_image(w,a.candidate.resolve(),a.isolate_camera)
 else:check(a.confirm_partuuid.lower()==PARTUUID,'Confirmation must match the exact GBVENDOR PARTUUID');flash(w,a.image.resolve() if a.cmd=='apply' else None,a.cmd=='rollback')
if __name__=='__main__':
 try:main()
 except (OSError,RuntimeError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('STOPPED: '+str(e))
