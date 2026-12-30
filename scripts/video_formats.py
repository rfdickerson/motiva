"""Publish complete previews atomically so a concurrent page load never sees a partial MP4."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def webm(source, destination):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source),
        "-an", "-pix_fmt", "yuv420p", "-c:v", "libvpx-vp9", "-row-mt", "1",
        "-threads", "4", "-deadline", "realtime", "-cpu-used", "5",
        "-g", "15", "-crf", "22", "-b:v", "0", str(destination)
    ], check=True)


@contextmanager
def publish(dest):
    dest = Path(dest)
    with TemporaryDirectory(dir=dest.parent) as directory:
        movie = Path(directory) / dest.name
        yield movie
        alternate = movie.with_suffix(".webm")
        webm(movie, alternate)
        for file in (movie, alternate, movie.with_suffix(".webp")):
            if file.is_file():
                file.replace(dest.parent / file.name)


if __name__ == "__main__":
    import sys
    for name in sys.argv[1:]:
        path = Path(name)
        with TemporaryDirectory(dir=path.parent) as directory:
            alt = path.with_suffix(".webm")
            temp = Path(directory) / alt.name
            webm(path, temp)
            temp.replace(alt)
            print(alt, flush=True)
