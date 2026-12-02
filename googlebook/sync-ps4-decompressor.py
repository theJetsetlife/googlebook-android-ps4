#!/usr/bin/env python3
"""Backport upstream 4a9ec5ec9555ad62dc5b81a37ac946025c2ea002.
x86/boot/compressed: Disable jump tables (Nathan Chancellor).
https://git.kernel.org/tip/4a9ec5ec9555ad62dc5b81a37ac946025c2ea002
Only the decompressor Makefile is changed; retain relocation assertions.
"""
import argparse
import difflib
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('ack', type=Path)
g = p.add_mutually_exclusive_group()
g.add_argument('--apply', action='store_true')
g.add_argument('--check', action='store_true')
a = p.parse_args()
f = a.ack / 'arch/x86/boot/compressed/Makefile'
old = f.read_text()
anchor = 'KBUILD_CFLAGS += -fno-strict-aliasing -fPIE\n'
fix = anchor + 'KBUILD_CFLAGS += -fno-jump-tables\n'
if old.count(anchor) != 1:
    p.error('Unexpected decompressor Makefile anchor')
if fix in old:
    print('Decompressor jump-table fix verified.')
elif '-fno-jump-tables' in old:
    p.error('Existing jump-table setting differs; inspect manually')
else:
    new = old.replace(anchor, fix, 1)
    print(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
        fromfile='a/arch/x86/boot/compressed/Makefile',
        tofile='b/arch/x86/boot/compressed/Makefile')), end='')
    if a.check:
        p.exit(1, 'Decompressor fix missing\n')
    if a.apply:
        f.write_text(new)
        print('Decompressor jump-table fix applied.')
    else:
        print('Preview only.')
