/* QEMU TCG regression for AES vs VEX.128 VAES feature gating.
 * CPUID requires AES=1 and VAES=0. The guest emits B after those checks, A
 * after legacy AESENCLAST succeeds, then expects both VEX.128 and VEX.256
 * VAESDEC to raise #UD. Success emits BAUUP and exits with host status 33.
 */
.code16
.global _start
_start:
    cli
    xor %ax, %ax
    mov %ax, %ss
    mov $0x7c00, %sp
    mov %ax, %ds

    /* Install a real-mode #UD handler at vector 6. */
    movw $ud_handler, 0x18
    movw %ax, 0x1a

    /* CPUID.1:ECX.AES must be present. */
    mov $1, %eax
    cpuid
    bt $25, %ecx
    jnc failed

    /* CPUID.7.0:ECX.VAES must be absent. */
    mov $7, %eax
    xor %ecx, %ecx
    cpuid
    bt $9, %ecx
    jc failed

    mov $0xe9, %dx
    mov $'B', %al
    out %al, %dx

    /* Enable SSE and OSXSAVE state for AES and VEX instruction execution. */
    mov %cr0, %eax
    and $~0x0c, %eax
    or $0x02, %eax
    mov %eax, %cr0
    mov %cr4, %eax
    or $0x40600, %eax
    mov %eax, %cr4
    xor %ecx, %ecx
    mov $7, %eax
    xor %edx, %edx
    xsetbv

    pxor %xmm0, %xmm0
    aesenclast %xmm0, %xmm0
    mov $0xe9, %dx
    mov $'A', %al
    out %al, %dx

vaes128:
    /* VAESDEC xmm0,xmm1,xmm1. This must #UD with CPUID.VAES clear. */
    .byte 0xc4, 0xe2, 0x71, 0xde, 0xc8
    jmp failed
vaes256:
    /* VAESDEC ymm0,ymm1,ymm1 must also #UD. */
    .byte 0xc4, 0xe2, 0x75, 0xde, 0xc8
    jmp failed
    mov $'P', %al
    out %al, %dx
    mov $0x10, %al
    jmp exit
failed:
    mov $0xe9, %dx
    mov $'F', %al
    out %al, %dx
    mov $0x11, %al
    jmp exit

ud_handler:
    push %bp
    mov %sp, %bp
    cmpw $vaes128, 2(%bp)
    je ud_expected
    cmpw $vaes256, 2(%bp)
    jne ud_unexpected
ud_expected:
    /* Skip the 5-byte VAES opcode and its 2-byte fail branch. */
    addw $7, 2(%bp)
    mov $0xe9, %dx
    mov $'U', %al
    out %al, %dx
    pop %bp
    iret
ud_unexpected:
    mov $0xe9, %dx
    mov $'F', %al
    out %al, %dx
    mov $0x11, %al
    jmp exit
exit:
    mov $0xf4, %dx
    out %al, %dx
1:  hlt
    jmp 1b
.org 510
.word 0xaa55
