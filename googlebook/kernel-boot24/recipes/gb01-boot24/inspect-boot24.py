#!/usr/bin/env python3
"""Identify the exact PID/TGID consuming traps and foreground boot milestones."""
import re, argparse, collections
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('log',type=Path);a=p.parse_args();s=a.log.read_text(errors='replace')
for name,pat in [('coldboot',r'Coldboot took'),('logd active',r'logd.auditd: start'),('user0 ready',r"Service 'exec \d+ \(/system/bin/vdc --wait cryptfs init_user0\)' .*exited with status 0"),('art_boot start',r"SVC_EXEC service 'art_boot'"),('art_boot completion',r"Service 'art_boot' .*exited with status 0"),('odsign key done',r"(?:Wait for property 'odsign.key.done=1'|start_waiting_for_property\(\"odsign.key.done\", \"1\"\): already set)"),('allocator starts',r"started service 'vendor.graphics.allocator' has pid"),('composer starts',r"started service '[^']*(?:composer|hwc3)[^']*' has pid"),('surfaceflinger starts',r"started service 'surfaceflinger' has pid"),('zygote starts',r"started service 'zygote[^']*' has pid"),('boot complete',r'sys\.boot_completed[= :]+1')]:
 hits=re.findall(r'^\[\s*([\d.]+)\].*'+pat,s,re.M);print(f'{name:26} {hits[0]+" s; count="+str(len(hits)) if hits else "NOT OBSERVED"}')
services={int(pid):name for name,pid in re.findall(r"started service '([^']+)' has pid (\d+)",s)}
rows=re.findall(r'^\[\s*([\d.]+)\] jaguar_isa: total=(\d+) kind=(\d+) comm=(\S+) pid=(\d+) tgid=(\d+) ip=(0x[0-9a-f]+)',s,re.M)
by=collections.defaultdict(list)
for t,n,k,comm,pid,tgid,ip in rows:by[int(tgid)].append((float(t),int(n),int(k),comm,pid,ip))
for tgid,rr in sorted(by.items(),key=lambda q:-len(q[1]))[:20]:
 print(f'TGID {tgid} ({services.get(tgid,rr[0][3])}): {len(rr)} samples, {rr[0][0]:.3f}–{rr[-1][0]:.3f}s, kinds={dict(collections.Counter(x[2] for x in rr))}')
if not rows:print('No BOOT24 PID/TGID samples found; process attribution unavailable')
else:
 dt=float(rows[-1][0])-float(rows[0][0]);print('Global trap rate:',round((int(rows[-1][1])-int(rows[0][1]))/dt) if dt>0 else 'unavailable','/sec (not a per-process counter)')
for pat in ('Kernel panic','jaguar_isa: unhandled','received SIGILL','section size must match'):
 print(pat+':',s.count(pat))
