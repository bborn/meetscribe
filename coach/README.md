# Live call coach (experimental)

A private coach on your side screen during a call. It follows the audio meetscribe is
recording, transcribes it on your Mac, and shows what to ask or say next in large type.

![The coach page during a call](../docs/coach.png)

**What leaves your Mac:** audio, screenshots and transcription stay local. The transcript text, the text
visible on your screen and your brief are sent to Claude, and lookups can search the web.

## Live transcript and screenshots

Once the coach is installed, **every** recording gets these, with or without hints:

- `transcript.txt` is written while you talk, so it is ready as soon as you stop. If the live
  transcriber fails, meetscribe transcribes the audio afterwards as it did before.
- `screens/` gets a picture of your main display each time something on it changes and settles: a
  new page or a drawing. Video, a grid of faces on a call, and a page whose text matches one of the last
  fifteen saved (a scroll, say) are skipped. The transcript says where each one belongs, e.g. `(screen: screens/012m40s.jpg)`.

The screenshots stay on your Mac and show whatever is on that display. **Pause** stops them. Add
`--no-screen` to `COACH_ARGS` to turn them off. They need the Screen Recording permission
described under Install.

## Requirements

An Apple Silicon Mac on macOS 14 or later, Python 3, Xcode's command line tools (for Swift) and
the [`claude`](https://docs.claude.com/en/docs/claude-code/overview) CLI, signed in.

## Install

    ./scripts/install-coach.sh          # builds the transcriber, links meetscribe-coach
    ./scripts/install-launchers.sh      # the SwiftBar plugin, which then shows the coach items

The first call downloads the speech models (about 600 MB) and compiles them, which takes around
40 seconds, so do one short test recording first. For screen reading, allow **SwiftBar** (or your
terminal) under System Settings > Privacy & Security > Screen & System Audio Recording, then
restart it.

## Use

In the menu bar, choose **Start recording with coach**, then a brief or **No brief**. If you're
already recording, choose **Turn on coach**. Drag the page to a screen you aren't sharing.
**Stop & save** ends both. The coach's notes, with its hints, are in `coach.md` next to the
transcript.

- Space asks for the most useful thing you haven't had yet. If there is none, the page says
  `nothing new right now`.
- While you do the talking, as in a demo, the coach checks in about once a minute.
- When the call sounds like it is ending, the unanswered brief questions fill the top of the page.
  Esc hides them (after clearing any lookup cards).
- Until a sentence comes through the computer's audio, the page says `only your mic so far` and
  the coach takes the mic as both of you, so it works with someone in the room. If you see that
  during a video call, the computer's audio isn't being captured.
- `/` lets you type the coach a question.
- **Pause** on the page does what the menu's Pause does: nothing is recorded, transcribed or
  screenshotted until you press **Resume**. The page follows the menu too.
- Lookup results appear as cards under the hint. The newest is open and an older one shows only its
  title; click a title to open or close it. × clears one card and Esc clears them all.

From a terminal: `meetscribe-coach start [path/to/brief.md]`.

## Practice calls

Choose **Practice call** in the menu, then a brief or **No brief**, to rehearse alone. It starts a recording, the coach and a
pretend prospect who talks through your speakers or headphones. Wait for them to say hello, answer
out loud, and they reply after about two seconds of quiet. **Stop & save** ends it. The recording
is saved like any other.

With a brief, the prospect plays the person it is about. Add a `## Prospect` section to say who they
are and what they should push on; the coach is not shown that section. A practice recording gets a
`PRACTICE.txt` file so you can tell it from a real call.

With no brief, describe who they are with `COACH_PERSONA`, for example "You run marketing at a small agency and
this is your first demo of our reporting software." They run on Claude Haiku; set
`COACH_PRACTICE_MODEL=sonnet` for a sharper one. `meetscribe-coach practice [brief.md]` does the
same from a terminal, and the log is `practice.log` in the state folder.

## Briefs

A brief is a short Markdown file about one call. The coach reads it when it starts.

- Choose **New brief…** from the coach submenu, type who the call is with, and fill in the file
  that opens. It appears in the submenu from then on (the eight most recently edited are listed).
- Or ask Claude Code in this folder to "write a brief for my call with Acme". See `CLAUDE.md`.

| Section | What goes in it |
|---|---|
| `## Goal` | What you want out of the call |
| `## Ask` | 3 to 6 short questions. They show on the page and are crossed off as they're answered |
| `## Facts` | Anything the coach should get right: pricing, limits, names, history |

Briefs live in `~/Desktop/meet-recordings/briefs/`.

## Settings

Add any of these to `~/.config/meetscribe/config`:

| Variable | Default | What it does |
|---|---|---|
| `COACH_PERSONA` | a generic manager | Who the practice prospect is |
| `COACH_PRACTICE_MODEL`, `COACH_PRACTICE_VOICE` | `haiku`, system voice | Their model and `say` voice |
| `COACH_DOCS` | none | A folder the coach may search, e.g. your help articles |
| `COACH_BRIEFS` | `<recordings folder>/briefs` | Where briefs live |
| `COACH_ARGS` | none | Extra flags: `--screen 2`, `--no-screen`, `--no-research`, `--model NAME` |
| `COACH_EDITOR` | `open -t` | What opens a new brief |
| `COACH_MEETSCRIBE` | `meetscribe` on your PATH | The recorder to start |
| `COACH_STATE`, `COACH_STATE_PREFIX` | `~/.local/state/meetscribe`, none | Where the recorder keeps its state, for a modified recorder |

Log: `coach.log` in the state folder.

## Lookups

Facts the coach can't answer from the brief go to Claude subagents: your `COACH_DOCS` folder
first, and the web in the background. Claude never asks for permission during a call; anything
not approved in advance is refused.

## Test

    python3 coach/test/test_coach.py
    python3 coach/test/e2e.py THEM.wav ME.wav SECONDS --no-research   # replays a call in real time

Design notes and measurements: [`DESIGN.md`](DESIGN.md).
