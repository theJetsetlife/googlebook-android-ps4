# Candidate 010 with corrected Jaguar QEMU profile

Observation on 2026-12-03 from the still-running disposable-overlay probe
`/tmp/boot28-qemu-probe-candidate-010-family22-bmi1`. This is interim evidence;
the original candidate image, kernel and initramfs were reused.

* Kernel reports AMD family `0x16`, model 0. Emulator hit messages now occur.
* Original proprietary `init_dev_config` exits 0 at guest time 20.400s.
* `apexd-bootstrap` reports 46 activated packages and exits 0 at 23.278s.
* Vendor and system BoringSSL self-test services exit 0.
* Vold starts; disposable userdata is formatted. KeyMint, SharedSecret,
  SecureClock, Gatekeeper and keystore2 service lookups appear in the log.
  Lookup messages alone do not validate their cryptographic behavior.
* `vdc keymaster earlyBootEnded`, `vdc cryptfs init_user0`, `derive_classpath`
  and `art_boot` exit 0. SELinux denials include `permissive=0`.
* Zygote starts at 66.234s and SurfaceFlinger at 72.374s. This does not prove
  SystemServer or desktop initialization.

## Current failure chain and remaining evidence

`vendor.graphics.allocator` exits 1 repeatedly, first observed at 72.312s.
Its onrestart action restarts SurfaceFlinger, whose onrestart action kills
Zygote. The later Zygote SIGKILL messages therefore do not independently
establish a Zygote ISA failure. Collect allocator logcat and inspect available
DRM devices before attributing the exit to linkage, allocation or CPU support.
This QEMU invocation has no passed-through PS4 GPU.

The saved kernel source configuration disables `CONFIG_DRM_BOCHS`,
`CONFIG_DRM_QXL`, `CONFIG_DRM_VIRTIO_GPU`, `CONFIG_DRM_VKMS` and
`CONFIG_DRM_SIMPLEDRM`. The default QEMU VGA therefore has no matching DRM
driver in this kernel. Adding a Virtio GPU device alone would not fix that.
In Minigbm's `cros_gralloc/aidl/Main.cpp`, failure of `Allocator::init()`
returns `EXIT_FAILURE`; initialization obtains the singleton driver, whose
constructor tries render nodes followed by card nodes. Lack of a supported
DRM driver is therefore a concrete environmental explanation consistent with
the status-1 exits. It is not yet a direct observation of the allocator's
error message, and does not rule out additional integration issues.

Continue the PS4 AMDGPU/Mesa integration independently of this limitation.
A virtual graphics validation configuration must explicitly provide a matching
kernel DRM driver and allocator backend, and remain a separate test artifact.
Do not change the accepted PS4 allocator to suppress these exits or treat
virtual rendering as physical Radeon validation. Collect guest logcat before
choosing the next graphics correction.

The emulator records total 1,048,576 at 40.793s in `aconfigd-mainli`, kind 14
(`K_SHA256RNDS2` in the kernel source enum). This is a cumulative global
counter sampled at one process's trap, not a per-process count or rate.
It supports prioritizing SHA dispatch/native builds and richer telemetry.

Other observed issues include platform aconfig init exiting 1, early KeyMint
accesses to an unlabeled userdata root, denied property reads, and optional
or nonfatal BPF loading failures. Do not automatically generate SELinux allow
rules: root relabeling and service start order need inspection first.

The Jaguar apexd rebuild and newly project-signed runtime APEX remain separate
artifacts, not replacements used in this probe. This result changes the
immediate diagnosis: the previous bootstrap SIGILLs were observed with the
kernel emulator ineligible because of the wrong guest CPU family.

REA's containing-function analysis locates the desktop crash in a function
starting at analysis address `0x1275f0`, referencing the embedded source path
`vendor/google/desktop/libs/libdev_ids_rust/src/hw_descr_decoder.rs`.
This supports a hardware-description parsing association, not a complete
reconstructed service contract. See the retained Evidence ID in the dispatch
regression report. The successful service exit makes preserving the original
binary through the existing emulator the current supported approach.
