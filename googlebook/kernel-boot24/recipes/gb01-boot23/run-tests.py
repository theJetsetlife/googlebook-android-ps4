#!/usr/bin/env python3
"""Host regressions. Requires an AVX2/BMI2/FMA-capable x86-64 host and GCC."""
import subprocess,tempfile,re
from pathlib import Path
root=Path(__file__).resolve().parent
flags=set(Path('/proc/cpuinfo').read_text().split('flags',1)[1].split('\n',1)[0].split())
if not {'avx2','bmi2','fma'}<=flags:raise SystemExit('Host lacks required native oracle instructions')
with tempfile.TemporaryDirectory() as t:
 for n in ('test_ops','test_extra','test_batch','test_dispatch','test_fma','test_fma_dispatch','test_boot23'):
  out=Path(t)/n;subprocess.run(['gcc','-O2','-mavx2','-mbmi2','-mfma',str(root/(n+'.c')),'-o',str(out)],check=True);subprocess.run([str(out)],check=True)
