#!/usr/bin/env python3
"""Reproduce the first PS4 core driver patch from the two pinned source archives.

This is an experimental source backport, not a proven bootable kernel.
The half-open line spans apply only to the exact archive hashes below.
"""
import argparse,difflib,hashlib,pathlib,subprocess,tarfile,tempfile
ACK_SHA='3b0df1d2670a250c2e9bb1b4373a33317e299cefa0c9751c48d1c22cd894c1b5'
REF_SHA='1907c294af846ccf34197ad6e944734c524362d2c8a90879ff508ba69ab19629'
SPANS={
'arch/x86/include/uapi/asm/bootparam.h':[(209,209,209,210)],
'arch/x86/kernel/head64.c':[(305,305,305,308)],
'include/linux/pci_ids.h':[(924,924,926,950)],
'arch/x86/include/asm/irqdomain.h':[(14,14,14,15)],
'arch/x86/include/asm/msi.h':[(10,10,10,13)],
'arch/x86/kernel/apic/msi.c':[(24,24,24,32)],
'arch/x86/kernel/apic/vector.c':[(691,691,691,700),(702,703,711,712)],
'arch/x86/kernel/tsc.c':[(32,32,33,34)],
'arch/x86/pci/acpi.c':[(13,13,13,14),(203,203,204,211)],
'arch/x86/pci/irq.c':[(23,23,23,24),(1722,1722,1719,1722)],
'drivers/acpi/osl.c':[(33,33,35,36),(572,572,579,587)],
'drivers/Makefile':[(91,91,91,92)],
'drivers/usb/host/Kconfig':[(123,123,129,137)],
'drivers/usb/host/Makefile':[(80,80,80,81)],
'drivers/cpufreq/Kconfig.x86':[(36,36,35,43)],
'drivers/cpufreq/Makefile':[(38,38,33,34)],
'drivers/mmc/host/sdhci-pci-core.c':[(39,39,38,42),(327,327,330,401),(1958,1958,2032,2037)],
'drivers/net/ethernet/Kconfig':[(190,190,176,177)],
'drivers/net/ethernet/Makefile':[(93,93,90,91)],
'drivers/pci/probe.c':[(24,24,26,30),(2884,2884,2858,2885),(2903,2903,2904,2907),(2904,2904,2908,2913)],
'drivers/ata/ahci.h':[(472,472,475,512)],
'drivers/ata/ahci.c':[(35,35,35,39),(45,45,49,50),(110,110,117,133),(1876,1876,2932,2953),(1919,1919,3008,3013),(1982,1982,3084,3098),(2151,2151,3273,3517)],
}
COPY=('arch/x86/include/asm/ps4.h','arch/x86/platform/ps4/Makefile','arch/x86/platform/ps4/ps4.c','arch/x86/platform/ps4/calibrate.c',
'drivers/ps4/ps4sb.h','drivers/ps4/sb-aeolia.c','drivers/ps4/sb-baikal.c','drivers/ps4/sb-uart.c','drivers/ps4/sb-icc.c','drivers/ps4/sb-icc-pwrbutton.c','drivers/ps4/sb-icc-i2c.c','drivers/ps4/sb-rtc.c','drivers/ps4/ps4-led.c','drivers/ps4/ps4-led.h','drivers/ps4/ps4-fan.c','drivers/ps4/ps4-fan.h','drivers/ps4/ps4-buzzer.c','drivers/ps4/ps4-buzzer.h','drivers/cpufreq/ps4-cpufreq.c','drivers/usb/host/xhci-aeolia.c','drivers/usb/host/xhci-aeolia.h',
'drivers/net/ethernet/sony/Kconfig','drivers/net/ethernet/sony/Makefile','drivers/net/ethernet/sony/mts/Kconfig','drivers/net/ethernet/sony/mts/Makefile','drivers/net/ethernet/sony/mts/mts.h','drivers/net/ethernet/sony/mts/mts_main.c','drivers/net/ethernet/sony/mts/mts_phy.c')
EXTRA=('arch/x86/Kconfig','arch/x86/include/asm/setup.h','arch/x86/platform/Makefile','drivers/ps4/Makefile')
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(path,prefix,names):
    out={}
    with tarfile.open(path,'r|gz') as t:
        for m in t:
            if m.isfile() and m.name.startswith(prefix) and m.name[len(prefix):] in names:
                name=m.name[len(prefix):]
                if name in out:raise ValueError('duplicate '+name)
                out[name]=t.extractfile(m).read().decode()
    return out
def once(text,old,new):
    if text.count(old)!=1:raise ValueError('ambiguous or absent anchor '+repr(old))
    return text.replace(old,new,1)
def transform(base,ref):
    out={p:ref[p] for p in COPY}
    for p,spans in SPANS.items():
        a=base[p].splitlines(True);r=ref[p].splitlines(True)
        for i,j,k,l in reversed(spans):a[i:j]=r[k:l]
        out[p]=''.join(a)
    p='arch/x86/Kconfig';block=ref[p].split('config X86_PS4\n',1)[1].split('config PS4_ICCNODE\n',1)[0]
    out[p]=once(base[p],'config X86_VSMP\n','config X86_PS4\n'+block+'config X86_VSMP\n')
    p='arch/x86/include/asm/setup.h';block=ref[p].split('#ifdef CONFIG_X86_PS4\n',1)[1].split('#endif\n',1)[0]
    out[p]=once(base[p],'#include <linux/kexec_handover.h>','#ifdef CONFIG_X86_PS4\n'+block+'#endif\n\n#include <linux/kexec_handover.h>')
    p='arch/x86/platform/Makefile';out[p]=base[p]+'obj-$(CONFIG_X86_PS4) += ps4/\n'
    p='drivers/ps4/Makefile';out[p]='\n'.join(x for x in ref[p].splitlines() if not any(k in x for k in ('CONFIG_PS4_SFLASH','CONFIG_PS4_TRNG','CONFIG_PS4_CCP')))+'\n'
    p='arch/x86/kernel/tsc.c';out[p]=once(out[p],'if (tsc_clocksource_reliable || no_tsc_watchdog)','if (tsc_clocksource_reliable || no_tsc_watchdog || ps4_is_baikal())')
    p='drivers/pci/probe.c';out[p]=once(out[p],'if (boot_params.hdr.hardware_subarch != X86_SUBARCH_PS4 &&\n\t    !(boot_cpu_data.x86_vendor == X86_VENDOR_AMD &&\n\t      boot_cpu_data.x86 == 0x16))','if (boot_params.hdr.hardware_subarch != X86_SUBARCH_PS4)')
    p='drivers/cpufreq/Kconfig.x86';out[p]=once(out[p],'depends on X86 && CPU_SUP_AMD\n\thelp\n\t  This driver adds cpufreq support for the PS4','depends on X86_PS4 && CPU_SUP_AMD\n\thelp\n\t  This driver adds cpufreq support for the PS4')
    p='drivers/mmc/host/sdhci-pci-core.c';out[p]=once(out[p],'slot = sdhci_pci_probe_slot(pdev, chip, first_bar, i);','slot = sdhci_pci_probe_slot(pdev, chip, chip->first_bar, i);')
    p='drivers/ata/ahci.c';s=out[p]
    anchor='\t/* Generic, PCI class code for AHCI */'
    ids='#ifdef CONFIG_X86_PS4\n'+''.join('\t{ PCI_VDEVICE(SONY, PCI_DEVICE_ID_SONY_'+x+'_AHCI), board_ahci },\n' for x in ('AEOLIA','BELIZE','BAIKAL'))+'#endif\n\n'
    s=once(s,anchor,ids+anchor)
    s=once(s,'\tint dma_bits;\n\tint rc;','\tint dma_bits;\n\tint rc;\n\n#ifdef CONFIG_X86_PS4\n\tif (pdev->vendor == PCI_VENDOR_ID_SONY)\n\t\treturn dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(31));\n#endif')
    s=once(s,'\tWARN_ON((int)ATA_MAX_QUEUE > AHCI_MAX_CMDS);','\tWARN_ON((int)ATA_MAX_QUEUE > AHCI_MAX_CMDS);\n#ifdef CONFIG_X86_PS4\n\tif (pdev->vendor == PCI_VENDOR_ID_SONY && ps4sb_status() == 0)\n\t\treturn -EPROBE_DEFER;\n#endif')
    s=once(s,'\tahci_init_irq(pdev, n_ports, hpriv);','#ifdef CONFIG_X86_PS4\n\tif (pdev->vendor == PCI_VENDOR_ID_SONY) {\n\t\trc = ps4sb_assign_irqs(pdev, 1);\n\t\tif (rc <= 0) {\n\t\t\trc = rc < 0 ? rc : -ENODEV;\n\t\t\tgoto err_rm_sysfs_file;\n\t\t}\n\t} else\n#endif\n\t\tahci_init_irq(pdev, n_ports, hpriv);')
    s=once(s,'\trc = ahci_host_activate(host, &ahci_sht);','#ifdef CONFIG_X86_PS4\n\trc = ahci_host_activate(host, pdev->vendor == PCI_VENDOR_ID_SONY ? &ahci_ps4_sht : &ahci_sht);\n#else\n\trc = ahci_host_activate(host, &ahci_sht);\n#endif')
    s=once(s,'\tata_pci_remove_one(pdev);','\tata_pci_remove_one(pdev);\n#ifdef CONFIG_X86_PS4\n\tif (pdev->vendor == PCI_VENDOR_ID_SONY)\n\t\tps4sb_free_irqs(pdev->irq, 1);\n#endif')
    out[p]=s
    # The host sorttable utility reads long_size only with MCOUNT sorting enabled.
    # Newer Clang diagnoses the other configuration under -Werror.
    p='scripts/sorttable.c'
    out[p]=once(base[p],'static int long_size;','static int __maybe_unused long_size;')
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ack',type=pathlib.Path,required=True);p.add_argument('--strawberry',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);a=p.parse_args()
    if a.out.exists():p.error('Output exists')
    if digest(a.ack)!=ACK_SHA or digest(a.strawberry)!=REF_SHA:p.error('Source archive checksum mismatch')
    names=set(SPANS)|set(COPY)|set(EXTRA)|{'scripts/sorttable.c'}
    base=load(a.ack,'ack-6.18.21/',names);ref=load(a.strawberry,'linux-v7.3.4/',names)
    out=transform(base,ref);patch=[]
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        for name,data in sorted(out.items()):
            if name in base:
                target=d/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(base[name])
            patch.append(f'diff --git a/{name} b/{name}\n')
            if name not in base:patch.append('new file mode 100644\n')
            patch.extend(difflib.unified_diff(base.get(name,'').splitlines(True),data.splitlines(True), '/dev/null' if name not in base else 'a/'+name,'b/'+name))
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(''.join(patch))
        subprocess.run(['git','-C',str(d),'apply','--check',str(a.out.resolve())],check=True)
    print(f'{len(out)} files, exact-context patch check passed: {a.out}')
if __name__=='__main__':main()
