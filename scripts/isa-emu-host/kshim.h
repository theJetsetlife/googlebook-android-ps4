/* Userspace shim: lets the kernel's isa_emu sources compile and run on a host. */
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef int8_t s8; typedef int16_t s16; typedef int32_t s32; typedef int64_t s64;
#define __user
#define __init
#define __ro_after_init
#define __setup(a,b)
#define early_initcall(f)
#define min(a,b) ((a)<(b)?(a):(b))
#define pr_info(...) ((void)0)
#define pr_warn_ratelimited(...) ((void)0)
#define X86_EFLAGS_CF 0x0001UL
#define X86_EFLAGS_ZF 0x0040UL
#define X86_EFLAGS_SF 0x0080UL
#define X86_EFLAGS_OF 0x0800UL
#include <signal.h>

#define X86_VENDOR_AMD 2
#define X86_FEATURE_AVX 1
#define X86_FEATURE_XSAVE 2
struct pt_regs { unsigned long r15,r14,r13,r12,bp,bx,r11,r10,r9,r8,ax,cx,dx,si,di,orig_ax,ip,cs,flags,sp,ss; };
struct xregs_state {
	struct { u32 mxcsr; u32 xmm_space[64]; } i387;
	struct { u64 xfeatures; } header;
	u8 ymmh[16][16];
};
#define XFEATURE_MASK_SSE 2
#define XFEATURE_YMM 2
static inline void *get_xsave_addr(struct xregs_state *xs, int f) { (void)f; return (u8 *)xs->ymmh - 0; }
static inline void *xstate_addr_for_write(struct xregs_state *xs, int f) { (void)f; return (u8 *)xs->ymmh; }
extern struct xregs_state g_xs;
static inline struct xregs_state *fpu_emu_begin(void) { return &g_xs; }
static inline void fpu_emu_end(void) {}
struct kcpu { int x86_vendor; int x86; } ;
static struct kcpu boot_cpu_data = { X86_VENDOR_AMD, 0x16 };
#define boot_cpu_has(f) 1
#define user_64bit_mode(r) 1
extern int g_sigsegv; extern int g_last_kind;
#ifndef SI_KERNEL
#define SI_KERNEL 0x80
#endif
#define force_sig_fault(a,b,c) (g_sigsegv++)
#ifdef REAL_COPY
static inline unsigned long copy_from_user(void *d, const void *s, unsigned long n) { memcpy(d,s,n); return 0; }
static inline unsigned long copy_to_user(void *d, const void *s, unsigned long n) { memcpy(d,s,n); return 0; }
#else
static inline unsigned long copy_from_user(void *d, const void *s, unsigned long n) { (void)s; memset(d,0,n); return 0; }
static inline unsigned long copy_to_user(void *d, const void *s, unsigned long n) { (void)d;(void)s;(void)n; return 0; }
#endif
typedef struct { long v; } atomic64_t;
static inline long atomic64_inc_return(atomic64_t *a) { return ++a->v; }
static struct { char comm[16]; } kcur;
#define current (&kcur)
#define task_pid_nr(x) 1
#define task_tgid_nr(x) 1
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define max(a,b) ((a)>(b)?(a):(b))
