
import hashlib


PARTITIONS = {
    "system",
    "product",
    "vendor",
    "system_ext",
    "bootimage",
}


def snapshot_properties(data, partition, extra=()):
    if partition not in PARTITIONS:
        raise ValueError("Unsupported property partition")

    names = set(extra)

    for prefix in ("ro.build", "ro." + partition + ".build"):
        for suffix in (
            "fingerprint",
            "type",
            "tags",
            "id",
            "version.release",
            "version.release_or_codename",
            "version.sdk",
            "version.incremental",
            "version.security_patch",
            "security_patch",
        ):
            names.add(prefix + "." + suffix)

    properties = {}

    for line in data.decode("utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        key, separator, value = line.partition("=")

        if not separator:
            continue

        key = key.strip()

        if key not in names:
            continue

        if key in properties:
            raise ValueError(
                f"Duplicate build property: {key}"
            )

        properties[key] = value.strip()

    return {
        "partition": partition,
        "build_prop_sha256": hashlib.sha256(data).hexdigest(),
        "properties": dict(sorted(properties.items())),
        "missing_properties": sorted(names - set(properties)),
        "source": "staged-partition-build-prop",
    }
