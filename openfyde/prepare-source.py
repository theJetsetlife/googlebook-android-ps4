#!/usr/bin/env python3
"""Apply PS4 build policy to the pinned r150 AMD board and its native Mesa ebuild."""
import json
import pathlib
import re
import subprocess
import sys

project, source = (pathlib.Path(p).resolve() for p in sys.argv[1:])
lock = json.loads((project / "openfyde/r150-sources.json").read_text())
overlays = source / "openfyde/overlays"
board = overlays / "overlay-amd64-openfyde_apu"
parent = overlays / "overlay-amd64-openfyde"
graphics = overlays / "project-openfyde-patches"
fydroid = overlays / "project-fydroid"

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

for path in (board, parent, graphics, fydroid):
    if git(path, "rev-parse", "HEAD") != lock["projects"][path.name]:
        sys.exit("Unpinned source checkout: " + str(path))

def pristine(repo, path):
    return subprocess.check_output(["git", "-C", str(repo), "show", "HEAD:" + path], text=True)

def replace_once(text, old, new):
    if text.count(old) != 1:
        sys.exit("Upstream anchor changed: " + old)
    return text.replace(old, new)

# This board already inherits Android 13 and enables the AMD native bridge.
if lock["fydroid"]["profile"] not in pristine(parent, "profiles/base/parent").splitlines():
    sys.exit("Missing Android 13 board profile")
if "fydroid fake-camera" not in pristine(parent, "make.conf"):
    sys.exit("Missing inherited fyDroid USE flags")
conf = pristine(board, "make.conf")
for flag in ("ndk_translation", "-houdini", "vulkan", "native_gpu_memory_buffers"):
    if not re.search(r"(?:^|\s)" + re.escape(flag) + r"(?:\s|\")", conf):
        sys.exit("Missing AMD board flag " + flag)
conf = replace_once(conf, 'VIDEO_CARDS="radeon amdgpu radeonsi nouveau"',
                    'VIDEO_CARDS="radeon amdgpu radeonsi"')
conf += '\n# PS4 Jaguar: avoid host-dependent ISA selection.\n'
conf += 'CFLAGS="${CFLAGS} -march=x86-64 -mtune=btver2"\n'
conf += 'CXXFLAGS="${CXXFLAGS} -march=x86-64 -mtune=btver2"\n'

# Keep the upstream host Mesa/minigbm/DRI contract. The imported patch is a
# port reference: fix the family order before attempting strict application.
base = (project / "mesa/experimental/ps4-mesa.patch").read_text()
base = replace_once(base, '+   CHIP_LIVERPOOL,\n+   CHIP_GLADIUS,\n    CHIP_BONAIRE,',
                    '    CHIP_BONAIRE,\n+   CHIP_LIVERPOOL,\n+   CHIP_GLADIUS,')
# The inherited threshold at CHIP_BONAIRE now classifies both as GFX7.
base, count = re.subn(r"(?m)^@@ -86,6 \+88,10 @@[^\n]*\n(?:(?!^@@ |^diff --git ).*\n)*", "", base)
if count != 1:
    sys.exit("Unexpected GFX-level patch hunk; review family ordering")
# Drop the unrelated CLC/LLVM compatibility workaround; the native package
# owns its compiler/toolchain selection.
base, count = re.subn(r"(?ms)^diff --git a/src/compiler/clc/clc_helpers\.cpp .*\Z", "", base)
if count != 1:
    sys.exit("Unexpected CLC patch layout")
vertex = (project / "mesa/experimental/ps4-vertex-fetch.patch").read_text()

ebuild_rel = lock["native_mesa"]["ebuild"]
ebuild = pristine(graphics, ebuild_rel)
if 'CROS_WORKON_COMMIT="' + lock["native_mesa"]["source_revision"] + '"' not in ebuild:
    sys.exit("Native Mesa source pin changed")
if re.search(r"(?m)^src_prepare\(\)", ebuild):
    sys.exit("Native ebuild already defines src_prepare; review")
# Retain all upstream PATCHES and the default eapply_user hook; use git apply
# for an exact, fail-closed PS4 patch application. No fuzzy patching.
ebuild += r'''

# PS4 native graphics: retain the r150 ebuild's dependencies, minigbm headers,
# zink, RADV, VA-API and Android-facing userspace interfaces.
src_prepare() {
    default
    local p
    for p in ps4-native-gpu.patch ps4-vertex-fetch.patch; do
        git -C "${S}" apply --check "${FILESDIR}/${p}" || die "PS4 Mesa port needs rebasing: ${p}"
        git -C "${S}" apply "${FILESDIR}/${p}" || die "PS4 Mesa patch failed: ${p}"
    done
}
'''
# Only write after all source checks pass.
(board / "make.conf").write_text(conf)
files = (graphics / ebuild_rel).parent / "files"
(files / "ps4-native-gpu.patch").write_text(base)
(files / "ps4-vertex-fetch.patch").write_text(vertex)
(graphics / ebuild_rel).write_text(ebuild)
print("AMD board and native Mesa source-build policy prepared.")
print("PS4 patch applicability will be checked inside the actual Mesa build.")
