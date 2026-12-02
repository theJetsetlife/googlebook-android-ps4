#!/usr/bin/env bash
# Build a separate Googlebook diagnostic loader from the pinned upstream source.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: $0 PS4_LOADER_SOURCE_ZIP NEW_OUTPUT_DIR" >&2; exit 2; }
archive=$(realpath "$1")
out=$(realpath -m "$2")
[[ ! -e "$out" ]] || { echo "Choose a new output directory" >&2; exit 1; }
echo "77b2cddd888d312ec757bdd9b131307d81c386630f232f5b6fbd14c9726bde7e  $archive" | sha256sum -c -
for tool in unzip python3 gcc make ld ar objcopy; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
mkdir -p "$out"
unzip -q "$archive" -d "$out"
src="$out/ps4-linux-loader-master"
python3 - "$src/linux/main-aio.c" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
a=s.index('int read_file('); b=s.index('// evf_open',a)
s=s[:a]+r'''static const char *read_problem;
static int read_file(const char *path, char **ptr, unsigned long long *sz,
                     unsigned long long limit)
{
    int fd = open(path, O_RDONLY);
    if (fd < 0) { read_problem = "open failed"; return -1; }
    off_t length = lseek(fd, 0, SEEK_END);
    if (length <= 0) { read_problem = "seek/empty file"; close(fd); return -1; }
    if ((unsigned long long)length > limit) { read_problem = "file exceeds size limit"; close(fd); return -1; }
    if (lseek(fd, 0, SEEK_SET) < 0) { read_problem = "seek to start failed"; close(fd); return -1; }
    char *buf = mmap(NULL, (size_t)length + 1, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED) { read_problem = "memory mapping failed"; close(fd); return -1; }
    size_t done = 0;
    while (done < (size_t)length) {
        size_t remaining = (size_t)length - done;
        ssize_t n = read(fd, buf + done, remaining > 1048576 ? 1048576 : remaining);
        if (n <= 0) { read_problem = "read failed or premature EOF"; munmap(buf, (size_t)length + 1); close(fd); return -1; }
        done += (size_t)n;
    }
    close(fd);
    buf[length] = '\0';
    *ptr = buf; *sz = (unsigned long long)length;
    return 0;
}

static unsigned int le32(const unsigned char *p)
{
    return (unsigned int)p[0] | ((unsigned int)p[1] << 8) |
           ((unsigned int)p[2] << 16) | ((unsigned int)p[3] << 24);
}

static int validate_boot_set(char *kernel, unsigned long long ks,
                             char *initrd, unsigned long long rs,
                             char *cmdline, unsigned long long cs,
                             char *vram, unsigned long long vs, int *mb)
{
    const unsigned char *k = (const unsigned char *)kernel;
    if (ks < 0x264 || k[0x1fe] != 0x55 || k[0x1ff] != 0xaa ||
        k[0x202] != 'H' || k[0x203] != 'd' || k[0x204] != 'r' || k[0x205] != 'S' ||
        (k[0x206] | (k[0x207] << 8)) < 0x20c || !(k[0x236] & 1)) return -1;
    if (rs < 3 || (unsigned char)initrd[0] != 0x1f ||
        (unsigned char)initrd[1] != 0x8b || initrd[2] != 8) return -1;
    while (cs && (cmdline[cs-1] == '\n' || cmdline[cs-1] == '\r')) cmdline[--cs] = 0;
    if (!cs || cs >= le32(k + 0x238)) return -1;
    for (unsigned long long i = 0; i < cs; i++)
        if ((unsigned char)cmdline[i] < 32 || (unsigned char)cmdline[i] > 126) return -1;
    while (vs && (vram[vs-1] == '\n' || vram[vs-1] == '\r')) vram[--vs] = 0;
    if (!vs || vs > 4) return -1;
    int n = 0;
    for (unsigned long long i = 0; i < vs; i++) {
        if (vram[i] < '0' || vram[i] > '9') return -1;
        n = n * 10 + vram[i] - '0';
    }
    if (n < 32 || n > 4096) return -1;
    *mb = n;
    return 0;
}

'''+s[b:]
a=s.index('    // Linux files loading from USB or HDD'); b=s.index('    // Launch kernel exploit',a)
s=s[:a]+r'''    // A complete Googlebook boot set must come from one USB device.
    char *kernel = NULL, *initrd = NULL, *cmdline = NULL, *vramstr = NULL;
    unsigned long long kernel_size = 0, initrd_size = 0, cmdline_size = 0, vramstr_size = 0;
    int vram_mb = 0, ready = 0;
    const char *paths[2][4] = {
        {"/mnt/usb0/bzImage", "/mnt/usb0/initramfs.cpio.gz", "/mnt/usb0/bootargs.txt", "/mnt/usb0/vram.txt"},
        {"/mnt/usb1/bzImage", "/mnt/usb1/initramfs.cpio.gz", "/mnt/usb1/bootargs.txt", "/mnt/usb1/vram.txt"}
    };
    // Rescan both roots for up to 10 seconds of mount-settle delay.
    // Every failed candidate is discarded before considering the next root.
    const char *last_path[2] = { NULL, NULL };
    const char *last_reason[2] = { NULL, NULL };
    for (int round = 0; round < 21 && !ready; round++) {
        for (int i = 0; i < 2; i++) {
            const char *problem = NULL;
            read_problem = NULL;
            // Cheap preflight avoids repeatedly allocating large buffers
            // when any of the four required files is absent.
            for (int j = 0; j < 4; j++) {
                int fd = open(paths[i][j], O_RDONLY);
                if (fd < 0) {
                    problem = paths[i][j];
                    read_problem = "file unavailable (mount, path or access)";
                    break;
                }
                close(fd);
            }
            if (!problem) {
                if (read_file(paths[i][2], &cmdline, &cmdline_size, 4096))
                    problem = paths[i][2];
                else if (read_file(paths[i][3], &vramstr, &vramstr_size, 16))
                    problem = paths[i][3];
                else if (read_file(paths[i][0], &kernel, &kernel_size, 128ULL << 20))
                    problem = paths[i][0];
                else if (read_file(paths[i][1], &initrd, &initrd_size, 64ULL << 20))
                    problem = paths[i][1];
                else if (validate_boot_set(kernel, kernel_size, initrd, initrd_size,
                                           cmdline, cmdline_size, vramstr, vramstr_size, &vram_mb)) {
                    problem = paths[i][0];
                    read_problem = "boot set header/content validation failed";
                }
            }
            if (!problem) {
                ready = 1;
                munmap(vramstr, vramstr_size + 1);
                vramstr = NULL;
                vramstr_size = 0;
                log_msg(i ? "Googlebook: selected USB1 root" : "Googlebook: selected USB0 root");
                break;
            }
            last_path[i] = problem;
            last_reason[i] = read_problem ? read_problem : "unknown file-loading failure";
            if (round == 0 || round == 20) {
                log_msg(last_path[i]);
                log_msg(last_reason[i]);
            }
            if (kernel) munmap(kernel, kernel_size + 1);
            if (initrd) munmap(initrd, initrd_size + 1);
            if (cmdline) munmap(cmdline, cmdline_size + 1);
            if (vramstr) munmap(vramstr, vramstr_size + 1);
            kernel = initrd = cmdline = vramstr = NULL;
            kernel_size = initrd_size = cmdline_size = vramstr_size = 0;
            vram_mb = 0;
        }
        if (!ready && round < 20) {
            const struct timespec delay = { .tv_sec = 0, .tv_nsec = 500000000L };
            nanosleep(&delay, NULL);
        }
    }
    if (!ready) {
        for (int i = 0; i < 2; i++) {
            if (last_path[i]) log_msg(last_path[i]);
            if (last_reason[i]) log_msg(last_reason[i]);
        }
        alert("Googlebook: neither USB root has a complete valid boot set after rescanning");
        return 1;
    }
    alert("Googlebook: validated USB-root boot set (retry build)");

'''+s[b:]
p.write_text(s)
PY
# Verify the changed userspace entry point without assembling the upstream blobs.
(cd "$src/linux" && gcc -fsyntax-only -isystem ../freebsd-headers -nostdinc -ffreestanding -DVRAM_MB_DEFAULT=1024 main-aio.c)
if [[ ${PREPARE_ONLY:-0} == 1 ]]; then echo "Prepared source: $src"; exit 0; fi
command -v yasm >/dev/null || { echo "Install yasm, then run make -C '$src/linux' payloads/linux-1024mb.bin" >&2; exit 1; }
make -C "$src/linux" -j"${JOBS:-$(nproc)}" payloads/linux-1024mb.bin
install -m 644 "$src/linux/payloads/linux-1024mb.bin" "$out/googlebook-loader.bin"
python3 - "$out/googlebook-loader.bin" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); b=p.read_bytes()
if not b or b[:4]==b'\x7fELF' or len(b)>512*1024: raise SystemExit('Unexpected raw payload format/size')
PY
(cd "$out" && sha256sum googlebook-loader.bin > googlebook-loader.bin.sha256)
echo "Loader: $out/googlebook-loader.bin"
