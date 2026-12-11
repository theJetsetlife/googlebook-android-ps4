#!/usr/bin/env python3
"""Check that an assembled system tree has a coherent ARM64 translator (libndk_translation).

Reuses the fail-closed gate from build-runtime-system-candidate.py: the bridge properties must
match, the guest ELF files must have the expected machine types, and libndk_translation.so must
export NativeBridgeItf. This proves the translator is wired in; it does not run an ARM64 app.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def load_gate():
    sys.path.insert(0, str(SCRIPT_DIR))
    spec = importlib.util.spec_from_file_location(
        "build_runtime_system_candidate", SCRIPT_DIR / "build-runtime-system-candidate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-root", required=True, type=Path,
                        help="directory holding the system partition contents (contains lib64/)")
    parser.add_argument("--build-prop", type=Path,
                        help="system build.prop (default: <system-root>/build.prop)")
    args = parser.parse_args(argv)

    gate = load_gate()
    root = args.system_root
    build_prop = args.build_prop or root / "build.prop"
    # The gate names files relative to a tree whose top directory is "system/".
    tree = root.parent if root.name == "system" else root
    try:
        gate.verify_berberis_candidate(tree, build_prop.read_bytes())
    except SystemExit as exc:
        print(f"NOT READY: {exc}")
        return 1
    except Exception as exc:  # the gate's tree helpers raise their own error type for missing paths
        print(f"NOT READY: {type(exc).__name__}: {exc}")
        return 1
    print("READY: ARM64 translator properties and guest files are coherent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
