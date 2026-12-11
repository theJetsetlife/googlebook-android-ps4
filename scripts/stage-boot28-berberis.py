#!/usr/bin/env python3
"""Stage a one-property Berberis experiment from the exact Ruby system input."""
import argparse
import re
from pathlib import Path

KEY = b"ro.dalvik.vm.native.bridge"
EXPECTED = {
    KEY: b"libhoudini.so",
    b"ro.dalvik.vm.isa.arm64": b"x86_64",
    b"ro.berberis.is_2nd_native_bridge": b"true",
    b"ro.berberis.version": b"16.0.0",
}


def stage(data: bytes) -> bytes:
    for key, value in EXPECTED.items():
        pattern = rb"(?m)^[ \t]*" + re.escape(key) + rb"[ \t]*=[ \t]*([^\r\n]*)"
        matches = re.findall(pattern, data)
        if len(matches) != 1 or matches[0].strip() != value:
            raise ValueError("Missing, duplicate or unexpected property: " + key.decode())
    pattern = rb"(?m)^(" + re.escape(KEY) + rb"=)libhoudini\.so(?=\r?$)"
    result, count = re.subn(pattern, rb"\g<1>libndk_translation.so", data)
    if count != 1:
        raise ValueError("Expected exactly one canonical Houdini assignment")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True,
                        help="system/build.prop extracted from the selected system_a input")
    parser.add_argument("--output", type=Path, required=True,
                        help="new staged build.prop, outside the source image/tree")
    args = parser.parse_args()
    if not args.source.is_file() or args.source.is_symlink():
        parser.error("source must be a regular file")
    try:
        candidate = stage(args.source.read_bytes())
        with args.output.open("xb") as out:
            out.write(candidate)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Staging refused: {exc}\n")
    print(f"Staged {args.output}; no device or image modified.")


if __name__ == "__main__":
    main()
