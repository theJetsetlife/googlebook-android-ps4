#!/usr/bin/env bash
set -euo pipefail
# Invoke from the known successful core-patched ACK directory.
root=$(pwd -P)
patchdir=$(cd -- "$(dirname -- "$0")" && pwd -P)
[[ -f "$root/arch/x86/boot/bzImage" && -f "$root/.config" ]] || { echo 'Expected milestone-1 build directory'; exit 1; }
# Dependent patches must be checked and applied sequentially.
# Roll back only this invocation's applied patches if a later one fails.
applied=()
for patch in "$patchdir"/000{5,6,7,8,9}-*.patch; do
  if git apply --check "$patch" && git apply "$patch"; then
    applied+=("$patch")
  else
    for ((i=${#applied[@]}-1; i>=0; i--)); do
      git apply -R "${applied[i]}" || { echo "Rollback failed: ${applied[i]}" >&2; exit 2; }
    done
    echo "Patch failed; previous patches from this invocation reverted" >&2
    exit 1
  fi
done
scripts/config --enable X86_PS4 --enable DRM --enable DRM_AMDGPU --enable DRM_AMDGPU_CIK --enable PCI_MSI --enable AMD_IOMMU --enable I2C --enable I2C_ALGOBIT --disable DRM_RADEON --disable DRM_AMD_DC
make LLVM=1 HOSTCFLAGS=-Wno-error=unused-but-set-global olddefconfig
for sym in X86_PS4 DRM_AMDGPU DRM_AMDGPU_CIK PCI_MSI; do
  grep -qx "CONFIG_${sym}=y" .config || { echo "Required $sym not built in"; exit 1; }
done
make LLVM=1 HOSTCFLAGS=-Wno-error=unused-but-set-global -k -j"$(nproc)" bzImage 2>&1 | tee "$HOME/ps4-ack-gpu-build.log"
