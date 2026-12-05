# BOOT28 partition candidate pipeline

This guide records the reproducible offline path for changing Ruby's system,
product, logical vendor, and physical `GBVENDOR` partitions. It uses a local
known-good candidate as the source and writes every result to a new directory.
It does not open or write a PS4 block device.

The source Ruby images, AOSP build output, and signing key are operator inputs
and stay outside Git. Run the EROFS builders as root so file ownership and
SELinux metadata can be preserved. The system builder also supports unprivileged
cleanroom hosts through `fakeroot -- ... --allow-fakeroot`; it requires the
`FAKEROOTKEY` environment provided by fakeroot and still checks the full EROFS
metadata round trip. Keep each output directory unique; the builders refuse to
overwrite an existing candidate.

## Inputs and signing keys

Set paths for the local checkout, candidate storage, compiled Android 17
`userdebug` output, and the known-good Ruby candidate. These are examples; use
the actual locally verified paths:

```sh
REPO=/path/to/boot28-publish-current
BUILD=/path/to/BOOT28_BUILD
AOSP_OUT=/path/to/aosp/out/target/product/ps4
BASE=$BUILD/candidates/candidate012
AVB_KEY=$HOME/.config/boot28/development-signing/avb-rsa4096.pem
```

The expected development AVB public-key fingerprint is
`c2ee92a4d811f12febb45043f55b2c78b63a3668c7c7020271c1b7c0a2d918d1`. Keep the
private key local. The product builder consumes the compiled AOSP
`system/product/etc/security/adb_keys`; the recorded Candidate 012 artifact
(`2dff49631c2a8a742e601fd4fd10de24e3a5c1c144e5469305d7b5eba4a08c29`) was
field-compared with the operator's `~/.android/adbkey.pub`; key type, public
payload, and comment match. Do not substitute another ADB identity or commit
either private key.

Host requirements are Python 3, a C compiler, `avbtool`, `fec`, `fsck.erofs`,
`mkfs.erofs`, `dump.erofs`, `lpdump`, and `lpunpack`. The EROFS builders verify
filesystem metadata by extracting the rebuilt image and comparing path,
content, owner, mode, modification time, and xattrs. On hosts that cannot set
`security.selinux`, `selinux-xattr-capture.c` records labels during extraction
and carries them through the EROFS PAX input.

## Rebuild userdebug system and product partitions

Use compiled artifacts from the same PS4-targeted Android 17 `userdebug`
build. The system builder checks the compiled debug properties and stages the
diagnostic log-persistence files with explicit ownership, mode, and SELinux
labels. The product builder checks the compiled ADB key format, requires
`persist.adb.tcp.port` and `ro.build.type=userdebug`, and replaces the product
AVB hashtree using the source product's parameters.

```sh
sudo python3 "$REPO/scripts/build-runtime-system-candidate.py" \
  --system-partition "$BASE/partitions/system_a.img" \
  --runtime-apex "$AOSP_OUT/system/apex/com.android.runtime.apex" \
  --bootstrap-linker "$AOSP_OUT/system/bin/bootstrap/linker64" \
  --bootstrap-lib-dir "$AOSP_OUT/system/lib64/bootstrap" \
  --init-binary "$AOSP_OUT/system/bin/init" \
  --system-build-prop "$AOSP_OUT/system/build.prop" \
  --add-file "system/bin/logpersist.start=$AOSP_OUT/system/bin/logpersist.start,0,2000,0755,u:object_r:system_file:s0" \
  --add-file "system/bin/logcatd=$AOSP_OUT/system/bin/logcatd,0,2000,0755,u:object_r:logcat_exec:s0" \
  --add-file "system/etc/init/logcatd.rc=$AOSP_OUT/system/etc/init/logcatd.rc,0,0,0644,u:object_r:system_file:s0" \
  --add-symlink "system/bin/logpersist.cat=logpersist.start,0,0,u:object_r:system_file:s0" \
  --add-symlink "system/bin/logpersist.stop=logpersist.start,0,0,u:object_r:system_file:s0" \
  --output "$BUILD/candidates/system-userdebug-001" \
  --avbtool "$(command -v avbtool)" --fec "$(command -v fec)"

# On a cleanroom host without sudo access, use the same system-builder
# arguments through fakeroot and add --allow-fakeroot. This loop stages every
# Rust shared library produced by the build that already exists in the source
# system image, keeping the Rust ABI set together.
replace_args=(
  --replace-file "system/bin/aconfigd-system=$AOSP_OUT/system/bin/aconfigd-system"
  --replace-file "system/bin/keystore2=$AOSP_OUT/system/bin/keystore2"
)
for library in "$AOSP_OUT"/system/lib64/*.dylib.so; do
  name=${library##*/}
  if dump.erofs --path="system/lib64/$name" "$BASE/partitions/system_a.img" 2>&1 \
      | rg -q '^Path : /system/lib64/'; then
    replace_args+=(--replace-file "system/lib64/$name=$library")
  fi
done
fakeroot -- python3 "$REPO/scripts/build-runtime-system-candidate.py" \
  --allow-fakeroot \
  --system-partition "$BASE/partitions/system_a.img" \
  "${replace_args[@]}" \
  --output "$BUILD/candidates/system-rust-jaguar-001" \
  --avbtool "$(command -v avbtool)" --fec "$(command -v fec)"

sudo python3 "$REPO/scripts/build-product-partition-candidate.py" \
  --source-product-image "$BASE/partitions/product_a.img" \
  --adb-keys "$AOSP_OUT/system/product/etc/security/adb_keys" \
  --product-build-prop "$AOSP_OUT/system/product/etc/build.prop" \
  --avbtool "$(command -v avbtool)" \
  --fsck-erofs "$(command -v fsck.erofs)" \
  --mkfs-erofs "$(command -v mkfs.erofs)" \
  --output-dir "$BUILD/candidates/product-userdebug-001"
```

The system EROFS and product AVB image are separate outputs. Re-sign the
changed AVB descriptors with the local development key; include every changed
partition image and the original descriptor inputs required by the candidate:

```sh
python3 "$REPO/scripts/build-boot28-dev-vbmeta.py" \
  --original-vbmeta "$BASE/partitions/vbmeta_a.img" \
  --system-image "$BUILD/candidates/system-userdebug-001/system-a-avb.img" \
  --vendor-image "$BASE/partitions/vendor_a.img" \
  --product-image "$BUILD/candidates/product-userdebug-001/product.img" \
  --init-boot-image "$BUILD/candidates/initboot-userdebug-001/init_boot.img" \
  --avbtool "$(command -v avbtool)" --key "$AVB_KEY" \
  --unchanged-image "boot=$BASE/partitions/boot.img" \
  --unchanged-image "pvmfw=$BASE/partitions/pvmfw.img" \
  --unchanged-image "vendor_boot=$BASE/partitions/vendor_boot.img" \
  --unchanged-image "system_dlkm=$BASE/partitions/system_dlkm_a.img" \
  --unchanged-image "system_ext=$BASE/partitions/system_ext_a.img" \
  --unchanged-image "vendor_dlkm=$BASE/partitions/vendor_dlkm_a.img" \
  --output "$BUILD/candidates/vbmeta-userdebug-001"
```

Omit an optional partition only when it is unchanged and its original AVB
descriptor must be retained. The signer validates the descriptor set and
verifies the resulting vbmeta image. Never add the key to the output bundle or
Git.

## Rebuild the mounted `/vendor` source

Android's first-stage mount record identifies physical `GBVENDOR` as the image
mounted at `/vendor`; logical `vendor_a` is a different partition. When
replacing files loaded from `/vendor`, rebuild the raw GBVENDOR EROFS input:

```sh
sudo python3 "$REPO/scripts/build-ruby-vendor-candidate.py" \
  --source-gbvendor-image "$BASE/GBVENDOR.img" \
  --replacement "lib64/libcrypto.so=$AOSP_OUT/system/lib64/libcrypto.so" \
  --replacement "lib64/libssl.so=$AOSP_OUT/system/lib64/libssl.so" \
  --avbtool "$(command -v avbtool)" \
  --fsck-erofs "$(command -v fsck.erofs)" \
  --mkfs-erofs "$(command -v mkfs.erofs)" \
  --output "$BUILD/candidates/gbvendor-userdebug-001"
```

GBVENDOR is not covered by the logical `vbmeta_a` descriptors, so this output
is a raw EROFS payload constrained to the GPT partition size. The same script
also supports `--source-vendor-image` for a changed AVB-footed logical
`vendor_a`; that mode requires `--fec` and produces a signed-size image.

## Assemble and run a disposable QEMU probe

Pass the rebuilt images into the existing assembler. Supply the known-good
boot, firmware, and unchanged logical partition images explicitly. It verifies
that only declared partition ranges changed, unpacks the resulting `super`,
checks EROFS readback, and runs `avbtool verify_image` with the local key.
Then use the QEMU runner, which creates a QCOW2 overlay and verifies that the
raw candidate is its backing image. The raw candidate stays read-only.

```sh
python3 "$REPO/scripts/assemble-boot28-development-image.py" \
  --source-image "$BASE/BOOT28-development.raw" \
  --system-image "$BUILD/candidates/system-userdebug-001/system-a-avb.img" \
  --product-image "$BUILD/candidates/product-userdebug-001/product.img" \
  --vendor-image "$BASE/partitions/vendor_a.img" \
  --gbvendor-erofs-image "$BUILD/candidates/gbvendor-userdebug-001/vendor.erofs" \
  --init-boot-image "$BUILD/candidates/initboot-userdebug-001/init_boot.img" \
  --vbmeta-image "$BUILD/candidates/vbmeta-userdebug-001/vbmeta-a-development.img" \
  --avb-key "$AVB_KEY" --avbtool "$(command -v avbtool)" \
  --lpdump "$(command -v lpdump)" --lpunpack "$(command -v lpunpack)" \
  --unchanged-image "boot=$BASE/partitions/boot.img" \
  --unchanged-image "pvmfw=$BASE/partitions/pvmfw.img" \
  --unchanged-image "vendor_boot=$BASE/partitions/vendor_boot.img" \
  --unchanged-image "system_dlkm=$BASE/partitions/system_dlkm_a.img" \
  --unchanged-image "system_ext=$BASE/partitions/system_ext_a.img" \
  --unchanged-image "vendor_dlkm=$BASE/partitions/vendor_dlkm_a.img" \
  --output "$BUILD/candidates/candidate-repro-001"
```

`scripts/prepare-boot28-qemu-bundle.py` can independently assemble a probe
bundle from a checksum-verified source bundle and compiled first-stage `init`.
It replaces only the root `init` member, checks the x86-64 ELF and newc archive
metadata, and records the explicit development SELinux boot argument. Use the
operator's authorized public key with `--adb-public-key`; the runner selects
the corresponding local ADB private key. An unauthorized ADB result means the
guest did not reach key authorization, not that a different key should be
substituted.

```sh
python3 "$REPO/scripts/run-boot28-qemu-probe.py" \
  --candidate "$BUILD/candidates/candidate-repro-001" \
  --kernel "$BUILD/qemu/bzImage" \
  --initramfs "$BUILD/qemu/initramfs.cpio.gz" \
  --bootargs "$BUILD/qemu/bootargs.txt" \
  --avbtool "$(command -v avbtool)" --profile fast-kvm --timeout 30 \
  --adb-public-key "$HOME/.android/adbkey.pub" \
  --output "$BUILD/qemu/candidate-repro-fast-kvm-001"
```

The run report distinguishes KVM-on-host from strict synthetic Jaguar TCG and
records the serial log, CPU profile, candidate digest source, ADB observations,
and boot markers. Neither virtual profile establishes physical PS4 behavior.

## Recorded implementation evidence

Candidate 012's system build recorded all expected userdebug properties and
passed its EROFS metadata round trip. The product builder preserved the
`adb_keys_file` SELinux label, regenerated the product hashtree, and verified
the AVB footer. Candidate 013 then demonstrated that changing logical
`vendor_a` did not change the `/vendor` library: Android mounts GBVENDOR there.
That evidence corrected the vendor replacement path.

Candidate 014 was assembled from Candidate 013 with the replacement in
GBVENDOR. Its raw image SHA-256 is
`73b2809d9453c2a2de3c1ba4136cc93fdb3f982f47e38e066caa9d43810ff7fb`; vbmeta
verification and all logical partition readbacks passed. The bounded
`candidate014-fast-kvm-001` run reached first-stage init and mounted all three
filesystems. Both BoringSSL self-tests exited successfully, while
`aconfigd-system` and `keystore2` still SIGILLed. The run timed out without
boot completion, ADB authorization, or Ruby startup. Its serial hash and exact
observations are in the [Candidate 014 report](../reports/candidate014-gbvendor-assembly-2026-12-04.json).
This host-KVM result does not establish Jaguar compatibility, graphics
acceleration, or physical PS4 behavior.

The current host unit and syntax checks are:

```sh
python3 -m py_compile scripts/assemble-boot28-development-image.py \
  scripts/build-boot28-dev-vbmeta.py scripts/build-runtime-system-candidate.py \
  scripts/run-boot28-qemu-probe.py scripts/stage-minigbm-vendor-candidate.py \
  scripts/build-product-partition-candidate.py scripts/build-ruby-vendor-candidate.py \
  scripts/prepare-boot28-qemu-bundle.py tests/test_boot28_product_partition.py \
  tests/test_boot28_qemu_bundle.py
python3 -m unittest tests.test_boot28_product_partition tests.test_boot28_qemu_bundle
git diff --check
```
