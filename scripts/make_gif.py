"""Assemble the README demo GIF from the frames written by e2e/capture.spec.ts (CAPTURE=1).

Usage: python scripts/make_gif.py [frames_dir] [out.gif]
Frames are downscaled to 900 px wide and palette-quantised to keep the file small.
"""
import sys
from pathlib import Path

from PIL import Image

src = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/cp-frames")
out = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/img/demo.gif")
frames = []
for p in sorted(src.glob("f*.png")):
    im = Image.open(p).convert("RGB")
    im = im.resize((900, round(im.height * 900 / im.width)), Image.LANCZOS)
    frames.append(im.quantize(colors=96, method=Image.MEDIANCUT, dither=Image.Dither.NONE))
durations = [650] * len(frames)
durations[-1] = 2500
frames[0].save(out, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True, disposal=1)
print(f"{out}: {len(frames)} frames, {out.stat().st_size / 1024:.0f} KB")
