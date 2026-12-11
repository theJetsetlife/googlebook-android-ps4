
import hashlib
import re
import struct


ROOTS = (
    "system/bin/linker64",
    "system/bin/resize2fs",
    "system/bin/tune2fs",
)

INTERPRETER = "/system/bin/linker64"

PT_LOAD = 1
PT_DYNAMIC = 2
PT_INTERP = 3

DT_NULL = 0
DT_NEEDED = 1
DT_STRTAB = 5
DT_STRSZ = 10
DT_SONAME = 14
DT_RPATH = 15
DT_RUNPATH = 29


def require(condition, message):
    if not condition:
        raise ValueError(message)


def library_name(name):
    return (
        name not in (".", "..")
        and bool(re.fullmatch(
            r"[A-Za-z0-9_.+-]+\.so(?:\.[0-9]+)*",
            name,
        ))
    )


def parse_elf(data):
    require(len(data) >= 64, "Truncated ELF header")

    header = struct.unpack_from(
        "<16sHHIQQQIHHHHHH",
        data,
    )

    ident = header[0]
    elf_type = header[1]
    machine = header[2]
    phoff = header[5]
    phentsize = header[9]
    phnum = header[10]

    require(
        ident[:4] == b"\x7fELF",
        "Invalid ELF magic",
    )

    require(
        ident[4:7] == bytes((2, 1, 1)),
        "Expected ELF64 little-endian",
    )

    require(
        machine == 62,
        "Expected x86-64 ELF",
    )

    require(
        elf_type in (2, 3),
        "Expected executable or shared object",
    )

    require(
        header[3] == 1 and header[8] == 64,
        "Invalid ELF header version or size",
    )

    require(
        phentsize == 56
        and 0 < phnum < 4096
        and phoff >= 64
        and phoff + phnum * phentsize <= len(data),
        "Invalid ELF program header table",
    )

    loads = []
    dynamics = []
    interpreters = []

    for index in range(phnum):
        fields = struct.unpack_from(
            "<IIQQQQQQ",
            data,
            phoff + index * phentsize,
        )

        kind, flags, offset, address, physical, filesz, memsz, align = fields

        require(
            offset + filesz <= len(data),
            "Truncated ELF segment",
        )

        if kind == PT_LOAD:
            require(
                filesz <= memsz,
                "Invalid ELF load segment",
            )

            loads.append((address, offset, filesz))

        elif kind == PT_DYNAMIC:
            dynamics.append(data[offset:offset + filesz])

        elif kind == PT_INTERP:
            value = data[offset:offset + filesz]

            require(
                value.endswith(b"\0")
                and b"\0" not in value[:-1],
                "Malformed ELF interpreter",
            )

            interpreters.append(
                value[:-1].decode("ascii")
            )

    require(loads, "Missing ELF load segments")

    require(
        len(interpreters) <= 1,
        "Multiple ELF interpreters",
    )

    require(
        len(dynamics) <= 1,
        "Multiple ELF dynamic segments",
    )

    result = {
        "elf_type": elf_type,
        "machine": machine,
        "interpreter": (
            interpreters[0] if interpreters else None
        ),
        "needed": [],
        "soname": None,
        "search_paths": [],
        "sha256": hashlib.sha256(data).hexdigest(),
    }

    if not dynamics:
        return result

    dynamic = dynamics[0]

    require(
        len(dynamic) > 0 and len(dynamic) % 16 == 0,
        "Malformed ELF dynamic segment",
    )

    tags = {}
    terminated = False

    for offset in range(0, len(dynamic), 16):
        tag, value = struct.unpack_from(
            "<qQ", dynamic, offset
        )

        if tag == DT_NULL:
            terminated = True
            break

        tags.setdefault(tag, []).append(value)

    require(terminated, "Missing DT_NULL")

    for tag in (DT_STRTAB, DT_STRSZ, DT_SONAME, DT_RPATH, DT_RUNPATH):
        require(
            len(tags.get(tag, [])) <= 1,
            "Duplicate ELF dynamic tag",
        )

    require(
        not any(tag in tags for tag in (
            0x6ffffefb,
            0x6ffffefc,
            0x7ffffffd,
            0x7fffffff,
        )),
        "Unsupported dynamic loading directive",
    )

    string_tags = (
        DT_NEEDED,
        DT_SONAME,
        DT_RPATH,
        DT_RUNPATH,
    )

    if not any(tag in tags for tag in string_tags):
        return result

    require(
        DT_STRTAB in tags and DT_STRSZ in tags,
        "Missing ELF dynamic string table",
    )

    address = tags[DT_STRTAB][0]
    size = tags[DT_STRSZ][0]

    require(size > 0, "Empty dynamic string table")

    matches = {
        offset + address - start
        for start, offset, length in loads
        if start <= address
        and address + size <= start + length
    }

    require(
        len(matches) == 1,
        "Invalid dynamic string table mapping",
    )

    start = next(iter(matches))
    table = data[start:start + size]

    require(
        len(table) == size and table[0] == 0,
        "Invalid dynamic string table",
    )

    def string_at(offset):
        require(
            offset < len(table),
            "Invalid dynamic string offset",
        )

        end = table.find(b"\0", offset)

        require(end >= 0, "Unterminated dynamic string")

        return table[offset:end].decode("ascii")

    result["needed"] = [
        string_at(value)
        for value in tags.get(DT_NEEDED, [])
    ]

    require(
        len(result["needed"]) == len(set(result["needed"])),
        "Duplicate DT_NEEDED dependency",
    )

    require(
        all(library_name(name) for name in result["needed"]),
        "Invalid shared library dependency name",
    )

    if DT_SONAME in tags:
        result["soname"] = string_at(tags[DT_SONAME][0])

    for tag in (DT_RPATH, DT_RUNPATH):
        if tag in tags:
            result["search_paths"].append(
                string_at(tags[tag][0])
            )

    return result


def resolve_closure(load):
    pending = list(ROOTS)
    records = {}

    while pending:
        path = pending.pop(0)

        if path in records:
            continue

        require(
            len(records) < 512,
            "ELF dependency closure exceeds limit",
        )

        try:
            payload = load(path)
        except (FileNotFoundError, KeyError) as error:
            raise ValueError(
                f"Missing native ELF dependency: {path}"
            ) from error

        try:
            info = parse_elf(payload)
        except (ValueError, struct.error) as error:
            raise ValueError(
                f"Invalid ELF input {path}: {error}"
            ) from error

        require(
            not any(info["search_paths"]),
            f"Unexpected ELF search path: {path}",
        )

        if path.startswith("system/lib64/"):
            require(
                info["elf_type"] == 3,
                f"Dependency is not a shared object: {path}",
            )

            require(
                info["interpreter"] is None,
                f"Shared object has interpreter: {path}",
            )

            require(
                info["soname"] is None
                or info["soname"] == path.rsplit("/", 1)[1],
                f"Shared library SONAME mismatch: {path}",
            )

        elif path == "system/bin/linker64":
            require(
                info["interpreter"] is None
                and not info["needed"],
                "Native linker is not self-contained",
            )

        else:
            require(
                info["interpreter"] in (None, INTERPRETER),
                f"Unexpected ELF interpreter: {path}",
            )

            require(
                not info["needed"]
                or info["interpreter"] == INTERPRETER,
                f"Dynamic executable lacks native interpreter: {path}",
            )

        records[path] = info

        for needed in info["needed"]:
            pending.append("system/lib64/" + needed)

    return {
        "format": "BOOT28-ENG-EFI-ELF-closure-v1",
        "architecture": "x86_64",
        "roots": list(ROOTS),
        "elf_count": len(records),
        "libraries": sorted(
            path for path in records
            if path.startswith("system/lib64/")
        ),
        "elf_inputs": dict(sorted(records.items())),
        "dependency_names_resolved": True,
        "symbol_resolution_verified": False,
        "isa_compatibility_verified": False,
        "runtime_verified": False,
    }
