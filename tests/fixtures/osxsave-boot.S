/* Standalone QEMU TCG regression: enable OSXSAVE, then verify CR4 readback.
 * Debug port 0xe9 emits B before the write and P only after readback passes.
 * isa-debug-exit returns host status 33 on success, 35 on readback failure.
 * This is an emulator test, not physical Jaguar feature evidence.
 */
.code16
.global _start
_start:
    cli
    xor %ax, %ax
    mov %ax, %ss
    mov $0x7c00, %sp
    mov $0xe9, %dx
    mov $'B', %al
    out %al, %dx
    mov %cr4, %eax
    or $0x40000, %eax
    mov %eax, %cr4
    mov %cr4, %eax
    test $0x40000, %eax
    jz failed
    mov $'P', %al
    out %al, %dx
    mov $0x10, %al
    jmp exit
failed:
    mov $'F', %al
    out %al, %dx
    mov $0x11, %al
exit:
    mov $0xf4, %dx
    out %al, %dx
1:  hlt
    jmp 1b
.org 510
.word 0xaa55
