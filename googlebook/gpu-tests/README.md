# GPU correctness tests

`boot28-offscreen-gl.c` is the test for validation gate 22, offscreen rendering correctness. It renders known content with OpenGL ES 3 into an EGL pbuffer and into framebuffer objects, reads every pixel back, and compares each one with the value computed on the CPU. The checks cover clears, a per-pixel gradient, render-to-texture, scissor, blending and depth.

Build with the Android NDK for the Jaguar, then run on the device:

```sh
$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/x86_64-linux-android35-clang \
    -O2 -march=btver2 -o boot28-offscreen-gl boot28-offscreen-gl.c -lEGL -lGLESv3
adb push boot28-offscreen-gl /data/local/tmp/
adb shell /data/local/tmp/boot28-offscreen-gl     # exit status 0 when every check passes
```
