
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def run(command, cwd=None):
    result = subprocess.run(
        list(map(str, command)),
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    if result.returncode:
        raise RuntimeError(
            "Source replay command failed: "
            + " ".join(map(str, command))
            + "\n" + result.stderr.decode(errors="replace")
        )

    return result.stdout


def verify_live_stack(
    root, active, patchdir, patches, coverage, backup
):
    paths = {}

    for project, metadata in sorted(active.items()):
        checkout = root / project

        head = run([
            "git", "rev-parse", "HEAD",
        ], cwd=checkout).decode().strip()

        if head.lower() != metadata["revision"].lower():
            raise RuntimeError(
                "Live HEAD differs from manifest: " + project
            )

        status = run([
            "git", "status", "--porcelain=v1", "-z",
            "--untracked-files=all", "--no-renames",
        ], cwd=checkout)

        for record in status.split(b"\0"):
            if not record:
                continue

            relative = os.fsdecode(record[3:])
            full = project + "/" + relative

            if (
                full == "external/protobuf/Android.bp.orig"
                and backup.get("verified") is True
            ):
                continue

            if full not in coverage:
                raise RuntimeError(
                    "Unaccounted source change: " + full
                )

            paths[full] = (project, relative)

    for full in coverage:
        owners = [
            p for p in active
            if full.startswith(p + "/")
        ]

        if not owners:
            raise RuntimeError("No project owns: " + full)

        project = max(owners, key=len)
        relative = full[len(project) + 1:]

        paths[full] = (project, relative)

    with tempfile.TemporaryDirectory(
        prefix="boot28-exact-source-replay-"
    ) as directory:
        scratch = Path(directory)

        for full in sorted(paths):
            source = root / full
            target = scratch / full

            if source.is_symlink():
                raise RuntimeError(
                    "Unexpected source symlink: " + full
                )

            if source.exists():
                if not source.is_file():
                    raise RuntimeError(
                        "Unexpected source object: " + full
                    )

                target.parent.mkdir(
                    parents=True, exist_ok=True
                )

                shutil.copy2(source, target)

        for filename, project in reversed(
            list(patches.items())
        ):
            command = ["git", "apply", "--reverse"]

            if project != ".":
                command.append("--directory=" + project)

            run(
                command + [str(patchdir / filename)],
                cwd=scratch,
            )

        for full, (project, relative) in sorted(
            paths.items()
        ):
            checkout = root / project
            target = scratch / full

            entry = run([
                "git", "ls-tree", "-z", "HEAD",
                "--", relative,
            ], cwd=checkout)

            if not entry:
                if target.exists() or target.is_symlink():
                    raise RuntimeError(
                        "Residual added file: " + full
                    )
                continue

            metadata, name = entry.rstrip(b"\0").split(
                b"\t", 1
            )

            mode, kind, object_id = metadata.split()

            if kind != b"blob" or mode not in (
                b"100644", b"100755"
            ):
                raise RuntimeError(
                    "Unsupported pinned source object: " + full
                )

            if not target.is_file() or target.is_symlink():
                raise RuntimeError(
                    "Missing reversed source: " + full
                )

            expected = run([
                "git", "cat-file", "blob",
                object_id.decode(),
            ], cwd=checkout)

            if target.read_bytes() != expected:
                raise RuntimeError(
                    "Residual source bytes: " + full
                )

            executable = bool(
                target.stat().st_mode & 0o111
            )

            if executable != (mode == b"100755"):
                raise RuntimeError(
                    "Residual source mode: " + full
                )

    return {
        "projects": len(active),
        "files": len(paths),
    }
