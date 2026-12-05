#define _GNU_SOURCE

#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/types.h>
#include <sys/xattr.h>
#include <unistd.h>

static int write_all(int fd, const void *buffer, size_t size) {
    const char *cursor = buffer;

    while (size) {
        ssize_t written = write(fd, cursor, size);
        if (written < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }
        cursor += written;
        size -= (size_t)written;
    }
    return 0;
}

static int record_security_xattr(const char *path, const char *name,
                                 const void *value, size_t value_size) {
    const char *sidecar = getenv("BOOT28_XATTR_SIDECAR");
    char header[128];
    size_t path_size, name_size;
    int fd, header_size, result = -1;

    if (!sidecar || !*sidecar) {
        errno = EINVAL;
        return -1;
    }
    path_size = strlen(path);
    name_size = strlen(name);
    header_size = snprintf(header, sizeof(header), "%zu %zu %zu\n",
                           path_size, name_size, value_size);
    if (header_size < 0 || (size_t)header_size >= sizeof(header)) {
        errno = EOVERFLOW;
        return -1;
    }
    fd = open(sidecar, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    if (fd < 0)
        return -1;
    if (flock(fd, LOCK_EX) < 0)
        goto out;
    if (write_all(fd, header, (size_t)header_size) < 0 ||
        write_all(fd, path, path_size) < 0 || write_all(fd, "\n", 1) < 0 ||
        write_all(fd, name, name_size) < 0 || write_all(fd, "\n", 1) < 0 ||
        write_all(fd, value, value_size) < 0 || write_all(fd, "\n", 1) < 0)
        goto unlock;
    result = 0;
unlock:
    flock(fd, LOCK_UN);
out:
    close(fd);
    return result;
}

static int is_security_xattr(const char *name) {
    return name && strncmp(name, "security.", sizeof("security.") - 1) == 0;
}

static int maybe_capture(const char *path, const char *name,
                         const void *value, size_t size, int *captured) {
    if (!is_security_xattr(name)) {
        *captured = 0;
        return 0;
    }
    *captured = 1;
    return record_security_xattr(path, name, value, size);
}

int setxattr(const char *path, const char *name, const void *value,
             size_t size, int flags) {
    static int (*real_setxattr)(const char *, const char *, const void *,
                                size_t, int);
    int captured;

    if (maybe_capture(path, name, value, size, &captured) < 0)
        return -1;
    if (captured)
        return 0;
    if (!real_setxattr)
        real_setxattr = dlsym(RTLD_NEXT, "setxattr");
    if (!real_setxattr) {
        errno = ENOSYS;
        return -1;
    }
    return real_setxattr(path, name, value, size, flags);
}

int lsetxattr(const char *path, const char *name, const void *value,
              size_t size, int flags) {
    static int (*real_lsetxattr)(const char *, const char *, const void *,
                                 size_t, int);
    int captured;

    if (maybe_capture(path, name, value, size, &captured) < 0)
        return -1;
    if (captured)
        return 0;
    if (!real_lsetxattr)
        real_lsetxattr = dlsym(RTLD_NEXT, "lsetxattr");
    if (!real_lsetxattr) {
        errno = ENOSYS;
        return -1;
    }
    return real_lsetxattr(path, name, value, size, flags);
}

int fsetxattr(int filedes, const char *name, const void *value, size_t size,
              int flags) {
    static int (*real_fsetxattr)(int, const char *, const void *, size_t, int);
    char proc_path[64], path[PATH_MAX];
    ssize_t path_size;
    int captured;

    if (!is_security_xattr(name)) {
        if (!real_fsetxattr)
            real_fsetxattr = dlsym(RTLD_NEXT, "fsetxattr");
        if (!real_fsetxattr) {
            errno = ENOSYS;
            return -1;
        }
        return real_fsetxattr(filedes, name, value, size, flags);
    }

    if (snprintf(proc_path, sizeof(proc_path), "/proc/self/fd/%d", filedes) < 0) {
        errno = EINVAL;
        return -1;
    }
    path_size = readlink(proc_path, path, sizeof(path) - 1);
    if (path_size < 0)
        return -1;
    path[path_size] = '\0';
    if (maybe_capture(path, name, value, size, &captured) < 0)
        return -1;
    if (captured)
        return 0;
    errno = ENOSYS;
    return -1;
}
