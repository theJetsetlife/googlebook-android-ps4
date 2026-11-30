#!/usr/bin/env python3
"""Generate audited family-support follow-up against an already core-patched ACK.
Requires the exact extracted Strawberry source and an ACK tree containing port-core.
No source files are changed; apply the resulting patch separately.
"""
import argparse
from pathlib import Path
import difflib, subprocess
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument("--ack",type=Path,required=True)
ap.add_argument("--strawberry",type=Path,required=True)
ap.add_argument("--out",type=Path,required=True)
args=ap.parse_args()
root=args.ack.resolve(); ref=args.strawberry.resolve(); changes={}
def once(s,a,b):
    if s.count(a)!=1: raise ValueError("Missing or ambiguous source anchor: "+repr(a))
    return s.replace(a,b,1)
def edit(p,fn):
    changes[p]=fn((root/p).read_text())
if args.out.exists(): ap.error("Choose a new output patch")
for p in ('drivers/net/ethernet/marvell/sky2.c','drivers/net/ethernet/marvell/sky2.h'):
    a=(root/p).read_text().splitlines(True); b=(ref/p).read_text().splitlines(True); out=[]
    for tag,i,j,k,l in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        old=''.join(a[i:j]); new=''.join(b[k:l])
        out.append(old if tag=='equal' or not (old.strip() or new.strip()) or 'kzalloc_objs(' in new else new)
    changes[p]=''.join(out)
p='drivers/net/ethernet/marvell/sky2.c';s=changes[p]
s=once(s,'\t{ PCI_DEVICE(PCI_VENDOR_ID_SONY, PCI_DEVICE_ID_SONY_AEOLIA_GBE) },\n\t{ PCI_DEVICE(PCI_VENDOR_ID_SONY, PCI_DEVICE_ID_SONY_BELIZE_GBE) },','#ifdef CONFIG_X86_PS4\n\t{ PCI_DEVICE(PCI_VENDOR_ID_SONY, PCI_DEVICE_ID_SONY_AEOLIA_GBE) },\n\t{ PCI_DEVICE(PCI_VENDOR_ID_SONY, PCI_DEVICE_ID_SONY_BELIZE_GBE) },\n#endif')
s=once(s,'\tsky2_write32(hw, AEOLIA_SP_ICR,1);','\tif (hw->pdev->vendor == PCI_VENDOR_ID_SONY)\n\t\tsky2_write32(hw, AEOLIA_SP_ICR, 1);')
s=once(s,'\tsky2_write32(hw, AEOLIA_SP_ICR, 2);','\tif (hw->pdev->vendor == PCI_VENDOR_ID_SONY)\n\t\tsky2_write32(hw, AEOLIA_SP_ICR, 2);')
s=once(s,'\tu8 default_addr[ETH_ALEN] = { 0x52, 0x54, 0x00, 0xf0, 0xff, 0x0f };\n','')
s=once(s,'\tmemcpy(addr, default_addr, sizeof(default_addr));','\teth_zero_addr(addr);')
s=once(s,'\tbp_base = pci_resource_start(mem_dev, 5) + AEOLIA_SPM_BP_BASE;','\tif (!(pci_resource_flags(mem_dev, 5) & IORESOURCE_MEM) ||\n\t    pci_resource_len(mem_dev, 5) < AEOLIA_SPM_BP_BASE + AEOLIA_SPM_BP_SIZE) {\n\t\tpci_dev_put(mem_dev);\n\t\treturn;\n\t}\n\tbp_base = pci_resource_start(mem_dev, 5) + AEOLIA_SPM_BP_BASE;\n\tpci_dev_put(mem_dev);')
s=once(s,'\tif (ps4sb_status() == 0)\n\t\treturn -EPROBE_DEFER;','\tif (pdev->vendor == PCI_VENDOR_ID_SONY) {\n\t\terr = ps4sb_status();\n\t\tif (err <= 0)\n\t\t\treturn err ? err : -EPROBE_DEFER;\n\t}')
s=once(s,'\t\tif (dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(31)) < 0) {','\t\terr = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(31));\n\t\tif (err < 0) {')
s=once(s,'\tif (pdev->vendor == PCI_VENDOR_ID_SONY &&\n\t    ps4sb_assign_irqs(pdev, 1) > 0) {','\tif (pdev->vendor == PCI_VENDOR_ID_SONY) {\n\t\terr = ps4sb_assign_irqs(pdev, 1);\n\t\tif (err <= 0) {\n\t\t\terr = err < 0 ? err : -ENODEV;\n\t\t\tgoto err_out_free_netdev;\n\t\t}')
changes[p]=s
edit('arch/x86/Kconfig',lambda s: once(s,'\t  Select to include support for the Sony PlayStation 4 game console.\n','\t  Select to include support for the Sony PlayStation 4 game console.\n\nconfig PS4_ICCNODE\n\tbool "PS4 /dev/icc character device node"\n\tdepends on X86_PS4\n\tdefault n\n\thelp\n\t  Optional userspace ICC ioctl interface. Not required for kernel ICC.\n'))
edit('drivers/usb/host/Kconfig',lambda s: once(s,'\ttristate "xHCI support for Sony PS4 (Aeolia)"\n\tdepends on X86_PS4','\ttristate "xHCI support for Sony PS4 (Aeolia, Belize, Baikal)"\n\tdepends on X86_PS4 && SATA_AHCI'))
edit('drivers/usb/host/xhci-aeolia.c',lambda s: once(once(s,'\taxhci->nr_irqs = retval = ps4sb_assign_irqs(dev, NR_DEVICES);\n\tif (retval < 0) {','\taxhci->nr_irqs = retval = ps4sb_assign_irqs(dev, NR_DEVICES);\n\tif (retval <= 0) {\n\t\tif (!retval)\n\t\t\tretval = -ENODEV;'),'\tif (dev->device == PCI_DEVICE_ID_SONY_BELIZE_XHCI ||\n\t    xhci_aeolia_is_baikal(dev))\n\t\tahci_remove_one(dev);','\tif (axhci->host)\n\t\tahci_remove_one(dev);'))
def fix_ahci(s):
    helper='static bool ahci_is_ps4(struct pci_dev *pdev)\n{\n\treturn IS_ENABLED(CONFIG_X86_PS4) && pdev->vendor == PCI_VENDOR_ID_SONY &&\n\t       (pdev->device == PCI_DEVICE_ID_SONY_AEOLIA_AHCI ||\n\t\tpdev->device == PCI_DEVICE_ID_SONY_BELIZE_AHCI ||\n\t\tpdev->device == PCI_DEVICE_ID_SONY_BAIKAL_AHCI);\n}\n\n'
    s=once(s,'static int ahci_configure_dma_masks(',helper+'static int ahci_configure_dma_masks(')
    return s.replace('if (pdev->vendor == PCI_VENDOR_ID_SONY)','if (ahci_is_ps4(pdev))').replace('pdev->vendor == PCI_VENDOR_ID_SONY && ps4sb_status() == 0','ahci_is_ps4(pdev) && ps4sb_status() == 0').replace('pdev->vendor == PCI_VENDOR_ID_SONY ? &ahci_ps4_sht','ahci_is_ps4(pdev) ? &ahci_ps4_sht')
edit('drivers/ata/ahci.c',fix_ahci)
patch=args.out.resolve()
data=[]
for p,s in sorted(changes.items()):
    data.append(f'diff --git a/{p} b/{p}\n')
    data.extend(difflib.unified_diff((root/p).read_text().splitlines(True),s.splitlines(True),'a/'+p,'b/'+p))
patch.parent.mkdir(parents=True,exist_ok=True)
with patch.open('x') as f: f.write(''.join(data))
try:
    subprocess.run(['git','-C',str(root),'apply','--check',str(patch)],check=True)
except subprocess.CalledProcessError:
    patch.unlink()
    raise
print(f"Family audit patch: {len(changes)} files, applicability verified: {patch}")
