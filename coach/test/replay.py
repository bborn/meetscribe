#!/usr/bin/env python3
"""Grow them.wav/me.wav in real time, the way sccap writes them: replay.py THEM ME OUTDIR [speed]"""
import subprocess
import sys
import time
from pathlib import Path


def pcm(path, rate):
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ar", str(rate), "-ac", "1", "-f", "s16le", "-"],
        check=True, capture_output=True).stdout


def main(them, me, outdir, speed=1.0):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    tracks = [(pcm(them, 16000), 16000, out / "them.wav"), (pcm(me, 48000), 48000, out / "me.wav")]
    files = [open(path, "wb", buffering=0) for _, _, path in tracks]
    for f in files:
        f.write(bytes(44))
    start = time.monotonic()
    sent = [0, 0]
    while any(sent[i] < len(data) for i, (data, _, _) in enumerate(tracks)):
        time.sleep(0.05)
        elapsed = (time.monotonic() - start) * speed
        for i, (data, rate, _) in enumerate(tracks):
            upto = min(len(data), int(elapsed * rate) * 2)
            if upto > sent[i]:
                files[i].write(data[sent[i]:upto])
                sent[i] = upto


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 1.0)
