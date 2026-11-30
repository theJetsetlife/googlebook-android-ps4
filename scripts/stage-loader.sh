#!/usr/bin/env bash
# Stage the supplied 1024 MB candidate artifact without modifying its code.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
if [ "$#" -ne 1 ]; then
  echo "Usage: bash scripts/stage-loader.sh /path/to/chromeos-ps4-v1.01-loader.zip" >&2
  exit 2
fi
python3 - "$1" "$B/out/loader" <<'PY'
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import zipfile

archive, target = sys.argv[1], Path(sys.argv[2])
name = "linux-1024mb.bin"
expected = "06067c680b52716632d2c94511f1f298bf8d1327d9d2d863231af34a09d022a5"
with zipfile.ZipFile(archive) as z:
    if sorted(z.namelist()) != sorted([name, name + ".sha256"]):
        raise SystemExit("Unexpected archive members")
    if z.getinfo(name).file_size != 329088:
        raise SystemExit("Unexpected binary size")
    if z.getinfo(name + ".sha256").file_size != 65:
        raise SystemExit("Unexpected checksum manifest size")
    data = z.read(name)
    manifest = z.read(name + ".sha256").decode("ascii").strip()
if hashlib.sha256(data).hexdigest() != expected or manifest != expected:
    raise SystemExit("Loader checksum mismatch")
target.mkdir(parents=True, exist_ok=True)
for filename, contents in ((name, data), (name + ".sha256", (expected + "\n").encode())):
    with tempfile.NamedTemporaryFile(dir=target, delete=False) as f:
        tmp = f.name
        f.write(contents)
    os.chmod(tmp, 0o644)
    os.replace(tmp, target / filename)
print(f"Staged {target / name}")
print("Candidate only: firmware 14.02 hardware validation remains pending.")
PY
