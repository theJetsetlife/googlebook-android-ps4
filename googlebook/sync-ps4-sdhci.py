#!/usr/bin/env python3
"""Complete Strawberry's SDHCI BAR and DMA callback port on ACK 6.18.21."""
import argparse
import difflib
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('ack', type=Path)
g = p.add_mutually_exclusive_group()
g.add_argument('--apply', action='store_true')
g.add_argument('--check', action='store_true')
a = p.parse_args()
root = a.ack.resolve()
base = root / 'drivers/mmc/host'
version = (root / 'Makefile').read_text().splitlines()
for line in ('VERSION = 6', 'PATCHLEVEL = 18', 'SUBLEVEL = 21'):
    if line not in version:
        p.error('Expected ACK 6.18.21')
changes = {}
def edit(name, old, new):
    original = (base / name).read_text()
    current = changes.get(name, (original, original))[1]
    if new not in current:
        if current.count(old) != 1:
            p.error(f'{name}: unexpected source anchor {old!r}')
        current = current.replace(old, new, 1)
    changes[name] = (original, current)

edit('sdhci-pci.h', '\tvoid\t\t\t(*remove_host) (struct sdhci_pci_slot *, int);\n',
     '\tvoid\t\t\t(*remove_host) (struct sdhci_pci_slot *, int);\n\tint\t\t\t(*enable_dma) (struct sdhci_pci_slot *);\n')
edit('sdhci-pci.h', '\tint\t\t\tnum_slots;\t/* Slots on controller */\n',
     '\tint\t\t\tnum_slots;\t/* Slots on controller */\n\tint\t\t\tfirst_bar;\t/* First valid BAR */\n')
edit('sdhci-pci-core.c', '\tchip->num_slots = slots;\n\tchip->pm_retune = true;',
     '\tchip->num_slots = slots;\n\tchip->first_bar = first_bar;\n\tchip->pm_retune = true;')
edit('sdhci-pci-core.c', '\tpci_set_master(pdev);\n\n\treturn 0;\n}\n\nstatic void sdhci_pci_hw_reset',
     '\tpci_set_master(pdev);\n\n\tif (slot->chip->fixes && slot->chip->fixes->enable_dma) {\n\t\treturn slot->chip->fixes->enable_dma(slot);\n\t}\n\n\treturn 0;\n}\n\nstatic void sdhci_pci_hw_reset')
s = changes['sdhci-pci-core.c'][1]
for token in ('chip->first_bar = 0;', '.enable_dma\t= aeolia_enable_dma,', 'DMA_BIT_MASK(31)', 'sdhci_pci_probe_slot(pdev, chip, chip->first_bar, i)'):
    if token not in s:
        p.error('Missing PS4 SDHCI prerequisite: '+token)
pending = {name: (old, new) for name, (old,new) in changes.items() if old != new}
for name, (old,new) in pending.items():
    print(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+name,tofile='b/'+name)),end='')
if a.check and pending:
    p.exit(1, 'SDHCI synchronization incomplete\n')
if a.apply:
    for name, (_,new) in pending.items():
        (base/name).write_text(new)
print('SDHCI synchronization verified.' if a.apply or not pending else 'Preview only.')
