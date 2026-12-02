#!/usr/bin/env python3
"""Synthetic source anchor and OEM transform tests; no actual disk writes."""
import importlib.util
from pathlib import Path
from build import transform, MARK, old, vector_transform, OPTIMIZED
from boot21_reference import config
spec=importlib.util.spec_from_file_location('repair',Path(__file__).with_name('repair-oem.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
base='''#include "jaguar_boot23.h"
'''+old.MARK+'''
static void count_hit(unsigned long ip, int kind) {
 pr_info("jaguar_isa: total=%ld kind=%d comm=%s ip=%#lx\\n",n,kind,current->comm,ip);
}
static bool inner(void) {
\tnbuf = insn_fetch_from_user(regs, buf);
}
'''
checks=0
out=transform(base);assert MARK in out and 'task_tgid_nr(current)' in out and 'jaguar_fast_integer(buf, nbuf, regs)' in out;checks+=1
for bad in (out,base.replace(old.MARK,''),base+base,base.replace('comm=%s ip','comm=%s foo')):
 try:transform(bad)
 except RuntimeError:checks+=1
 else:raise AssertionError('source guard failed')
root=Path(__file__).parent
for n in OPTIMIZED:
 s=(root/n).read_text();v=vector_transform(n,s);assert s!=v;checks+=1
 try:vector_transform(n,v)
 except RuntimeError:checks+=1
 else:raise AssertionError('double vector patch')
c={n:'y' for n in m.EXPECTED.values() if n};c['MAC80211']='y'
s='on post-fs-data\n'+''.join('    insmod '+p+'\n' for p in m.EXPECTED)+'\non init\n    start logd\n'
o=m.transform(s,c);assert o.count('# BOOT24: /')==8 and '# BOOT24: removed empty on post-fs-data' in o and 'on init\n    start logd' in o;checks+=1
s2=s.replace('on post-fs-data\n','on post-fs-data\n    start gbrunch.boot\n');o=m.transform(s2,c);assert o.startswith('on post-fs-data\n    start gbrunch.boot\n');checks+=1
for bad,cfg in [(s.replace('on post-fs-data','on init'),c),(s.replace('    insmod /system/lib/modules/rfkill.ko\n',''),c),(s.replace('    insmod /system/lib/modules/rfkill.ko\n','    insmod /system/lib/modules/rfkill.ko\n'*2),c),(s,dict(c,RFKILL='m')),(s,dict(c,IWLWIFI='y'))]:
 try:m.transform(bad,cfg)
 except RuntimeError:checks+=1
 else:raise AssertionError('OEM guard failed')
print(f'{checks} source-transform and OEM guard checks passed')
