// SPDX-License-Identifier: Apache-2.0
/*
 * Minimal host `fec` for avbtool: the two modes avbtool invokes.
 *
 *   fec --print-fec-size <bytes> --roots <n>
 *   fec --encode --roots <n> <image> <output>
 *
 * This reproduces the encode path of AOSP system/extras/verity/fec
 * (main.cpp encode_rs/encode/print_size, image.cpp calculate_rounds/
 * image_ecc_new/image_ecc_save, image.h image_get_interleaved_byte) for a
 * single non-sparse input with no padding, which is how avbtool calls it.
 * The Reed-Solomon arithmetic is the unmodified AOSP external/fec
 * libfec_rs code (init_rs_char.c, encode_rs_char.c), linked from the pinned
 * source tree, not copied here. AOSP image_process() splits codewords across
 * threads; each codeword writes only its own parity bytes, so a sequential
 * loop over the same codewords yields identical output.
 *
 * Validate any build bit-for-bit against an AOSP-generated FEC region before
 * use (see tools/fec-host/README.md).
 */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include <openssl/sha.h>

#include <fec/ecc.h> /* FEC_RSM, FEC_PARAMS, fec_ecc_get_size, fec_ecc_interleave */
#include <fec/io.h>  /* FEC_BLOCKSIZE, FEC_MAGIC, FEC_VERSION, struct fec_header */

/* libfec_rs (external/fec/fec.h) */
void *init_rs_char(int symsize, int gfpoly, int fcr, int prim, int nroots, int pad);
void encode_rs_char(void *rs, unsigned char *data, unsigned char *parity);
void free_rs_char(void *rs);

static void die(const char *msg)
{
    fprintf(stderr, "fec: %s%s%s\n", msg, errno ? ": " : "", errno ? strerror(errno) : "");
    exit(1);
}

static int write_all(int fd, const uint8_t *buf, size_t len)
{
    while (len) {
        ssize_t n = write(fd, buf, len);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        buf += n;
        len -= (size_t)n;
    }
    return 0;
}

static unsigned long long parse_u64(const char *s, const char *what)
{
    char *end = NULL;
    errno = 0;
    unsigned long long v = strtoull(s, &end, 0);
    if (errno || !end || *end) {
        fprintf(stderr, "fec: invalid %s '%s'\n", what, s);
        exit(1);
    }
    return v;
}

int main(int argc, char **argv)
{
    int encode = 0, print_size = 0, roots = FEC_DEFAULT_ROOTS;
    uint64_t size_arg = 0;
    const char *pos[2] = {NULL, NULL};
    int npos = 0;

    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--encode") || !strcmp(argv[i], "-e")) {
            encode = 1;
        } else if (!strcmp(argv[i], "--roots") && i + 1 < argc) {
            roots = (int)parse_u64(argv[++i], "roots");
        } else if (!strcmp(argv[i], "--print-fec-size") && i + 1 < argc) {
            print_size = 1;
            size_arg = parse_u64(argv[++i], "print-fec-size");
        } else if (argv[i][0] == '-') {
            fprintf(stderr, "fec: unsupported option '%s' (encode-only host build)\n", argv[i]);
            return 1;
        } else if (npos < 2) {
            pos[npos++] = argv[i];
        } else {
            fprintf(stderr, "fec: only one input image is supported\n");
            return 1;
        }
    }
    if (roots <= 0 || roots >= FEC_RSM) {
        fprintf(stderr, "fec: invalid roots %d\n", roots);
        return 1;
    }

    if (print_size) {
        if (encode || npos) {
            fprintf(stderr, "fec: --print-fec-size takes no files\n");
            return 1;
        }
        printf("%" PRIu64 "\n", fec_ecc_get_size(size_arg, roots));
        return 0;
    }
    if (npos != 2) {
        fprintf(stderr, "usage: fec --encode --roots N <image> <output>\n"
                        "       fec --print-fec-size <bytes> --roots N\n");
        return 1;
    }

    const int rs_n = FEC_RSM - roots;
    int fd = open(pos[0], O_RDONLY);
    if (fd < 0) die("failed to open input");
    struct stat st;
    if (fstat(fd, &st)) die("fstat failed");
    uint64_t inp_size = (uint64_t)st.st_size;
    /* image.cpp calculate_rounds() */
    if (!inp_size) die("empty file?");
    if (inp_size % FEC_BLOCKSIZE) {
        errno = 0;
        die("input size is not a multiple of 4096 bytes");
    }
    /* sparse_file_import_auto() would accept an Android sparse image here; avbtool
     * passes a raw partition image, so reject the sparse magic explicitly. */
    uint32_t magic = 0;
    if (pread(fd, &magic, sizeof(magic), 0) == (ssize_t)sizeof(magic) && magic == 0xed26ff3a) {
        errno = 0;
        die("Android sparse input is not supported by this host build");
    }
    const uint8_t *input = mmap(NULL, inp_size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (input == MAP_FAILED) die("mmap failed");

    uint64_t blocks = fec_div_round_up(inp_size, FEC_BLOCKSIZE);
    uint64_t rounds = fec_div_round_up(blocks, rs_n);
    uint64_t fec_size64 = rounds * (uint64_t)roots * FEC_BLOCKSIZE;
    if (fec_size64 > UINT32_MAX) {
        errno = 0;
        die("fec size exceeds the 32-bit header field");
    }
    uint32_t fec_size = (uint32_t)fec_size64;
    uint8_t *fec = calloc(1, fec_size);
    if (!fec) die("failed to allocate fec buffer");

    void *rs = init_rs_char(FEC_PARAMS(roots));
    if (!rs) {
        errno = 0;
        die("failed to initialize RS encoder");
    }

    /* main.cpp encode_rs() over [0, rounds * rs_n * FEC_BLOCKSIZE) */
    uint8_t data[FEC_RSM];
    const uint64_t end = rounds * (uint64_t)rs_n * FEC_BLOCKSIZE;
    uint64_t fec_pos = 0;
    for (uint64_t i = 0; i < end; i += rs_n) {
        for (int j = 0; j < rs_n; ++j) {
            /* image.h image_get_interleaved_byte() */
            uint64_t off = fec_ecc_interleave(i + j, rs_n, rounds);
            data[j] = off < inp_size ? input[off] : 0;
        }
        encode_rs_char(rs, data, &fec[fec_pos]);
        fec_pos += roots;
    }
    free_rs_char(rs);
    munmap((void *)input, inp_size);
    close(fd);

    /* image.cpp image_ecc_save() with padding == 0 */
    uint8_t header[FEC_BLOCKSIZE];
    memset(header, 0, sizeof(header));
    struct fec_header f;
    memset(&f, 0, sizeof(f));
    f.magic = FEC_MAGIC;
    f.version = FEC_VERSION;
    f.size = sizeof(struct fec_header);
    f.roots = (uint32_t)roots;
    f.fec_size = fec_size;
    f.inp_size = inp_size;
    SHA256(fec, fec_size, f.hash);
    memcpy(header, &f, sizeof(f));
    memcpy(&header[sizeof(header) - sizeof(f)], &f, sizeof(f));

    int out = open(pos[1], O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (out < 0) die("failed to open output");
    if (write_all(out, fec, fec_size) || write_all(out, header, sizeof(header)))
        die("failed to write output");
    if (close(out)) die("failed to close output");
    free(fec);
    return 0;
}
