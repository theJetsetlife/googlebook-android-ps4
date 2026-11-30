#!/usr/bin/env python3
"""Generate experimental GPU patches 0005-0008 from pinned local source archives.
The selected reference diff groups require compiler and semantic review.
Hardware video blocks are deliberately excluded from the first PS4 GPU build.
Apply the separately committed 0009 compatibility patch after this series.
"""
import argparse,difflib,hashlib,pathlib,re,subprocess,tarfile,tempfile
ACK='3b0df1d2670a250c2e9bb1b4373a33317e299cefa0c9751c48d1c22cd894c1b5'
REF='1907c294af846ccf34197ad6e944734c524362d2c8a90879ff508ba69ab19629'
G='drivers/gpu/drm/amd/amdgpu/'
CORE='cik.c gfx_v7_0.c gmc_v7_0.c cik_sdma.c amdgpu_object.c amdgpu_ucode.c amdgpu_irq.c amdgpu_ib.c amdgpu_vkms.c'.split()
DISPLAY='dce_v8_0.c atombios_dp.c atombios_encoders.c amdgpu_connectors.c amdgpu_encoders.c'.split()
NEW='liverpool_clk.c liverpool_clk.h liverpool_smu.c liverpool_smu.h ps4_bridge.c ps4_samu_vm.c ps4_samu_vm.h'.split()
ENUM='include/drm/amd_asic_type.h';DEV=G+'amdgpu_device.c';DRV=G+'amdgpu_drv.c';MK=G+'Makefile';IOM='drivers/iommu/amd/iommu.c'
PAT=re.compile(r'ps4|liverpool|gladius|aeolia|belize|baikal',re.I)
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p,prefix,names):
    out={}
    with tarfile.open(p,'r|gz') as t:
        for m in t:
            if m.isfile() and m.name.startswith(prefix) and m.name[len(prefix):] in names:
                n=m.name[len(prefix):]
                if n in out:raise ValueError('duplicate '+n)
                out[n]=t.extractfile(m).read().decode()
    return out
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('missing/ambiguous anchor: '+a[:100])
    return s.replace(a,b,1)
def marked(a,b,skip=()):
    x=a.splitlines(True);y=b.splitlines(True);out=[];end=0
    for g in difflib.SequenceMatcher(None,x,y,autojunk=False).get_grouped_opcodes(3):
        i,j=g[0][1],g[-1][2];k,l=g[0][3],g[-1][4]
        edits=''.join(''.join(x[u:v]+y[w:z]) for tag,u,v,w,z in g if tag!='equal')
        out.extend(x[end:i]);out.extend(y[k:l] if PAT.search(edits) and not any(s in edits for s in skip) else x[i:j]);end=j
    out.extend(x[end:]);return ''.join(out)
def series(a,b):
    s=once(a[IOM],'\t\tdevid = get_hpet_devid(fwspec->param[0]);','\t\tdevid = get_hpet_devid(fwspec->param[0]);\n#ifdef CONFIG_X86_PS4\n\telse if (x86_fwspec_is_aeolia(fwspec))\n\t\tdevid = fwspec->param[0];\n#endif')
    yield '0005-ps4-iommu-irq-selector.patch',{IOM:s}
    names=once(a[DEV],'\t"MULLINS",','\t"LIVERPOOL",\n\t"GLADIUS",\n\t"MULLINS",')
    yield '0006-ps4-gpu-foundation.patch',{ENUM:once(a[ENUM],'\tCHIP_MULLINS,','\tCHIP_LIVERPOOL,\n\tCHIP_GLADIUS,\n\tCHIP_MULLINS,'),DEV:names,**{G+n:b[G+n] for n in NEW}}
    out={G+n:marked(a[G+n],b[G+n],('liverpool_video_codecs','amdgpu_vce_is_native','vce_liverpool.h','vce_gladius.h','vce_gladius_ip_block') if n=='cik.c' else ()) for n in CORE}
    p=G+'cik.c';s=out[p];r=b[p];start=r.rindex('\tcase CHIP_LIVERPOOL:');end=r.index('\tdefault:',start)
    cases='\n'.join(line for line in r[start:end].splitlines() if not any(k in line for k in ('amdgpu_vce_is_native','uvd_v5_0_ip_block','vce_liverpool_ip_block','vce_gladius_ip_block')))+'\n'
    i=s.index('\tdefault:',s.index('int cik_set_ip_blocks'));s=s[:i]+cases+s[i:]
    for h in ('liverpool_clk.h','liverpool_smu.h'):
        if '#include "'+h+'"' not in s:s=once(s,'#include "cik_sdma.h"\n','#include "cik_sdma.h"\n#include "'+h+'"\n')
    out[p]=s
    s=once(names,'\tamdgpu_asic_pre_asic_init(adev);','\tamdgpu_asic_pre_asic_init(adev);\n\tif (adev->asic_type == CHIP_LIVERPOOL || adev->asic_type == CHIP_GLADIUS)\n\t\treturn 0;')
    s=re.sub(r'(?m)^(\s*)case CHIP_MULLINS:$',lambda m:m[0]+'\n'+m[1]+'case CHIP_LIVERPOOL:\n'+m[1]+'case CHIP_GLADIUS:',s);out[DEV]=s
    s=once(a[DRV],'#include "../amdxcp/amdgpu_xcp_drv.h"','#include "../amdxcp/amdgpu_xcp_drv.h"\n#ifdef CONFIG_X86_PS4\n#include <asm/ps4.h>\n#endif')
    anchor='\t{0x1002, 0x985F, PCI_ANY_ID, PCI_ANY_ID, 0, 0, CHIP_MULLINS|AMD_IS_MOBILITY|AMD_IS_APU},\n'
    ids='#ifdef CONFIG_X86_PS4\n'+''.join('\t{0x1002, 0x%04X, PCI_ANY_ID, PCI_ANY_ID, 0, 0, CHIP_%s|AMD_IS_APU},\n'%(n,'GLADIUS' if n==0x9924 else 'LIVERPOOL') for n in (0x9920,0x9922,0x9923,0x9924))+'#endif\n'
    s=once(s,anchor,anchor+ids);s=once(s,'\tcase CHIP_MULLINS:\n','\tcase CHIP_MULLINS:\n\tcase CHIP_LIVERPOOL:\n\tcase CHIP_GLADIUS:\n')
    anchor='\tadev = devm_drm_dev_alloc(&pdev->dev, &amdgpu_kms_driver, typeof(*adev), ddev);'
    s=once(s,anchor,'#ifdef CONFIG_X86_PS4\n\tif (pdev->device >= 0x9920 && pdev->device <= 0x9924) {\n\t\tint status = ps4sb_status();\n\t\tif (status <= 0)\n\t\t\treturn status ? status : -EPROBE_DEFER;\n\t}\n#endif\n'+anchor);out[DRV]=s
    out[MK]=once(a[MK],'\tdce_v8_0.o gfx_v7_0.o cik_sdma.o uvd_v4_2.o vce_v2_0.o\n','\tdce_v8_0.o gfx_v7_0.o cik_sdma.o uvd_v4_2.o vce_v2_0.o\n\namdgpu-$(CONFIG_X86_PS4) += liverpool_clk.o liverpool_smu.o ps4_bridge.o ps4_samu_vm.o\n')
    yield '0007-ps4-gpu-render-core.patch',out
    yield '0008-ps4-gpu-hdmi-display.patch',{G+n:marked(a[G+n],b[G+n]) for n in DISPLAY}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ack',type=pathlib.Path,required=True);p.add_argument('--strawberry',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);x=p.parse_args()
    if digest(x.ack)!=ACK or digest(x.strawberry)!=REF:p.error('archive hash mismatch')
    files={ENUM,DEV,DRV,MK,IOM}|{G+n for n in CORE+DISPLAY+NEW};a=load(x.ack,'ack-6.18.21/',files);b=load(x.strawberry,'linux-v7.3.4/',files)
    x.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)
        for name,s in a.items():q=root/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(s)
        for name,edits in series(a,b):
            patch=[];count=0
            for path,new in sorted(edits.items()):
                q=root/path;exists=q.exists();old=q.read_text() if exists else ''
                if new==old:continue
                count+=1;patch.append(f'diff --git a/{path} b/{path}\n')
                if not exists:patch.append('new file mode 100644\n')
                patch.extend(difflib.unified_diff(old.splitlines(True),new.splitlines(True),'a/'+path if exists else '/dev/null','b/'+path))
            q=(x.out/name).resolve();q.write_text(''.join(patch));subprocess.run(['git','-C',tmp,'apply','--check',str(q)],check=True);subprocess.run(['git','-C',tmp,'apply',str(q)],check=True);print(name,count,'files: sequential application passed',flush=True)
if __name__=='__main__':main()
