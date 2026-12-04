/* fw_offsets_1402.h -- PS4 firmware 14.02 kernel symbol offsets
 *
 * KERNEL_BASE = 0xFFFFFFFF82200000  (static; before KASLR slide)
 * All values are RVAs from KERNEL_BASE.
 *
 * Grade key:
 *   PROVEN     -- byte-verified against retail 14.02 kernel dump
 *                 (ps4debug-NG init_1402sdk guard: 8/8 bytes checked)
 *   DERIVED    -- ps4debug-NG region-shift confirmed against dump
 *   DATA_FIXED -- fixed linked address; NG1402 == GoldHEN1300 == kpayload1402
 *   ASSUMED    -- carried from 14.00; unverifiable without userland dump
 *
 * Sources:
 *   - ps4debug-NG init_1402sdk / patch_1402_v119 (NG guard table)
 *   - kpayload offsets struct (ps4-hen port, 1402.c proven entries)
 *   - scan/derive_1402.py byte-verification against kernel_1402.bin
 *   - scan/ksdk_1402.json (21 PROVEN, 7 DATA_FIXED)
 *
 * Verified: all PROVEN and DERIVED RVAs byte-checked against
 * the uploaded 14.02 kernel text dump (13,625,472 bytes, ELF PT_LOAD
 * p_offset=0; RVA == file offset for the text segment).
 */

#pragma once
#include <stdint.h>

#define KERNEL_BASE_1402  UINT64_C(0xFFFFFFFF82200000)
#define SYM_1402(rva)     (KERNEL_BASE_1402 + (uint64_t)(rva))

/* ------------------------------------------------------------------ */
/*  DATA SYMBOLS  (fixed linked addresses; DATA_FIXED)                 */
/* ------------------------------------------------------------------ */

#define K1402_XFAST_SYSCALL          0x000001C0ULL /* PROVEN  */
#define K1402_SYSENT                 0x01102B70ULL /* DATA_FIXED */
#define K1402_PRISON0                0x0111FA18ULL /* DATA_FIXED */
#define K1402_M_TEMP                 0x01520D00ULL /* DATA_FIXED */
#define K1402_MINI_SYSCORE_SELF_BIN  0x0153D6C8ULL /* PROVEN  */
#define K1402_DISABLE_CONSOLE_OUTPUT 0x01A47F90ULL /* DATA_FIXED */
#define K1402_ALLPROC                0x01B28538ULL /* DATA_FIXED */
#define K1402_ROOTVNODE              0x02136E90ULL /* DATA_FIXED */
#define K1402_KERNEL_MAP             0x022D1D50ULL /* DATA_FIXED */
#define K1402_FPU_CTX                0x026542C0ULL /* PROVEN  */
#define K1402_SBL_DRIVER_MAPPED_PAGES 0x02647350ULL /* PROVEN */
#define K1402_SBL_PFS_SX             0x0265C080ULL /* PROVEN  */
#define K1402_SBL_KEYMGR_KEY_SLOTS   0x02668040ULL /* PROVEN  */
#define K1402_SBL_KEYMGR_KEY_RBTREE  0x02668050ULL /* PROVEN  */
#define K1402_SBL_KEYMGR_BUF_VA      0x0266C000ULL /* PROVEN  */
#define K1402_SBL_KEYMGR_BUF_GVA     0x0266C808ULL /* PROVEN  */

/* ------------------------------------------------------------------ */
/*  TEXT SYMBOLS -- core kernel primitives  (PROVEN)                   */
/* ------------------------------------------------------------------ */

#define K1402_MALLOC                 0x00009520ULL /* PROVEN  */
#define K1402_FREE                   0x000096E0ULL /* PROVEN  */
#define K1402_CREATE_THREAD          0x0004C6C0ULL /* PROVEN  */
#define K1402_SX_XLOCK               0x000A3840ULL /* PROVEN  */
#define K1402_SX_XUNLOCK             0x000A3A00ULL /* PROVEN  */
#define K1402_FPU_KERN_ENTER         0x001E0620ULL /* PROVEN  */
#define K1402_FPU_KERN_LEAVE         0x001E06E0ULL /* PROVEN  */
#define K1402_MEMSET                 0x001FA900ULL /* PROVEN  */
#define K1402_SHA256_HMAC            0x001F9500ULL /* PROVEN  */
#define K1402_STRSTR                 0x0021D420ULL /* PROVEN  */
#define K1402_RSAES_PKCS1V15_DEC     0x0021C3E0ULL /* PROVEN  */
#define K1402_EVENTHANDLER_REGISTER  0x00224920ULL /* PROVEN  */
#define K1402_PRINTF                 0x002E0B20ULL /* PROVEN  */
#define K1402_MEMCPY                 0x002BDB50ULL /* PROVEN  */
#define K1402_VMSPACE_FREE           0x002F7B20ULL /* PROVEN  */
#define K1402_VMSPACE_ACQUIRE_REF    0x002F7CF0ULL /* PROVEN  */
#define K1402_VM_MAP_LOCK            0x002F7D30ULL /* PROVEN  */
#define K1402_VM_MAP_LOCK_READ       0x002F7E80ULL /* PROVEN  */
#define K1402_VM_MAP_UNLOCK_READ     0x002F7ED0ULL /* PROVEN  */
#define K1402_VM_MAP_UNLOCK          0x002F7DA0ULL /* PROVEN  */
#define K1402_VM_MAP_LOOKUP_ENTRY    0x002F84C0ULL /* PROVEN  */
#define K1402_VM_MAP_INSERT          0x002F9080ULL /* PROVEN  */
#define K1402_VM_MAP_DELETE          0x002FA980ULL /* PROVEN  */
#define K1402_VM_MAP_FINDSPACE       0x002FAF40ULL /* PROVEN  */
#define K1402_VM_MAP_PROTECT         0x002FCCE0ULL /* PROVEN  */
#define K1402_AES_CBC_CFB128_ENCRYPT 0x00341C10ULL /* PROVEN  */
#define K1402_AES_CBC_CFB128_DECRYPT 0x00341E40ULL /* PROVEN  */
#define K1402_PROC_RWMEM             0x00366D80ULL /* PROVEN  */
#define K1402_STRLEN                 0x0036B910ULL /* PROVEN  */
#define K1402_MEMCMP                 0x003950F0ULL /* PROVEN  */
#define K1402_KERN_REBOOT            0x003A2BC0ULL /* PROVEN  */
#define K1402_SCE_SBL_ACMGR_GET_PATH_ID      0x003B3BC0ULL /* PROVEN */
#define K1402_KMEM_ALLOC             0x00466920ULL /* PROVEN  */
#define K1402_SCE_SBL_DRIVER_SEND_MSG_0      0x0061CFB0ULL /* PROVEN */
#define K1402_SCE_SBL_KEYMGR_SET_KEY_STORAGE 0x00625750ULL /* PROVEN */
#define K1402_SCE_SBL_PFS_SET_KEYS           0x006276F0ULL /* PROVEN */
#define K1402_SCE_SBL_KEYMGR_SM_CALLFUNC     0x0062BC10ULL /* PROVEN */
#define K1402_SCE_SBL_KEYMGR_SET_KEY_FOR_PFS 0x0062C040ULL /* PROVEN */
#define K1402_SCE_SBL_KEYMGR_CLEAR_KEY       0x0062C380ULL /* PROVEN */
#define K1402_SCE_SBL_SERVICE_MAILBOX         0x00630970ULL /* PROVEN */
#define K1402_SCE_SBL_AUTH_MGR_SM_IS_LOADABLE2 0x0063D7E0ULL /* PROVEN */
#define K1402_SCE_SBL_AUTH_MGR_GET_SELF_INFO  0x0063E020ULL /* PROVEN */
#define K1402_SCE_SBL_AUTH_MGR_SM_START       0x0063EBB0ULL /* PROVEN */
#define K1402_SCE_SBL_AUTH_MGR_VERIFY_HEADER  0x00640930ULL /* PROVEN */

/* ------------------------------------------------------------------ */
/*  TEXT SYMBOLS -- patch sites  (DERIVED: region-shift from 14.00)   */
/* ------------------------------------------------------------------ */

#define K1402_VMSPACE_ACQUIRE_REF_D  0x002F7CF0ULL /* DERIVED */

/* ------------------------------------------------------------------ */
/*  PATCH HOOK SITES  (DERIVED)                                        */
/* ------------------------------------------------------------------ */

#define K1402_HOOK_FSELF_IS_LOADABLE_GETPATHID  0x00642FFCULL /* DERIVED */
#define K1402_HOOK_FSELF_IS_LOADABLE2            0x0064314EULL /* DERIVED */
#define K1402_HOOK_FSELF_VERIFY_HDR1             0x006438E6ULL /* DERIVED */
#define K1402_HOOK_FSELF_VERIFY_HDR2             0x006445C9ULL /* DERIVED */
#define K1402_HOOK_FSELF_MAILBOX_LOAD_SEG        0x00640FFDULL /* DERIVED */
#define K1402_HOOK_FSELF_MAILBOX_LOAD_BLK        0x00641C38ULL /* DERIVED */
#define K1402_HOOK_FPKG_KEYMGR_SENDMSG           0x006257F5ULL /* DERIVED */
#define K1402_HOOK_FPKG_INVALIDATE_SX            0x0062D1FDULL /* DERIVED */
#define K1402_HOOK_FPKG_NPDRM_ISOLATED           0x0064D550ULL /* DERIVED */
#define K1402_HOOK_FPKG_NPDRM_RIF_NEW            0x0064E31EULL /* DERIVED */
#define K1402_HOOK_MOUNTPFS_SETKEYS1             0x006A3E79ULL /* DERIVED */
#define K1402_HOOK_MOUNTPFS_SETKEYS2             0x006A40AAULL /* DERIVED */

/* ------------------------------------------------------------------ */
/*  PROCESS STRUCTURE OFFSETS                                          */
/* ------------------------------------------------------------------ */

#define K1402_PROC_P_COMM_OFFSET  0x454  /* ASSUMED: 14.00 value */
#define K1402_PROC_PATH_OFFSET    0x474  /* ASSUMED: 14.00 value */

/* ------------------------------------------------------------------ */
/*  USERLAND PATCH SITES  (ASSUMED: 14.00 values, unverifiable)        */
/*  These target SceShellCore / SceShellUI / SceRemotePlay sprx;      */
/*  patch at your own risk until a 14.02 userland dump is available.  */
/* ------------------------------------------------------------------ */

/* libkernel_sys.sprx */
#define K1402_RCMGR_IS_ALLOW_DEBUG_SETTINGS 0x0001D100ULL /* ASSUMED */
#define K1402_RCMGR_IS_STORE_MODE            0x0001D460ULL /* ASSUMED */

/* SceShellUI */
#define K1402_CREATE_USER_FOR_IDU            0x0018B3B0ULL /* ASSUMED */
#define K1402_REMOTE_PLAY_MENU               0x00EC8BE2ULL /* ASSUMED */

/* SceRemotePlay */
#define K1402_SCE_REMOTE_PLAY_PATCH1         0x000ED1F5ULL /* ASSUMED */
#define K1402_SCE_REMOTE_PLAY_PATCH2         0x000ED210ULL /* ASSUMED */

/* SceShellCore -- is-genuine-CEX */
#define K1402_IS_GENUINE_CEX_1               0x0016F5A4ULL /* ASSUMED */
#define K1402_IS_GENUINE_CEX_2               0x00874C14ULL /* ASSUMED */
#define K1402_IS_GENUINE_CEX_3               0x008C4F32ULL /* ASSUMED */
#define K1402_IS_GENUINE_CEX_4               0x00A287E4ULL /* ASSUMED */

/* SceShellCore -- nidf_libSceDipsw */
#define K1402_NIDF_DIPSW_1                   0x0016F5D2ULL /* ASSUMED */
#define K1402_NIDF_DIPSW_2                   0x0024E11CULL /* ASSUMED */
#define K1402_NIDF_DIPSW_3                   0x00874C42ULL /* ASSUMED */
#define K1402_NIDF_DIPSW_4                   0x00A28812ULL /* ASSUMED */

/* SceShellCore -- firmware / disc / package checks */
#define K1402_CHECK_DISC_ROOT_PARAM          0xDEADC0DEULL /* ASSUMED: placeholder */
#define K1402_APP_INSTALLER                  0x001389A0ULL /* ASSUMED */
#define K1402_CHECK_SYSTEM_VERSION           0x003CA3A7ULL /* ASSUMED */
#define K1402_CHECK_TITLE_SYSTEM_UPDATE      0x003CD5F0ULL /* ASSUMED */
#define K1402_ENABLE_DATA_MOUNT              0x00323380ULL /* ASSUMED */
#define K1402_ENABLE_PSVR                    0x00DAFB80ULL /* ASSUMED */
#define K1402_ENABLE_FPKG                    0x003DE07FULL /* ASSUMED */
#define K1402_FAKE_FREE                      0x00FD13F9ULL /* ASSUMED */
#define K1402_PKG_INSTALLER                  0x00A11D31ULL /* ASSUMED */
#define K1402_EXT_HDD                        0x0061465DULL /* ASSUMED */
#define K1402_DEBUG_TROPHIES                 0x0074D5E9ULL /* ASSUMED */
#define K1402_DISABLE_SCREENSHOT             0x000D2216ULL /* ASSUMED */
