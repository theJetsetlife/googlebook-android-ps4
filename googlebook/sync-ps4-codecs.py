#!/usr/bin/env python3
"""Restore Strawberry Liverpool/Gladius UVD/VCE on the ACK 6.18.21 codec ABI.
Preview by default. No changes to Strawberry, config, or loader.
"""
import argparse
import difflib
import hashlib
from pathlib import Path
import re

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('ack', type=Path)
p.add_argument('reference', type=Path)
p.add_argument('--apply', action='store_true')
a = p.parse_args()
ack, ref = a.ack.resolve(), a.reference.resolve()
if ack == ref:
    p.error('Separate ACK and read-only Strawberry trees required')
for root, version in ((ack, (6,18,21)), (ref, (7,3,4))):
    s = (root/'Makefile').read_text()
    if tuple(int(re.search(r'^'+k+r'\s*=\s*(\d+)', s, re.M)[1]) for k in ('VERSION','PATCHLEVEL','SUBLEVEL')) != version:
        p.error(f'Incorrect kernel version: {root}')
base = Path('drivers/gpu/drm/amd/amdgpu')
changes = {}

def read(root, f):
    return (root/base/f).read_text()

def replace(s, old, new):
    if new in s:
        return s
    if s.count(old) != 1:
        p.error('Unexpected source anchor: '+repr(old))
    return s.replace(old, new, 1)

def edit(f, old, new):
    before = read(ack, f)
    after = changes.get(f,(before,before))[1]
    changes[f] = before, replace(after, old, new)

def abi(s):
    s = s.replace('amdgpu_hdp_flush(', 'amdgpu_device_flush_hdp(')
    s = s.replace('amdgpu_hdp_invalidate(', 'amdgpu_device_invalidate_hdp(')
    # ACK has the output pointer before the internal job ID.
    s = re.sub(r'AMDGPU_KERNEL_JOB_ID_VCN_RING_TEST,\s*&job\)',
               '&job, AMDGPU_KERNEL_JOB_ID_VCN_RING_TEST)', s)
    return s.replace('amdgpu_fence_driver_force_completion(&adev->uvd.inst[i].ring, NULL)',
                     'amdgpu_fence_driver_force_completion(&adev->uvd.inst[i].ring)')

# These five existing files are codec-specific. Refuse a different ACK preimage;
# do not replace other common AMDGPU infrastructure with Linux 7.3 sources.
preimage = {
    'amdgpu_vce.c':'b573dde362f65fa441c03ff0dabf75bdcead3de4daa42dc16fd13c533c3ea13c',
    'amdgpu_uvd.c':'3ef20c3f9b6110a925843dd39f23dfdcef5a9557d2be309074127f791af5cbd0',
    'amdgpu_vce.h':'0a41de93c8cea082f92ad619b0de845ef3e5b831af9a6eb96f5953d8323b0096',
    'amdgpu_uvd.h':'8a863d7b7f51cf7dbca45e83a04bab36927f4a6cbb376fa60129be11ec4a3f78',
    'uvd_v5_0.c':'9f8f4442883e4bc2bc4c93906e5a19cbb5bf0bb0dae8c7c465cb54d674d02a7e',
}
for f, digest in preimage.items():
    old = read(ack,f)
    new = abi(read(ref,f))
    if f == 'amdgpu_vce.c':
        # Existing ACK VCE v2/v3/v4 callers load firmware in sw_init.
        # Preserve that interface; native PS4 VCE also loads it in early_init.
        new = replace(new, '\tif (!adev->vce.fw)\n\t\treturn -ENOENT;',
            '\tif (!adev->vce.fw) {\n\t\tr = amdgpu_vce_early_init(adev);\n\t\tif (r)\n\t\t\treturn r;\n\t}')
    if old != new and hashlib.sha256(old.encode()).hexdigest() != digest:
        p.error(f'{f}: ACK preimage differs; review local edits')
    changes[f] = old,new

# Original codec implementations and their command translation data.
for f in ('uvd_gladius.c','uvd_gladius.h','vce_liverpool.c','vce_liverpool.h',
          'vce_liverpool_compat.c','vce_liverpool_sps.h','vce_liverpool_vectors.h',
          'vce_gladius.c','vce_gladius.h','vce_gladius_compat.c','vce_gladius_vectors.h'):
    old = read(ack,f) if (ack/base/f).exists() else ''
    new = abi(read(ref,f))
    if old and old != new:
        p.error(f'{f}: existing port differs')
    changes[f] = old,new

# Preserve ACK's embedded hardware fence and job allocation/free ABI.
edit('amdgpu_job.h','struct amdgpu_fence;\n','struct amdgpu_fence;\nstruct vce_liverpool_job;\n')
edit('amdgpu_job.h','\tstruct drm_sched_job    base;\n','\tstruct drm_sched_job    base;\n\tstruct vce_liverpool_job *vce_native;\n')
edit('amdgpu_job.c','#include "amdgpu_xgmi.h"\n','#include "amdgpu_xgmi.h"\n#include "vce_liverpool.h"\n')
edit('amdgpu_job.c','\tint idx, r;\n\n\tif (!drm_dev_enter',
     '\tint idx, r;\n\n\tif (vce_liverpool_job_timeout(job)) {\n\t\tdrm_sched_suspend_timeout(&ring->sched);\n\t\treturn DRM_GPU_SCHED_STAT_ENODEV;\n\t}\n\n\tif (!drm_dev_enter')
edit('amdgpu_job.c','\tstruct amdgpu_job *job = to_amdgpu_job(s_job);\n\n\tdrm_sched_job_cleanup(s_job);',
     '\tstruct amdgpu_job *job = to_amdgpu_job(s_job);\n\n\tvce_liverpool_free_job(job);\n\tdrm_sched_job_cleanup(s_job);')
edit('amdgpu_job.c','void amdgpu_job_free(struct amdgpu_job *job)\n{\n',
     'void amdgpu_job_free(struct amdgpu_job *job)\n{\n\tvce_liverpool_free_job(job);\n')
edit('amdgpu_job.c','\tjob->base.sched = &ring->sched;\n\tr = amdgpu_ib_schedule(ring, job->num_ibs, job->ibs, job, fence);\n\n\tif (r)\n\t\treturn r;\n',
     '\tjob->base.sched = &ring->sched;\n\tif (vce_liverpool_cpu_job(job)) {\n\t\t*fence = dma_fence_get_stub();\n\t\tr = 0;\n\t} else {\n\t\tr = amdgpu_ib_schedule(ring, job->num_ibs, job->ibs, job, fence);\n\t}\n\n\tif (r)\n\t\treturn r;\n\tif (job->vce_native && *fence)\n\t\t*fence = vce_liverpool_complete_job(job, *fence);\n')
edit('amdgpu_job.c','\t\tr = amdgpu_ib_schedule(ring, job->num_ibs, job->ibs, job,\n\t\t\t\t       &fence);',
     '\t\tif (vce_liverpool_cpu_job(job))\n\t\t\tfence = dma_fence_get_stub();\n\t\telse\n\t\t\tr = amdgpu_ib_schedule(ring, job->num_ibs, job->ibs, job,\n\t\t\t\t\t       &fence);')
edit('amdgpu_job.c','\tjob->job_run_counter++;\n\tamdgpu_job_free_resources(job);',
     '\tjob->job_run_counter++;\n\tif (!r && fence && job->vce_native)\n\t\tfence = vce_liverpool_complete_job(job, fence);\n\tamdgpu_job_free_resources(job);')

edit('Makefile','dce_v8_0.o gfx_v7_0.o cik_sdma.o uvd_v4_2.o vce_v2_0.o\n',
     'dce_v8_0.o gfx_v7_0.o cik_sdma.o uvd_v4_2.o vce_v2_0.o \\\n\tvce_liverpool.o vce_liverpool_compat.o vce_gladius.o vce_gladius_compat.o\n')
# UVD helper is referenced by uvd_v5_0 on all builds, same as Strawberry.
edit('Makefile','\tuvd_v5_0.o \\\n','\tuvd_v5_0.o uvd_gladius.o \\\n')
edit('cik.c','#include "uvd_v4_2.h"\n#include "vce_v2_0.h"\n',
     '#include "uvd_v4_2.h"\n#include "uvd_v5_0.h"\n#include "vce_v2_0.h"\n#include "vce_liverpool.h"\n#include "vce_gladius.h"\n')
s = read(ref,'cik.c')
array = s[s.index('static const struct amdgpu_video_codec_info liverpool_video_codecs_encode_array'):s.index('static const struct amdgpu_video_codec_info cik_video_codecs_decode_array')]
edit('cik.c','static const struct amdgpu_video_codec_info cik_video_codecs_decode_array',
     array+'static const struct amdgpu_video_codec_info cik_video_codecs_decode_array')
old = read(ack,'cik.c')
start='static int cik_query_video_codecs('
end='static u32 cik_pcie_rreg('
old_fn = old[old.index(start):old.index(end)]
new_fn = s[s.index(start):s.index(end)]
edit('cik.c',old_fn,new_fn)
# Preserve the exact reference revision gating; never register an unsupported codec.
for chip, extra in (('LIVERPOOL','\t\tif (amdgpu_vce_is_native(adev))\n\t\t\tamdgpu_device_ip_block_add(adev, &uvd_v5_0_ip_block);\n\t\tif (amdgpu_vce_is_native(adev))\n\t\t\tamdgpu_device_ip_block_add(adev, &vce_liverpool_ip_block);\n'),
                    ('GLADIUS','\t\tamdgpu_device_ip_block_add(adev, &uvd_v5_0_ip_block);\n\t\tamdgpu_device_ip_block_add(adev, &vce_gladius_ip_block);\n')):
    current=changes['cik.c'][1]
    start=current.index('\tcase CHIP_'+chip+':', current.index('int cik_set_ip_blocks('))
    end=current.index('\t\tbreak;',start)
    block=current[start:end]
    if extra not in block:
        edit('cik.c',block+'\t\tbreak;',block+extra+'\t\tbreak;')

for f,(old,new) in changes.items():
    if old!=new:
        print(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+str(base/f),tofile='b/'+str(base/f))),end='')
if a.apply:
    for f,(old,new) in changes.items():
        if old!=new: (ack/base/f).write_text(new)
print(f'{sum(x!=y for x,y in changes.values())} changed files; '+('applied' if a.apply else 'preview only'))
