#!/usr/bin/env python3
"""Apply an opt-in stage-0-only ring-0 kernel diagnostic to Escape Velocity II.

Usage (from the root of a clean hardware-probe checkout):
    python3 apply_ps4_test1_kernel_probe.py --check
    python3 apply_ps4_test1_kernel_probe.py --apply
    make clean
    make -C src/directboot PC_IP=<PC_IP> PC_PORT=9031 EXTRA_CFLAGS=-DDB_TEST1_ONLY=1

No firmware addresses or hardware constants are changed. All existing arm stages,
hook paths and device operations are unchanged for the ordinary build.
"""
from pathlib import Path
import argparse
import difflib
import sys

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--check", action="store_true", help="verify exact source matches and show the proposed diff, without editing")
p.add_argument("--apply", action="store_true", help="apply changes to the checkout")
a = p.parse_args()
if not (a.check or a.apply) or (a.check and a.apply):
    p.error("select exactly one of --check or --apply")

root = Path.cwd()
patches = {
    "src/directboot/arm.c": [
        (
            '#include "db.h"\nstruct db_state g_db',
            '#include "db.h"\n#ifndef DB_TEST1_ONLY\n#define DB_TEST1_ONLY 0\n#endif\nstruct db_state g_db'
        ),
        (
            '    a->result = -(s64)(100 + st);                   /* stays negative if the step does not finish */\n    if (st == 0) {',
            '    a->result = -(s64)(100 + st);                   /* stays negative if the step does not finish */\n'
            '    /* Test 1 exercises the identical syscall-11 entry but never enables arm1..arm9. */\n'
            '    if (DB_TEST1_ONLY && st != 0) FAIL(12, "TEST1: nonzero arm stage disabled");\n'
            '    if (st == 0) {'
        ),
        (
            '        /* refuse BEFORE the DMAP proof: that dereferences an address built from the row\'s globals, and for an',
            '        /* The version/symbol selection above executes in ring 0, but modifies no OrbisOS kernel state.\n'
            '         * In this diagnostic-only build, report success before the phys_avail/DMAP gate.\n'
            '         * The regular build keeps the existing fail-closed arm0 behavior intact. */\n'
            '        if (DB_TEST1_ONLY) {\n'
            '            rec_s(log, T_NOTE, kbase, g_k.icc_nowait, "TEST1 kernel base | icc_query_nowait offset");\n'
            '            /* CPU inventory is deliberately read in the syscall-11 ring-0 callback. */\n'
            '            u32 eax, ebx, ecx, edx;\n'
            '            __asm__ volatile("cpuid" : "=a"(eax), "=b"(ebx), "=c"(ecx), "=d"(edx)\n'
            '                             : "a"(0), "c"(0));\n'
            '            int authentic_amd = (ebx == 0x68747541u && edx == 0x69746e65u &&\n'
            '                                 ecx == 0x444d4163u);\n'
            '            rec_s(log, T_NOTE, ((u64)ebx << 32) | edx, ecx,\n'
            '                  "TEST1 CPU vendor EBX:EDX | ECX");\n'
            '            __asm__ volatile("cpuid" : "=a"(eax), "=b"(ebx), "=c"(ecx), "=d"(edx)\n'
            '                             : "a"(1), "c"(0));\n'
            '            u32 family = (eax >> 8) & 15u;\n'
            '            if (family == 15u) family += (eax >> 20) & 255u;\n'
            '            rec_s(log, T_NOTE, family, ((u64)eax << 32) | ebx,\n'
            '                  "TEST1 CPU family | CPUID.1 EAX:EBX");\n'
            '            rec_s(log, T_NOTE, ((u64)ecx << 32) | edx, DB_RDCR(3),\n'
            '                  "TEST1 CPUID.1 ECX:EDX | CR3");\n'
            '            if (authentic_amd && family == 0x16u) {\n'
            '                /* Read only. EDK II Ps4UartLib discovers ECAM using this MSR. */\n'
            '                u64 cfg = db_rdmsr(0xC0010058u);\n'
            '                rec_s(log, T_NOTE, cfg, cfg & 0x0000FFFFFFF00000ull,\n'
            '                      "TEST1 MMIO_CFG MSR | ECAM physical base (bit 0=enabled)");\n'
            '            } else {\n'
            '                rec_s(log, T_NOTE, family, 0,\n'
            '                      "TEST1 not Jaguar family16; MMIO_CFG MSR not read");\n'
            '            }\n'
            '            rec_s(log, T_GATE, 0, 1, "TEST1 ring0 firmware checks complete; no hook or takeover");\n'
            '            a->s_kbase = kbase;\n'
            '            a->result = 0;\n'
            '            return 0;\n'
            '        }\n'
            '        /* refuse BEFORE the DMAP proof: that dereferences an address built from the row\'s globals, and for an'
        ),
    ],
    "src/directboot/user.c": [
        (
            '#include "db.h"\nstruct db_cfg',
            '#include "db.h"\n#ifndef DB_TEST1_ONLY\n#define DB_TEST1_ONLY 0\n#endif\nstruct db_cfg'
        ),
        (
            '        for (u32 st = 0; st < DB_ARM_STEPS && a.result == 0; st++) {',
            '        for (u32 st = 0; st < (DB_TEST1_ONLY ? 1u : DB_ARM_STEPS) && a.result == 0; st++) {'
        ),
        (
            '        if (a.result == 0) {\n            rec_s(c, T_STAGE, 3, 0, "install hook (all CPUs stopped)");',
            '        if (a.result == 0 && !DB_TEST1_ONLY) {\n            rec_s(c, T_STAGE, 3, 0, "install hook (all CPUs stopped)");'
        ),
        (
            '    if (a.result == 0) {\n        rec_s(c, T_NOTE, 0, 0, "ARMED - sync, then taking over NOW (display still live); squares top-left show progress");',
            '    if (a.result == 0 && DB_TEST1_ONLY) {\n'
            '        rec_s(c, T_NOTE, 1, 0, "TEST1 PASSED: ring0 arm0 returned; no install, no takeover");\n'
            '    } else if (a.result == 0) {\n'
            '        rec_s(c, T_NOTE, 0, 0, "ARMED - sync, then taking over NOW (display still live); squares top-left show progress");'
        ),
        (
            '    rec(c, T_END, c->nrec, (u64)(a.result == 0) << 8, 0, 0);',
            '    rec(c, T_END, c->nrec, (u64)(a.result == 0 && !DB_TEST1_ONLY) << 8, 0, 0);'
        ),
        (
            '    sys6(SYS_close, fd, 0, 0, 0, 0, 0);\n    if (a.result == 0) {',
            '    sys6(SYS_close, fd, 0, 0, 0, 0, 0);\n    if (a.result == 0 && !DB_TEST1_ONLY) {'
        ),
    ],
}

# USB mirrors the exact ring-0 records through the EXISTING user.c transport half.
# It is not a userland hardware probe. The kernel-only diagnostics execute in db_arm.
# No filesystem operations execute in ring 0; USB is required to be mounted as /mnt/usb0 or /mnt/usb1.
patches["src/directboot/user.c"].extend([
    (
        '#define SYS_close       6\n',
        '#define SYS_close       6\n'
        '#if DB_TEST1_ONLY\n'
        '#define SYS_open        5\n'
        '#define SYS_fsync       95\n'
        '#define O_USB_CREATE    (0x0001 | 0x0200 | 0x0800) /* WRONLY|CREAT|EXCL (FreeBSD) */\n'
        'static long g_usb_fd = -1;\n'
        'static int g_usb_failed;\n'
        '#endif\n'
    ),
    (
        'static long connect_pc(void)\n',
        '#if DB_TEST1_ONLY\n'
        '/* Require a mounted writable USB volume.  Use a unique name; never truncate an old log. */\n'
        'static long open_usb_log(void)\n'
        '{\n'
        '    long ts[2] = {0, 0};\n'
        '    if (sys6(SYS_clock_gettime, 0, (long)ts, 0, 0, 0, 0) < 0) return -1;\n'
        '    u32 lo, hi;\n'
        '    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));\n'
        '    u64 unique = (((u64)hi << 32) | lo) ^ ((u64)ts[0] << 20) ^ (u64)ts[1];\n'
        '    char path[] = "/mnt/usb0/PS4-HAL-TEST1-0000000000000000.bin";\n'
        '    char *id = path + sizeof("/mnt/usb0/PS4-HAL-TEST1-") - 1;\n'
        '    static const char hex[] = "0123456789abcdef";\n'
        '    for (u32 i = 0; i < 16; ++i) id[i] = hex[(unique >> (60 - 4 * i)) & 15];\n'
        '    for (char dev = \'0\'; dev <= \'1\'; ++dev) {\n'
        '        path[8] = dev;\n'
        '        long f = sys6(SYS_open, (long)path, O_USB_CREATE, 0644, 0, 0, 0);\n'
        '        if (f < 0) continue;\n'
        '        if (send_all(f, DIAG_MAGIC, 8) == 0 &&\n'
        '            sys6(SYS_fsync, f, 0, 0, 0, 0, 0) >= 0) return f;\n'
        '        sys6(SYS_close, f, 0, 0, 0, 0, 0);\n'
        '        return -1; /* created a file but could not write it: do not proceed */\n'
        '    }\n'
        '    return -1;\n'
        '}\n'
        '#endif\n'
        'static long connect_pc(void)\n'
    ),
    (
        'static int flush(long fd, struct diag_ctx *c)\n'
        '{\n'
        '    int r = send_all(fd, c->out, c->len);\n'
        '    c->len = 0;\n'
        '    return r;\n'
        '}\n',
        'static int flush(long fd, struct diag_ctx *c)\n'
        '{\n'
        '    int r = send_all(fd, c->out, c->len);\n'
        '#if DB_TEST1_ONLY\n'
        '    if (g_usb_fd < 0 || send_all(g_usb_fd, c->out, c->len) != 0 ||\n'
        '        sys6(SYS_fsync, g_usb_fd, 0, 0, 0, 0, 0) < 0) g_usb_failed = 1;\n'
        '#endif\n'
        '    c->len = 0;\n'
        '#if DB_TEST1_ONLY\n'
        '    return (r || g_usb_failed) ? -1 : 0;\n'
        '#else\n'
        '    return r;\n'
        '#endif\n'
        '}\n'
    ),
    (
        '    c->magic = DIAG_CTX_MAGIC; c->out = lb + 0x1000; c->cap = LOG_SIZE - 0x1000;\n'
        '    send_all(fd, DIAG_MAGIC, 8);\n',
        '    c->magic = DIAG_CTX_MAGIC; c->out = lb + 0x1000; c->cap = LOG_SIZE - 0x1000;\n'
        '#if DB_TEST1_ONLY\n'
        '    g_usb_fd = open_usb_log();\n'
        '    if (g_usb_fd < 0) {\n'
        '        send_all(fd, DIAG_MAGIC, 8);\n'
        '        rec_s(c, T_ERR, 77, 0, "TEST1: cannot create or fsync USB file; abort before ring0");\n'
        '        send_all(fd, c->out, c->len);\n'
        '        sys6(SYS_close, fd, 0, 0, 0, 0, 0);\n'
        '        return 3;\n'
        '    }\n'
        '#endif\n'
        '    send_all(fd, DIAG_MAGIC, 8);\n'
    ),
    (
        '            flush(fd, c);\n'
        '            msleep(100);\n',
        '            flush(fd, c);\n'
        '#if DB_TEST1_ONLY\n'
        '            if (g_usb_failed) { a.result = -77; break; }\n'
        '#endif\n'
        '            msleep(100);\n'
    ),
    (
        '            rec_s(c, T_STAGE, 20 + st, 1, stepname[st]);\n'
        '            flush(fd, c);\n',
        '            rec_s(c, T_STAGE, 20 + st, 1, stepname[st]);\n'
        '            flush(fd, c);\n'
        '#if DB_TEST1_ONLY\n'
        '            if (g_usb_failed) { a.result = -77; break; }\n'
        '#endif\n'
    ),
    (
        '    sys6(SYS_close, fd, 0, 0, 0, 0, 0);\n'
        '    if (a.result == 0 && !DB_TEST1_ONLY) {\n',
        '    sys6(SYS_close, fd, 0, 0, 0, 0, 0);\n'
        '#if DB_TEST1_ONLY\n'
        '    if (g_usb_fd >= 0) {\n'
        '        if (sys6(SYS_fsync, g_usb_fd, 0, 0, 0, 0, 0) < 0) g_usb_failed = 1;\n'
        '        sys6(SYS_close, g_usb_fd, 0, 0, 0, 0, 0);\n'
        '    }\n'
        '    if (g_usb_failed) return 4;\n'
        '#endif\n'
        '    if (a.result == 0 && !DB_TEST1_ONLY) {\n'
    )
])

proposed = {}
for filename, transformations in patches.items():
    path = root / filename
    if not path.is_file():
        sys.exit(f"FAIL: {filename} not found. Run this from your hardware-probe checkout root.")
    original = path.read_text(encoding="utf-8")
    changed = original
    for old, new in transformations:
        n = changed.count(old)
        if n != 1:
            sys.exit(f"FAIL: {filename}: exact matching context found {n} times; source has changed. No files edited.")
        changed = changed.replace(old, new, 1)
    proposed[path] = (original, changed)
for path, (original, changed) in proposed.items():
    diff = difflib.unified_diff(original.splitlines(keepends=True), changed.splitlines(keepends=True),
                                fromfile="a/"+str(path.relative_to(root)),
                                tofile="b/"+str(path.relative_to(root)))
    print("".join(diff), end="")
if a.apply:
    for path, (_, changed) in proposed.items():
        path.write_text(changed, encoding="utf-8")
    print("APPLIED: stage-0-only ring-0 test gate. Normal build unchanged unless DB_TEST1_ONLY=1.")
else:
    print("CHECK PASSED: exact contexts matched; no files edited.")
