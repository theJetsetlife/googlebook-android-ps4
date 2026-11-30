#!/usr/bin/env python3
"""Restore missing Strawberry IRQ behavior in the existing PS4 ACK checkout."""
import argparse
from pathlib import Path
import difflib

p = argparse.ArgumentParser()
p.add_argument("tree", type=Path)
p.add_argument("--apply", action="store_true")
args = p.parse_args()
root = args.tree.resolve()
header = (root / "arch/x86/include/asm/ps4.h").read_text()
if "ps4sb_status(void)" not in header or "ps4_is_baikal(void)" not in header:
    raise SystemExit("PS4 platform interfaces missing")
changes = {}
def read(path):
    return (root / path).read_text()
def replace_once(s, old, new):
    if new in s:
        return s
    if s.count(old) != 1:
        raise SystemExit("Unexpected source anchor: " + repr(old))
    return s.replace(old, new, 1)

path = "kernel/irq/irqdomain.c"
old = read(path)
new = old
if "#include <asm/ps4.h>" not in new:
    new = replace_once(new, '#include <linux/fs.h>\n', '#include <linux/fs.h>\n\n#ifdef CONFIG_X86_PS4\n#include <asm/ps4.h>\n#endif\n')
helper = """static bool irq_select_on_any_bus(void)
{
#ifdef CONFIG_X86_PS4
\treturn ps4sb_status() >= 0 && !ps4_is_baikal();
#else
\treturn false;
#endif
}

"""
if helper not in new:
    if "static bool irq_select_on_any_bus(" in new:
        raise SystemExit("Existing IRQ helper differs; review rather than overwrite")
    anchor = "/**\n * irq_find_matching_fwspec()"
    new = replace_once(new, anchor, helper + anchor)
new = replace_once(new, "if (h->ops->select && bus_token != DOMAIN_BUS_ANY)",
                   "if (h->ops->select && (bus_token != DOMAIN_BUS_ANY ||\n\t\t\t\t       irq_select_on_any_bus()))")
changes[path] = (old, new)

path = "drivers/iommu/amd/init.c"
old = read(path)
new = old
if "#include <asm/ps4.h>" not in new:
    new = replace_once(new, "#include <asm/pci-direct.h>\n",
                       "#include <asm/ps4.h>\n#include <asm/pci-direct.h>\n")
new = replace_once(new,
    "\tif (amd_iommu_irq_remap)\n\t\tamd_iommu_irq_remap = check_ioapic_information();",
    "\tif (amd_iommu_irq_remap && ps4sb_status() < 0)\n\t\tamd_iommu_irq_remap = check_ioapic_information();")
changes[path] = (old, new)

# Confirm the existing downstream selectors are present before writing.
for path, needle in [
    ("drivers/ps4/sb-aeolia.c", "irq_find_matching_fwspec(&fwspec, DOMAIN_BUS_ANY)"),
    ("drivers/iommu/amd/iommu.c", "x86_fwspec_is_aeolia(fwspec)"),
    ("arch/x86/kernel/apic/vector.c", "x86_fwspec_is_aeolia(fwspec)")]:
    if needle not in read(path):
        raise SystemExit("Missing existing selector: " + path)
for path, (old, new) in changes.items():
    if old != new:
        print("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
              fromfile="a/"+path, tofile="b/"+path)), end="")
        if args.apply:
            (root / path).write_text(new)
print("Applied source synchronization." if args.apply else "Preview only; rerun with --apply.")
