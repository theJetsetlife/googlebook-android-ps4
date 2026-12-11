#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 ]]; then
  echo "Usage: measure-boot28-protobuf-layout.sh AOSP_ROOT PROTOBUF_ROOT ABSEIL_ROOT" >&2
  exit 2
fi

aosp=$(realpath -e "$1")
protobuf=$(realpath -e "$2")
abseil=$(realpath -e "$3")
clang="$aosp/prebuilts/clang/host/linux-x86/clang-r584948b"
libc="$aosp/bionic/libc"

# Compile constants to LLVM IR so the probe can run on a cleanroom host
# without executing target code. The first libc++ directory supplies the
# Android platform configuration and the second supplies the common headers.
"$clang/bin/clang++" --target=x86_64-linux-android10000 -march=btver2 \
  -std=gnu++2b -DNDEBUG -nostdlibinc -nostdinc++ \
  -isystem "$clang/android_libc++/platform/x86_64/include/c++/v1" \
  -isystem "$clang/include/c++/v1" -isystem "$libc/include" \
  -isystem "$libc/kernel/uapi/asm-x86" -isystem "$libc/kernel/uapi" \
  -isystem "$libc/kernel/android/uapi" \
  -I "$abseil" -I "$protobuf/src" -I "$protobuf/third_party/utf8_range" \
  -S -emit-llvm -x c++ - -o - <<'CPP' | grep -E '^@(differencer_size|differencer_alignment|container_size) '
#include "google/protobuf/util/message_differencer.h"
#include "absl/container/flat_hash_map.h"

extern "C" {
extern const unsigned long differencer_size = sizeof(google::protobuf::util::MessageDifferencer);
extern const unsigned long differencer_alignment = alignof(google::protobuf::util::MessageDifferencer);
extern const unsigned long container_size = sizeof(absl::flat_hash_map<int, int>);
}
CPP
