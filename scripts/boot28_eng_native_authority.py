
import re
import json

def parse_properties(data):
    result = {}

    for number, line in enumerate(data.decode("utf-8").splitlines(), 1):
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        if "=" not in line:
            raise ValueError("Unsupported property directive: " + line)

        key, value = map(str.strip, line.split("=", 1))

        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            raise ValueError("Invalid property key: " + key)

        if key in result and result[key] != value:
            raise ValueError("Conflicting native property: " + key)

        result[key] = value

    return result

REQUIRED = {
    "system": {
        "ro.build.type": "eng",
        "ro.system.build.type": "eng",
        "ro.debuggable": "1",
        "ro.secure": "0",
        "ro.dalvik.vm.native.bridge": "libndk_translation.so",
        "ro.dalvik.vm.isa.arm64": "x86_64",
        "ro.berberis.is_2nd_native_bridge": "true",
        "ro.berberis.version": "16.0.0"
    },
    "odm": {
        "ro.odm.build.type": "eng",
        "ro.product.odm.device": "ps4",
        "ro.product.odm.name": "gb01_ps4",
        "ro.odm.product.cpu.abilist": "x86_64,arm64-v8a",
        "ro.odm.product.cpu.abilist64": "x86_64,arm64-v8a",
        "ro.odm.product.cpu.abilist32": "",
    },
    "vendor": {
        "ro.vendor.build.type": "eng",
        "dalvik.vm.isa.x86_64.variant": "generic",
        "dalvik.vm.isa.x86_64.features": "ssse3,sse4.1,sse4.2,avx,popcnt",
        "ro.bionic.cpu_variant": "generic",
        "ro.hardware.hwcomposer": "drm",
        "ro.vendor.hwc.use_overlay_planes": "false",
        "ro.vendor.hwc.drm.present_fence_not_reliable": "true",
        "debug.minigbm.amdgpu.linear_only": "true"
    },
    "product": {
        "ro.build.type": "eng",
        "ro.product.build.type": "eng",
        "persist.adb.tcp.port": "5555"
    },
    "system_ext": {
        "ro.system_ext.build.type": "eng"
    }
}

def validate_native(data, partition):
    props = parse_properties(data)

    for key, expected in REQUIRED[partition].items():
        if props.get(key) != expected:
            raise ValueError(
                partition + ": incorrect native property " + key
                + "; expected=" + expected
                + "; actual=" + str(props.get(key))
            )

    scope = "ro." + partition + ".build."

    for key in (scope + "fingerprint", scope + "tags"):
        if not props.get(key):
            raise ValueError("Missing native identity: " + key)

    fingerprint = props[scope + "fingerprint"]

    if ":eng/" not in fingerprint:
        raise ValueError("Non-ENG native fingerprint: " + fingerprint)

    for key, value in props.items():
        if key.endswith(".build.type") or key == "ro.build.type":
            if value != "eng":
                raise ValueError("Non-ENG build type: " + key)

        if key.endswith(".cpu_variant") or key.startswith("dalvik.vm.isa."):
            if "pantherlake" in value.lower():
                raise ValueError("Incompatible CPU variant: " + key)

    return props

def authoritative(original, compiled, partition):
    props = validate_native(compiled, partition)

    # No Ruby-derived build properties are implicitly retained.
    # Compatibility requirements must be implemented in native source.
    return "".join(
        key + "=" + value + chr(10)
        for key, value in props.items()
    ).encode("utf-8")

def inventory(original, compiled, partition):
    old = {}

    for line in original.decode("utf-8").splitlines():
        line = line.strip()

        if line and not line.startswith("#") and "=" in line:
            key, value = map(str.strip, line.split("=", 1))
            old.setdefault(key, []).append(value)

    new = validate_native(compiled, partition)

    return {
        "partition": partition,
        "native_properties": len(new),
        "removed_inherited_keys": sorted(set(old) - set(new)),
        "replaced_keys": sorted(
            key for key in set(old) & set(new)
            if old[key] != [new[key]]
        ),
        "inherited_property_fallback": False
    }
