#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <drm_fourcc.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "gbm.h"

int main(int argc, char **argv) {
  const char *node = argc > 1 ? argv[1] : "/dev/dri/card1";
  const uint32_t width = 1920, height = 1080;
  int fd = -1, prime = -1, ok = 1;
  struct gbm_device *gbm = NULL;
  struct gbm_bo *bo = NULL;
  EGLDisplay dpy = EGL_NO_DISPLAY;
  EGLSurface surface = EGL_NO_SURFACE;
  EGLContext ctx = EGL_NO_CONTEXT;
  EGLImageKHR image = EGL_NO_IMAGE_KHR;
  GLuint tex = 0, fbo = 0;
  void *map_data = NULL;
  void *map = NULL;

  fd = open(node, O_RDWR | O_CLOEXEC);
  if (fd < 0) { perror("open DRM node"); return 1; }
  gbm = gbm_create_device(fd);
  if (!gbm) { perror("gbm_create_device"); ok = 0; goto done; }
  bo = gbm_bo_create(gbm, width, height, GBM_FORMAT_XRGB8888, GBM_BO_USE_SCANOUT | GBM_BO_USE_RENDERING);
  if (!bo) { perror("gbm_bo_create"); ok = 0; goto done; }
  uint32_t stride = gbm_bo_get_stride(bo);
  prime = gbm_bo_get_fd(bo);
  if (prime < 0) { perror("gbm_bo_get_fd"); ok = 0; goto done; }

  dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY);
  EGLint major = 0, minor = 0;
  if (dpy == EGL_NO_DISPLAY || !eglInitialize(dpy, &major, &minor)) { fprintf(stderr, "eglInitialize failed: 0x%x\n", eglGetError()); ok = 0; goto done; }
  const char *egl_ext = eglQueryString(dpy, EGL_EXTENSIONS);
  if (!egl_ext || !strstr(egl_ext, "EGL_EXT_image_dma_buf_import")) { fprintf(stderr, "missing EGL_EXT_image_dma_buf_import\n"); ok = 0; goto done; }
  EGLint cfg_attrs[] = { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_NONE };
  EGLConfig config;
  EGLint count = 0;
  if (!eglChooseConfig(dpy, cfg_attrs, &config, 1, &count) || count != 1) { fprintf(stderr, "eglChooseConfig failed: 0x%x\n", eglGetError()); ok = 0; goto done; }
  EGLint pbuffer_attrs[] = { EGL_WIDTH, 4, EGL_HEIGHT, 4, EGL_NONE };
  surface = eglCreatePbufferSurface(dpy, config, pbuffer_attrs);
  EGLint ctx_attrs[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE };
  ctx = eglCreateContext(dpy, config, EGL_NO_CONTEXT, ctx_attrs);
  if (surface == EGL_NO_SURFACE || ctx == EGL_NO_CONTEXT || !eglMakeCurrent(dpy, surface, surface, ctx)) { fprintf(stderr, "EGL context setup failed: 0x%x\n", eglGetError()); ok = 0; goto done; }
  const char *renderer = (const char *)glGetString(GL_RENDERER);
  if (!renderer || !strstr(renderer, "AMD")) { fprintf(stderr, "not using AMD renderer: %s\n", renderer ? renderer : "(null)"); ok = 0; goto done; }

  PFNEGLCREATEIMAGEKHRPROC create_image = (PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
  PFNGLEGLIMAGETARGETTEXTURE2DOESPROC image_to_texture = (PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
  if (!create_image || !image_to_texture) { fprintf(stderr, "missing EGL image entry points\n"); ok = 0; goto done; }
  EGLint image_attrs[] = { EGL_WIDTH, (EGLint)width, EGL_HEIGHT, (EGLint)height, EGL_LINUX_DRM_FOURCC_EXT, DRM_FORMAT_XRGB8888, EGL_DMA_BUF_PLANE0_FD_EXT, prime, EGL_DMA_BUF_PLANE0_OFFSET_EXT, 0, EGL_DMA_BUF_PLANE0_PITCH_EXT, (EGLint)stride, EGL_NONE };
  image = create_image(dpy, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, NULL, image_attrs);
  if (image == EGL_NO_IMAGE_KHR) { fprintf(stderr, "eglCreateImageKHR dmabuf import failed: 0x%x\n", eglGetError()); ok = 0; goto done; }
  glGenTextures(1, &tex);
  glBindTexture(GL_TEXTURE_2D, tex);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
  image_to_texture(GL_TEXTURE_2D, image);
  if (glGetError() != GL_NO_ERROR) { fprintf(stderr, "GL dma-buf texture import failed\n"); ok = 0; goto done; }
  glGenFramebuffers(1, &fbo);
  glBindFramebuffer(GL_FRAMEBUFFER, fbo);
  glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
  GLenum fb_status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
  if (fb_status != GL_FRAMEBUFFER_COMPLETE) { fprintf(stderr, "dma-buf FBO incomplete: 0x%x\n", fb_status); ok = 0; goto done; }
  glViewport(0, 0, width, height);
  glClearColor(1.f, 0.f, 0.f, 1.f);
  glClear(GL_COLOR_BUFFER_BIT);
  glFinish();
  if (glGetError() != GL_NO_ERROR) { fprintf(stderr, "GPU clear failed\n"); ok = 0; goto done; }

  map = gbm_bo_map(bo, 0, 0, width, height, GBM_BO_TRANSFER_READ, &stride, &map_data);
  if (!map) { perror("gbm_bo_map after GPU render"); ok = 0; goto done; }
  const uint8_t *pixel = (const uint8_t *)map + (size_t)stride * (height / 2) + (size_t)(width / 2) * 4;
  int pixel_ok = pixel[0] < 8 && pixel[1] < 8 && pixel[2] > 247;
  printf("renderer=%s format=XRGB8888 size=%ux%u stride=%u pixel=%02x%02x%02x%02x result=%s\n", renderer, width, height, stride, pixel[0], pixel[1], pixel[2], pixel[3], pixel_ok ? "pass" : "fail");
  gbm_bo_unmap(bo, map_data);
  map = NULL;
  if (!pixel_ok) ok = 0;

done:
  if (map) gbm_bo_unmap(bo, map_data);
  if (dpy != EGL_NO_DISPLAY) {
    if (ctx != EGL_NO_CONTEXT) eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    if (fbo) glDeleteFramebuffers(1, &fbo);
    if (tex) glDeleteTextures(1, &tex);
    if (image != EGL_NO_IMAGE_KHR) { PFNEGLDESTROYIMAGEKHRPROC destroy_image = (PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR"); if (destroy_image) destroy_image(dpy, image); }
    if (ctx != EGL_NO_CONTEXT) eglDestroyContext(dpy, ctx);
    if (surface != EGL_NO_SURFACE) eglDestroySurface(dpy, surface);
    eglTerminate(dpy);
  }
  if (prime >= 0) close(prime);
  if (bo) gbm_bo_destroy(bo);
  if (gbm) gbm_device_destroy(gbm);
  if (fd >= 0) close(fd);
  return ok ? 0 : 2;
}
