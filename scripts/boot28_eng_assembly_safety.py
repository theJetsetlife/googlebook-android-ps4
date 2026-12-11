
import shutil
from pathlib import Path


GIB = 1024**3

LOGICAL_READBACK = (
    "system_a",
    "vendor_a",
    "product_a",
    "system_ext_a",
    "system_dlkm_a",
    "vendor_dlkm_a",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def storage_budget(raw_size, super_size, gbvendor_size, binding):
    layout = binding["logical"]["layout"]["partitions"]

    logical = sum(
        layout[name][1]
        for name in LOGICAL_READBACK
    )

    physical = sum(
        binding["source_partitions"][name]["size"]
        for name in (
            "boot_a",
            "vendor_boot_a",
            "pvmfw_a",
            "init_boot_a",
            "vbmeta_a",
        )
    )

    allocations = {
        "raw_candidate": raw_size,
        "source_super": super_size,
        "candidate_super": super_size,
        "logical_readback": logical,
        "physical_readback": physical,
        "gbvendor_readback": gbvendor_size,
        "safety_reserve": GIB,
    }

    require(
        all(
            type(value) is int and value > 0
            for value in allocations.values()
        ),
        "Invalid assembly storage allocation",
    )

    return {
        "allocations": allocations,
        "required_bytes": sum(allocations.values()),
        "reflink_savings_assumed": False,
        "sparse_savings_assumed": False,
    }


def check_storage(output, budget):
    parent = Path(output).parent

    while not parent.exists():
        parent = parent.parent

    require(
        parent.is_dir(),
        "Invalid assembly output parent",
    )

    available = shutil.disk_usage(parent).free
    required = budget["required_bytes"]

    require(
        available >= required,
        "Insufficient assembly storage: "
        f"required={required / GIB:.2f} GiB, "
        f"available={available / GIB:.2f} GiB",
    )

    return {
        **budget,
        "available_bytes_at_preflight": available,
        "checked_filesystem_path": str(parent),
    }


def validate_mutation_ranges(ranges, capacity):
    require(
        type(capacity) is int and capacity > 0,
        "Invalid image capacity",
    )

    require(bool(ranges), "Empty mutation inventory")

    for start, end in ranges:
        require(
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= capacity,
            "Invalid image mutation range",
        )

    ordered = sorted(ranges)

    previous_end = 0

    for start, end in ordered:
        require(
            start >= previous_end,
            "Overlapping image mutation ranges",
        )

        previous_end = end

    return ordered
