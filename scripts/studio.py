"""Render the actual exported glTF channels on the demo page's gridded stage."""
import math
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from motiva.preview import _Scene, _raster, _shade, _studio, _unit, VIEWS

WIDTH, HEIGHT = 960, 720
SS = 1.40


class Stage:
    def __init__(self, glb, clip, times, view, fit=.88):
        self.scene = _Scene(glb, clip)
        eye = _unit(VIEWS[view] if isinstance(view, str) else view)
        right = _unit(np.cross([0, 1, 0], eye))
        self.camera = np.array((right, np.cross(eye, right), eye))
        lo, hi, floor = np.inf, -np.inf, np.inf
        for t in times:
            pos, _ = self.scene.pose(t)
            xy = pos @ self.camera[:2].T
            lo, hi = np.minimum(lo, xy.min(0)), np.maximum(hi, xy.max(0))
            floor = min(floor, pos[:, 1].min())
        self.n, self.h = int(WIDTH * SS), int(HEIGHT * SS)
        self.center = (lo + hi) / 2
        self.scale = min(self.n/(hi-lo)[0], self.h/(hi-lo)[1]) * fit
        self.floor = floor
        self.background = self.stage()

    def project(self, p):
        # Return normalized top-left image coordinates, matching the video pixels.
        x, y = (self.camera[:2] @ np.array([p[0], p[2], -p[1]]) - self.center)*self.scale
        return [round(float(.5 + x/self.n), 6), round(float(.5 - y/self.h), 6)]

    def stage(self):
        n, h = self.n, self.h
        y, x = np.ogrid[-.5:.5:n*1j, -.5:.5:n*1j]
        glow = np.exp(-((x*2.6)**2 + ((y+.016)*3.1)**2))
        pool = np.exp(-((x*2)**2 + ((y+.24)*6)**2))
        level = 16 + glow*43 + pool*17
        # Intersect each orthographic camera ray with the horizontal floor.
        right, up, eye = self.camera
        u = x*n/self.scale + self.center[0]
        v = y*n/self.scale + self.center[1]
        d = (self.floor - v*up[1])/eye[1]
        lines = 0.
        for i in (0,2):
            coord = (right[i]*u + up[i]*v + eye[i]*d)*self.scale*9/n
            lines = np.maximum(lines, (1-abs((coord+.5)%1-.5)*46).clip(0,1))
        level += lines * 16 * np.exp(-((y+.29)*5)**2)
        return np.asarray(level[:,:,None]*[.72,.87,1.03] + [2,3,5],np.float32)

    def frame(self, t):
        pos, linear = self.scene.pose(t)
        xyz = pos @ self.camera.T
        xyz[:,:2] = (xyz[:,:2] - self.center)*self.scale + (self.n-1)/2
        pixels, faces, weights = _raster(xyz,self.scene.tri,self.n)
        # Reuse the preview contact shadow, separated from its light background.
        shadow = _studio(pos,self.floor,self.camera,self.center,self.scale,self.n)[:,:,1]
        blank = np.linspace(.97,.83,self.n)[:,None]*234
        ratio = np.minimum(1., (shadow+1)/blank).astype(np.float32)
        buf = np.asarray(self.background * (ratio*ratio)[:,:,None],np.uint8)
        for start in range(0,len(pixels),250_000):
            batch = slice(start,start+250_000)
            rgb = _shade(self.scene,linear,self.camera,faces[batch],weights[batch])
            buf.reshape(-1,3)[pixels[batch]] = rgb
        edge = (self.n-self.h)//2
        return Image.fromarray(buf[::-1][edge:edge+self.h]).resize((WIDTH,HEIGHT),Image.Resampling.LANCZOS)

    def encode(self, dest, times, fps, poster=0):
        dest = Path(dest)
        self.frame(poster).save(dest.with_suffix(".webp"),quality=95)
        command = ["ffmpeg","-nostdin","-loglevel","error","-y","-f","rawvideo","-s",f"{WIDTH}x{HEIGHT}",
                   "-pix_fmt","rgb24","-r",str(fps),"-i","-","-an","-pix_fmt","yuv420p","-c:v",
                   os.environ.get("MOTIVA_H264","libopenh264"),"-b:v","6M","-g",str(fps//2),
                   "-movflags","+faststart",str(dest)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for t in times:
                proc.stdin.write(self.frame(t).tobytes())
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError(f"ffmpeg failed rendering {dest}")
