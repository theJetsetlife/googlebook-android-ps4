/* ve_offsets_1402.h -- Velocity Escape EDK II kernel offsets, firmware 14.02
 *
 * Source: PS4-14.02-offsets.zip (ps4-hen-1402 / pup1402 derivation)
 *
 * Confidence legend (from the derivation toolchain):
 *   PROVEN  -- byte-checked against the 14.02 kernel dump via ksdk symbol table
 *   DERIVED -- shift-corrected relative to a PROVEN anchor in the same region
 *   ASSUMED -- carried from 14.00; no 14.02 dump coverage (SceShellCore / userland)
 *
 * Velocity Escape only uses the kernel symbols below.  SceShellCore /
 * SceShellUI / SceRemotePlay offsets from the HEN table are NOT included --
 * we exit Orbis entirely before those processes matter.
 *
 * All values are RVAs from KERNEL_BASE (kernel .text load address).
 * Add KERNEL_BASE at runtime to get the absolute virtual address.
 */

#pragma once
#include <stdint.h>

/* -----------------------------------------------------------------------
 * Runtime kernel base for 14.02
 * Provided by the kexec stub in the info block; reproduced here for
 * reference.  The payload reads the actual value from the info block --
 * do NOT hard-code this in position-dependent code.
 * --------------------------------------------------------------------- */
#define VE_KERNEL_BASE_1402  UINT64_C(0xFFFFFFFF82200000)

/* -----------------------------------------------------------------------
 * Data segment symbols (RVA from kernel base)
 * These are in the data/BSS region.  Shifts relative to 14.00 are +0
 * (table region) unless noted.
 * --------------------------------------------------------------------- */

/* kernel sysent table -- used to locate the syscall dispatch array      */
#define VE_SYSENT            UINT64_C(0x01102B70)  /* PROVEN */

/* prison0 -- escape to root jail                                        */
#define VE_PRISON0           UINT64_C(0x0111FA18)  /* PROVEN */

/* rootvnode -- reference for chroot / VFS teardown                     */
#define VE_ROOTVNODE         UINT64_C(0x02136E90)  /* PROVEN */

/* allproc -- process list head; walk to find / signal Orbis procs      */
#define VE_ALLPROC           UINT64_C(0x01B28538)  /* PROVEN */

/* M_TEMP -- kernel malloc type tag used by our allocations              */
#define VE_M_TEMP            UINT64_C(0x01520D00)  /* PROVEN */

/* FPU context save area -- must save/restore around FPU use            */
#define VE_FPU_CTX           UINT64_C(0x026542C0)  /* PROVEN */

/* -----------------------------------------------------------------------
 * Text segment -- kernel function RVAs
 * --------------------------------------------------------------------- */

/* XFAST_SYSCALL entry trampoline -- lowest anchor; shift = +0          */
#define VE_XFAST_SYSCALL     UINT64_C(0x000001C0)  /* PROVEN / anchor */

/* Core memory primitives                                                */
#define VE_MALLOC            UINT64_C(0x00009520)  /* PROVEN */
#define VE_FREE              UINT64_C(0x000096E0)  /* PROVEN */
#define VE_MEMCPY            UINT64_C(0x002BDB50)  /* PROVEN */
#define VE_MEMSET            UINT64_C(0x001FA900)  /* PROVEN */
#define VE_MEMCMP            UINT64_C(0x003950F0)  /* PROVEN */
#define VE_STRLEN            UINT64_C(0x0036B910)  /* PROVEN */
#define VE_STRSTR            UINT64_C(0x0021D420)  /* PROVEN */
#define VE_PRINTF            UINT64_C(0x002E0B20)  /* PROVEN */

/* sx (shared-exclusive) lock -- needed for allproc walk                */
#define VE_SX_XLOCK          UINT64_C(0x000A3840)  /* PROVEN */
#define VE_SX_XUNLOCK        UINT64_C(0x000A3A00)  /* PROVEN */

/* FPU kernel context                                                    */
#define VE_FPU_KERN_ENTER    UINT64_C(0x001E0620)  /* PROVEN */
#define VE_FPU_KERN_LEAVE    UINT64_C(0x001E06E0)  /* PROVEN */

/* vm_map -- used to validate / release Orbis mappings before DXE       */
#define VE_VM_MAP_LOCK_READ      UINT64_C(0x002F7E80)  /* PROVEN */
#define VE_VM_MAP_UNLOCK_READ    UINT64_C(0x002F7ED0)  /* PROVEN */
#define VE_VM_MAP_LOOKUP_ENTRY   UINT64_C(0x002F84C0)  /* PROVEN */
#define VE_VMSPACE_ACQUIRE_REF   UINT64_C(0x002F7CF0)  /* DERIVED */
#define VE_VMSPACE_FREE          UINT64_C(0x002F7B20)  /* DERIVED */

/* proc_rwmem -- read/write arbitrary process memory (teardown use)     */
#define VE_PROC_RWMEM        UINT64_C(0x00366D80)  /* PROVEN */

/* eventhandler_register -- used to hook shutdown/reboot events         */
#define VE_EVENTHANDLER_REGISTER UINT64_C(0x00224920)  /* PROVEN */

/* kern_reboot -- trigger clean Orbis shutdown path if needed           */
#define VE_KERN_REBOOT       UINT64_C(0x003A2BC0)  /* PROVEN (pup1402) */

/* kmem_alloc -- large contiguous kernel allocations for HOB staging    */
#define VE_KMEM_ALLOC        UINT64_C(0x00466920)  /* PROVEN (pup1402) */

/* vm_map_insert / delete / protect -- for carving out HOB region       */
#define VE_VM_MAP_INSERT     UINT64_C(0x002F9080)  /* PROVEN (pup1402) */
#define VE_VM_MAP_DELETE     UINT64_C(0x002FA980)  /* PROVEN (pup1402) */
#define VE_VM_MAP_FINDSPACE  UINT64_C(0x002FAF40)  /* PROVEN (pup1402) */
#define VE_VM_MAP_PROTECT    UINT64_C(0x002FCCE0)  /* PROVEN (pup1402) */

/* create_thread -- wake secondary cores after Orbis hands off          */
#define VE_CREATE_THREAD     UINT64_C(0x0004C6C0)  /* PROVEN (pup1402) */

/* kernel_map -- global vm_map pointer for kernel address space         */
#define VE_KERNEL_MAP        UINT64_C(0x022D1D50)  /* PROVEN (pup1402) */

/* -----------------------------------------------------------------------
 * proc structure field offsets (from struct proc base)
 * Unchanged from 14.00 (ASSUMED -- no 14.02 coverage of proc layout).
 * --------------------------------------------------------------------- */
#define VE_PROC_P_COMM_OFF   0x454U   /* char p_comm[MAXCOMLEN+1] */
#define VE_PROC_PATH_OFF     0x474U   /* char *p_path */

/* -----------------------------------------------------------------------
 * Convenience macro: RVA -> absolute VA
 * kbase must be the runtime kernel base read from the kexec info block.
 * --------------------------------------------------------------------- */
#define VE_SYM(kbase, rva)  ((kbase) + (uint64_t)(rva))
