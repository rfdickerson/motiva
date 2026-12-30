"""Render the exported GLB channels to MP4 with preview extras and ffmpeg.

Requires out/{bench,keeper,rook,crawler}.glb. Set MOTIVA_H264 for a different encoder.
"""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["OPENBLAS_NUM_THREADS"] = "1"

from motiva.glb import unpack
from video_formats import publish
from motiva.preview import frames

SHOTS = [("keeper", "greet", "iso"), ("rook", "signal", "iso"),
         ("crawler", "survey", "rear-iso"), ("rook", "service", "other"),
         ("bench", "stamp", "iso")]
OUT = ROOT / "out"
SIZE = 512


def encode(options, output, bitrate):
    return ["ffmpeg", "-loglevel", "error", "-y", *options, "-an", "-pix_fmt", "yuv420p",
            "-c:v", ENCODER, "-b:v", bitrate, "-movflags", "+faststart", str(OUT / output)]


def shot(spec):
    name, clip, view = spec
    glb = (OUT / (name + ".glb")).read_bytes()
    doc, _ = unpack(glb)
    anim = next(a for a in doc["animations"] if a["name"] == clip)
    fps = anim["extras"]["fps"]
    duration = doc["accessors"][anim["samplers"][0]["input"]]["max"][0]
    times = [i / fps for i in range(round(duration * fps))]
    args = ["-f", "rawvideo", "-s", f"{SIZE}x{SIZE}", "-pix_fmt", "rgb24", "-r", str(fps), "-i", "-"]
    print(f"Rendering {clip} ({len(times)} frames)", flush=True)
    with publish(OUT / (clip + ".mp4")) as movie, subprocess.Popen(
            encode(args, movie, "4M"), stdin=subprocess.PIPE) as proc:
        for image in frames(glb, clip, times, SIZE, view):
            proc.stdin.write(image.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("ffmpeg encoding failed")
    print(f"{clip}.mp4 ready", flush=True)


ENCODER = os.environ.get("MOTIVA_H264", "libopenh264")
if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        list(pool.map(shot, SHOTS))
    inputs = [arg for _, clip, _ in SHOTS[:3] for arg in ["-i", str(OUT / (clip + ".mp4"))]]
    subprocess.run(encode(inputs + ["-filter_complex", "hstack=inputs=3:shortest=1"],
                          "motiva.mp4", "10M"), check=True)
