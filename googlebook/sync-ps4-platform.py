#!/usr/bin/env python3
"""Restore reviewed Strawberry platform pieces into the existing ACK port.
No changes without --apply; never modify the reference tree or active .config.
"""
import argparse
import difflib
import hashlib
import pathlib
import re
import shutil

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('ack', type=pathlib.Path)
p.add_argument('reference', type=pathlib.Path, help='Extracted Strawberry 7.3.4 source')
p.add_argument('working_config', type=pathlib.Path, help='Resolved PS4 hardware reference config')
p.add_argument('firmware_dir', type=pathlib.Path, help='Separate local destination for original firmware')
p.add_argument('--apply', action='store_true')
a = p.parse_args()
ack, ref, fwdir = (x.resolve() for x in (a.ack, a.reference, a.firmware_dir))
if ack == ref or ref in fwdir.parents or fwdir == ref or fwdir == ack:
    p.error('Keep the reference read-only and use a separate firmware directory')
for root, version in ((ack, (6, 18, 21)), (ref, (7, 3, 4))):
    text = (root/'Makefile').read_text()
    found = tuple(int(re.search(r'^'+k+r'\s*=\s*(\d+)', text, re.M)[1]) for k in ('VERSION','PATCHLEVEL','SUBLEVEL'))
    if found != version: p.error(f'{root}: unexpected version {found}')
changes = {}
def edit(path, old, new):
    original = (ack/path).read_text()
    current = changes.get(path, (original, original))[1]
    if new not in current:
        if current.count(old) != 1:
            p.error(f'{path}: unexpected anchor {old!r}')
        current = current.replace(old, new, 1)
    changes[path] = (original, current)

def copy_reference(path):
    original = (ack/path).read_text() if (ack/path).exists() else ''
    new = (ref/path).read_text()
    if original and original != new: p.error(f'{path}: existing file differs from reference; review manually')
    changes[path] = (original, new)

# TRNG is the original driver's registration layer for an already-ported GPU API.
header = (ack/'arch/x86/include/asm/ps4.h').read_text()
impl = (ack/'drivers/gpu/drm/amd/amdgpu/ps4_samu_vm.c').read_text()
if 'ps4_samu_rng(void *buf, size_t len)' not in header or 'EXPORT_SYMBOL_GPL(ps4_samu_rng);' not in impl:
    p.error('Existing RNG API is incomplete')
copy_reference('drivers/ps4/ps4-trng.c')
ref_cfg = (ref/'arch/x86/Kconfig').read_text()
trng = ref_cfg[ref_cfg.index('config PS4_TRNG\n'):ref_cfg.index('config PS4_SFLASH\n')]
# Preserve the upstream code and explicitly require the hwrng framework.
trng = trng.replace('depends on DRM_AMDGPU=y\n', 'depends on DRM_AMDGPU=y\n\tdepends on HW_RANDOM=y\n')
edit('arch/x86/Kconfig', 'config X86_VSMP\n', trng+'config X86_VSMP\n')
edit('drivers/ps4/Makefile', 'obj-y += ps4-buzzer.o\n', 'obj-y += ps4-buzzer.o\nobj-$(CONFIG_PS4_TRNG) += ps4-trng.o\n')
# Copy the reference auto-recovery safeguard, before the RAS early return.
path = 'drivers/gpu/drm/amd/amdgpu/amdgpu_device.c'
ref_gpu = (ref/path).read_text()
start = ref_gpu.index('\t/*\n\t * No RAS poison on PS4 APUs')
end = ref_gpu.index('\t/* Skip soft reset check in fatal error mode */', start)
anchor = '\t/* Skip soft reset check in fatal error mode */'
edit(path, anchor, ref_gpu[start:end]+anchor)
# DMI: copy the original identity strings and guard the fallback by the
# actual PS4 subarchitecture. Do not expose a nonexistent raw SMBIOS table.
copy_reference('drivers/firmware/ps4-dmi.c')
copy_reference('drivers/firmware/ps4-dmi.h')
ref_dmi_cfg = (ref/'drivers/firmware/Kconfig').read_text()
dmi = ref_dmi_cfg[ref_dmi_cfg.index('config PS4_DMI_SPOOF\n'):ref_dmi_cfg.index('config ISCSI_IBFT_FIND\n')]
dmi = dmi.replace('depends on DMI && ACPI && X86', 'depends on DMI && ACPI && X86_PS4')
edit('drivers/firmware/Kconfig', 'config ISCSI_IBFT_FIND\n', dmi+'config ISCSI_IBFT_FIND\n')
edit('drivers/firmware/Makefile', 'obj-$(CONFIG_DMI)\t\t+= dmi_scan.o\n',
     'obj-$(CONFIG_DMI)\t\t+= dmi_scan.o\nobj-$(CONFIG_PS4_DMI_SPOOF)\t+= ps4-dmi.o\n')
path = 'drivers/firmware/dmi_scan.c'
edit(path, '#include <linux/unaligned.h>\n', '#include <linux/unaligned.h>\n#ifdef CONFIG_PS4_DMI_SPOOF\n#include <asm/ps4.h>\n#include "ps4-dmi.h"\n#endif\n')
edit(path, '\tdmi_scan_machine();\n\tif (!dmi_available)', '\tdmi_scan_machine();\n#ifdef CONFIG_PS4_DMI_SPOOF\n\tif (ps4sb_status() >= 0) {\n\t\tif (!dmi_available) {\n\t\t\t/* The fallback is identity only, not a raw SMBIOS table. */\n\t\t\tdmi_len = 0;\n\t\t\tdmi_base = 0;\n\t\t\tsmbios_entry_point_size = 0;\n\t\t}\n\t\tps4_dmi_populate(dmi_ident);\n\t\tdmi_available = 1;\n\t\tdmi_format_ids(dmi_ids_string, sizeof(dmi_ids_string));\n\t}\n#endif\n\tif (!dmi_available)')
edit(path, '\tdmi_memdev_walk();\n\tpr_info("DMI:', '\tif (dmi_len)\n\t\tdmi_memdev_walk();\n\tpr_info("DMI:')
edit(path, '\ttables_kobj = kobject_create_and_add("tables", dmi_kobj);',
     '\tif (!dmi_len)\n\t\treturn 0;\n\n\ttables_kobj = kobject_create_and_add("tables", dmi_kobj);')
edit(path, '\tif (!dmi_available)\n\t\treturn -ENXIO;\n\n\tbuf = dmi_remap(dmi_base, dmi_len);',
     '\tif (!dmi_available || !dmi_len)\n\t\treturn -ENXIO;\n\n\tbuf = dmi_remap(dmi_base, dmi_len);')
# Marvell's original power-management quirks and already-ported SDHCI host.
base = 'drivers/net/wireless/marvell/mwifiex/'
ref_main = (ref/(base+'main.h')).read_text()
helper = ref_main[ref_main.index('static inline bool mwifiex_is_ps4(void)'):ref_main.index('enum {', ref_main.index('static inline bool mwifiex_is_ps4(void)'))]
edit(base+'main.h', '#include <linux/workqueue.h>\n', '#include <linux/workqueue.h>\n\n#ifdef CONFIG_X86_PS4\n#include <asm/ps4.h>\n#endif\n')
edit(base+'main.h', 'struct mwifiex_private;\n\n', 'struct mwifiex_private;\n\n'+helper)
edit(base+'cfg80211.c', '\tps_mode = enabled;\n', '\tif (mwifiex_is_ps4())\n\t\tenabled = false;\n\n\tps_mode = enabled;\n')
ref_sta = (ref/(base+'sta_cmd.c')).read_text()
start = ref_sta.index('\t\tif (priv->bss_type != MWIFIEX_BSS_TYPE_UAP) {\n\t\t\tif (mwifiex_is_ps4())')
end = ref_sta.index('\n\t\tif (drcs)', start)
old = (ack/(base+'sta_cmd.c')).read_text()
start_old = old.index('\t\tif (priv->bss_type != MWIFIEX_BSS_TYPE_UAP) {\n\t\t\t/* Enable IEEE PS by default */') if ref_sta[start:end] not in old else -1
if start_old >= 0:
    end_old = old.index('\n\t\tif (drcs)', start_old)
    edit(base+'sta_cmd.c', old[start_old:end_old], ref_sta[start:end])
else:
    changes[base+'sta_cmd.c'] = (old, old)
sdhci = (ack/'drivers/mmc/host/sdhci-pci-core.c').read_text()
for token in ('SDHCI_PCI_DEVICE(SONY, AEOLIA_SDHCI, aeolia)', 'SDHCI_PCI_DEVICE(SONY, BELIZE_SDHCI, aeolia)', 'SDHCI_PCI_DEVICE(SONY, BAIKAL_SDHCI, aeolia)', 'sdhci_pci_probe_slot(pdev, chip, chip->first_bar, i)'):
    if token not in sdhci: p.error('Missing PS4 SDHCI hook: '+token)
# Full firmware inventory from the resolved, working config. Do not distribute blobs.
line = re.search(r'^CONFIG_EXTRA_FIRMWARE="([^"\n]+)"$', a.working_config.read_text(), re.M)
if not line: p.error('Working config has no embedded firmware inventory')
blobs = line[1].split()
if len(blobs) != 37 or len(set(blobs)) != 37: p.error('Expected the original 37 distinct firmware files')
manifest = []
for name in blobs:
    rel = pathlib.PurePosixPath(name)
    if rel.is_absolute() or '..' in rel.parts: p.error('Invalid firmware path')
    source = ref/'extra_firmware'/name
    if not source.is_file() or not source.stat().st_size: p.error(f'Missing firmware {name}')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    dest = fwdir/name
    if dest.exists() and (not dest.is_file() or hashlib.sha256(dest.read_bytes()).hexdigest() != digest):
        p.error(f'Firmware destination differs: {dest}')
    manifest.append((name, digest, source.stat().st_size))
for path, (old, new) in changes.items():
    if old != new:
        print(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), fromfile='a/'+path, tofile='b/'+path)), end='')
print(f'{len(manifest)} firmware files, {sum(x[2] for x in manifest)} bytes')
if a.apply:
    for path, (old, new) in changes.items():
        if old != new: (ack/path).write_text(new)
    for name, digest, size in manifest:
        dest = fwdir/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists(): shutil.copyfile(ref/'extra_firmware'/name, dest)
    (fwdir/'SHA256SUMS').write_text(''.join(f'{h}  {n}\n' for n,h,_ in manifest))
    # A separate merge fragment, not a replacement for the active hardware profile.
    fragment = ['CONFIG_EXTRA_FIRMWARE="'+' '.join(blobs)+'"',
                'CONFIG_EXTRA_FIRMWARE_DIR="'+str(fwdir)+'"',
                'CONFIG_HW_RANDOM=y', 'CONFIG_PS4_TRNG=y', 'CONFIG_PS4_DMI_SPOOF=y',
                'CONFIG_MMC=y', 'CONFIG_MMC_SDHCI=y', 'CONFIG_MMC_SDHCI_PCI=y',
                'CONFIG_MWIFIEX=y', 'CONFIG_MWIFIEX_SDIO=y',
                'CONFIG_BT=y', 'CONFIG_BT_BREDR=y', 'CONFIG_BT_MRVL=y', 'CONFIG_BT_MRVL_SDIO=y',
                'CONFIG_SND_HDA_RECONFIG=y', 'CONFIG_SND_HDA_GENERIC=y',
                'CONFIG_SND_HDA_CODEC_HDMI=y', 'CONFIG_SND_HDA_CODEC_HDMI_GENERIC=y',
                'CONFIG_SND_HDA_CODEC_HDMI_SIMPLE=y', 'CONFIG_SND_HDA_CODEC_HDMI_ATI=y',
                '# CONFIG_SND_HDA_CODEC_HDMI_INTEL is not set',
                '# CONFIG_SND_HDA_CODEC_HDMI_NVIDIA is not set',
                '# CONFIG_SND_HDA_CODEC_HDMI_NVIDIA_MCP is not set',
                '# CONFIG_SND_HDA_CODEC_HDMI_TEGRA is not set']
    (fwdir/'platform.cfg').write_text('\n'.join(fragment)+'\n')
    print('Source synchronized; merge and resolve '+str(fwdir/'platform.cfg'))
else:
    print('Preview only. No changes made.')
