/* SPDX-License-Identifier: MIT
 * GB01 KMS capability inventory. No modeset, page flip, GEM allocation,
 * set-master ioctl, or sysfs writes. ConnectorCurrent avoids forced probe.
 */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>

static int cap(int fd, uint64_t which, const char *name)
{
    errno = 0;
    int rc = drmSetClientCap(fd, which, 1);
    int e = errno;
    printf("client_cap %s rc=%d errno=%d (%s)\n", name, rc, e,
           rc ? strerror(e ? e : -rc) : "ok");
    return rc;
}
static void getcap(int fd, uint64_t which, const char *name)
{
    uint64_t value = 0;
    int rc = drmGetCap(fd, which, &value);
    printf("cap %s rc=%d value=%" PRIu64 "\n", name, rc, value);
}
static void properties(int fd, uint32_t id, uint32_t type)
{
    drmModeObjectPropertiesPtr ps = drmModeObjectGetProperties(fd, id, type);
    if (!ps) { perror("drmModeObjectGetProperties"); return; }
    for (uint32_t i = 0; i < ps->count_props; ++i) {
        drmModePropertyPtr p = drmModeGetProperty(fd, ps->props[i]);
        if (!p) continue;
        printf("  property %s=%" PRIu64 "\n", p->name, (uint64_t)ps->prop_values[i]);
        drmModeFreeProperty(p);
    }
    drmModeFreeObjectProperties(ps);
}
int main(int argc, char **argv)
{
    if (argc != 2) { fprintf(stderr, "usage: %s /dev/dri/cardN\n", argv[0]); return 2; }
    int fd = open(argv[1], O_RDWR | O_CLOEXEC);
    if (fd < 0) { perror("open DRM card"); return 1; }
    drmVersionPtr v = drmGetVersion(fd);
    if (v) { printf("driver %.*s %d.%d.%d\n", (int)v->name_len, v->name,
                  v->version_major, v->version_minor, v->version_patchlevel); drmFreeVersion(v); }
    printf("master_on_probe_fd=%d\n", drmIsMaster(fd));
    getcap(fd, DRM_CAP_DUMB_BUFFER, "dumb_buffer");
    getcap(fd, DRM_CAP_PRIME, "prime");
    getcap(fd, DRM_CAP_ADDFB2_MODIFIERS, "addfb2_modifiers");
    cap(fd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, "universal_planes");
    int atomic = cap(fd, DRM_CLIENT_CAP_ATOMIC, "atomic");
    drmModeResPtr r = drmModeGetResources(fd);
    if (!r) { perror("drmModeGetResources"); close(fd); return 1; }
    printf("resources connectors=%d crtcs=%d encoders=%d atomic_rc=%d\n",
           r->count_connectors, r->count_crtcs, r->count_encoders, atomic);
    for (int i = 0; i < r->count_connectors; ++i) {
        drmModeConnectorPtr c = drmModeGetConnectorCurrent(fd, r->connectors[i]);
        if (!c) { perror("drmModeGetConnectorCurrent"); continue; }
        printf("connector id=%u type=%u state=%d encoder=%u modes=%d\n",
               c->connector_id, c->connector_type, c->connection, c->encoder_id, c->count_modes);
        for (int j = 0; j < c->count_modes; ++j)
            printf("  mode %s %ux%u clock=%u flags=0x%x type=0x%x\n",
                   c->modes[j].name, c->modes[j].hdisplay, c->modes[j].vdisplay,
                   c->modes[j].clock, c->modes[j].flags, c->modes[j].type);
        properties(fd, c->connector_id, DRM_MODE_OBJECT_CONNECTOR);
        drmModeFreeConnector(c);
    }
    for (int i = 0; i < r->count_crtcs; ++i) {
        drmModeCrtcPtr c = drmModeGetCrtc(fd, r->crtcs[i]);
        if (!c) { perror("drmModeGetCrtc"); continue; }
        printf("crtc id=%u fb=%u valid=%d size=%ux%u\n", c->crtc_id,
               c->buffer_id, c->mode_valid, c->width, c->height);
        properties(fd, c->crtc_id, DRM_MODE_OBJECT_CRTC);
        drmModeFreeCrtc(c);
    }
    drmModePlaneResPtr pr = drmModeGetPlaneResources(fd);
    if (pr) {
        for (uint32_t i = 0; i < pr->count_planes; ++i) {
            drmModePlanePtr p = drmModeGetPlane(fd, pr->planes[i]);
            if (!p) { perror("drmModeGetPlane"); continue; }
            printf("plane id=%u crtc=%u fb=%u possible_crtcs=0x%x\n",
                   p->plane_id, p->crtc_id, p->fb_id, p->possible_crtcs);
            for (uint32_t j = 0; j < p->count_formats; ++j) {
                uint32_t f = p->formats[j];
                printf("  format 0x%08x %c%c%c%c\n", f, (char)(f & 255),
                       (char)((f >> 8) & 255), (char)((f >> 16) & 255), (char)((f >> 24) & 127));
            }
            properties(fd, p->plane_id, DRM_MODE_OBJECT_PLANE);
            drmModeFreePlane(p);
        }
        drmModeFreePlaneResources(pr);
    } else { perror("drmModeGetPlaneResources"); }
    drmModeFreeResources(r);
    close(fd);
    return 0;
}
