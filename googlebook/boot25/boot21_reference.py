"""Shared BOOT21-derived helpers; not a kernel build recipe."""
import hashlib, re
FILES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def check(v,m):
    if not v: raise RuntimeError(m)
def config(p):
    d={}
    for l in p.read_text().splitlines():
        m=re.fullmatch(r'CONFIG_(\w+)=(.*)',l)
        if m: d[m[1]]=m[2]
        m=re.fullmatch(r'# CONFIG_(\w+) is not set',l)
        if m: d[m[1]]='n'
    return d
