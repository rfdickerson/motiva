"""Download pinned x86-64 integration test tools into build/tools, with digest verification."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "build"
BIN = ROOT / "tools"
SCULTA = "https://github.com/wrong-nebula/sculta/releases/download/v0.6.0/"
PATINA = "https://github.com/rfdickerson/patina/releases/download/v1.1.0/"
WINDOWS = os.name == "nt"

if WINDOWS:
    tools = [
        (SCULTA, "sculta-windows-x86_64.zip", "0467e5962d864999de5ab58f8b05f6f985e385308d80cd35a3e6652e7548efba"),
        (PATINA, "Patina-1.1.0-win64-runtime.zip", "b4ca3337de9b2f852881ef5107e9d16a72148558710728166fbbb2827bdf6688"),
    ]
else:
    tools = [
        (SCULTA, "sculta-linux-x86_64-musl.tar.gz", "60230f20dfc6f1474a45084d6529aa972d3f99ad74d78e13446e5ce0f9fa7345"),
        (PATINA, "Patina-1.1.0-Linux-runtime.zip", "688db567e6b88caaba9e1e1d7612d976430a396a389500b95c600a960f9cfc9c"),
    ]


def install(prefix, filename, digest):
    path = ROOT / "deps" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with urllib.request.urlopen(prefix + filename, timeout=60) as response:
            path.write_bytes(response.read())
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {filename}")
    for tool in (["sculta", "sculta-mcp"] if prefix == SCULTA else ["patina"]):
        name = tool + (".exe" if WINDOWS else "")
        if filename.endswith(".zip"):
            with ZipFile(path) as z:
                data = z.read(next(n for n in z.namelist() if Path(n).name == name))
        else:
            with tarfile.open(path, "r:gz") as tar:
                data = tar.extractfile(name).read()
        (BIN / name).write_bytes(data)
        (BIN / name).chmod(0o755)


if __name__ == "__main__":
    BIN.mkdir(parents=True, exist_ok=True)
    for spec in tools:
        install(*spec)
    for tool in ("sculta", "patina"):
        subprocess.run([str(BIN / tool), "--version"], check=True)
    if "GITHUB_PATH" in os.environ:
        with open(os.environ["GITHUB_PATH"], "a", encoding="utf-8") as f:
            print(BIN, file=f)
