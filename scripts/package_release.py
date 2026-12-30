"""Stage a local release from the built wheel, runtime, demo and release notes.

Run scripts/package.py and scripts/build_demo.py --index-only first. Build
the wheel in dist/ with SOURCE_DATE_EPOCH=1577836800 for fixed timestamps.
Then run python scripts/package_release.py. Nothing is published.
"""
from hashlib import file_digest
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]


def inputs(root, folder, *, tracked=False):
    """Exclude editor state, local Godot imports and hidden directories."""
    if tracked and (root / ".git").exists() and shutil.which("git"):
        names = subprocess.check_output(["git", "ls-files", "-z", "--", folder], cwd=root)
        paths = (root / name for name in names.decode("utf-8").split("\0") if name)
    else:
        # Also support packaging from an unpacked source distribution.
        paths = (root / folder).rglob("*")
    files = []
    for path in paths:
        parts = path.relative_to(root).parts
        if any(p.startswith(".") or p in ("__pycache__", "__MACOSX") for p in parts):
            continue
        if path.name in ("Thumbs.db", "desktop.ini") or path.name.endswith(
                ("~", ".tmp", ".bak", ".swp", ".pyc", ".gd.uid", ".import")):
            continue
        if path.is_file() and not path.is_symlink():
            files.append(path)
    return files


def archive(target, prefix, base, files):
    # Fixed Unix metadata and stored bytes avoid timestamp, platform and
    # compressor differences. Sort the POSIX names identically on Windows.
    with ZipFile(target, "w") as output:
        for path in sorted(files, key=lambda p: p.relative_to(base).as_posix()):
            name = prefix + "/" + path.relative_to(base).as_posix()
            entry = ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            with path.open("rb") as source, output.open(entry, "w") as dest:
                shutil.copyfileobj(source, dest)


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def package(root):
    dist, docs = root / "dist", root / "docs"
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    stem = f"motiva-{version}"
    runtime = dist / "motiva.pyz"
    wheel = dist / f"{stem}-py3-none-any.whl"
    notes = root / "RELEASE.md"
    demo = inputs(root, "docs")
    godot = inputs(root, "examples/godot", tracked=True)
    rook = [docs / "demos" / f"rook.{ext}" for ext in ("glb", "events.json")]
    credits = docs / "demos/ASSETS.md"
    required = [runtime, wheel, notes, *rook, credits, docs / "index.html", docs / "demos/motiva.pyz",
                docs / "demos/shots.js", *(root / "examples/godot" / name for name in
                ("project.godot", "Rook.tscn", "events.gd", "samplers.gd", "player.gd"))]
    available = {runtime, wheel, notes, *demo, *godot}
    missing = [str(p.relative_to(root)) for p in required if p not in available or not p.is_file()]
    if missing:
        raise ValueError("Missing release inputs or untracked project files: " + ", ".join(missing))
    if runtime.read_bytes() != (docs / "demos/motiva.pyz").read_bytes():
        raise ValueError("Demo runtime differs from dist/motiva.pyz. Rebuild the demo index.")

    release = dist / "release"
    generated = (f"{stem}.pyz", f"{stem}-demo.zip", f"{stem}-godot.zip")
    if release.is_symlink():
        raise ValueError("dist/release must be a directory, not a symlink")
    if release.exists():
        expected = {*generated, wheel.name, notes.name, "SHA256SUMS"}
        if any(path.name not in expected for path in release.iterdir()):
            raise ValueError("Move previous or unrelated files out of dist/release before staging")

    # Build and checksum every file before replacing existing outputs.
    with TemporaryDirectory(dir=dist) as tmp:
        stage = Path(tmp)
        shutil.copyfile(runtime, stage / generated[0])
        archive(stage / generated[1], "motiva-demo", docs, demo)
        archive(stage / generated[2], "motiva-godot", root, godot + rook + [credits])
        for path in (wheel, notes):
            shutil.copyfile(path, stage / path.name)
        files = sorted(stage.iterdir(), key=lambda path: path.name)
        checksums = "".join(f"{digest(path)}  {path.name}\n" for path in files)
        manifest = stage / "SHA256SUMS"
        manifest.write_text(checksums, encoding="utf-8", newline="\n")
        release.mkdir(exist_ok=True)
        for name in generated:
            copy = stage / (name + ".tmp")
            shutil.copyfile(stage / name, copy)
            copy.replace(dist / name)
        for path in [*files, manifest]:
            path.replace(release / path.name)
    return release


if __name__ == "__main__":
    try:
        print(package(ROOT))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Release packaging failed: {exc}") from None
