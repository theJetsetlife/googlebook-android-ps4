#!/usr/bin/env python3
"""Upgrade the existing GB01 root-retry loader, keeping the original source intact."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

READ = r'''static const char *read_problem;
static long read_result;
static unsigned long long read_progress;

static void log_number(const char *label, long value)
{
    char buf[32];
    unsigned long n = (unsigned long)value;
    unsigned int pos = sizeof(buf);
    buf[--pos] = 0;
    if (value < 0) n = 0UL - n;
    do { buf[--pos] = '0' + n % 10; n /= 10; } while (n);
    if (value < 0) buf[--pos] = '-';
    log_msg(label);
    log_msg(buf + pos);
}

static int read_file(const char *path, char **ptr, unsigned long long *sz,
                     unsigned long long limit)
{
    int fd;
    off_t length;
    char *buf;
    size_t done = 0;
    *ptr = NULL;
    *sz = 0;
    read_progress = 0;
    fd = open(path, O_RDONLY);
    read_result = fd;
    if (fd < 0) { read_problem = "open failed"; return -1; }
    length = lseek(fd, 0, SEEK_END);
    read_result = length;
    if (length <= 0 || (unsigned long long)length > limit) {
        read_problem = length <= 0 ? "seek/empty file" : "file exceeds size limit";
        close(fd); return -1;
    }
    read_result = lseek(fd, 0, SEEK_SET);
    if (read_result != 0) { read_problem = "seek to start failed"; close(fd); return -1; }
    buf = mmap(NULL, (size_t)length + 1, PROT_READ | PROT_WRITE,
               MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED || !buf) {
        read_problem = "memory mapping failed"; read_result = -1;
        close(fd); return -1;
    }
    while (done < (size_t)length) {
        size_t want = (size_t)length - done;
        if (want > 1048576) want = 1048576;
        ssize_t n = read(fd, buf + done, want);
        read_result = n;
        if (n <= 0 || (size_t)n > want) {
            read_problem = "read failed or premature EOF";
            munmap(buf, (size_t)length + 1); close(fd); return -1;
        }
        done += (size_t)n;
        read_progress = done;
    }
    read_result = close(fd);
    if (read_result != 0) {
        read_problem = "close failed";
        munmap(buf, (size_t)length + 1); return -1;
    }
    buf[length] = 0;
    *ptr = buf;
    *sz = (unsigned long long)length;
    return 0;
}

'''

SCAN = r'''    // GB01 recovery v2: transactional USB-only loading, no platform setup yet.
    char *kernel = NULL, *initrd = NULL, *cmdline = NULL, *vramstr = NULL;
    unsigned long long kernel_size = 0, initrd_size = 0, cmdline_size = 0, vramstr_size = 0;
    int vram_mb = 0, ready = 0;
    char path[4][48];
    const char *names[4] = {"bzImage", "initramfs.cpio.gz", "bootargs.txt", "vram.txt"};
    const unsigned long long limits[4] = {128ULL << 20, 64ULL << 20, 4096, 16};
    char **ptrs[4] = {&kernel, &initrd, &cmdline, &vramstr};
    unsigned long long *sizes[4] = {&kernel_size, &initrd_size, &cmdline_size, &vramstr_size};
    const int order[4] = {2, 3, 0, 1};
    log_msg("GB01 recovery v2: scanning USB roots");
    for (int round = 0; round < 121 && !ready; ++round) {
        for (int root = 0; root < 8 && !ready; ++root) {
            int failed = -1;
            read_problem = NULL;
            for (int j = 0; j < 4; ++j) {
                const char *prefix = "/mnt/usb0/";
                int k = 0;
                while (prefix[k]) { path[j][k] = prefix[k]; ++k; }
                path[j][8] = '0' + root;
                for (int n = 0; ; ++n) {
                    path[j][k+n] = names[j][n];
                    if (!names[j][n]) break;
                }
            }
            // No double open/preflight: each attempt owns just one fd at a time.
            for (int j = 0; j < 4; ++j) {
                int ix = order[j];
                if (read_file(path[ix], ptrs[ix], sizes[ix], limits[ix])) {
                    failed = ix; break;
                }
            }
            if (failed < 0 && validate_boot_set(kernel, kernel_size, initrd, initrd_size,
                 cmdline, cmdline_size, vramstr, vramstr_size, &vram_mb)) {
                failed = 0; read_problem = "boot set validation failed";
                read_result = -1; read_progress = 0;
            }
            if (failed < 0) {
                ready = 1;
                munmap(vramstr, vramstr_size + 1);
                vramstr = NULL; vramstr_size = 0;
                log_msg("GB01 recovery v2: complete boot set selected");
                log_msg(path[0]);
                break;
            }
            if (round == 0 || round == 120 || failed != 2) {
                // Report real return values, not assumed errno ABI.
                log_msg(path[failed]);
                log_msg(read_problem ? read_problem : "unknown failure");
                log_number("return value:", read_result);
                log_number("bytes read:", (long)read_progress);
            }
            for (int j = 0; j < 4; ++j) {
                if (*ptrs[j]) munmap(*ptrs[j], *sizes[j] + 1);
                *ptrs[j] = NULL; *sizes[j] = 0;
            }
            vram_mb = 0;
        }
        if (!ready && round < 120) {
            const struct timespec delay = { .tv_sec = 0, .tv_nsec = 500000000L };
            nanosleep(&delay, NULL);
        }
    }
    if (!ready) {
        log_msg("GB01 recovery v2: no complete boot set; clean return");
        alert("GB01 recovery v2: USB files unavailable. Reinsert USB and retry.");
        return 1;
    }

'''


def transform(s):
    # Only upgrade the previous known root-retry source, not arbitrary upstream versions.
    markers = ('static const char *read_problem;', 'static unsigned int le32(',
               '    // A complete Googlebook boot set must come from one USB device.',
               '    // Launch kernel exploit', 'int main(void)',
               '    // Firmware detection and blob selection',
               '    // southbridge', 'int sb_val = get_sb_id();')
    for m in markers:
        if s.count(m) != 1:
            raise ValueError('Expected exactly one source marker: ' + m)
    a = s.index(markers[0]); b = s.index(markers[1], a)
    s = s[:a] + READ + s[b:]
    a = s.index(markers[2]); b = s.index(markers[3], a)
    # Original selection includes alert, globals and firmware detection; preserve all but
    # defer it until a complete file set exists. Early error returns must free the set.
    main = s.index(markers[4]); brace = s.index('{', main) + 1
    f = s.index(markers[5], brace)
    original_setup = s[brace:f]
    if not all(x in original_setup for x in ('sigaction(SIGSTOP', 'sigaction(SIGTERM', 'sigaction(SIGKILL')):
        raise ValueError('Unexpected initial signal handling')
    platform = s[f:a]
    if platform.count('return 1;') != 2:
        raise ValueError('Unexpected platform validation failure paths')
    cleanup = ('if (kernel) munmap(kernel, kernel_size + 1);\n'
               '        if (initrd) munmap(initrd, initrd_size + 1);\n'
               '        if (cmdline) munmap(cmdline, cmdline_size + 1);\n'
               '        return 1;')
    platform = platform.replace('return 1;', cleanup)
    # Don't change shared signal dispositions for failed reads or platform checks.
    # Retain the existing handoff-only SIGTERM behavior, omit impossible STOP/KILL ignores.
    final_setup = ('    // The boot set and platform have passed validation.\n'
                   '    struct sigaction sa = { .sa_handler = SIG_IGN, .sa_flags = 0 };\n'
                   '    sigaction(SIGTERM, &sa, NULL);\n'
                   '    alert("GB01 recovery v2: validated USB-root boot set");\n\n')
    return s[:brace] + '\n' + SCAN + platform + final_setup + s[b:]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--prepare-only', action='store_true')
    p.add_argument('--jobs', type=int, default=min(8, os.cpu_count() or 1))
    a = p.parse_args()
    src, out = a.source.resolve(), a.out.resolve()
    if out.exists() or src == out or src in out.parents:
        p.error('Choose a new output directory outside the source tree')
    mainpath = src / 'linux/main-aio.c'
    if not mainpath.is_file() or not (src/'linux/Makefile').is_file():
        p.error(f'Missing existing root-retry source: {src}')
    try:
        patched = transform(mainpath.read_text())
    except ValueError as e:
        p.error(str(e))
    for tool in ['gcc'] + ([] if a.prepare_only else ['make','ld','ar','objcopy','yasm']):
        if not shutil.which(tool): p.error(f'Missing build dependency: {tool}')
    out.mkdir(parents=True)
    work = out/'ps4-linux-loader-master'
    shutil.copytree(src, work, symlinks=True)
    (work/'linux/main-aio.c').write_text(patched)
    linux = work/'linux'
    subprocess.run(['gcc','-fsyntax-only','-isystem','../freebsd-headers','-nostdinc','-ffreestanding','-DVRAM_MB_DEFAULT=1024','main-aio.c'],cwd=linux,check=True)
    if a.prepare_only:
        print('Prepared source:',work); return
    subprocess.run(['make','clean'],cwd=linux,check=True)
    subprocess.run(['make',f'-j{max(1,a.jobs)}','payloads/linux-1024mb.bin'],cwd=linux,check=True)
    artifact = linux/'payloads/linux-1024mb.bin'
    data = artifact.read_bytes()
    if not 0 < len(data) <= 512*1024 or data.startswith(b'\x7fELF'):
        raise ValueError('Unexpected raw payload format/size')
    for name in ('launcher.bin','googlebook-loader.bin'):
        (out/name).write_bytes(data)
    (out/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name in ('launcher.bin','googlebook-loader.bin')))
    print('New launcher:',out/'launcher.bin')

if __name__ == '__main__':
    try: main()
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        sys.exit(f'ERROR: {e}')
