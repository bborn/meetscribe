#!/usr/bin/env python3
"""Replay a two-track call through the real coach and print what it showed, with timings."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(them, me, seconds, *extra):
    work = Path(tempfile.mkdtemp(prefix="coach-e2e-"))
    audio = work / "audio"
    audio.mkdir()
    log = open(work / "coach.log", "w")
    coach = subprocess.Popen([ROOT / "coach", "--dir", audio, "--no-screen", "--no-open", "--port", "8766", *extra],
                             stdout=log, stderr=log, env={**os.environ, "COACH_SESSIONS": str(work / "sessions")})
    replay = None
    try:
        for _ in range(100):
            try:
                stream = urllib.request.urlopen("http://127.0.0.1:8766/events", timeout=20)
                break
            except OSError:
                time.sleep(0.2)
        cards = {}
        seen, last, started, end = set(), None, None, time.monotonic() + float(seconds) + 60
        for raw in stream:
            now = time.monotonic()
            if now > end:
                break
            if not raw.startswith(b"data: "):
                continue
            state = json.loads(raw[6:])
            last = state
            if replay is None and state["status"] in ("loading", "listening"):
                time.sleep(2)  # let the models load before the "call" starts
                replay = subprocess.Popen([sys.executable, ROOT / "test/replay.py", them, me, audio])
                started, end = time.monotonic(), time.monotonic() + float(seconds)
                continue
            for hint in state["hints"]:
                if started:
                    first = cards.get(hint["at"], (now - started, None))[0]
                    cards[hint["at"]] = (first, hint)
            for answer in state["answers"]:
                if answer["text"] not in seen:
                    seen.add(answer["text"])
                    print(f"{now - started:5.1f}s LOOKUP {answer['question']}\n{answer['text']}")
        for first, hint in cards.values():
            print(f"{first:5.1f}s HINT {hint['say']} {hint['points']}")
        print("done:", [(q["text"], q["done"]) for q in last["ask"]])
        for line in last["lines"]:
            print(f"  {line['who']}: {line['text']}")
    finally:
        for child in (replay, coach):
            if child:
                child.terminate()
        coach.wait(10)
        print((work / "coach.log").read_text())


if __name__ == "__main__":
    main(*sys.argv[1:])
