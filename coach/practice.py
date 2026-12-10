#!/usr/bin/env python3
"""A pretend prospect to rehearse with. They talk through your speakers, hear you through the coach's
transcript, and answer.

    meetscribe-coach practice          starts a recording, the coach and the prospect
"""
import argparse
import json
import os
import queue
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import coach

PERSONA = "You manage a small team at a mid-sized company, on a first call with someone selling software."

PROSPECT = """You are playing the prospect on a practice sales call, so the seller can rehearse. {persona}

Each message is what the seller just said, taken down by speech to text, so expect mistakes. Reply with \
only the words you say out loud: one or two short sentences of plain spoken English, with no stage \
directions and no formatting.

Behave like a real, busy person. React to what they actually said. Make them work for it: answer what is \
asked and don't volunteer the rest. Over the call, raise the concerns your description gives you, or \
else a couple of real ones (price, the effort of switching, who has to approve it), one at a time. If an answer is \
vague, say so politely. When they wrap up, say goodbye."""

OPENING = "(The call just connected. Say hello and, in one sentence, why you took the call.)"


def persona_from(brief):
    """Who to play: the brief's `## Prospect` section, or else whoever the brief is about."""
    section = coach.prospect_section(brief)
    if section and section.group(1).strip():
        return section.group(1).strip()
    return ("The seller wrote these notes before the call. Play the person they are about, and never recite "
            "them.\n" + brief)


class Page:
    """Follows the coach's page. When the coach quits, `closed` is set and the practice is over."""

    def __init__(self, url):
        self.url = url
        self.lock = threading.Lock()
        self.status = ""
        self.speaking = []
        self.lines = {}  # start time -> text, mine only
        self.theirs = 0  # lines that arrived through the computer's audio
        self.changed = time.monotonic()
        self.closed = threading.Event()

    def follow(self):
        for _ in range(150):
            try:
                stream = urllib.request.urlopen(self.url + "/events", timeout=40)
                break
            except OSError:
                time.sleep(0.2)
        else:
            return self.closed.set()
        try:
            for raw in stream:
                if raw.startswith(b"data: "):
                    self.update(json.loads(raw[6:]))
        except OSError:
            pass
        self.closed.set()

    def update(self, state):
        with self.lock:
            self.status = state["status"]
            self.speaking = [who for who in state.get("speaking", []) if who != "them"]
            self.theirs += any(line["who"] == "them" for line in state["lines"])
            mine = {line["start"]: line["text"] for line in state.get("mine", [])}
            if mine != self.lines:  # replaced whole, so an echo the coach removes is gone here too
                self.lines = mine
                self.changed = time.monotonic()

    def wait_again(self):
        """The prospect just stopped: give the coach time to finish removing their echo."""
        with self.lock:
            self.changed = time.monotonic()

    def my_turn(self, used, said, pause):
        """What I have said since the prospect last answered, once I seem to be done. `said` is the
        prospect's last line, which the mic picks up when it plays through speakers."""
        with self.lock:
            quiet = time.monotonic() - self.changed
            if quiet < pause or (self.speaking and quiet < pause + 4):
                return ""
            fresh = sorted((start, text) for start, text in self.lines.items() if start not in used)
        if not fresh:
            return ""
        used.update(start for start, _ in fresh)  # answered once, even if the text is tidied later
        return coach.strip_echo(" ".join(text for _, text in fresh), said)


def answer(claude, message):
    claude.send(message)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            event = claude.events.get(timeout=1)
        except queue.Empty:
            continue
        if event is None:
            break
        if event.get("type") == "result":
            return "" if event.get("is_error") else event.get("result", "").strip()
    return ""


def speak(text, closed, voice=None):
    """Play through the default output, so the recording hears it as the other side."""
    with tempfile.TemporaryDirectory(prefix="coach-practice-") as work:
        audio = Path(work) / "line.aiff"
        subprocess.run(["say", *(["-v", voice] if voice else []), "-o", audio, "--", text], check=True)
        player = subprocess.Popen(["afplay", audio])
        while player.poll() is None:
            if closed.wait(0.1):
                player.kill()
        player.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description="practice a call against a pretend prospect")
    parser.add_argument("--persona", default=os.environ.get("COACH_PERSONA") or PERSONA, help="who they are")
    parser.add_argument("--brief", help="play the person in this call brief")
    parser.add_argument("--model", default=os.environ.get("COACH_PRACTICE_MODEL") or "haiku")
    parser.add_argument("--voice", default=os.environ.get("COACH_PRACTICE_VOICE"), help="see `say -v ?`")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds of quiet that end your turn")
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    args = parser.parse_args(argv)

    persona = persona_from(Path(args.brief).read_text()) if args.brief else f"{args.persona} Your name is Sam unless said otherwise."
    claude = coach.Claude(PROSPECT.format(persona=persona), args.model, max_turns=10_000)
    claude.start()
    page = Page(args.url)
    threading.Thread(target=page.follow, daemon=True).start()
    try:
        started = time.monotonic()
        while not page.status.startswith("listening"):
            if page.closed.wait(0.2) or time.monotonic() - started > 180:
                return print("the coach never started listening")

        used, said, message, spoke_at, checked = set(), "", OPENING, 0, False
        while not page.closed.is_set():
            if message:
                asked = time.monotonic()
                said = answer(claude, message)
                if not said:
                    print("the prospect did not answer", flush=True)
                    break
                print(f"prospect ({time.monotonic() - asked:.1f}s): {said}", flush=True)
                speak(said, page.closed, args.voice)
                spoke_at = time.monotonic()
                page.wait_again()
            elif not checked and time.monotonic() - spoke_at > 4:
                checked = True
                if not page.theirs:
                    print("the computer's audio is not reaching the coach", flush=True)
            page.closed.wait(0.1)
            message = page.my_turn(used, said, args.pause)
    except KeyboardInterrupt:
        pass
    finally:
        claude.stop()


if __name__ == "__main__":
    main()
