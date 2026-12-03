#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gbm.h"

int main(int argc, char **argv) {
  const char *device = argc > 1 ? argv[1] : "/dev/dri/card1";
  const uint32_t width = 1920, height = 1080;
  int drm_fd = open(device, O_RDWR | O_CLOEXEC);
  if (drm_fd < 0) { perror("open DRM primary node"); return 1; }
  struct gbm_device *gbm = gbm_create_device(drm_fd);
  if (!gbm) { perror("gbm_create_device"); close(drm_fd); return 2; }
  struct gbm_bo *bo = gbm_bo_create(gbm, width, height, GBM_FORMAT_XRGB8888,
                                    GBM_BO_USE_SCANOUT | GBM_BO_USE_RENDERING);
  if (!bo) { perror("gbm_bo_create scanout+rendering"); gbm_device_destroy(gbm); close(drm_fd); return 3; }
  uint32_t stride = gbm_bo_get_stride(bo);
  uint64_t modifier = gbm_bo_get_modifier(bo);
  void *map_data = NULL;
  void *map = gbm_bo_map(bo, 0, 0, width, height, GBM_BO_TRANSFER_WRITE, &stride, &map_data);
  if (!map) { perror("gbm_bo_map"); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 4; }
  memset(map, 0x5a, (size_t)stride * height);
  gbm_bo_unmap(bo, map_data);
  int prime_fd = gbm_bo_get_fd(bo);
  if (prime_fd < 0) { perror("gbm_bo_get_fd"); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 5; }
  int import_fd = open(device, O_RDWR | O_CLOEXEC);
  if (import_fd < 0) { perror("open second DRM primary node"); close(prime_fd); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 6; }
  struct gbm_device *import_gbm = gbm_create_device(import_fd);
  if (!import_gbm) { perror("gbm_create_device for import"); close(import_fd); close(prime_fd); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 7; }
  struct gbm_import_fd_data import_data = { .fd = prime_fd, .width = width, .height = height, .stride = stride, .format = GBM_FORMAT_XRGB8888 };
  struct gbm_bo *imported = gbm_bo_import(import_gbm, GBM_BO_IMPORT_FD, &import_data, GBM_BO_USE_RENDERING);
  if (!imported) { perror("gbm_bo_import PRIME buffer"); gbm_device_destroy(import_gbm); close(import_fd); close(prime_fd); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 8; }
  uint32_t import_stride = 0;
  void *import_map_data = NULL;
  uint8_t *import_map = gbm_bo_map(imported, 0, 0, width, height, GBM_BO_TRANSFER_READ, &import_stride, &import_map_data);
  if (!import_map) { perror("gbm_bo_map imported buffer"); gbm_bo_destroy(imported); gbm_device_destroy(import_gbm); close(import_fd); close(prime_fd); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 9; }
  int data_matches = import_stride == stride && import_map[0] == 0x5a && import_map[(size_t)stride * height - 1] == 0x5a;
  uint8_t first_byte = import_map[0];
  uint8_t last_byte = import_map[(size_t)stride * height - 1];
  gbm_bo_unmap(imported, import_map_data);
  if (!data_matches) { fprintf(stderr, "PRIME import contents/stride mismatch: stride=%u expected=%u first=%02x last=%02x\n", import_stride, stride, first_byte, last_byte); gbm_bo_destroy(imported); gbm_device_destroy(import_gbm); close(import_fd); close(prime_fd); gbm_bo_destroy(bo); gbm_device_destroy(gbm); close(drm_fd); return 10; }
  printf("device=%s format=XRGB8888 size=%ux%u stride=%u modifier=0x%016llx prime_fd=%d\n",
         device, width, height, stride, (unsigned long long)modifier, prime_fd);
  printf("prime_import=pass import_stride=%u mapped_bytes=%u content=pass\n", import_stride, stride * height);
  gbm_bo_destroy(imported);
  gbm_device_destroy(import_gbm);
  close(import_fd);
  close(prime_fd);
  gbm_bo_destroy(bo);
  gbm_device_destroy(gbm);
  close(drm_fd);
  return 0;
}
