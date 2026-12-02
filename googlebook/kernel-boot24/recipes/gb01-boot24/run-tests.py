#!/usr/bin/env python3
"""Host regression on the candidate headers; requires AVX2/BMI2/FMA/ADX."""
import subprocess,tempfile,shutil
from pathlib import Path
from build import vector_transform,OPTIMIZED
root=Path(__file__).resolve().parent
flags=set(Path('/proc/cpuinfo').read_text().split('flags',1)[1].split('\n',1)[0].split())
if not {'avx2','bmi2','fma','adx'}<=flags:raise SystemExit('Host lacks required native oracle instructions')
with tempfile.TemporaryDirectory() as t:
 t=Path(t)
 for p in [*root.glob('*.c'),*root.glob('*.h')]:shutil.copy2(p,t/p.name)
 for n in OPTIMIZED:(t/n).write_text(vector_transform(n,(t/n).read_text()))
 for n in ('test_ops','test_extra','test_batch','test_dispatch','test_fma','test_fma_dispatch','test_boot23','test_boot24','test_classify'):
  out=t/n;subprocess.run(['gcc','-O2','-mavx2','-mbmi2','-mfma','-madx',str(t/(n+'.c')),'-o',str(out)],check=True);subprocess.run([str(out)],check=True)
