#!/usr/bin/env python3
"""Install pinned openFyde manifests alongside the ChromiumOS manifest."""
import json
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

lock_path, source = map(pathlib.Path, sys.argv[1:])
lock = json.loads(lock_path.read_text())
source = source.resolve()
manifest = source / "openfyde/manifest"
manifest.mkdir(parents=True, exist_ok=True)
def git(*args):
    return subprocess.check_output(["git", "-C", str(manifest), *args], text=True).strip()
if not (manifest / ".git").exists():
    git("init")
    git("remote", "add", "origin", lock["openfyde_manifest"]["url"])
if git("remote", "get-url", "origin") != lock["openfyde_manifest"]["url"]:
    sys.exit("Unexpected openFyde manifest remote")
if git("status", "--porcelain"):
    sys.exit("Local manifest has uncommitted changes")
revision = lock["openfyde_manifest"]["revision"]
git("fetch", "--no-tags", "origin", revision)
git("checkout", "--detach", revision)
local = source / ".repo/local_manifests"
local.mkdir(exist_ok=True)
for path in sorted(manifest.glob("*.xml")):
    root = ET.parse(path)
    for project in root.findall("project"):
        if project.get("remote") == "openfyde" and project.get("name") in lock["projects"]:
            old = project.get("revision")
            if old and old.startswith("refs/"):
                project.set("upstream", old)
            project.set("revision", lock["projects"][project.get("name")])
    # Use a regular file rather than a symlink: keep upstream manifest pristine.
    dest = local / ("ps4-openfyde-" + path.name)
    root.write(dest, encoding="utf-8", xml_declaration=True)
print("Pinned openFyde local manifests installed.")
