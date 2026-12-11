
import json
from datetime import date
from pathlib import Path

from boot28_eng_properties import snapshot_properties
from boot28_eng_provenance import EngEvidence, sha256


CHANGED = {
    "system",
    "vendor",
    "product",
    "system_ext",
    "init_boot",
}

RETAINED = {
    "boot",
    "vendor_boot",
    "pvmfw",
    "system_dlkm",
    "vendor_dlkm",
}

FIELDS = (
    "fingerprint",
    "os_version",
    "security_patch",
)

PREFIX = "com.android.build."


def require(condition, message):
    if not condition:
        raise ValueError(message)


def property_inventory(module, descriptors):
    result = {}

    for descriptor in descriptors:
        if isinstance(descriptor, module.AvbPropertyDescriptor):
            key = descriptor.key

            require(
                bool(key) and key not in result,
                f"Duplicate or invalid AVB property: {key}",
            )

            result[key] = bytes(descriptor.value)

        elif not isinstance(descriptor, (
            module.AvbHashDescriptor,
            module.AvbHashtreeDescriptor,
        )):
            raise ValueError(
                "Unsupported AVB descriptor type: "
                + type(descriptor).__name__
            )

    return result


def property_key(partition, field):
    return PREFIX + partition + "." + field


def select_property(snapshot, partition, field):
    properties = snapshot["properties"]

    scope = (
        "bootimage" if partition == "init_boot"
        else partition
    )

    require(
        snapshot.get("partition") == scope,
        f"Incorrect property snapshot: {partition}",
    )

    scoped = "ro." + scope + ".build."
    common = "ro.build."

    suffix = {
        "fingerprint": "fingerprint",
        "os_version": "version.release",
        "security_patch": "version.security_patch",
    }[field]

    candidates = [scoped + suffix]

    if field == "security_patch":
        candidates.append(scoped + "security_patch")

    candidates.append(common + suffix)

    for key in candidates:
        value = properties.get(key)

        if isinstance(value, str) and value.strip():
            return value, key

    if partition == "init_boot" and field == "security_patch":
        source = snapshot.get("native_security_patch_source")
        if source is not None:
            require(source["property"] == "ro.build.version.security_patch",
                    "Incorrect boot security patch source")
            value = source["value"]
            require(date.fromisoformat(value).isoformat() == value,
                    "Invalid native security patch date")
            return value, source["property"]

    raise ValueError(
        f"Missing required AVB property: {partition}.{field}; "
        f"checked {candidates}"
    )


def _reconcile_properties(original, snapshots, changed, retained):
    require(
        set(snapshots) == changed,
        "Incomplete changed partition property snapshots",
    )

    required = {
        property_key(partition, field)
        for partition in changed
        for field in FIELDS
    }

    require(
        required <= set(original),
        "Incomplete original AVB property inventory",
    )

    values = {}
    origins = {}

    for key, value in sorted(original.items()):
        require(
            key.startswith(PREFIX),
            f"Unexpected original property: {key}",
        )

        partition, separator, field = (
            key.removeprefix(PREFIX).partition(".")
        )

        require(
            bool(separator)
            and partition in changed | retained
            and field in FIELDS,
            f"Unsupported original property: {key}",
        )

        if partition in retained:
            values[key] = value
            origins[key] = "original-ruby-vbmeta"
            continue

        snapshot = snapshots[partition]

        previous = value.decode("utf-8")
        inherited_spl = None
        # Only a missing/empty logical SPL may use this explicit conservative
        # policy. Never invent fingerprint, version, or override a present SPL.
        if partition != "init_boot" and field == "security_patch":
            require(snapshot.get("partition") == partition,
                    "Incorrect property snapshot: " + partition)
            keys = ("ro." + partition + ".build.version.security_patch",
                    "ro." + partition + ".build.security_patch",
                    "ro.build.version.security_patch")
            candidates = [snapshot["properties"].get(k) for k in keys]
            require(all(v is None or isinstance(v, str) for v in candidates),
                    "Invalid logical security patch property type: " + partition)
            if not any(v and v.strip() for v in candidates):
                boot = snapshots.get("init_boot", {})
                source = boot.get("native_security_patch_source")
                if source is not None:
                    platform, platform_key = select_property(boot, "init_boot", "security_patch")
                    require(platform_key == source["property"] and platform == source["value"],
                            "Unbound native platform SPL")
                    native_date, original_date = date.fromisoformat(platform), date.fromisoformat(previous)
                    require(native_date.isoformat() == platform and original_date.isoformat() == previous,
                            "Invalid logical security patch fallback date")
                    selected = min(native_date, original_date).isoformat()
                    source_key = platform_key if native_date <= original_date else key
                    inherited_spl = {
                        "policy": "minimum-native-platform-and-original-ruby-declarations",
                        "native_platform_source": dict(source),
                        "original_ruby_avb_property": key,
                        "original_ruby_avb_value": previous,
                        "selected_value": selected,
                        "selected_from": "native-platform" if native_date <= original_date else "original-ruby-vbmeta",
                        "security_fix_coverage_verified": False,
                    }
        if inherited_spl is None:
            selected, source_key = select_property(snapshot, partition, field)

        if field == "os_version":
            require(
                selected == previous,
                f"Unexpected Android version change: {partition}",
            )

        elif field == "security_patch":
            selected_date = date.fromisoformat(selected)
            original_date = date.fromisoformat(previous)

            require(
                selected_date.isoformat() == selected,
                f"Invalid security patch format: {partition}",
            )

            if partition != "init_boot":
                require(
                    selected_date <= original_date,
                    "Unsupported security patch increase "
                    f"for inherited partition: {partition}",
                )

        elif field == "fingerprint":
            require(
                ":" in selected and "/" in selected,
                f"Invalid partition fingerprint: {partition}",
            )

            if partition == "init_boot":
                require(
                    snapshot["properties"].get(
                        "ro.bootimage.build.type"
                    ) == "eng",
                    "Native ramdisk build type is not ENG",
                )

                require(
                    selected.rsplit(":", 1)[-1].split("/", 1)[0]
                    == "eng",
                    "Native ramdisk fingerprint is not ENG",
                )

        values[key] = selected.encode("utf-8")

        origins[key] = {
            "partition": partition,
            "property": source_key,
            "build_prop_sha256": snapshot["build_prop_sha256"],
        }
        if (partition == "init_boot" and field == "security_patch"
                and snapshot.get("native_security_patch_source") is not None
                and not snapshot["properties"].get(source_key)):
            source = snapshot["native_security_patch_source"]
            origins[key].update({
                "build_prop_sha256": source["build_prop_sha256"],
                "bootimage_build_prop_sha256": snapshot["build_prop_sha256"],
                "source_artifact": source["source_artifact"],
                "corroborating_artifact": source["corroborating_artifact"],
                "corroborating_build_prop_sha256": source["corroborating_build_prop_sha256"],
            })

        if inherited_spl is not None:
            origins[key]["inherited_logical_security_patch_policy"] = inherited_spl

    return values, origins



def reconcile_properties(original, snapshots):
    return _reconcile_properties(
        original,
        snapshots,
        CHANGED,
        RETAINED,
    )


def reconcile_init_boot_properties(original, snapshot):
    required = {
        property_key("init_boot", field)
        for field in FIELDS
    }

    require(
        set(original) == required,
        "Unexpected original init_boot property inventory",
    )

    return _reconcile_properties(
        original,
        {"init_boot": snapshot},
        {"init_boot"},
        set(),
    )


def native_boot_snapshot(evidence):
    relative = (
        "target/product/ps4/ramdisk/"
        "system/etc/ramdisk/build.prop"
    )

    native = evidence.require_artifact(relative)
    payload = native.read_bytes()

    evidence.require_artifact(relative)

    require(
        native.read_bytes() == payload,
        "Native ramdisk properties changed during inspection",
    )

    snapshot = snapshot_properties(payload, "bootimage")
    boot = snapshot["properties"]
    keys = ("ro.bootimage.build.version.security_patch",
            "ro.bootimage.build.security_patch",
            "ro.build.version.security_patch")
    if any(boot.get(key) for key in keys):
        return snapshot

    # AOSP does not emit this field in the generic ramdisk build.prop.
    # Bind the declared platform SPL to two independently inventoried
    # outputs of the *same* native ENG build. Do not borrow Ruby's SPL.
    require(boot.get("ro.bootimage.build.type") == "eng",
            "Native ENG boot properties required")
    inputs = []
    for scope, relative in (
        ("system", "target/product/ps4/system/build.prop"),
        ("product", "target/product/ps4/system/product/etc/build.prop"),
    ):
        path = evidence.require_artifact(relative)
        data = path.read_bytes()
        evidence.require_artifact(relative)
        require(path.read_bytes() == data, "Native platform properties changed")
        props = snapshot_properties(data, scope)
        values = props["properties"]
        for field in ("type", "id", "version.incremental", "version.release"):
            expected = boot.get("ro.bootimage.build." + field)
            require(bool(expected) and values.get("ro." + scope + ".build." + field) == expected,
                    "Native platform/boot build identity mismatch: " + scope + "." + field)
        value = values.get("ro.build.version.security_patch")
        require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value,
                "Missing or invalid native platform SPL: " + scope)
        inputs.append((relative, props["build_prop_sha256"], value))

    system, product = inputs
    require(system[2] == product[2], "Native system/product SPL disagreement")
    snapshot["native_security_patch_source"] = {
        "property": "ro.build.version.security_patch",
        "value": system[2],
        "source_artifact": system[0],
        "build_prop_sha256": system[1],
        "corroborating_artifact": product[0],
        "corroborating_build_prop_sha256": product[1],
    }
    return snapshot


def boot_patch_month(snapshot):
    value, _ = select_property(snapshot, "init_boot", "security_patch")
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value and 2000 <= parsed.year <= 2127,
            "Invalid boot header security patch")
    return value[:7]



def read_init_boot_properties(avbtool, image):
    from importlib.machinery import SourceFileLoader
    import importlib.util

    loader = SourceFileLoader(
        "boot28_init_boot_avbtool",
        str(avbtool),
    )

    spec = importlib.util.spec_from_loader(
        loader.name,
        loader,
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    handler = module.ImageHandler(
        str(image),
        read_only=True,
    )

    _, _, descriptors, _ = module.Avb()._parse_image(
        handler
    )

    partitions = [
        descriptor
        for descriptor in descriptors
        if isinstance(descriptor, (
            module.AvbHashDescriptor,
            module.AvbHashtreeDescriptor,
        ))
    ]

    require(
        len(partitions) == 1
        and isinstance(
            partitions[0],
            module.AvbHashDescriptor,
        )
        and partitions[0].partition_name == "init_boot",
        "Unexpected internal init_boot partition descriptor",
    )

    return property_inventory(module, descriptors)


def collect_signing_snapshots(args, provenance):
    snapshots = {}

    for partition in sorted(CHANGED - {"init_boot"}):
        accepted = provenance["partitions"][partition]

        path = Path(accepted["report"])

        require(
            sha256(path) == accepted["report_sha256"],
            f"Partition report changed: {partition}",
        )

        report = json.loads(path.read_text())

        if partition in ("system", "product"):
            record = report["avb_property_inputs"]

        elif partition == "vendor":
            record = report[
                "merged_vendor_properties"
            ]["avb_property_inputs"]

        else:
            record = report[
                "merged_system_ext_properties"
            ]["avb_property_inputs"]

        require(
            record["partition"] == partition,
            f"Incorrect partition snapshot: {partition}",
        )

        snapshots[partition] = record

    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    snapshots["init_boot"] = native_boot_snapshot(evidence)

    return snapshots


def encode_properties(module, values):
    result = []

    for key, value in sorted(values.items()):
        descriptor = module.AvbPropertyDescriptor()
        descriptor.key = key
        descriptor.value = value

        result.append(bytes(descriptor.encode()))

    return b"".join(result)
