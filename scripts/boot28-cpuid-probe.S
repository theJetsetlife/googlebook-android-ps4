.text
.globl _start
.type _start,@function
_start:
    xorq %rbp, %rbp
    movq %rsp, %rdi
    andq $-16, %rsp
    callq boot28_main
    movl %eax, %edi
    movl $60, %eax
    syscall
    hlt
.size _start, .-_start

.globl probe_sse41
.type probe_sse41,@function
probe_sse41:
    .byte 0x66,0x0f,0x38,0x17,0xc0
    ret
.size probe_sse41, .-probe_sse41

.globl probe_sse42
.type probe_sse42,@function
probe_sse42:
    .byte 0xf2,0x0f,0x38,0xf1,0xc1
    ret
.size probe_sse42, .-probe_sse42

.globl probe_popcnt
.type probe_popcnt,@function
probe_popcnt:
    .byte 0xf3,0x0f,0xb8,0xc1
    ret
.size probe_popcnt, .-probe_popcnt

.globl probe_bmi1
.type probe_bmi1,@function
probe_bmi1:
    .byte 0xc4,0xe2,0x70,0xf2,0xc2
    ret
.size probe_bmi1, .-probe_bmi1

.globl probe_avx
.type probe_avx,@function
probe_avx:
    .byte 0xc5,0xfc,0x57,0xc0,0xc5,0xf8,0x77
    ret
.size probe_avx, .-probe_avx

.globl probe_f16c
.type probe_f16c,@function
probe_f16c:
    .byte 0xc4,0xe2,0x7d,0x13,0xc0,0xc5,0xf8,0x77
    ret
.size probe_f16c, .-probe_f16c

.globl probe_aesni
.type probe_aesni,@function
probe_aesni:
    .byte 0x66,0x0f,0x38,0xdc,0xc1
    ret
.size probe_aesni, .-probe_aesni

.globl probe_pclmul
.type probe_pclmul,@function
probe_pclmul:
    .byte 0x66,0x0f,0x3a,0x44,0xc1,0x00
    ret
.size probe_pclmul, .-probe_pclmul

.globl probe_force_avx2
.type probe_force_avx2,@function
probe_force_avx2:
    .byte 0xc5,0xfd,0xef,0xc0,0xc5,0xf8,0x77
    ret
.size probe_force_avx2, .-probe_force_avx2

.globl probe_force_bmi2
.type probe_force_bmi2,@function
probe_force_bmi2:
    .byte 0xc4,0xe2,0x73,0xf7,0xc2
    ret
.size probe_force_bmi2, .-probe_force_bmi2

.globl probe_force_fma3
.type probe_force_fma3,@function
probe_force_fma3:
    .byte 0xc4,0xe2,0x7d,0x98,0xc0,0xc5,0xf8,0x77
    ret
.size probe_force_fma3, .-probe_force_fma3

.section .note.GNU-stack,"",@progbits
