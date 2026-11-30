# Isolated experimental Mesa toolchain; never use host Arch Linux binaries.
FROM debian:13
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential pkg-config ninja-build meson python3 python3-mako python3-yaml python3-ply python3-packaging \
    bison flex llvm-19-dev libclang-cpp19-dev libdrm-dev libelf-dev libexpat1-dev zlib1g-dev libzstd-dev \
    libglvnd-dev libtinfo-dev libxml2-dev libxxhash-dev ca-certificates git file \
    && rm -rf /var/lib/apt/lists/*
ENV PATH=/usr/lib/llvm-19/bin:$PATH
