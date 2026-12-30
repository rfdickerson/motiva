"""Build a deterministic Python zipapp for Linux and Windows."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
dest = root / "dist" / "motiva.pyz"
dest.parent.mkdir(exist_ok=True)


def entry(name):
    # Fixed timestamps, platform, mode and stored bytes across Python versions.
    info = ZipInfo(name, (2020, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


with ZipFile(dest, "w") as app:
    app.writestr(entry("__main__.py"), "from motiva.__main__ import main\nraise SystemExit(main())\n")
    for module in sorted((root / "motiva").glob("*.py")):
        app.writestr(entry("motiva/" + module.name), module.read_bytes().replace(b"\r\n", b"\n"))
print(dest)
