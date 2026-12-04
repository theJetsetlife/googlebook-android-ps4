/*
 * Freestanding x86_64 guest probe for BOOT28 strict-TCG runs.
 * It has no dynamic dependencies and uses Linux write/exit syscalls only.
 * Compile the C file for generic x86_64; the separate assembly file contains
 * feature-gated instruction probes and deliberately forced #UD probes.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef unsigned long usize;

extern void probe_sse41(void);
extern void probe_sse42(void);
extern void probe_popcnt(void);
extern void probe_bmi1(void);
extern void probe_avx(void);
extern void probe_f16c(void);
extern void probe_aesni(void);
extern void probe_pclmul(void);
extern void probe_force_avx2(void);
extern void probe_force_bmi2(void);
extern void probe_force_fma3(void);

static char output[8192];
static usize output_size;

static long write_stdout(const char *data, usize size)
{
    long result = 1;
    __asm__ volatile("syscall"
                     : "+a"(result)
                     : "D"(1L), "S"(data), "d"(size)
                     : "rcx", "r11", "memory");
    return result;
}

static void put_char(char value)
{
    if (output_size < sizeof(output))
        output[output_size++] = value;
}

static void put_text(const char *value)
{
    while (*value)
        put_char(*value++);
}

static void put_u32(u32 value)
{
    char digits[10];
    unsigned int count = 0;
    if (!value) {
        put_char('0');
        return;
    }
    while (value && count < sizeof(digits)) {
        digits[count++] = (char)('0' + value % 10);
        value /= 10;
    }
    while (count)
        put_char(digits[--count]);
}

static void put_hex64(u64 value)
{
    static const char digits[] = "0123456789abcdef";
    int shift;
    put_text("\"0x");
    for (shift = 60; shift >= 0; shift -= 4)
        put_char(digits[(value >> shift) & 15]);
    put_text("\"");
}

static void put_bool(int value)
{
    put_text(value ? "true" : "false");
}

static void cpuid(u32 leaf, u32 subleaf, u32 *a, u32 *b, u32 *c, u32 *d)
{
    __asm__ volatile("cpuid"
                     : "=a"(*a), "=b"(*b), "=c"(*c), "=d"(*d)
                     : "0"(leaf), "2"(subleaf));
}

static u64 xgetbv0(void)
{
    u32 low, high;
    __asm__ volatile("xgetbv" : "=a"(low), "=d"(high) : "c"(0));
    return ((u64)high << 32) | low;
}

static void append_word(const char *name, u32 value, int comma)
{
    put_text("\"");
    put_text(name);
    put_text("\": ");
    put_hex64(value);
    if (comma)
        put_char(',');
}

static void append_execution(const char *name, int supported, void (*probe)(void), int comma)
{
    put_text("\"");
    put_text(name);
    put_text("\": \"");
    if (supported) {
        probe();
        put_text("executed\"");
    } else {
        put_text("skipped_cpu_or_os\"");
    }
    if (comma)
        put_char(',');
}

static int same_text(const char *left, const char *right)
{
    while (*left && *right && *left == *right) {
        ++left;
        ++right;
    }
    return *left == *right;
}

static void run_forced(const char *name, void (*probe)(void))
{
    put_text("{\"schema_version\":1,\"mode\":\"forced_instruction\",\"instruction\":\"");
    put_text(name);
    put_text("\",\"before\":\"executing\",\"after\":\"");
    write_stdout(output, output_size);
    output_size = 0;
    probe();
    put_text("executed\"}\n");
    write_stdout(output, output_size);
}

int boot28_main(usize *initial_stack)
{
    u32 argc = (u32)initial_stack[0];
    char **argv = (char **)&initial_stack[1];
    u32 a0, b0, c0, d0, a1, b1, c1, d1;
    u32 a7 = 0, b7 = 0, c7 = 0, d7 = 0;
    u32 ad = 0, bd = 0, cd = 0, dd = 0;
    u32 ad1 = 0, bd1 = 0, cd1 = 0, dd1 = 0;
    u32 max_basic, max_extended, base_family, ext_family, family;
    u32 base_model, ext_model, model, stepping;
    u64 xcr0 = 0;
    int have_xcr0;
    char vendor[13];

    if (argc > 1 && same_text(argv[1], "--force-avx2")) {
        run_forced("avx2_vpxor_ymm", probe_force_avx2);
        return 0;
    }
    if (argc > 1 && same_text(argv[1], "--force-bmi2")) {
        run_forced("bmi2_shrx", probe_force_bmi2);
        return 0;
    }
    if (argc > 1 && same_text(argv[1], "--force-fma3")) {
        run_forced("fma3_vfmadd132ps_ymm", probe_force_fma3);
        return 0;
    }

    cpuid(0, 0, &a0, &b0, &c0, &d0);
    max_basic = a0;
    vendor[0] = (char)b0; vendor[1] = (char)(b0 >> 8);
    vendor[2] = (char)(b0 >> 16); vendor[3] = (char)(b0 >> 24);
    vendor[4] = (char)d0; vendor[5] = (char)(d0 >> 8);
    vendor[6] = (char)(d0 >> 16); vendor[7] = (char)(d0 >> 24);
    vendor[8] = (char)c0; vendor[9] = (char)(c0 >> 8);
    vendor[10] = (char)(c0 >> 16); vendor[11] = (char)(c0 >> 24);
    vendor[12] = 0;
    cpuid(1, 0, &a1, &b1, &c1, &d1);
    if (max_basic >= 7)
        cpuid(7, 0, &a7, &b7, &c7, &d7);
    cpuid(0x80000000U, 0, &a0, &b0, &c0, &d0);
    max_extended = a0;

    base_family = (a1 >> 8) & 15;
    ext_family = (a1 >> 20) & 255;
    family = base_family == 15 ? base_family + ext_family : base_family;
    base_model = (a1 >> 4) & 15;
    ext_model = (a1 >> 16) & 15;
    model = (base_family == 6 || base_family == 15) ? base_model | (ext_model << 4) : base_model;
    stepping = a1 & 15;

    have_xcr0 = (c1 & (1U << 26)) && (c1 & (1U << 27));
    if (have_xcr0)
        xcr0 = xgetbv0();
    if (max_basic >= 0x0d) {
        cpuid(0x0d, 0, &ad, &bd, &cd, &dd);
        cpuid(0x0d, 1, &ad1, &bd1, &cd1, &dd1);
    }

    put_text("{\"schema_version\":1,\"mode\":\"inventory\",\"vendor\":\"");
    put_text(vendor);
    put_text("\",\"max_basic_leaf\":"); put_u32(max_basic);
    put_text(",\"max_extended_leaf\":"); put_u32(max_extended);
    put_text(",\"signature\":{\"eax\":"); put_hex64(a1);
    put_text(",\"family\":"); put_u32(family);
    put_text(",\"family_hex\":"); put_hex64(family);
    put_text(",\"model\":"); put_u32(model);
    put_text(",\"stepping\":"); put_u32(stepping);
    put_text("},\"leaf1\":{");
    append_word("eax", a1, 1); append_word("ebx", b1, 1);
    append_word("ecx", c1, 1); append_word("edx", d1, 0);
    put_text("},\"leaf7_0\":{");
    append_word("eax", a7, 1); append_word("ebx", b7, 1);
    append_word("ecx", c7, 1); append_word("edx", d7, 0);
    put_text("},\"features\":{");
#define FEATURE(name, value, comma) do { put_text("\"" name "\":"); put_bool(value); if (comma) put_char(','); } while (0)
    FEATURE("sse4_1", (c1 >> 19) & 1, 1);
    FEATURE("sse4_2", (c1 >> 20) & 1, 1);
    FEATURE("popcnt", (c1 >> 23) & 1, 1);
    FEATURE("fma", (c1 >> 12) & 1, 1);
    FEATURE("aes_ni", (c1 >> 25) & 1, 1);
    FEATURE("pclmulqdq", (c1 >> 1) & 1, 1);
    FEATURE("xsave", (c1 >> 26) & 1, 1);
    FEATURE("osxsave", (c1 >> 27) & 1, 1);
    FEATURE("avx", (c1 >> 28) & 1, 1);
    FEATURE("f16c", (c1 >> 29) & 1, 1);
    FEATURE("bmi1", (b7 >> 3) & 1, 1);
    FEATURE("avx2", (b7 >> 5) & 1, 1);
    FEATURE("bmi2", (b7 >> 8) & 1, 0);
    put_text("},\"xcr0\":");
    if (have_xcr0) put_hex64(xcr0); else put_text("null");
    put_text(",\"xsave_layout\":{\"supported_xcr0_mask_low\":"); put_hex64(ad);
    put_text(",\"supported_xcr0_mask_high\":"); put_hex64(dd);
    put_text(",\"current_xstate_size\":"); put_u32(bd);
    put_text(",\"maximum_xstate_size\":"); put_u32(cd);
    put_text(",\"leaf_d_1_eax\":"); put_hex64(ad1);
    put_text(",\"leaf_d_1_ebx\":"); put_hex64(bd1);
    put_text("},\"execution_tests\":{");
    append_execution("sse4_1", (c1 >> 19) & 1, probe_sse41, 1);
    append_execution("sse4_2", (c1 >> 20) & 1, probe_sse42, 1);
    append_execution("popcnt", (c1 >> 23) & 1, probe_popcnt, 1);
    append_execution("bmi1", (b7 >> 3) & 1, probe_bmi1, 1);
    append_execution("avx", ((c1 >> 28) & 1) && have_xcr0 && (xcr0 & 6) == 6,
                     probe_avx, 1);
    append_execution("f16c", ((c1 >> 29) & 1) && ((c1 >> 28) & 1) &&
                     have_xcr0 && (xcr0 & 6) == 6, probe_f16c, 1);
    append_execution("aes_ni", (c1 >> 25) & 1, probe_aesni, 1);
    append_execution("pclmulqdq", (c1 >> 1) & 1, probe_pclmul, 0);
    put_text("}}\n");
    write_stdout(output, output_size);
    return 0;
}
