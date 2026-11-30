#!/usr/bin/env python3
"""Import original MT7668 WLAN and adapt ACK 6.18 cfg80211/BT interfaces.
Preview by default; reference tree and active config remain unchanged.
"""
import argparse
from pathlib import Path
import re

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('ack', type=Path)
p.add_argument('reference', type=Path)
p.add_argument('--apply', action='store_true')
a = p.parse_args()
ack, ref = a.ack.resolve(), a.reference.resolve()
if ack == ref or ack in ref.parents or ref in ack.parents:
    p.error('Use independent source trees')
for root, version in ((ack,(6,18,21)),(ref,(7,3,4))):
    s = (root/'Makefile').read_text()
    if tuple(int(re.search(r'^'+k+r'\s*=\s*(\d+)',s,re.M)[1]) for k in ('VERSION','PATCHLEVEL','SUBLEVEL')) != version:
        p.error('Unexpected kernel version: '+str(root))
base = Path('drivers/net/wireless/mediatek')
vendor = base/'mt76x8'
linux = vendor/'drv_wlan/MT6632/wlan/os/linux'
changes = {}

def replace(s, old, new):
    if s.count(old)!=1:
        p.error('Unexpected anchor: '+repr(old))
    return s.replace(old,new,1)

def stage(path, data, imported=False):
    old = (ack/path).read_bytes() if (ack/path).exists() else None
    if imported and old is not None and old!=data:
        p.error('Existing vendor file differs: '+str(path))
    changes[path] = old,data

# Verify the callback ABI before adapting vendor source.
h = re.sub(r'\s+',' ',(ack/'include/net/cfg80211.h').read_text())
for sig in ('unsigned int duration, u64 *cookie, const u8 *rx_addr)', 'struct cfg80211_mgmt_tx_params *params, u64 *cookie)', 'int radio_idx, unsigned int link_id, int *dbm)'):
    if sig not in h: p.error('ACK cfg80211 signature changed: '+sig)
files = {}
for f in sorted((ref/vendor).rglob('*')):
    if f.is_symlink(): p.error('Unexpected symlink: '+str(f))
    if f.is_file(): files[f.relative_to(ref)] = f.read_bytes()
for stem, prefix, header, counter in (
    ('gl_cfg80211.c','mtk_cfg80211','gl_cfg80211.h','prGlueInfo'),
    ('gl_p2p_cfg80211.c','mtk_p2p_cfg80211','gl_p2p_ioctl.h','prGlueP2pDevInfo')):
    path = linux/stem
    s = files[path].decode()
    for suffix in ('remain_on_channel','mgmt_tx'):
        start = s.index('int '+prefix+'_'+suffix+'(')
        end = s.index('\n}',start)+2
        fn = s[start:end]
        if suffix=='remain_on_channel':
            fn = replace(fn,'u64 cookie, const u8 *rx_addr)','u64 *cookie, const u8 *rx_addr)')
            fn = replace(fn,'\tdo {','\tif (!cookie)\n\t\treturn -EINVAL;\n\tif (rx_addr)\n\t\treturn -EOPNOTSUPP;\n\n\tdo {')
            if counter=='prGlueP2pDevInfo':
                fn = replace(fn,'\t\tDBGLOG(P2P, TRACE, "mtk_p2p_cfg80211_remain_on_channel:%d\\n", (INT_32) cookie);','\t\t*cookie = prGlueP2pDevInfo->u8Cookie++;\n\t\tDBGLOG(P2P, TRACE, "mtk_p2p_cfg80211_remain_on_channel:%d\\n", (INT_32) *cookie);')
                fn = replace(fn,'prMsgChnlReq->u8Cookie = cookie;','prMsgChnlReq->u8Cookie = *cookie;')
            else:
                fn = replace(fn,'prMsgChnlReq->u8Cookie = cookie;','*cookie = prGlueInfo->u8Cookie++;\n\t\tprMsgChnlReq->u8Cookie = *cookie;')
        else:
            fn = replace(fn,'u64 cookie)','u64 *cookie)')
            fn = replace(fn,'(params == 0))','(params == 0) || !cookie)')
            fn = replace(fn,'prMsgTxReq->u8Cookie = cookie;','*cookie = prGlueInfo->u8Cookie++;\n\t\tprMsgTxReq->u8Cookie = *cookie;')
            if counter=='prGlueP2pDevInfo':
                fn = replace(fn,'*pu8GlCookie = cookie;','*pu8GlCookie = *cookie;')
        s = s[:start]+fn+s[end:]
    files[path] = s.encode()
    path = linux/'include'/header
    s = files[path].decode()
    for suffix in ('remain_on_channel','mgmt_tx'):
        start = s.index('int '+prefix+'_'+suffix+'(')
        end = s.index(';',start)+1
        s = s[:start]+replace(s[start:end],'u64 cookie','u64 *cookie')+s[end:]
    files[path] = s.encode()
path = linux/'gl_p2p.c'
s = files[path].decode()
s = replace(s,'int ifindex, unsigned int dbm, int *type)\n{\n\tunsigned int out = dbm;\n\treturn mtk_p2p_cfg80211_get_txpower(wiphy, wdev, ifindex, &out);','int radio_idx, unsigned int link_id, int *dbm)\n{\n\treturn mtk_p2p_cfg80211_get_txpower(wiphy, wdev, link_id, dbm);')
files[path] = s.encode()
for path,data in files.items(): stage(path,data,True)

def edit(path, old, new):
    s = (ack/path).read_text()
    stage(path,(s if new in s else replace(s,old,new)).encode())
edit(base/'Kconfig','endif # WLAN_VENDOR_MEDIATEK','source "drivers/net/wireless/mediatek/mt76x8/Kconfig"\nendif # WLAN_VENDOR_MEDIATEK')
edit(base/'Makefile','obj-$(CONFIG_MT76_CORE)\t+= mt76/\n','obj-$(CONFIG_MT76_CORE)\t+= mt76/\nobj-$(CONFIG_MT76X8)\t+= mt76x8/\n')
path = Path('drivers/bluetooth/btmtksdio.c')
s = (ack/path).read_text()
for old,new in (('tci_sleep.mode = 0x5;','tci_sleep.mode = bdev->data->chipid == 0x7668 ? 0x0 : 0x5;'),('if (enable_autosuspend)','if (enable_autosuspend && bdev->data->chipid != 0x7668)')):
    if new not in s: s = replace(s,old,new)
stage(path,s.encode())
changed = [path for path,(old,new) in changes.items() if old!=new]
print(f'{len(files)} vendor files; {len(changed)} changed paths')
if a.apply:
    for path in changed:
        dest = ack/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(changes[path][1])
print('Applied' if a.apply else 'Preview only')
