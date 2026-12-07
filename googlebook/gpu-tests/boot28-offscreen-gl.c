/*
 * BOOT28 offscreen rendering correctness test (validation gate 22).
 *
 * Renders known content with OpenGL ES 3 into offscreen targets (an EGL
 * pbuffer and framebuffer objects), reads every pixel back and compares it
 * with the value computed on the CPU. Run on the device as a native binary:
 *
 *   boot28-offscreen-gl          prints one line per check, exits 0 if all pass
 *
 * Checks: pbuffer clear, framebuffer-object clear, per-pixel gradient from
 * gl_FragCoord, scissor boundaries, render-to-texture then sampling, alpha
 * blending, and a depth test. A tolerance of 1/255 allows for rounding.
 */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SIZE 256
static int failures;

static void report(const char *name, int bad, int total, const char *detail) {
    printf("%s %s: %d/%d pixels wrong%s%s\n", bad ? "FAIL" : "PASS", name, bad, total,
           detail[0] ? " " : "", detail);
    if (bad) failures++;
}

static int near(int a, int b) { return abs(a - b) <= 1; }

static GLuint shader(GLenum type, const char *src) {
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &src, NULL);
    glCompileShader(s);
    GLint ok;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[1024];
        glGetShaderInfoLog(s, sizeof log, NULL, log);
        fprintf(stderr, "shader compile failed: %s\n", log);
        exit(2);
    }
    return s;
}

static GLuint program(const char *fs) {
    static const char *vs =
        "#version 300 es\n"
        "layout(location=0) in vec2 p;\n"
        "out vec2 uv;\n"
        "void main(){ uv = p * 0.5 + 0.5; gl_Position = vec4(p, 0.0, 1.0); }\n";
    GLuint p = glCreateProgram();
    glAttachShader(p, shader(GL_VERTEX_SHADER, vs));
    glAttachShader(p, shader(GL_FRAGMENT_SHADER, fs));
    glLinkProgram(p);
    GLint ok;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    if (!ok) { fprintf(stderr, "program link failed\n"); exit(2); }
    return p;
}

static void fullscreen_quad(void) {
    static const float quad[] = {-1, -1, 1, -1, -1, 1, 1, 1};
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, quad);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

static GLuint target(GLuint *texture, int depth) {
    GLuint fbo;
    glGenTextures(1, texture);
    glBindTexture(GL_TEXTURE_2D, *texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, SIZE, SIZE, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, *texture, 0);
    if (depth) {
        GLuint rb;
        glGenRenderbuffers(1, &rb);
        glBindRenderbuffer(GL_RENDERBUFFER, rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, SIZE, SIZE);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, rb);
    }
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
        fprintf(stderr, "framebuffer incomplete\n");
        exit(2);
    }
    glViewport(0, 0, SIZE, SIZE);
    return fbo;
}

static unsigned char px[SIZE * SIZE * 4];

static void read_back(int w, int h) {
    memset(px, 0xA5, sizeof px);
    glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, px);
}

static int check_solid(int w, int h, int r, int g, int b, int a) {
    int bad = 0;
    for (int i = 0; i < w * h; i++) {
        const unsigned char *p = px + 4 * i;
        if (!near(p[0], r) || !near(p[1], g) || !near(p[2], b) || !near(p[3], a)) bad++;
    }
    return bad;
}

int main(void) {
    EGLDisplay dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(dpy, NULL, NULL)) { fprintf(stderr, "eglInitialize failed\n"); return 2; }
    const EGLint config_attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                                   EGL_OPENGL_ES3_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
                                   EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    EGLConfig config;
    EGLint count = 0;
    if (!eglChooseConfig(dpy, config_attrs, &config, 1, &count) || count < 1) {
        fprintf(stderr, "no RGBA8 ES3 pbuffer config\n");
        return 2;
    }
    const EGLint pbuffer_attrs[] = {EGL_WIDTH, SIZE, EGL_HEIGHT, SIZE, EGL_NONE};
    EGLSurface surface = eglCreatePbufferSurface(dpy, config, pbuffer_attrs);
    const EGLint context_attrs[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    EGLContext context = eglCreateContext(dpy, config, EGL_NO_CONTEXT, context_attrs);
    if (surface == EGL_NO_SURFACE || context == EGL_NO_CONTEXT ||
        !eglMakeCurrent(dpy, surface, surface, context)) {
        fprintf(stderr, "pbuffer/context setup failed: 0x%x\n", eglGetError());
        return 2;
    }
    printf("GL_VENDOR=%s\nGL_RENDERER=%s\nGL_VERSION=%s\n", glGetString(GL_VENDOR),
           glGetString(GL_RENDERER), glGetString(GL_VERSION));
    const int total = SIZE * SIZE;
    char detail[128] = "";

    /* 1. Pbuffer (default framebuffer) clear. */
    glViewport(0, 0, SIZE, SIZE);
    glClearColor(64 / 255.0f, 128 / 255.0f, 191 / 255.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    read_back(SIZE, SIZE);
    report("pbuffer-clear", check_solid(SIZE, SIZE, 64, 128, 191, 255), total, "");

    /* 2. Framebuffer-object clear. */
    GLuint tex_a, fbo_a = target(&tex_a, 1);
    glClearColor(1.0f, 0.0f, 0.5f, 0.25f);
    glClear(GL_COLOR_BUFFER_BIT);
    read_back(SIZE, SIZE);
    report("fbo-clear", check_solid(SIZE, SIZE, 255, 0, 128, 64), total, "");

    /* 3. Per-pixel gradient: R = x, G = y, B = x xor y. */
    GLuint gradient = program(
        "#version 300 es\nprecision highp float;\nout vec4 c;\n"
        "void main(){ ivec2 p = ivec2(gl_FragCoord.xy);\n"
        "  c = vec4(float(p.x), float(p.y), float(p.x ^ p.y), 255.0) / 255.0; }\n");
    glUseProgram(gradient);
    fullscreen_quad();
    read_back(SIZE, SIZE);
    int bad = 0, first = -1;
    for (int y = 0; y < SIZE; y++)
        for (int x = 0; x < SIZE; x++) {
            const unsigned char *p = px + 4 * (y * SIZE + x);
            if (!near(p[0], x) || !near(p[1], y) || !near(p[2], x ^ y) || p[3] != 255) {
                if (first < 0) first = y * SIZE + x;
                bad++;
            }
        }
    if (first >= 0)
        snprintf(detail, sizeof detail, "(first at %d,%d)", first % SIZE, first / SIZE);
    report("gradient", bad, total, detail);
    detail[0] = 0;

    /* 4. Render-to-texture, then sample it into a second target. */
    GLuint tex_b, fbo_b = target(&tex_b, 0);
    GLuint copy = program(
        "#version 300 es\nprecision highp float;\nuniform sampler2D t;\nout vec4 c;\n"
        "void main(){ c = texelFetch(t, ivec2(gl_FragCoord.xy), 0); }\n");
    glUseProgram(copy);
    glBindTexture(GL_TEXTURE_2D, tex_a);
    fullscreen_quad();
    read_back(SIZE, SIZE);
    bad = 0;
    for (int y = 0; y < SIZE; y++)
        for (int x = 0; x < SIZE; x++) {
            const unsigned char *p = px + 4 * (y * SIZE + x);
            if (!near(p[0], x) || !near(p[1], y) || !near(p[2], x ^ y) || p[3] != 255) bad++;
        }
    report("render-to-texture", bad, total, "");

    /* 5. Scissor: only the box [64,192) x [32,96) turns green. */
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_SCISSOR_TEST);
    glScissor(64, 32, 128, 64);
    glClearColor(0, 1, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glDisable(GL_SCISSOR_TEST);
    read_back(SIZE, SIZE);
    bad = 0;
    for (int y = 0; y < SIZE; y++)
        for (int x = 0; x < SIZE; x++) {
            int in = x >= 64 && x < 192 && y >= 32 && y < 96;
            const unsigned char *p = px + 4 * (y * SIZE + x);
            if (p[0] != 0 || p[1] != (in ? 255 : 0) || p[2] != 0 || p[3] != 255) bad++;
        }
    report("scissor", bad, total, "");

    /* 6. Blending: 50% white over (0, 0, 200). */
    GLuint flat = program(
        "#version 300 es\nprecision highp float;\nuniform vec4 k;\nout vec4 c;\n"
        "void main(){ c = k; }\n");
    glUseProgram(flat);
    glClearColor(0, 0, 200 / 255.0f, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    glUniform4f(glGetUniformLocation(flat, "k"), 1, 1, 1, 0.5f);
    fullscreen_quad();
    glDisable(GL_BLEND);
    read_back(SIZE, SIZE);
    report("blend", check_solid(SIZE, SIZE, 128, 128, 228, 191), total, "");

    /* 7. Depth test: a nearer red quad hides a farther blue one drawn after it. */
    glBindFramebuffer(GL_FRAMEBUFFER, fbo_a);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glClearColor(0, 0, 0, 1);
    glClearDepthf(1.0f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    GLuint depth = program(
        "#version 300 es\nprecision highp float;\nuniform vec4 k;\nuniform float z;\nout vec4 c;\n"
        "void main(){ c = k; gl_FragDepth = z; }\n");
    glUseProgram(depth);
    glUniform4f(glGetUniformLocation(depth, "k"), 1, 0, 0, 1);
    glUniform1f(glGetUniformLocation(depth, "z"), 0.25f);
    fullscreen_quad();
    glUniform4f(glGetUniformLocation(depth, "k"), 0, 0, 1, 1);
    glUniform1f(glGetUniformLocation(depth, "z"), 0.75f);
    fullscreen_quad();
    glDisable(GL_DEPTH_TEST);
    read_back(SIZE, SIZE);
    report("depth", check_solid(SIZE, SIZE, 255, 0, 0, 255), total, "");

    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        printf("FAIL gl-error: 0x%x\n", error);
        failures++;
    }
    (void)fbo_b;
    printf("%s: %d check(s) failed\n", failures ? "RESULT FAIL" : "RESULT PASS", failures);
    eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglTerminate(dpy);
    return failures ? 1 : 0;
}
