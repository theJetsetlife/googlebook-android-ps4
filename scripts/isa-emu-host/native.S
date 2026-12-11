	.text
	.globl run_native
	.globl native_ret
	.type run_native,@function
# void run_native(struct st *st /*rdi*/, void *code /*rsi*/)
# struct st { u8 ymm[16][32]; u64 gpr[16]; u64 flags; u64 saved_rsp; }
run_native:
	push %rbx
	push %rbp
	push %r12
	push %r13
	push %r14
	push %r15
	mov %rdi,g_cur_st(%rip)
	mov %rsi,g_cur_code(%rip)
	mov %rsp,648(%rdi)
	vmovdqu 0(%rdi),%ymm0
	vmovdqu 32(%rdi),%ymm1
	vmovdqu 64(%rdi),%ymm2
	vmovdqu 96(%rdi),%ymm3
	vmovdqu 128(%rdi),%ymm4
	vmovdqu 160(%rdi),%ymm5
	vmovdqu 192(%rdi),%ymm6
	vmovdqu 224(%rdi),%ymm7
	vmovdqu 256(%rdi),%ymm8
	vmovdqu 288(%rdi),%ymm9
	vmovdqu 320(%rdi),%ymm10
	vmovdqu 352(%rdi),%ymm11
	vmovdqu 384(%rdi),%ymm12
	vmovdqu 416(%rdi),%ymm13
	vmovdqu 448(%rdi),%ymm14
	vmovdqu 480(%rdi),%ymm15
	pushq 640(%rdi)
	popfq
	mov 664(%rdi),%rax
	mov 648(%rdi,%rax,8),%rsp
	mov 512(%rdi),%rax
	mov 520(%rdi),%rcx
	mov 528(%rdi),%rdx
	mov 536(%rdi),%rbx
	mov 552(%rdi),%rbp
	mov 560(%rdi),%rsi
	mov 576(%rdi),%r8
	mov 584(%rdi),%r9
	mov 592(%rdi),%r10
	mov 600(%rdi),%r11
	mov 608(%rdi),%r12
	mov 616(%rdi),%r13
	mov 624(%rdi),%r14
	mov 632(%rdi),%r15
	mov 568(%rdi),%rdi
	jmp *g_cur_code(%rip)
native_ret:
	pushfq
	push %rax
	mov g_cur_st(%rip),%rax
	mov %rcx,520(%rax)
	mov %rdx,528(%rax)
	mov %rbx,536(%rax)
	mov %rbp,552(%rax)
	mov %rsi,560(%rax)
	mov %r8,576(%rax)
	mov %r9,584(%rax)
	mov %r10,592(%rax)
	mov %r11,600(%rax)
	mov %r12,608(%rax)
	mov %r13,616(%rax)
	mov %r14,624(%rax)
	mov %r15,632(%rax)
	mov %rdi,568(%rax)
	pop %rcx
	mov %rcx,512(%rax)
	pop %rcx
	mov %rcx,640(%rax)
	vmovdqu %ymm0,0(%rax)
	vmovdqu %ymm1,32(%rax)
	vmovdqu %ymm2,64(%rax)
	vmovdqu %ymm3,96(%rax)
	vmovdqu %ymm4,128(%rax)
	vmovdqu %ymm5,160(%rax)
	vmovdqu %ymm6,192(%rax)
	vmovdqu %ymm7,224(%rax)
	vmovdqu %ymm8,256(%rax)
	vmovdqu %ymm9,288(%rax)
	vmovdqu %ymm10,320(%rax)
	vmovdqu %ymm11,352(%rax)
	vmovdqu %ymm12,384(%rax)
	vmovdqu %ymm13,416(%rax)
	vmovdqu %ymm14,448(%rax)
	vmovdqu %ymm15,480(%rax)
	vzeroupper
	mov 648(%rax),%rsp
	pop %r15
	pop %r14
	pop %r13
	pop %r12
	pop %rbp
	pop %rbx
	ret
	.size run_native,.-run_native
	.bss
	.align 8
g_cur_st: .quad 0
g_cur_code: .quad 0
	.section .note.GNU-stack,"",@progbits
