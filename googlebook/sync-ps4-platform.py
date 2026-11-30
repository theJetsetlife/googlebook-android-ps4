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
p.add_argument('working_config', type=pathlib.Path, help='Resolved working ChromeOS config')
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
                'CONFIG_HW_RANDOM=y', 'CONFIG_PS4_TRNG=y',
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
