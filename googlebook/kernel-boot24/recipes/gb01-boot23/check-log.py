#!/usr/bin/env python3
import argparse,re,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('log',type=Path);a=p.parse_args();s=a.log.read_text(errors='replace')
checks={'first_init':'init first stage started!', 'system_mount':r'target=/system,type=erofs\)=0: Success','vendor_mount':r'target=/vendor,type=erofs\)=0: Success','selinux_enforcing':'enforcing=1 old_enforcing=0','second_init':'init second stage started!', 'cgroups':'Created cgroup /sys/fs/cgroup/system/uid_0','apex46':'Activated 46 packages','apex_exit':r"Service 'apexd-bootstrap'.*exited with status 0",'linkerconfig':'linkerconfig generated','coldboot':r'Coldboot took','mmap_randomization':'processing action \\(SetMmapRndBits\\)','servicemanager':r"started service 'servicemanager' has pid",'vold':r"started service 'vold' has pid",'zygote':r"started service 'zygote[^']*' has pid",'surfaceflinger':r"started service 'surfaceflinger' has pid",'boot_completed':r'sys\.boot_completed[= :]+1'}
for name,pat in checks.items():
    m=re.search(r'^\[\s*([\d.]+)\].*'+pat,s,re.M);print(f'{name:24} {m[1]+"s" if m else "NOT OBSERVED"}')
for name,pat in [('panic','Kernel panic'),('SIGILL','trap invalid opcode'),('unhandled','jaguar_isa: unhandled'),('module ABI mismatch','section size must match')]:print(f'{name:24} {len(re.findall(pat,s))}')
# Distinguish an executed service from one that stays running, and catch
# Android init's explicit SIGILL notices even when no traps message is logged.
from collections import Counter
for name in ('logd','vendor.graphics.allocator','vendor.hwcomposer-3','surfaceflinger','zygote','zygote_next'):
    events=Counter(re.findall(r"Service '"+re.escape(name)+r"' \(pid \d+\) (received SIG\w+|exited with status \d+)",s))
    starts=len(re.findall(r"started service '"+re.escape(name)+r"' has pid",s))
    print(f'{name:32} starts={starts} exits={dict(events)}')
print('Unhandled encodings:',dict(Counter(re.findall(r'jaguar_isa: unhandled.*?bytes=([0-9a-f]+)',s))))
print('Android init reports SIGILL:',len(re.findall(r'received SIGILL',s)))
