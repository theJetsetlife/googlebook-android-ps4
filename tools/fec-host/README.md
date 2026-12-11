# Host `fec` for avbtool

`avbtool add_hashtree_footer` generates forward-error-correction data by
calling a host `fec` binary (unless `--do_not_generate_fec` is passed). The
Arch `android-tools` package ships `avbtool` but not `fec`, and the Soong build
output that previously supplied `out/host/linux-x86/bin/fec` is not always
available. Ruby's `system_a` carries FEC with two roots, so BOOT28 system
candidates must too.

[`fec.c`](fec.c) implements only the two modes avbtool uses:

```text
fec --print-fec-size <bytes> --roots <n>
fec --encode --roots <n> <image> <output>
```

It follows AOSP `system/extras/verity/fec` (`main.cpp`, `image.cpp`,
`image.h`) for one raw input with no padding and links the unmodified AOSP
`external/fec` Reed-Solomon sources from the pinned source tree. Android sparse
input and decode/verify modes are rejected.

## Build

Fish:

```fish
set A $BOOT28_BUILD_ROOT/aosp-source/android17-full
set O $BOOT28_BUILD_ROOT/tools/fec-host
mkdir -p $O
cc -std=gnu11 -fgnu89-inline -O2 -Wall -Wextra -Werror \
  -I$A/system/extras/libfec/include -I$A/system/core/libcrypto_utils/include -I$A/external/fec \
  tools/fec-host/fec.c $A/external/fec/init_rs_char.c $A/external/fec/encode_rs_char.c \
  -lcrypto -o $O/fec
```

`-fgnu89-inline` is required because the AOSP `fec/ecc.h` helpers are plain
`inline` functions written for C++; C99 inline semantics would emit no
definition.

## Validation (required before use)

Validate against FEC bytes produced by AOSP's own `fec`. Take an AOSP-built
AVB system image, encode the bytes before its `FEC offset`, and compare the
first `FEC size` bytes of the output with the image's FEC region:

```fish
set I /path/to/aosp-built/system-a-avb.img
avbtool info_image --image $I   # read "FEC offset" and "FEC size"
set W (mktemp -d)
head -c <fec_offset> $I > $W/fec-input.img
$O/fec --encode --roots 2 $W/fec-input.img $W/fec-out.bin
cmp -n <fec_size> $W/fec-out.bin (tail -c +(math <fec_offset> + 1) $I | psub)
```

Recorded result, 5 December 2026: input was the first 1,075,929,088 bytes of
Candidate 020 `system-a-avb.img`; the 8,511,488-byte output matched the AOSP
FEC region bit-for-bit (SHA-256 prefix `258c17aec7c99b7c` for both). The footer
reported magic `0xfecfecfe`, two roots and the same input size.
