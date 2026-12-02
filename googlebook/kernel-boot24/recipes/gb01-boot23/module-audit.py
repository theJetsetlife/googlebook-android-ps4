#!/usr/bin/env python3
"""Report evidence for all 11 stock module ABI mismatches; no writes to images."""
import argparse,re
from pathlib import Path
from boot21_reference import config
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--log',type=Path,required=True);a=p.parse_args();c=config(a.kernel/'.config');b=a.kernel/'modules.builtin';names={Path(x).name.removesuffix('.ko').replace('-','_') for x in b.read_text().splitlines()} if b.is_file() else set()
for n in sorted(set(re.findall(r'module ([\w-]+): .*section size must match',a.log.read_text(errors='replace')))):
 print(n,'built-in (modules.builtin)' if n in names else 'not proven built-in')
print('Known PS4 interface config:')
for k in ('PS4_CPUFREQ','SND_HDA_CORE','CDROM','BLK_DEV_SR','RFKILL','PPS','PTP_1588_CLOCK','CRYPTO_LIB_ARC4','CFG80211','MAC80211','IWLWIFI','IWLMVM'):print(k,c.get(k,'absent'))
print('Do not load incompatible stock .ko files or force module ABI checks. Intel iwlwifi/iwlmvm are not PS4 MT7668 drivers.')
