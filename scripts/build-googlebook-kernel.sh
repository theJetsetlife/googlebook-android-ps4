#!/usr/bin/env bash
# Build the audited in-tree ACK port without silently reconfiguring hardware.
set -euo pipefail
B=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
: "${ACK_PS4_SOURCE:?Set ACK_PS4_SOURCE to the existing patched ACK checkout}"
SRC=$(realpath "$ACK_PS4_SOURCE")
case "${1:-}" in ""|--compile|--clean-build) ;; *) echo "Usage: $0 [--compile|--clean-build]" >&2; exit 2;; esac
cd "$SRC"
[[ -s .config && -f Makefile ]] || { echo "Missing existing audited ACK config" >&2; exit 1; }
version=$(awk '$1=="VERSION"{v=$3} $1=="PATCHLEVEL"{p=$3} $1=="SUBLEVEL"{s=$3} END{print v "." p "." s}' Makefile)
[[ "$version" == 6.18.21 ]] || { echo "Expected ACK 6.18.21" >&2; exit 1; }
git merge-base --is-ancestor 3938c8d97142d5cf31543aa96f864a2cf832dda0 HEAD || { echo "Incorrect ACK baseline" >&2; exit 1; }
if grep -qx 'CONFIG_RUST=y' .config; then
    for tool in ACK_LLVM RUSTC HOSTRUSTC RUST_LIB_SRC BINDGEN LIBCLANG_PATH; do
        [[ -n "${!tool:-}" ]] || { echo "CONFIG_RUST=y requires $tool" >&2; exit 1; }
    done
    [[ -x "${ACK_LLVM%/}/clang" && -x "$RUSTC" && -x "$HOSTRUSTC" && -x "$BINDGEN" ]] || { echo "Pinned Rust/LLVM toolchain is incomplete" >&2; exit 1; }
    [[ -f "$RUST_LIB_SRC/core/src/lib.rs" && -d "$LIBCLANG_PATH" ]] || { echo "Pinned Rust library or libclang is missing" >&2; exit 1; }
fi
python3 "$B/googlebook/check-ack-hardware.py" .config
python3 "$B/googlebook/sync-ps4-irq.py" "$SRC" --check
# Check resolved configuration, do not apply a generic profile or toggle the
# optional userspace ICC node. This is hardware bring-up, not Android KMI admission.
python3 - .config <<'PY'
import pathlib, re, sys
s=pathlib.Path(sys.argv[1]).read_text()
v=dict(re.findall(r'^CONFIG_([A-Z0-9_]+)=(.*)$',s,re.M))
required='X86_PS4 AMD_IOMMU IRQ_REMAP PCI_MSI HPET_TIMER USB_XHCI_AEOLIA USB_HID DRM_AMDGPU DRM_AMDGPU_CIK DRM_FBDEV_EMULATION DRM_LOAD_EDID_FIRMWARE VT_CONSOLE FRAMEBUFFER_CONSOLE BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT DEVTMPFS'.split()
off='RANDOMIZE_BASE RANDOMIZE_MEMORY HPET RTC_DRV_CMOS HPET_EMULATE_RTC X86_PM_TIMER NUMA EFI'.split()
errors=[f'{k}={v.get(k,"n")} (expected y)' for k in required if v.get(k)!='y']
errors += [f'{k}={v[k]} (expected n or absent)' for k in off if v.get(k,'n')!='n']
for k,w in {'NR_CPUS':'8','HZ':'250','PHYSICAL_START':'0x1000000','PHYSICAL_ALIGN':'0x200000'}.items():
    if v.get(k)!=w: errors.append(f'{k}={v.get(k)} (expected {w})')
fw=set(v.get('EXTRA_FIRMWARE','').strip('"').split())
expected={f'amdgpu/{c}_{b}.bin' for c in ('liverpool','gladius_a','gladius_b') for b in ('ce','me','mec','mec2','pfp')}
expected|={f'amdgpu/{c}_{b}.bin' for c in ('liverpool','gladius') for b in ('rlc','sdma','sdma1')}
root=pathlib.Path(v.get('EXTRA_FIRMWARE_DIR','').strip('"'))
for blob in sorted(expected):
    if blob not in fw: errors.append('Missing embedded rendering firmware: '+blob)
for blob in sorted(fw):
    if not (root/blob).is_file(): errors.append('Missing local firmware file: '+str(root/blob))
if errors: sys.exit('Hardware configuration gate failed:\n'+'\n'.join(errors))
print('Hardware configuration gate passed. Media/Wi-Fi and Android KMI not validated.')
PY
if [[ $# == 0 ]]; then echo "Source/configuration preflight only."; exit 0; fi
OUT=$(realpath -m "${GOOGLEBOOK_KERNEL_OUT:-$B/work/googlebook/ack-boot-$(date +%Y%m%d-%H%M%S)}")
[[ ! -e "$OUT" ]] || { echo "Choose a new artifact directory" >&2; exit 1; }
mkdir -p "$OUT"
cp .config "$OUT/config.before"
git diff HEAD > "$OUT/source.diff"
git ls-files --others --exclude-standard > "$OUT/untracked-files.txt"
export KCFLAGS="-march=btver2 -mtune=btver2 -Os"
export KAFLAGS="-march=btver2 -mtune=btver2"
MAKE=(make "LLVM=${ACK_LLVM:-1}" "HOSTCC=${ACK_HOSTCC:-gcc}" "HOSTCXX=${ACK_HOSTCXX:-g++}" "HOSTLD=${ACK_HOSTLD:-gcc}" "HOSTCFLAGS=${ACK_HOSTCFLAGS:--Wno-error=unused-but-set-variable}" -j"${JOBS:-$(nproc)}")
for tool in RUSTC HOSTRUSTC RUST_LIB_SRC BINDGEN LIBCLANG_PATH; do
    [[ -n "${!tool:-}" ]] && MAKE+=("$tool=${!tool}")
done
if [[ $1 == --clean-build ]]; then "${MAKE[@]}" clean; fi
"${MAKE[@]}" bzImage modules 2>&1 | tee "$OUT/build.log"
cmp .config "$OUT/config.before" || { echo "Kconfig changed during build; review before deployment" >&2; exit 1; }
cp arch/x86/boot/bzImage "$OUT/bzImage"
cp .config "$OUT/.config"
"${MAKE[@]}" INSTALL_MOD_PATH="$OUT/modules" modules_install 2>&1 | tee "$OUT/modules-install.log"
(cd "$OUT" && find modules -type f -name '*.ko' -exec sha256sum {} + > modules.SHA256SUMS && sha256sum bzImage .config > SHA256SUMS)
echo "Candidate only: $OUT/bzImage"
echo "Keep the previously working loader and firmware delivery; no automatic deployment."
