#!/usr/bin/env python3
"""Restore the Strawberry IRQ and IOMMU dependency chain in the PS4 ACK checkout."""
import argparse
from pathlib import Path
import difflib

p = argparse.ArgumentParser()
p.add_argument("tree", type=Path)
mode = p.add_mutually_exclusive_group()
mode.add_argument("--apply", action="store_true")
mode.add_argument("--check", action="store_true", help="Fail if the source still needs synchronization")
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
# Restore the remaining original IOMMU lifecycle decisions as a unit.
# Accept both the old 0012 implementation and the previously synced state.
if "if (ps4_is_baikal()) {" not in new:
    new = replace_once(new,
        r'''		iommu_disable(iommu);
		clear_translation_pre_enabled(iommu);
		pr_warn("Translation was enabled for IOMMU:%d but we are not in kdump mode\n",
			iommu->index);''',
        r'''		if (ps4_is_baikal()) {
			pr_info("PS4 Baikal: IOMMU:%d pre-enabled, preserving state\n",
				iommu->index);
		} else {
			iommu_disable(iommu);
			clear_translation_pre_enabled(iommu);
			pr_warn("Translation was enabled for IOMMU:%d but we are not in kdump mode\n",
				iommu->index);
		}''')
if "amd_iommu_pre_enabled && ps4_is_baikal()" not in new:
    new = replace_once(new,
        "\t/* Disable any previously enabled IOMMUs */\n\tif (!is_kdump_kernel() || amd_iommu_disabled)\n\t\tdisable_iommus();",
        "\t/* Disable any previously enabled IOMMUs */\n\tif (amd_iommu_pre_enabled && ps4_is_baikal())\n\t\tpr_info(\"PS4 Baikal: preserving pre-enabled IOMMU\\n\");\n\telse if (!is_kdump_kernel() || amd_iommu_disabled)\n\t\tdisable_iommus();")
new = replace_once(new,
    "\tif (no_iommu || (iommu_detected && !gart_iommu_aperture))\n\t\tgoto disable_snp;",
    "\tif (ps4_is_baikal())\n\t\tgoto disable_snp;\n\n\tif (no_iommu || (iommu_detected && !gart_iommu_aperture))\n\t\tgoto disable_snp;") if "\tif (ps4_is_baikal())\n\t\tgoto disable_snp;" not in new else new
for marker in ("if (ps4_is_baikal()) {", "amd_iommu_pre_enabled && ps4_is_baikal()", "if (ps4_is_baikal())\n\t\tgoto disable_snp;"):
    if marker not in new:
        raise SystemExit("Incomplete IOMMU lifecycle: " + marker)
changes[path] = (old, new)

path = "drivers/iommu/amd/iommu.c"
old = read(path)
new = old
if "#include <asm/ps4.h>" not in new:
    new = replace_once(new, "#include <asm/irq_remapping.h>\n",
                       "#include <asm/ps4.h>\n#include <asm/irq_remapping.h>\n")
if "amd_iommu_ps4_baikal_sony_device(" not in new:
    helper = """static bool amd_iommu_ps4_baikal_sony_device(struct device *dev)
{
	struct pci_dev *pdev;

	if (!ps4_is_baikal() || !dev_is_pci(dev))
		return false;
	pdev = to_pci_dev(dev);
	return pdev->vendor == PCI_VENDOR_ID_SONY &&
	       pdev->device >= PCI_DEVICE_ID_SONY_BAIKAL_ACPI &&
	       pdev->device <= PCI_DEVICE_ID_SONY_BAIKAL_XHCI;
}

"""
    anchor = "static int amd_iommu_def_domain_type(struct device *dev)\n"
    new = replace_once(new, anchor, helper + anchor)
if "if (ps4sb_status() >= 0 && !ps4_is_baikal())" not in new:
    anchor = "\t/* Always use DMA domain for untrusted device */\n\tif (dev_is_pci(dev) && to_pci_dev(dev)->untrusted)\n\t\treturn IOMMU_DOMAIN_DMA;"
    new = replace_once(new, anchor, anchor + """

	/* Preserve the original PS4 DMA policy; untrusted devices stay mapped. */
	if (ps4sb_status() >= 0 && !ps4_is_baikal())
		return IOMMU_DOMAIN_IDENTITY;
	if (amd_iommu_ps4_baikal_sony_device(dev) &&
	    !cc_platform_has(CC_ATTR_MEM_ENCRYPT) && !amd_iommu_snp_en)
		return IOMMU_DOMAIN_IDENTITY;""")
if "if (amd_iommu_ps4_baikal_sony_device(dev) &&" not in new:
    raise SystemExit("Incomplete PS4 DMA domain policy")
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
if args.check and any(old != new for old, new in changes.values()):
    raise SystemExit("PS4 IRQ/IOMMU dependency chain incomplete; review the diff before --apply")
print("Source synchronization verified." if args.check else "Applied source synchronization." if args.apply else "Preview only; rerun with --apply.")
